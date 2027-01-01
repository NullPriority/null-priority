//! Execute `Operation::SetPublicTapState` through `events::commit_ordinary_taps`.

use super::{EffectProgress, bindings, completed, effect_error, invalid_state};
use crate::game::artifacts::{CardType, Catalog, ObjectPredicate};
use crate::game::events;
use crate::game::layers::{self, MatchContext};
use crate::game::scheduler::StackEntry;
use crate::game::state::{State, Zone};
use crate::game::wire::{Error, Target};

/// Tap a simultaneous cohort and leave one shared source continuity proof.
pub(super) fn tap_selection_while_source_remains_tapped(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
) -> Result<EffectProgress, Error> {
    let selected = layers::select_battlefield(state, catalog, predicate, MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    })?;
    let mut changed = !events::commit_public_tap_state_snapshot(state, catalog, &selected, true)
        .map_err(|error| effect_error(entry, error))?.is_empty();
    if let Some(source) = bindings::live_battlefield_source(state, entry)
        && state.object(source).is_ok_and(|card| card.tapped)
        && !selected.is_empty()
    {
        let history = state.start_source_continuity(source)
            .map_err(|error| effect_error(entry, error))?;
        for object in selected {
            changed |= state.lock_untap_while_source_tapped(object, source, history.snapshot())
                .map_err(|error| effect_error(entry, error))?;
        }
    }
    Ok(completed(changed))
}

/// Tap or untap every current battlefield permanent matching `predicate`,
/// optionally scoped to one targeted player and/or excluding the live source.
///
/// Reuses `layers::matches` for predicate/controller evaluation and
/// `events::commit_ordinary_taps` for atomic cohort staging, CR 122.1d stun
/// counter replacement, `TapChanged` receipts, and observer publishing.
pub(super) fn execute(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    tapped: bool,
    exclude_source: bool,
    target_player: Option<u8>,
) -> Result<EffectProgress, Error> {
    if events::occurrences::entry_attached_player_attack_reward(catalog, entry)
        == Some(events::occurrences::AttachedPlayerAttackReward::UntapNonland)
    {
        let seat = if predicate.controller_seat.is_some() {
            events::occurrences::opponent_attacking_attached_player(state, entry)
                .map_err(|error| effect_error(entry, error))?
        } else {
            Some(entry.object.controller)
        };
        let Some(seat) = seat else { return Ok(completed(false)) };
        let mut objects = Vec::new();
        for card in state.battlefield().filter(|card| card.tapped && !card.phased_out) {
            let reference = card.reference();
            if layers::current_characteristics(state, catalog, reference)
                .map_err(|error| effect_error(entry, error))?
                .is_some_and(|facts| facts.controller == seat && !facts.has_type(CardType::Land))
            {
                objects.push(reference);
            }
        }
        let emitted = events::commit_public_tap_state_snapshot(state, catalog, &objects, false)
            .map_err(|error| effect_error(entry, error))?;
        return Ok(completed(!emitted.is_empty()));
    }
    if predicate.controller_seat == Some(crate::game::artifacts::ControllerSeatBinding::DefendingPlayer) {
        let objects = bindings::defending_creature_selection(state, catalog, entry, predicate)?;
        let emitted = events::commit_public_tap_state_snapshot(
            state, catalog, &objects, tapped,
        ).map_err(|error| effect_error(entry, error))?;
        return Ok(completed(!emitted.is_empty()));
    }
    let target_seat = match target_player {
        Some(slot) => match bindings::current_bound_target(state, entry, usize::from(slot))? {
            None => return Ok(completed(false)),
            Some(Target::Player { seat }) => Some(seat),
            Some(_) => {
                return Err(invalid_state(
                    "set_public_tap_state target_player needs a player target",
                ));
            }
        },
        None => None,
    };

    use crate::game::artifacts::object_predicate::ControllerSeatBinding;
    let contextual=predicate.controller_seat==Some(ControllerSeatBinding::ContextPlayer);
    let target_seat=if contextual {
        let player=super::player_hit::grouped_player_hit(state,entry)?;
        if !state.player(player)?.in_game { return Ok(completed(false)); }
        Some(player)
    } else { target_seat };
    let mut predicate=predicate.clone();
    if contextual { predicate.controller_seat=None; }
    let predicate=&predicate;
    let source = bindings::live_battlefield_source(state, entry);
    let context = MatchContext {
        controller: entry.object.controller,
        source,
    };

    let only_source = predicate == &ObjectPredicate {
        zones: vec![Zone::Battlefield],
        is_source: true,
        ..ObjectPredicate::default()
    };
    let mut objects = Vec::new();
    for card in state.battlefield() {
        // The exact source needs no public characteristics to be tapped.
        if card.zone != Zone::Battlefield || card.phased_out
            || (card.face_down && !(only_source && target_seat.is_none()))
        {
            continue;
        }
        let reference = card.reference();
        if exclude_source && source == Some(reference) {
            continue;
        }
        if card.tapped == tapped {
            continue;
        }
        if only_source && target_seat.is_none() {
            if source == Some(reference) {
                objects.push(reference);
            }
            continue;
        }
        let Some(facts) = layers::current_characteristics(state, catalog, reference)
            .map_err(|error| effect_error(entry, error))?
        else {
            continue;
        };
        if target_seat.is_some_and(|seat| facts.controller != seat) {
            continue;
        }
        if crate::game::layers::predicates::matches_with_state(
            state, catalog, card, &facts, predicate, context,
        ) {
            objects.push(reference);
        }
    }

    if objects.is_empty() {
        return Ok(completed(false));
    }

    let emitted = events::commit_ordinary_taps(
        state,
        catalog,
        &objects,
        tapped,
        events::CommittedTapCause::Effect,
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(completed(!emitted.is_empty()))
}

/// One revalidated target controls both clauses. Tap events are published
/// before emptying the pool, and the mana clause also runs with no lands.
pub(super) fn execute_tap_lands_and_empty_mana(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: u8,
) -> Result<EffectProgress, Error> {
    let seat = match bindings::current_bound_target(state, entry, usize::from(target))? {
        Some(Target::Player { seat }) => seat,
        None => return Ok(completed(false)),
        Some(_) => return Err(invalid_state("tap and empty mana requires a player target")),
    };
    let mut lands = Vec::new();
    for card in state.battlefield() {
        if card.phased_out || card.tapped {
            continue;
        }
        let object = card.reference();
        if layers::current_characteristics(state, catalog, object)
            .map_err(|error| effect_error(entry, error))?
            .is_some_and(|facts| facts.controller == seat && facts.has_type(CardType::Land))
        {
            lands.push(object);
        }
    }
    if !lands.is_empty() {
        events::commit_ordinary_taps(state, catalog, &lands, true, events::CommittedTapCause::Effect)
            .map_err(|error| effect_error(entry, error))?;
    }
    state.empty_mana_pool(seat).map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}

/// Resolve both clauses against the same incarnation snapshot. A creature
/// already tapped is still affected by the untap restriction.
pub(super) fn execute_untap_snapshot(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    target_player: Option<u8>,
    use_target_player_untap: bool,
) -> Result<EffectProgress, Error> {
    let target_seat = match target_player {
        Some(slot) => match bindings::current_bound_target(state, entry, usize::from(slot))? {
            Some(Target::Player { seat }) => Some(seat),
            Some(_) => return Err(invalid_state("tap snapshot requires its player target")),
            None => return Ok(completed(false)),
        },
        None => None,
    };
    let named_untap = if use_target_player_untap {
        Some(target_seat.ok_or_else(|| invalid_state("tap snapshot lost its designated untap seat"))?)
    } else {
        None
    };
    let mut predicate = predicate.clone();
    let controller = if let Some(seat) = target_seat {
        predicate.controller = crate::game::artifacts::ControllerRelation::ContextController;
        seat
    } else {
        entry.object.controller
    };
    let context = MatchContext { controller, source: bindings::live_battlefield_source(state, entry) };
    let objects = layers::select_battlefield(state, catalog, &predicate, context)?;
    let changes = objects.iter().copied()
        .filter(|object| state.object(*object).is_ok_and(|card| !card.tapped))
        .collect::<Vec<_>>();
    if !changes.is_empty() {
        events::commit_public_tap_state_snapshot(state, catalog, &changes, true)
            .map_err(|error| effect_error(entry, error))?;
    }
    for &object in &objects {
        if let Some(seat) = named_untap {
            state.prohibit_actor_untap(object, seat)
        } else {
            state.prohibit_next_untap(object, 1)
        }.map_err(|error| effect_error(entry, error))?;
    }
    Ok(completed(!objects.is_empty()))
}

/// Seal the live incarnation set without changing its tapped state.
pub(super) fn execute_freeze_snapshot(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
    scope: crate::game::artifacts::instruction::UntapSnapshotScope,
) -> Result<EffectProgress, Error> {
    use crate::game::artifacts::{CardType, CombatStateFilter, ControllerRelation};
    use crate::game::artifacts::instruction::UntapSnapshotScope;

    let mut predicate = ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() };
    let target = match scope {
        UntapSnapshotScope::AttackingCreatures => {
            predicate.types_all = vec![CardType::Creature];
            predicate.combat_state = Some(CombatStateFilter::Attacking);
            None
        }
        UntapSnapshotScope::TargetPlayerLands | UntapSnapshotScope::TargetOpponentCreaturesAndLands => {
            let Some(Target::Player { seat }) = bindings::current_bound_target(state, entry, 0)? else {
                return Ok(completed(false));
            };
            predicate.controller = ControllerRelation::ContextController;
            predicate.types_any = if scope == UntapSnapshotScope::TargetPlayerLands {
                vec![CardType::Land]
            } else {
                vec![CardType::Creature, CardType::Land]
            };
            Some(seat)
        }
    };
    let context = MatchContext { controller: target.unwrap_or(entry.object.controller), source: None };
    let objects = layers::select_battlefield(state, catalog, &predicate, context)?;
    for &object in &objects {
        if let Some(seat) = target {
            state.prohibit_actor_untap(object, seat)
        } else {
            state.prohibit_next_untap(object, 1)
        }.map_err(|error| effect_error(entry, error))?;
    }
    Ok(completed(!objects.is_empty()))
}

pub(super) fn tap_target_for_mana_value(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    let Some(object) = bindings::legal_bound_object(state, catalog, entry, 0)? else {
        return Ok(completed(false));
    };
    let taps = events::commit_public_tap_state_snapshot(state, catalog, &[object], true)
        .map_err(|error| effect_error(entry, error))?;
    if taps.is_empty() {
        return Ok(completed(false));
    }
    let amount = layers::predicates::mana_value_of(state, catalog, object)?
        .ok_or_else(|| invalid_state("tapped creature lost its mana value"))?;
    if amount > 0 {
        events::produce_fixed_effect_mana(
            state, catalog, entry, entry.object.controller, [0,0,0,0,0,amount],
            crate::game::artifacts::ManaRetention::EndOfStep, None,
        ).map_err(|error| effect_error(entry, error))?;
    }
    Ok(completed(true))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationCost, ActivationResult, ActivationSpec,
        ActivationTiming, CardDefinition, CardProvenance, CardType, ControllerRelation, ManaColor,
        ManaCost, ManaOutput, fixture_catalog_with_tokens,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::events::{CommittedTapCause, EventKind};
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, StackId,
    };

    const ACTOR: SeatId = SeatId(0);
    const OPPONENT_A: SeatId = SeatId(1);
    const OPPONENT_B: SeatId = SeatId(2);
    const CREATURE_ID: &str = "10000000-0000-0000-0000-000000000001";
    const LAND_ID: &str = "10000000-0000-0000-0000-000000000002";

    fn card_def(id: &str, name: &str, card_type: CardType) -> CardDefinition {
        let is_creature = card_type == CardType::Creature;
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: card_type == CardType::Land,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: if is_creature {
                vec![ManaColor::Green]
            } else {
                vec![]
            },
            color_identity: if is_creature {
                vec![ManaColor::Green]
            } else {
                vec![]
            },
            mana_cost: is_creature.then_some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![if card_type == CardType::Land {
                AbilityDefinition {
                    id: format!("{id}:mana"),
                    kind: AbilityKind::Activated {
                        activation: ActivationSpec {
                            access: Default::default(),
                            spend_restriction: None,
                            requirements: Default::default(),
                            timing: ActivationTiming::Priority,
                            cost: ActivationCost {
                                mana: ManaCost {
                                    generic: 0,
                                    colored: [0; 6],
                                },
                                tap_source: true,
                                untap_source: false,
                                sacrifice_source: false,
                                exile_source: false,
                                discard_source: false,
                                life_payment: 0,
                                loyalty_delta: None,
                                crew_power: None,
                                energy_payment: 0,
                                selected_cost: None,
                                station: None,
                            },
                            result: ActivationResult::Mana(ManaOutput::FixedBundle([
                                0, 0, 0, 0, 0, 1,
                            ])),
                        },
                    },
                    targets: vec![],
                    instructions: vec![],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                }
            } else {
                AbilityDefinition {
                    id: format!("{id}:spell"),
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
                }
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

    fn catalog() -> Catalog {
        fixture_catalog_with_tokens(
            vec![
                card_def(CREATURE_ID, "Fixture Bear", CardType::Creature),
                card_def(LAND_ID, "Fixture Land", CardType::Land),
            ],
            vec![],
        )
        .unwrap()
    }

    fn fixture_card(
        definition: &str,
        owner: SeatId,
        controller: SeatId,
        tapped: bool,
    ) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller,
            zone: Zone::Battlefield,
            tapped,
            commander: false,
        }
    }

    fn state_with_players(catalog: &Catalog, player_count: usize, cards: Vec<FixtureCard>) -> State {
        let players = (0..player_count)
            .map(|i| FixturePlayer {
                label: format!("P{i}"),
                life: 40,
            })
            .collect();
        State::from_fixture(
            catalog,
            Fixture {
                game_id: "fixture-tap-state".into(),
                seed: 11,
                first_player: ACTOR,
                config: GameConfig::default(),
                players,
                cards,
            },
        )
        .unwrap()
    }

    fn entry(controller: SeatId, source: Option<ObjectRef>, targets: Vec<Target>) -> StackEntry {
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
                controller,
                kind: StackKind::TriggeredAbility,
                source,
                program: ProgramRef {
                    card: CREATURE_ID.into(),
                    ability: None,
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn battlefield_refs(state: &State, seat: SeatId) -> Vec<ObjectRef> {
        state
            .objects_in(seat, Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect()
    }

    fn creature_predicate(controller: ControllerRelation) -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }
    }

    fn tap_events(state: &State) -> Vec<(ObjectRef, bool, CommittedTapCause)> {
        events::events_after(state, events::EventId(0))
            .iter()
            .filter_map(|event| match &event.kind {
                EventKind::TapChanged {
                    before,
                    tapped,
                    cause,
                    ..
                } => Some((before.reference, *tapped, *cause)),
                _ => None,
            })
            .collect()
    }

    fn assert_completed(progress: EffectProgress, expected_changed: bool) {
        let expected = if expected_changed {
            InstructionOutcome::Applied
        } else {
            InstructionOutcome::Skipped
        };
        assert!(matches!(progress, EffectProgress::Complete(outcome) if outcome == expected));
    }

    #[test]
    fn taps_all_opponent_creatures_and_skips_own_and_noncreatures() {
        let catalog = catalog();
        let mut state = state_with_players(
            &catalog,
            2,
            vec![
                fixture_card(CREATURE_ID, ACTOR, ACTOR, false),
                fixture_card(CREATURE_ID, OPPONENT_A, OPPONENT_A, false),
                fixture_card(CREATURE_ID, OPPONENT_A, OPPONENT_A, false),
                fixture_card(LAND_ID, OPPONENT_A, OPPONENT_A, false),
            ],
        );
        let own_creature = battlefield_refs(&state, ACTOR)[0];
        let opp_refs = battlefield_refs(&state, OPPONENT_A);
        let (opp_c1, opp_c2, opp_land) = (opp_refs[0], opp_refs[1], opp_refs[2]);

        let progress = execute(
            &mut state,
            &catalog,
            &entry(ACTOR, None, vec![]),
            &creature_predicate(ControllerRelation::Opponent),
            true,
            false,
            None,
        )
        .unwrap();

        assert_completed(progress, true);
        assert!(!state.object(own_creature).unwrap().tapped);
        assert!(state.object(opp_c1).unwrap().tapped);
        assert!(state.object(opp_c2).unwrap().tapped);
        assert!(!state.object(opp_land).unwrap().tapped);

        let receipts = tap_events(&state);
        assert_eq!(receipts.len(), 2);
        assert!(receipts
            .iter()
            .all(|(_, tapped, cause)| *tapped && *cause == CommittedTapCause::Effect));
    }

    #[test]
    fn untaps_own_permanents_and_leaves_opponents_tapped() {
        let catalog = catalog();
        let mut state = state_with_players(
            &catalog,
            2,
            vec![
                fixture_card(CREATURE_ID, ACTOR, ACTOR, true),
                fixture_card(LAND_ID, ACTOR, ACTOR, true),
                fixture_card(CREATURE_ID, OPPONENT_A, OPPONENT_A, true),
            ],
        );
        let own_refs = battlefield_refs(&state, ACTOR);
        let opp_creature = battlefield_refs(&state, OPPONENT_A)[0];
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            ..ObjectPredicate::default()
        };

        let progress = execute(
            &mut state,
            &catalog,
            &entry(ACTOR, None, vec![]),
            &predicate,
            false,
            false,
            None,
        )
        .unwrap();

        assert_completed(progress, true);
        assert!(!state.object(own_refs[0]).unwrap().tapped);
        assert!(!state.object(own_refs[1]).unwrap().tapped);
        assert!(state.object(opp_creature).unwrap().tapped);
        assert_eq!(tap_events(&state).len(), 2);
    }

    #[test]
    fn exclude_source_keeps_live_battlefield_source_unchanged() {
        let catalog = catalog();
        let mut state = state_with_players(
            &catalog,
            2,
            vec![
                fixture_card(CREATURE_ID, ACTOR, ACTOR, false),
                fixture_card(CREATURE_ID, ACTOR, ACTOR, false),
                fixture_card(CREATURE_ID, OPPONENT_A, OPPONENT_A, false),
            ],
        );
        let own_refs = battlefield_refs(&state, ACTOR);
        let (source, peer) = (own_refs[0], own_refs[1]);
        let opp_creature = battlefield_refs(&state, OPPONENT_A)[0];

        let progress = execute(
            &mut state,
            &catalog,
            &entry(ACTOR, Some(source), vec![]),
            &creature_predicate(ControllerRelation::Any),
            true,
            true,
            None,
        )
        .unwrap();

        assert_completed(progress, true);
        assert!(!state.object(source).unwrap().tapped);
        assert!(state.object(peer).unwrap().tapped);
        assert!(state.object(opp_creature).unwrap().tapped);
    }

    #[test]
    fn tap_snapshot_keeps_already_tapped_members_and_distinguishes_untap_owners() {
        let catalog = catalog();
        for named in [true, false] {
            let mut state = state_with_players(&catalog, 3, vec![
                fixture_card(CREATURE_ID, OPPONENT_A, OPPONENT_A, false),
                fixture_card(CREATURE_ID, OPPONENT_A, OPPONENT_A, true),
                fixture_card(LAND_ID, OPPONENT_A, OPPONENT_A, false),
                fixture_card(CREATURE_ID, OPPONENT_B, OPPONENT_B, false),
            ]);
            let cohort = battlefield_refs(&state, OPPONENT_A);
            let foreign = battlefield_refs(&state, OPPONENT_B)[0];
            let effect = entry(ACTOR, None, vec![Target::Player { seat: OPPONENT_A }]);
            assert_completed(execute_untap_snapshot(&mut state, &catalog, &effect,
                &creature_predicate(ControllerRelation::Any), Some(0), named).unwrap(), true);
            assert_eq!(tap_events(&state).len(), 1);
            state.change_control(cohort[1], OPPONENT_B).unwrap();
            assert!(!state.object(foreign).unwrap().tapped);
            assert!(state.object(cohort[0]).unwrap().tapped);
            assert!(state.object(cohort[1]).unwrap().tapped);
            assert!(!state.object(cohort[2]).unwrap().tapped);
            if named {
                assert!(state.expire_actor_untap(OPPONENT_B).is_empty());
                assert_eq!(state.expire_actor_untap(OPPONENT_A), [cohort[0], cohort[1]].into_iter().collect());
            } else {
                assert!(state.expire_actor_untap(OPPONENT_A).is_empty());
                assert!(state.consume_next_untap_skip(cohort[1]).unwrap());
                assert!(!state.consume_next_untap_skip(cohort[1]).unwrap());
            }
        }
    }

    #[test]
    fn target_player_affects_only_targeted_seat_in_multiplayer() {
        let catalog = catalog();
        let mut state = state_with_players(
            &catalog,
            3,
            vec![
                fixture_card(CREATURE_ID, ACTOR, ACTOR, false),
                fixture_card(CREATURE_ID, OPPONENT_A, OPPONENT_A, false),
                fixture_card(CREATURE_ID, OPPONENT_B, OPPONENT_B, false),
            ],
        );
        let actor_c = battlefield_refs(&state, ACTOR)[0];
        let opp_a_c = battlefield_refs(&state, OPPONENT_A)[0];
        let opp_b_c = battlefield_refs(&state, OPPONENT_B)[0];

        let progress = execute(
            &mut state,
            &catalog,
            &entry(ACTOR, None, vec![Target::Player { seat: OPPONENT_A }]),
            &creature_predicate(ControllerRelation::Any),
            true,
            false,
            Some(0),
        )
        .unwrap();

        assert_completed(progress, true);
        assert!(!state.object(actor_c).unwrap().tapped);
        assert!(state.object(opp_a_c).unwrap().tapped);
        assert!(!state.object(opp_b_c).unwrap().tapped);
    }

    #[test]
    fn untap_removes_stun_counter_instead_of_untapping_cr_122_1d() {
        let catalog = catalog();
        let mut state = state_with_players(
            &catalog,
            2,
            vec![
                fixture_card(CREATURE_ID, ACTOR, ACTOR, true),
                fixture_card(CREATURE_ID, ACTOR, ACTOR, true),
            ],
        );
        let own_refs = battlefield_refs(&state, ACTOR);
        let (stunned, unstunned) = (own_refs[0], own_refs[1]);
        state.add_counters(stunned, "stun", 2).unwrap();

        let progress = execute(
            &mut state,
            &catalog,
            &entry(ACTOR, None, vec![]),
            &creature_predicate(ControllerRelation::ContextController),
            false,
            false,
            None,
        )
        .unwrap();

        assert_completed(progress, true);
        assert!(state.object(stunned).unwrap().tapped);
        assert_eq!(state.counter_count(stunned, "stun").unwrap(), 1);
        assert!(!state.object(unstunned).unwrap().tapped);
        assert_eq!(
            tap_events(&state),
            vec![(unstunned, false, CommittedTapCause::Effect)]
        );
    }

    #[test]
    fn already_in_target_state_is_noop_and_emits_no_tap_events() {
        let catalog = catalog();
        let mut state = state_with_players(
            &catalog,
            2,
            vec![
                fixture_card(CREATURE_ID, OPPONENT_A, OPPONENT_A, true),
                fixture_card(CREATURE_ID, ACTOR, ACTOR, false),
            ],
        );
        let opp_c = battlefield_refs(&state, OPPONENT_A)[0];
        let own_c = battlefield_refs(&state, ACTOR)[0];

        let progress = execute(
            &mut state,
            &catalog,
            &entry(ACTOR, None, vec![]),
            &creature_predicate(ControllerRelation::Opponent),
            true,
            false,
            None,
        )
        .unwrap();

        assert_completed(progress, false);
        assert!(state.object(opp_c).unwrap().tapped);
        assert!(!state.object(own_c).unwrap().tapped);
        assert!(tap_events(&state).is_empty());
    }

    #[test]
    fn skips_phased_out_permanents() {
        let catalog = catalog();
        let mut state = state_with_players(
            &catalog,
            2,
            vec![
                fixture_card(CREATURE_ID, OPPONENT_A, OPPONENT_A, false),
                fixture_card(CREATURE_ID, OPPONENT_A, OPPONENT_A, false),
            ],
        );
        let opp_refs = battlefield_refs(&state, OPPONENT_A);
        let (phased, live) = (opp_refs[0], opp_refs[1]);
        state.object_mut(phased).unwrap().phased_out = true;

        let progress = execute(
            &mut state,
            &catalog,
            &entry(ACTOR, None, vec![]),
            &creature_predicate(ControllerRelation::Opponent),
            true,
            false,
            None,
        )
        .unwrap();

        assert_completed(progress, true);
        assert!(!state.object(phased).unwrap().tapped);
        assert!(state.object(live).unwrap().tapped);
        assert_eq!(tap_events(&state).len(), 1);
    }

    #[test]
    fn target_player_rejects_non_player_and_respects_opponent_predicate() {
        let catalog = catalog();
        let mut state = state_with_players(
            &catalog,
            2,
            vec![
                fixture_card(CREATURE_ID, ACTOR, ACTOR, false),
                fixture_card(CREATURE_ID, OPPONENT_A, OPPONENT_A, false),
            ],
        );
        let actor_c = battlefield_refs(&state, ACTOR)[0];
        let opp_c = battlefield_refs(&state, OPPONENT_A)[0];

        // Non-opponent target with Opponent predicate taps nothing.
        let progress = execute(
            &mut state,
            &catalog,
            &entry(ACTOR, None, vec![Target::Player { seat: ACTOR }]),
            &creature_predicate(ControllerRelation::Opponent),
            true,
            false,
            Some(0),
        )
        .unwrap();
        assert_completed(progress, false);
        assert!(!state.object(actor_c).unwrap().tapped);
        assert!(!state.object(opp_c).unwrap().tapped);

        // Missing target slot fails closed.
        let err = execute(
            &mut state,
            &catalog,
            &entry(ACTOR, None, vec![]),
            &creature_predicate(ControllerRelation::Opponent),
            true,
            false,
            Some(0),
        )
        .unwrap_err();
        assert!(err.detail.contains("missing announced instruction target"));

        // Non-player target returns an error.
        let err = execute(
            &mut state,
            &catalog,
            &entry(ACTOR, None, vec![Target::Object { object: opp_c }]),
            &creature_predicate(ControllerRelation::Opponent),
            true,
            false,
            Some(0),
        )
        .unwrap_err();
        assert!(err.detail.contains("player target"));
    }
}
