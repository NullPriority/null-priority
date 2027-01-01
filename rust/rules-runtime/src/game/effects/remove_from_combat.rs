//! Execute `Operation::RemoveFromCombat` (CR 506.4) through
//! `combat::remove_from_combat` and ordered untap via
//! `events::commit_ordinary_tap`.

use super::{EffectProgress, bindings, completed, effect_error, invalid_state};
use crate::game::artifacts::instruction::RemoveFromCombatSubject;
use crate::game::artifacts::Catalog;
use crate::game::combat;
use crate::game::events;
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, State, Zone};
use crate::game::wire::{Error, Target};

fn resolve_subject(
    state: &State,
    entry: &StackEntry,
    subject: RemoveFromCombatSubject,
) -> Result<Option<ObjectRef>, Error> {
    match subject {
        RemoveFromCombatSubject::AttackingSource => Ok(match entry.trigger_context {
            events::TriggerContext::Attack { .. } => bindings::live_battlefield_source(state, entry),
            _ => None,
        }),
        RemoveFromCombatSubject::Target { slot } => {
            match bindings::current_bound_target(state, entry, usize::from(slot))? {
                None => Ok(None),
                Some(Target::Object { object }) => Ok(Some(object)),
                Some(_) => Err(invalid_state(
                    "remove_from_combat target must be a permanent object",
                )),
            }
        }
        RemoveFromCombatSubject::EventBlockedAttacker => {
            let events::TriggerContext::BlockPair { event, pair } = &entry.trigger_context else {
                return Ok(None);
            };
            let row = match events::event_at(state, *event).map(|event| &event.kind) {
                Some(events::EventKind::Combat(combat::CombatEvent::BlockingPairs {
                    pairs,
                    ..
                })) => pairs.get(*pair as usize),
                _ => None,
            };
            Ok(row.map(|pair| pair.attacker))
        }
    }
}

#[cfg(test)]
fn execute(state: &mut State, catalog: &Catalog, entry: &StackEntry,
    subject: RemoveFromCombatSubject, untap_before: bool) -> Result<EffectProgress, Error> {
    execute_ordered(state, catalog, entry, subject, untap_before, false)
}

pub(super) fn execute_ordered(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    subject: RemoveFromCombatSubject,
    untap_before: bool,
    untap_after: bool,
) -> Result<EffectProgress, Error> {
    let Some(object) = resolve_subject(state, entry, subject)? else {
        return Ok(completed(false));
    };
    let Ok(card) = state.object(object) else {
        return Ok(completed(false));
    };
    if card.zone != Zone::Battlefield || card.phased_out {
        return Ok(completed(false));
    }
    // The self-attack branch independently untaps the live source even
    // if another effect has already removed it from combat.
    if subject != RemoveFromCombatSubject::AttackingSource
        && !state.combat().is_attacking(object) && !state.combat().is_blocking(object)
    {
        return Ok(completed(false));
    }
    let mut changed = false;
    if untap_before {
        changed |= events::commit_ordinary_tap(
            state,
            catalog,
            object,
            false,
            events::CommittedTapCause::Effect,
        )
        .map_err(|error| effect_error(entry, error))?
        .is_some();
        // Re-verify live battlefield identity after untap (CR 400.7 / CR 122.1d).
        let still_live = state
            .object(object)
            .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out);
        if !still_live {
            return Ok(completed(changed));
        }
    }
    changed |= combat::remove_from_combat(state, object)
        .map_err(|error| effect_error(entry, error))?;
    if untap_after {
        changed |= events::commit_ordinary_tap(
            state, catalog, object, false, events::CommittedTapCause::Effect,
        ).map_err(|error| effect_error(entry, error))?.is_some();
    }
    Ok(completed(changed))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, Keyword,
        ManaColor, ManaCost, fixture_catalog_with_tokens,
    };
    use crate::game::combat::{AttackAssignment, BlockAssignment, CombatEvent, DeclaredBlockPair};
    use crate::game::effects::InstructionOutcome;
    use crate::game::events::{CommittedTapCause, EventKind, TriggerContext};
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, StackId};

    const ATTACKER_SEAT: SeatId = SeatId(0);
    const DEFENDER_SEAT: SeatId = SeatId(1);
    const CREATURE_ID: &str = "20000000-0000-0000-0000-000000000001";

    fn creature_def(id: &str, name: &str) -> CardDefinition {
        let pin = "2".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![Keyword::Haste],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 0, 1],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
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
        fixture_catalog_with_tokens(vec![creature_def(CREATURE_ID, "Fixture Attacker")], vec![])
            .unwrap()
    }

    fn fixture_card(owner: SeatId, controller: SeatId, tapped: bool) -> FixtureCard {
        FixtureCard {
            definition: CREATURE_ID.into(),
            owner,
            controller,
            zone: Zone::Battlefield,
            tapped,
            commander: false,
        }
    }

    fn state_with_players(catalog: &Catalog, cards: Vec<FixtureCard>) -> State {
        State::from_fixture(
            catalog,
            Fixture {
                game_id: "fixture-remove-from-combat".into(),
                seed: 17,
                first_player: ATTACKER_SEAT,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap()
    }

    fn battlefield_refs(state: &State, seat: SeatId) -> Vec<ObjectRef> {
        state
            .objects_in(seat, Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect()
    }

    fn entry(
        controller: SeatId,
        source: Option<ObjectRef>,
        targets: Vec<Target>,
        trigger_context: TriggerContext,
    ) -> StackEntry {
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
            trigger_context,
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

    fn setup_attack_and_block(
        catalog: &Catalog,
        state: &mut State,
        attacker: ObjectRef,
        blocker: ObjectRef,
    ) {
        combat::begin_combat(state);
        combat::declare_attackers(
            catalog,
            state,
            ATTACKER_SEAT,
            &[AttackAssignment {
                attacker,
                defender: DEFENDER_SEAT,
                permanent: None,
            }],
        )
        .unwrap();
        combat::declare_blockers(
            catalog,
            state,
            DEFENDER_SEAT,
            &[BlockAssignment { blocker, attacker }],
        )
        .unwrap();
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

    fn assert_completed(progress: EffectProgress, expected_applied: bool) {
        let expected = if expected_applied {
            InstructionOutcome::Applied
        } else {
            InstructionOutcome::Skipped
        };
        assert!(matches!(progress, EffectProgress::Complete(outcome) if outcome == expected));
    }

    #[test]
    fn removes_attacking_creature_and_keeps_tapped_without_untap_before() {
        let catalog = catalog();
        let mut state = state_with_players(
            &catalog,
            vec![
                fixture_card(ATTACKER_SEAT, ATTACKER_SEAT, false),
                fixture_card(DEFENDER_SEAT, DEFENDER_SEAT, false),
            ],
        );
        let attacker = battlefield_refs(&state, ATTACKER_SEAT)[0];
        let blocker = battlefield_refs(&state, DEFENDER_SEAT)[0];
        setup_attack_and_block(&catalog, &mut state, attacker, blocker);
        state.set_tapped(attacker, true).unwrap();

        let progress = execute(
            &mut state,
            &catalog,
            &entry(
                DEFENDER_SEAT,
                None,
                vec![Target::Object { object: attacker }],
                TriggerContext::None,
            ),
            RemoveFromCombatSubject::Target { slot: 0 },
            false,
        )
        .unwrap();

        assert_completed(progress, true);
        assert!(!state.combat().is_attacking(attacker));
        assert_eq!(state.combat().attacks().count(), 0);
        // CR 506.4: blocker remains blocking until combat ends.
        assert!(state.combat().is_blocking(blocker));
        assert!(state.object(attacker).unwrap().tapped);
        assert!(tap_events(&state).is_empty());
    }

    #[test]
    fn remove_then_untap_keeps_the_original_subject() {
        let catalog = catalog();
        let mut state = state_with_players(&catalog,vec![
            fixture_card(ATTACKER_SEAT,ATTACKER_SEAT,false),
            fixture_card(DEFENDER_SEAT,DEFENDER_SEAT,false),
        ]);
        let attacker = battlefield_refs(&state,ATTACKER_SEAT)[0];
        let blocker = battlefield_refs(&state,DEFENDER_SEAT)[0];
        setup_attack_and_block(&catalog,&mut state,attacker,blocker);
        state.set_tapped(attacker,true).unwrap();
        let frame = entry(ATTACKER_SEAT,None,vec![Target::Object{object:attacker}],TriggerContext::None);
        let run = |state: &mut State| execute_ordered(state,&catalog,&frame,
            RemoveFromCombatSubject::Target { slot:0 },false,true).unwrap();
        assert_completed(run(&mut state),true);
        assert!(!state.combat().is_attacking(attacker));
        assert!(!state.object(attacker).unwrap().tapped);
        state.set_tapped(attacker,true).unwrap();
        assert_completed(run(&mut state),false);
        assert!(state.object(attacker).unwrap().tapped);
    }

    #[test]
    fn removes_blocking_creature_and_leaves_attacker_attacking() {
        let catalog = catalog();
        let mut state = state_with_players(
            &catalog,
            vec![
                fixture_card(ATTACKER_SEAT, ATTACKER_SEAT, false),
                fixture_card(DEFENDER_SEAT, DEFENDER_SEAT, false),
            ],
        );
        let attacker = battlefield_refs(&state, ATTACKER_SEAT)[0];
        let blocker = battlefield_refs(&state, DEFENDER_SEAT)[0];
        setup_attack_and_block(&catalog, &mut state, attacker, blocker);

        let progress = execute(
            &mut state,
            &catalog,
            &entry(
                ATTACKER_SEAT,
                None,
                vec![Target::Object { object: blocker }],
                TriggerContext::None,
            ),
            RemoveFromCombatSubject::Target { slot: 0 },
            false,
        )
        .unwrap();

        assert_completed(progress, true);
        assert!(!state.combat().is_blocking(blocker));
        assert_eq!(state.combat().blocks().count(), 0);
        assert!(state.combat().is_attacking(attacker));
        assert_eq!(state.combat().attacks().count(), 1);
    }

    #[test]
    fn untap_before_untaps_attacker_and_removes_from_combat() {
        let catalog = catalog();
        let mut state = state_with_players(
            &catalog,
            vec![
                fixture_card(ATTACKER_SEAT, ATTACKER_SEAT, false),
                fixture_card(DEFENDER_SEAT, DEFENDER_SEAT, false),
            ],
        );
        let attacker = battlefield_refs(&state, ATTACKER_SEAT)[0];
        let blocker = battlefield_refs(&state, DEFENDER_SEAT)[0];
        setup_attack_and_block(&catalog, &mut state, attacker, blocker);
        state.set_tapped(attacker, true).unwrap();

        let progress = execute(
            &mut state,
            &catalog,
            &entry(
                DEFENDER_SEAT,
                None,
                vec![Target::Object { object: attacker }],
                TriggerContext::None,
            ),
            RemoveFromCombatSubject::Target { slot: 0 },
            true,
        )
        .unwrap();

        assert_completed(progress, true);
        assert!(!state.object(attacker).unwrap().tapped);
        assert!(!state.combat().is_attacking(attacker));
        assert_eq!(
            tap_events(&state),
            vec![(attacker, false, CommittedTapCause::Effect)]
        );
    }

    #[test]
    fn non_combat_permanent_is_noop_even_with_untap_before() {
        let catalog = catalog();
        let mut state =
            state_with_players(&catalog, vec![fixture_card(ATTACKER_SEAT, ATTACKER_SEAT, true)]);
        let idle = battlefield_refs(&state, ATTACKER_SEAT)[0];

        let progress = execute(
            &mut state,
            &catalog,
            &entry(
                ATTACKER_SEAT,
                None,
                vec![Target::Object { object: idle }],
                TriggerContext::None,
            ),
            RemoveFromCombatSubject::Target { slot: 0 },
            true,
        )
        .unwrap();

        assert_completed(progress, false);
        assert!(state.object(idle).unwrap().tapped);
        assert!(tap_events(&state).is_empty());
    }

    #[test]
    fn event_blocked_attacker_resolves_gustcloak_shape_and_untaps_before_removal() {
        let catalog = catalog();
        let mut state = state_with_players(
            &catalog,
            vec![
                fixture_card(ATTACKER_SEAT, ATTACKER_SEAT, false),
                fixture_card(ATTACKER_SEAT, ATTACKER_SEAT, false),
                fixture_card(DEFENDER_SEAT, DEFENDER_SEAT, false),
            ],
        );
        let attacker_refs = battlefield_refs(&state, ATTACKER_SEAT);
        let (savior, blocked_attacker) = (attacker_refs[0], attacker_refs[1]);
        let blocker = battlefield_refs(&state, DEFENDER_SEAT)[0];
        setup_attack_and_block(&catalog, &mut state, blocked_attacker, blocker);
        state.set_tapped(blocked_attacker, true).unwrap();

        let declaration = combat::declaration_id(&state).unwrap_or(events::EventId(1));
        let block_event = events::emit(
            &mut state,
            EventKind::Combat(CombatEvent::BlockingPairs {
                declaration,
                pairs: vec![DeclaredBlockPair {
                    attacker: blocked_attacker,
                    blocker,
                    attacker_facts: None,
                    blocker_facts: None,
                    equipment: Vec::new(),
                }],
            }),
        )
        .unwrap();

        let progress = execute(
            &mut state,
            &catalog,
            &entry(
                ATTACKER_SEAT,
                Some(savior),
                vec![],
                TriggerContext::BlockPair {
                    event: block_event,
                    pair: 0,
                },
            ),
            RemoveFromCombatSubject::EventBlockedAttacker,
            true,
        )
        .unwrap();

        assert_completed(progress, true);
        assert!(!state.object(blocked_attacker).unwrap().tapped);
        assert!(!state.combat().is_attacking(blocked_attacker));
        assert!(state.combat().is_blocking(blocker));
        assert_eq!(
            tap_events(&state),
            vec![(blocked_attacker, false, CommittedTapCause::Effect)]
        );
    }
}
