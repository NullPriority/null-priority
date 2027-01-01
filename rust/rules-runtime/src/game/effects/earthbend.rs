//! CR 701.66 (Earthbend): animate a target land you control as a 0/0 land
//! creature with haste (retaining its land identity and types), place `N`
//! `+1/+1` counters on it, and register a delayed return-to-battlefield-tapped
//! mark that returns the card under its owner's control if it dies or is exiled.

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use super::bindings;
use super::modifiers;
use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::quantity::AmountExpr;
use crate::game::events::{
    self, EventId, ZoneArrival, ZoneContinuation, ZoneOptions, ZoneProgress, ZoneProposal,
};
use crate::game::layers;
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectKind, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode, Target};

/// Incarnation-scoped return mark registered by Earthbend (CR 701.66a).
///
/// While `return_zone` is `None`, `object` is the live earthbent land on the
/// battlefield. When that incarnation dies (`Zone::Graveyard`) or is exiled
/// (`Zone::Exile`), `record_zone_arrivals` advances `object` to the new arrived
/// incarnation and sets `return_zone = Some(destination)`. `reconcile_earthbend_returns`
/// then returns that card tapped under `owner`'s control and drains the mark.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct EarthbendReturnMark {
    pub(crate) object: ObjectRef,
    pub(crate) owner: SeatId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) return_zone: Option<Zone>,
}

/// Outcome of processing pending earthbend graveyard/exile returns.
#[derive(Clone, Debug)]
pub(crate) enum EarthbendReturnOutcome {
    None,
    Returned(Vec<ZoneArrival>),
    Awaiting {
        marks: Vec<EarthbendReturnMark>,
        continuation: ZoneContinuation,
    },
}

/// Register a battlefield return-on-die-or-exile mark for `object` owned by `owner`.
///
/// Returns `true` if a new mark was inserted, or `false` if `object` already
/// has an active battlefield earthbend mark.
pub(crate) fn register_earthbend_return_mark(
    state: &mut State,
    object: ObjectRef,
    owner: SeatId,
) -> bool {
    if state
        .earthbend_return_marks
        .iter()
        .any(|mark| mark.return_zone.is_none() && mark.object == object)
    {
        return false;
    }
    state.earthbend_return_marks.push(EarthbendReturnMark {
        object,
        owner,
        return_zone: None,
    });
    true
}

/// Resolve `Operation::Earthbend { target, amount }` (CR 701.66a).
///
/// Requires catalog schema v6+. If the target left play, phased out, became
/// face-down, or is no longer a land, the instruction fizzles cleanly with
/// `Ok(completed(false))`.
pub(crate) fn execute_earthbend(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: u8,
    amount: &AmountExpr,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "earthbend requires catalog schema v6 or newer",
        ));
    }
    let Some(bound) = bindings::current_bound_target(state, entry, usize::from(target))? else {
        return Ok(completed(false));
    };
    let Target::Object { object } = bound else {
        return Err(invalid_state("earthbend target must be an object"));
    };
    if !modifiers::earthbend_target_is_live_land(state, catalog, object)? {
        return Ok(completed(false));
    }
    let owner = state
        .object(object)
        .map_err(|error| effect_error(entry, error))?
        .owner;
    layers::add_land_creature_animation_persistent(state, catalog, object)
        .map_err(|error| effect_error(entry, error))?;
    let count = modifiers::resolve_earthbend_counter_amount(state, catalog, entry, amount)?;
    let _placed = modifiers::place_earthbend_counters(state, catalog, entry, object, count)?;
    let _registered = register_earthbend_return_mark(state, object, owner);
    Ok(completed(true))
}

/// Advance or prune `State::earthbend_return_marks` after a zone-change batch commits.
///
/// - A battlefield mark whose object dies (`Graveyard`) or is exiled (`Exile`)
///   transitions to a pending return for the new card incarnation (CR 400.7).
///   Tokens that leave play drop their mark (CR 111.8).
/// - A battlefield mark whose object moves to any other zone (hand, library,
///   command) is dropped.
/// - A pending return mark whose graveyard/exile incarnation changes zones
///   again before returning is dropped (CR 400.7).
pub(crate) fn record_zone_arrivals(state: &mut State, arrivals: &[ZoneArrival]) {
    if state.earthbend_return_marks.is_empty() || arrivals.is_empty() {
        return;
    }
    let mut updated = Vec::with_capacity(state.earthbend_return_marks.len());
    let existing = std::mem::take(&mut state.earthbend_return_marks);
    for mark in existing {
        match mark.return_zone {
            None => {
                if let Some(arrival) = arrivals.iter().find(|arrival| {
                    arrival.departure.origin == Zone::Battlefield && arrival.previous == mark.object
                }) {
                    if matches!(arrival.destination, Zone::Graveyard | Zone::Exile)
                        && state.object(arrival.object).is_ok_and(|card| {
                            card.kind == ObjectKind::Card && card.zone == arrival.destination
                        })
                    {
                        updated.push(EarthbendReturnMark {
                            object: arrival.object,
                            owner: mark.owner,
                            return_zone: Some(arrival.destination),
                        });
                    }
                    // Otherwise: moved to hand/library/command or token left play -> drop.
                } else {
                    updated.push(mark);
                }
            }
            Some(expected_zone) => {
                let departed_again = arrivals
                    .iter()
                    .any(|arrival| arrival.previous == mark.object);
                if !departed_again
                    && state.object(mark.object).is_ok_and(|card| {
                        card.kind == ObjectKind::Card && card.zone == expected_zone
                    })
                {
                    updated.push(mark);
                }
            }
        }
    }
    state.earthbend_return_marks = updated;
}

/// Return all pending earthbent cards still in their graveyard/exile zone to
/// the battlefield tapped under their owners' control (CR 701.66a).
///
/// Marks remain intact if `prepare_zone_with_options` awaits an entry replacement
/// choice and are drained strictly after commit.
pub(crate) fn reconcile_earthbend_returns(
    catalog: &Catalog,
    state: &mut State,
    cause: Option<EventId>,
) -> Result<EarthbendReturnOutcome, Error> {
    if !state
        .earthbend_return_marks
        .iter()
        .any(|mark| mark.return_zone.is_some())
    {
        return Ok(EarthbendReturnOutcome::None);
    }
    let mut ready = Vec::new();
    for mark in &state.earthbend_return_marks {
        if mark.return_zone.is_some() {
            ready.push(*mark);
        }
    }
    let mut seen_objects = BTreeSet::new();
    let mut proposals = Vec::new();
    let mut enters_tapped = Vec::new();
    for mark in &ready {
        let Some(expected_zone) = mark.return_zone else {
            continue;
        };
        let eligible = state.player(mark.owner).is_ok_and(|player| player.in_game)
            && state.object(mark.object).is_ok_and(|card| {
                card.kind == ObjectKind::Card && card.zone == expected_zone
            });
        if !eligible || !seen_objects.insert(mark.object) {
            continue;
        }
        proposals.push(
            ZoneProposal::for_object(state, mark.object, Zone::Battlefield, Some(mark.owner))
                .map_err(Error::from)?,
        );
        enters_tapped.push(mark.object);
    }
    if proposals.is_empty() {
        drain_marks(state, &ready);
        return Ok(EarthbendReturnOutcome::None);
    }
    let options = ZoneOptions {
        enters_tapped,
        cause,
        ..ZoneOptions::default()
    };
    let progress = events::prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(Error::from)?;
    match progress {
        ZoneProgress::Complete(draft) => {
            let arrivals =
                events::commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
                    .map_err(Error::from)?;
            drain_marks(state, &ready);
            Ok(EarthbendReturnOutcome::Returned(arrivals))
        }
        ZoneProgress::Awaiting(continuation) => Ok(EarthbendReturnOutcome::Awaiting {
            marks: ready,
            continuation,
        }),
    }
}

fn drain_marks(state: &mut State, drained: &[EarthbendReturnMark]) {
    state
        .earthbend_return_marks
        .retain(|mark| !drained.contains(mark));
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationSpec, CardDefinition, CardProvenance, CardType,
        Keyword, ManaColor, ManaCost, Operation, fixture_catalog, fixture_catalog_v6,
    };
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject, Step};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, StackId,
    };

    const ALICE: SeatId = SeatId(0);
    const BOB: SeatId = SeatId(1);
    const SOURCE_ID: &str = "70000000-0000-0000-0000-000000000001";
    const LAND_ID: &str = "70000000-0000-0000-0000-000000000002";
    const BEAR_ID: &str = "70000000-0000-0000-0000-000000000003";

    fn card_def(id: &str, name: &str, card_types: Vec<CardType>, subtypes: Vec<&str>) -> CardDefinition {
        let pin = "1".repeat(64);
        let is_creature = card_types.contains(&CardType::Creature);
        let is_land = card_types.contains(&CardType::Land);
        let is_spell = card_types.contains(&CardType::Instant)
            || card_types.contains(&CardType::Sorcery);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types,
            legendary: false,
            basic: name == "Forest",
            token: false,
            subtypes: subtypes.into_iter().map(str::to_string).collect(),
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: if is_land {
                vec![]
            } else {
                vec![ManaColor::Green]
            },
            color_identity: vec![ManaColor::Green],
            mana_cost: (!is_land).then_some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: if is_land {
                vec![AbilityDefinition {
                    id: format!("{id}:mana"),
                    kind: AbilityKind::Activated {
                        activation: ActivationSpec::from_v1(ManaColor::Green),
                    },
                    targets: vec![],
                    instructions: vec![],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                }]
            } else {
                vec![AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: vec![],
                    instructions: if is_spell {
                        vec![Operation::GainLife { amount: 1 }]
                    } else {
                        vec![]
                    },
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                }]
            },
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn fixture_card(card: &str, owner: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: card.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        }
    }

    fn build_fixture(cards: Vec<FixtureCard>, v6: bool) -> (Catalog, State) {
        let defs = vec![
            card_def(SOURCE_ID, "Earthbending Lesson", vec![CardType::Sorcery], vec![]),
            card_def(LAND_ID, "Forest", vec![CardType::Land], vec!["forest"]),
            card_def(BEAR_ID, "Bear", vec![CardType::Creature], vec!["bear"]),
        ];
        let catalog = if v6 {
            fixture_catalog_v6(defs).unwrap()
        } else {
            fixture_catalog(defs).unwrap()
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "earthbend-unit".into(),
                seed: 7,
                first_player: ALICE,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Alice".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Bob".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.step = Step::PrecombatMain;
        (catalog, state)
    }

    fn entry(controller: SeatId, targets: Vec<Target>) -> StackEntry {
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: vec![],
            triggered_target_groups: vec![],
            triggered_damage_shares: vec![],
            trigger_declaration: None,
            trigger_occurrence: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            object: StackObject {
                controller,
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: SOURCE_ID.into(),
                    ability: Some(format!("{SOURCE_ID}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn find_ref(state: &State, owner: SeatId, zone: Zone, definition: &str) -> ObjectRef {
        state
            .objects_in(owner, zone)
            .iter()
            .copied()
            .find_map(|id| {
                let card = state.card(id)?;
                (card.definition == definition).then_some(card.reference())
            })
            .expect("expected fixture card")
    }

    fn move_via_pipeline(state: &mut State, catalog: &Catalog, object: ObjectRef, dest: Zone) -> ZoneArrival {
        let proposal = ZoneProposal::for_object(state, object, dest, None).unwrap();
        let ZoneProgress::Complete(draft) =
            events::prepare_zone_with_options(state, catalog, vec![proposal], ZoneOptions::default())
                .unwrap()
        else {
            panic!("expected synchronous zone move");
        };
        let mut arrivals =
            events::commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new()).unwrap();
        assert_eq!(arrivals.len(), 1);
        arrivals.pop().unwrap()
    }

    #[test]
    fn earthbend_animates_land_adds_haste_counters_and_registers_return_mark() {
        let (catalog, mut state) =
            build_fixture(vec![fixture_card(LAND_ID, ALICE, Zone::Battlefield)], true);
        let land = find_ref(&state, ALICE, Zone::Battlefield, LAND_ID);
        let spell = entry(ALICE, vec![Target::Object { object: land }]);

        let progress =
            execute_earthbend(&mut state, &catalog, &spell, 0, &AmountExpr::Fixed(3)).unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(super::super::InstructionOutcome::Applied)
        ));

        let facts = layers::current_characteristics(&state, &catalog, land)
            .unwrap()
            .expect("land characteristics");
        assert!(facts.has_type(CardType::Land));
        assert!(facts.has_type(CardType::Creature));
        assert!(facts.has_keyword(Keyword::Haste));
        assert_eq!(facts.power, Some(3));
        assert_eq!(facts.toughness, Some(3));
        assert_eq!(
            state.object(land).unwrap().counters.get("+1/+1").copied(),
            Some(3)
        );
        assert_eq!(
            state.earthbend_return_marks,
            vec![EarthbendReturnMark {
                object: land,
                owner: ALICE,
                return_zone: None,
            }]
        );

        // Earthbending the same land again adds counters without duplicating the return mark.
        execute_earthbend(&mut state, &catalog, &spell, 0, &AmountExpr::Fixed(2)).unwrap();
        let facts = layers::current_characteristics(&state, &catalog, land)
            .unwrap()
            .expect("land characteristics");
        assert_eq!(facts.power, Some(5));
        assert_eq!(facts.toughness, Some(5));
        assert_eq!(state.earthbend_return_marks.len(), 1);
    }

    #[test]
    fn earthbend_returns_land_tapped_under_owner_when_it_dies() {
        let (catalog, mut state) =
            build_fixture(vec![fixture_card(LAND_ID, ALICE, Zone::Battlefield)], true);
        let land = find_ref(&state, ALICE, Zone::Battlefield, LAND_ID);
        let spell = entry(ALICE, vec![Target::Object { object: land }]);
        execute_earthbend(&mut state, &catalog, &spell, 0, &AmountExpr::Fixed(2)).unwrap();

        let arrival = move_via_pipeline(&mut state, &catalog, land, Zone::Graveyard);
        let gy_land = arrival.object;
        assert_eq!(state.object(gy_land).unwrap().zone, Zone::Graveyard);
        assert_eq!(
            state.earthbend_return_marks,
            vec![EarthbendReturnMark {
                object: gy_land,
                owner: ALICE,
                return_zone: Some(Zone::Graveyard),
            }]
        );

        let EarthbendReturnOutcome::Returned(returned) =
            reconcile_earthbend_returns(&catalog, &mut state, None).unwrap()
        else {
            panic!("expected land to return from graveyard");
        };
        assert_eq!(returned.len(), 1);
        let back = returned[0].object;
        let card = state.object(back).unwrap();
        assert_eq!(card.zone, Zone::Battlefield);
        assert_eq!(card.owner, ALICE);
        assert_eq!(card.controller, ALICE);
        assert!(card.tapped);
        assert!(card.counters.is_empty());
        assert!(state.earthbend_return_marks.is_empty());

        let facts = layers::current_characteristics(&state, &catalog, back)
            .unwrap()
            .expect("returned land characteristics");
        assert!(facts.has_type(CardType::Land));
        assert!(!facts.has_type(CardType::Creature));
        assert!(!facts.has_keyword(Keyword::Haste));
    }

    #[test]
    fn earthbend_returns_land_tapped_when_exiled() {
        let (catalog, mut state) =
            build_fixture(vec![fixture_card(LAND_ID, ALICE, Zone::Battlefield)], true);
        let land = find_ref(&state, ALICE, Zone::Battlefield, LAND_ID);
        let spell = entry(ALICE, vec![Target::Object { object: land }]);
        execute_earthbend(&mut state, &catalog, &spell, 0, &AmountExpr::Fixed(2)).unwrap();

        let arrival = move_via_pipeline(&mut state, &catalog, land, Zone::Exile);
        assert_eq!(state.object(arrival.object).unwrap().zone, Zone::Exile);

        let EarthbendReturnOutcome::Returned(returned) =
            reconcile_earthbend_returns(&catalog, &mut state, None).unwrap()
        else {
            panic!("expected land to return from exile");
        };
        let back = returned[0].object;
        let card = state.object(back).unwrap();
        assert_eq!(card.zone, Zone::Battlefield);
        assert_eq!(card.controller, ALICE);
        assert!(card.tapped);
        assert!(state.earthbend_return_marks.is_empty());
    }

    #[test]
    fn earthbend_drops_mark_on_bounce_or_second_zone_change() {
        // Case 1: bounce to hand does not trigger return.
        let (catalog, mut state) =
            build_fixture(vec![fixture_card(LAND_ID, ALICE, Zone::Battlefield)], true);
        let land = find_ref(&state, ALICE, Zone::Battlefield, LAND_ID);
        let spell = entry(ALICE, vec![Target::Object { object: land }]);
        execute_earthbend(&mut state, &catalog, &spell, 0, &AmountExpr::Fixed(1)).unwrap();
        let _bounced = move_via_pipeline(&mut state, &catalog, land, Zone::Hand);
        assert!(state.earthbend_return_marks.is_empty());
        assert!(matches!(
            reconcile_earthbend_returns(&catalog, &mut state, None).unwrap(),
            EarthbendReturnOutcome::None
        ));

        // Case 2: dies then exiled before return -> delayed trigger loses track (CR 400.7).
        let (catalog, mut state) =
            build_fixture(vec![fixture_card(LAND_ID, ALICE, Zone::Battlefield)], true);
        let land = find_ref(&state, ALICE, Zone::Battlefield, LAND_ID);
        let spell = entry(ALICE, vec![Target::Object { object: land }]);
        execute_earthbend(&mut state, &catalog, &spell, 0, &AmountExpr::Fixed(1)).unwrap();
        let died = move_via_pipeline(&mut state, &catalog, land, Zone::Graveyard);
        let exiled = move_via_pipeline(&mut state, &catalog, died.object, Zone::Exile);
        assert!(state.earthbend_return_marks.is_empty());
        assert_eq!(state.object(exiled.object).unwrap().zone, Zone::Exile);
        assert!(matches!(
            reconcile_earthbend_returns(&catalog, &mut state, None).unwrap(),
            EarthbendReturnOutcome::None
        ));
    }

    #[test]
    fn earthbend_fizzles_when_target_left_or_is_not_a_land() {
        let (catalog, mut state) = build_fixture(
            vec![
                fixture_card(LAND_ID, ALICE, Zone::Battlefield),
                fixture_card(BEAR_ID, ALICE, Zone::Battlefield),
            ],
            true,
        );
        let land = find_ref(&state, ALICE, Zone::Battlefield, LAND_ID);
        let bear = find_ref(&state, ALICE, Zone::Battlefield, BEAR_ID);

        // Non-land target skips cleanly.
        let bear_spell = entry(ALICE, vec![Target::Object { object: bear }]);
        let bear_progress =
            execute_earthbend(&mut state, &catalog, &bear_spell, 0, &AmountExpr::Fixed(2)).unwrap();
        assert!(matches!(
            bear_progress,
            EffectProgress::Complete(super::super::InstructionOutcome::Skipped)
        ));
        assert!(state.earthbend_return_marks.is_empty());

        // Land that leaves play before resolution fizzles cleanly.
        let land_spell = entry(ALICE, vec![Target::Object { object: land }]);
        let _departed = state.move_object(land, Zone::Graveyard, None).unwrap();
        let progress =
            execute_earthbend(&mut state, &catalog, &land_spell, 0, &AmountExpr::Fixed(2)).unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(super::super::InstructionOutcome::Skipped)
        ));
        assert!(state.earthbend_return_marks.is_empty());
    }

    #[test]
    fn earthbend_rejects_pre_v6_catalog() {
        let (catalog, mut state) =
            build_fixture(vec![fixture_card(LAND_ID, ALICE, Zone::Battlefield)], false);
        let land = find_ref(&state, ALICE, Zone::Battlefield, LAND_ID);
        let spell = entry(ALICE, vec![Target::Object { object: land }]);
        let err = execute_earthbend(&mut state, &catalog, &spell, 0, &AmountExpr::Fixed(2))
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);
    }

    #[test]
    fn earthbend_return_mark_serde_omission_and_roundtrip() {
        let (catalog, mut state) =
            build_fixture(vec![fixture_card(LAND_ID, ALICE, Zone::Battlefield)], true);
        let default_json = serde_json::to_string(&state).unwrap();
        assert!(!default_json.contains("\"earthbend_return_marks\""));

        let land = find_ref(&state, ALICE, Zone::Battlefield, LAND_ID);
        let spell = entry(ALICE, vec![Target::Object { object: land }]);
        execute_earthbend(&mut state, &catalog, &spell, 0, &AmountExpr::Fixed(2)).unwrap();
        let active_json = serde_json::to_string(&state).unwrap();
        assert!(active_json.contains("\"earthbend_return_marks\""));
        let decoded: State = serde_json::from_str(&active_json).unwrap();
        assert_eq!(decoded.earthbend_return_marks, state.earthbend_return_marks);
        // Suppress unused import lint when Operation is referenced via tests.
        let _ = Operation::Earthbend {
            target: 0,
            amount: AmountExpr::Fixed(1),
        };
    }

    #[test]
    fn earthbend_owner_check_returns_under_owner_even_after_opponent_control() {
        let (catalog, mut state) =
            build_fixture(vec![fixture_card(LAND_ID, ALICE, Zone::Battlefield)], true);
        let land = find_ref(&state, ALICE, Zone::Battlefield, LAND_ID);
        let spell = entry(ALICE, vec![Target::Object { object: land }]);
        execute_earthbend(&mut state, &catalog, &spell, 0, &AmountExpr::Fixed(2)).unwrap();
        // Simulate Bob gaining control of Alice's earthbent land before it dies.
        state.change_control(land, BOB).unwrap();
        let died = move_via_pipeline(&mut state, &catalog, land, Zone::Graveyard);
        let EarthbendReturnOutcome::Returned(returned) =
            reconcile_earthbend_returns(&catalog, &mut state, None).unwrap()
        else {
            panic!("expected return");
        };
        assert_ne!(returned[0].object, died.object);
        let back = state.object(returned[0].object).unwrap();
        assert_eq!(back.zone, Zone::Battlefield);
        assert_eq!(back.owner, ALICE);
        assert_eq!(back.controller, ALICE);
        assert!(back.tapped);
    }
}
