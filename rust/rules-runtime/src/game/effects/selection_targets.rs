//! Target-bound battlefield selection modifiers (CR 201.2, CR 611.2c, CR 613).
//!
//! Executes [`Operation::ModifyTargetBoundSelection`], covering:
//! - [`TargetBoundSelection::SameNameAsTarget`]: target permanent and every
//!   other matching battlefield permanent sharing its current name (CR 201.2;
//!   face-down permanents have no name under CR 201.2a).
//! - [`TargetBoundSelection::ControlledByTargetPlayer`]: every matching
//!   battlefield permanent currently controlled by the targeted player, with
//!   optional untap committed through `events::commit_ordinary_taps` so stun
//!   counters are respected (CR 122.1d).

use super::{bindings, invalid_artifact, invalid_state};
use crate::game::artifacts::instruction::TargetBoundSelection;
use crate::game::artifacts::{Catalog, ObjectPredicate};
use crate::game::events::{self, CommittedTapCause};
use crate::game::layers::{self, MatchContext, Modifier};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, Target};

fn match_context(entry: &StackEntry) -> MatchContext {
    MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    }
}

fn select_same_name_recipients(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    target_slot: u8,
    predicate: &ObjectPredicate,
) -> Result<Vec<ObjectRef>, Error> {
    let Some(bound) = bindings::current_bound_target(state, entry, usize::from(target_slot))? else {
        return Ok(Vec::new());
    };
    let Target::Object { object: target_obj } = bound else {
        return Err(invalid_state(
            "same-name selection modifier requires a permanent target",
        ));
    };
    let Some(target_card) = state.card(target_obj.id) else {
        return Ok(Vec::new());
    };
    if target_card.reference() != target_obj
        || target_card.zone != Zone::Battlefield
        || target_card.phased_out
        || target_card.face_down
    {
        return Ok(Vec::new());
    }
    let Some(target_facts) = layers::current_characteristics(state, catalog, target_obj)? else {
        return Ok(Vec::new());
    };
    if target_facts.name.is_empty() {
        return Ok(Vec::new());
    }
    let candidates = layers::select_battlefield(state, catalog, predicate, match_context(entry))?;
    let mut recipients = Vec::new();
    for candidate in candidates {
        if candidate == target_obj {
            recipients.push(candidate);
            continue;
        }
        let Some(card) = state.card(candidate.id) else {
            continue;
        };
        if card.face_down || card.phased_out || card.zone != Zone::Battlefield {
            continue;
        }
        if let Some(facts) = layers::current_characteristics(state, catalog, candidate)?
            && !facts.name.is_empty()
            && facts.name == target_facts.name
        {
            recipients.push(candidate);
        }
    }
    Ok(recipients)
}

pub(super) fn select_controlled_by_target_player_recipients(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    target_slot: u8,
    predicate: &ObjectPredicate,
) -> Result<Vec<ObjectRef>, Error> {
    let Some(bound) = bindings::current_bound_target(state, entry, usize::from(target_slot))? else {
        return Ok(Vec::new());
    };
    let Target::Player { seat } = bound else {
        return Err(invalid_state(
            "target-player selection modifier requires a player target",
        ));
    };
    select_matching_for_controller(state, catalog, entry, seat, predicate)
}

fn select_matching_for_controller(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    controller: SeatId,
    predicate: &ObjectPredicate,
) -> Result<Vec<ObjectRef>, Error> {
    let candidates = layers::select_battlefield(state, catalog, predicate, match_context(entry))?;
    Ok(candidates
        .into_iter()
        .filter(|candidate| {
            state.card(candidate.id).is_some_and(|card| {
                card.reference() == *candidate
                    && card.zone == Zone::Battlefield
                    && !card.phased_out
                    && card.controller == controller
            })
        })
        .collect())
}

pub(super) fn modify_controller_then_untap(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    power: i32,
    toughness: i32,
    subtypes: Option<&[String]>,
) -> Result<bool, Error> {
    let mut predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..ObjectPredicate::default()
    };
    if let Some(subtypes) = subtypes {
        predicate.subtypes_any = subtypes.to_vec();
    } else {
        predicate.types_all.push(crate::game::artifacts::CardType::Creature);
    }
    // Both parts refer to the same objects selected on resolution.
    let recipients = select_matching_for_controller(
        state, catalog, entry, entry.object.controller, &predicate,
    )?;
    if recipients.is_empty() {
        return Ok(false);
    }
    layers::add_until_end_of_turn_set(state, catalog, &recipients, Modifier {
        power, toughness, ..Modifier::default()
    })?;
    events::commit_ordinary_taps(state, catalog, &recipients, false, CommittedTapCause::Effect)?;
    Ok(true)
}

/// Apply a target-bound until-end-of-turn modifier to every matching
/// battlefield permanent with one shared timestamp (CR 611.2c), and optionally
/// untap those permanents through ordinary tap-event commit (CR 122.1d).
pub(super) fn modify_target_bound_selection(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    selector: &TargetBoundSelection,
    modifier: &Modifier,
    untap: bool,
) -> Result<bool, Error> {
    if !modifier.is_valid() {
        return Err(invalid_artifact("invalid target-bound selection modifier"));
    }
    let recipients = match selector {
        TargetBoundSelection::SameNameAsTarget { target, predicate } => {
            select_same_name_recipients(state, catalog, entry, *target, predicate)?
        }
        TargetBoundSelection::ControlledByTargetPlayer { target, predicate } => {
            select_controlled_by_target_player_recipients(state, catalog, entry, *target, predicate)?
        }
    };
    if recipients.is_empty() {
        return Ok(false);
    }
    layers::add_until_end_of_turn_set(state, catalog, &recipients, modifier.clone())?;
    let mut changed = true;
    if untap {
        let untapped = events::commit_ordinary_taps(
            state,
            catalog,
            &recipients,
            false,
            CommittedTapCause::Effect,
        )?;
        changed = changed || !untapped.is_empty();
    }
    Ok(changed)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, Catalog,
        CounterKind, Keyword, ManaColor, ManaCost, Operation, TargetRequirement,
        fixture_catalog_v6_with_tokens,
    };
    use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, StackId, State, Zone,
    };
    use crate::game::wire::Target;

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL: &str = "20000000-0000-0000-0000-000000000001";
    const BEAR: &str = "20000000-0000-0000-0000-000000000002";
    const ELF: &str = "20000000-0000-0000-0000-000000000003";

    fn creature_predicate() -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }
    }

    fn make_def(
        id: &str,
        name: &str,
        card_type: CardType,
        power: Option<i32>,
        toughness: Option<i32>,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> CardDefinition {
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
            basic: false,
            token: false,
            subtypes: vec![],
            power,
            toughness,
            keywords: vec![],
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 1, 0, 0, 0],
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

    fn build_catalog(
        targets: Vec<TargetRequirement>,
        selector: TargetBoundSelection,
        modifier: Modifier,
        untap: bool,
    ) -> Catalog {
        let spell = make_def(
            SPELL,
            "Test Selection Spell",
            CardType::Instant,
            None,
            None,
            targets,
            vec![Operation::ModifyTargetBoundSelection {
                selector,
                modifier,
                untap,
            }],
        );
        let bear = make_def(
            BEAR,
            "Grizzly Bears",
            CardType::Creature,
            Some(2),
            Some(2),
            vec![],
            vec![],
        );
        let elf = make_def(
            ELF,
            "Llanowar Elves",
            CardType::Creature,
            Some(1),
            Some(1),
            vec![],
            vec![],
        );
        fixture_catalog_v6_with_tokens(vec![spell, bear, elf], vec![]).unwrap()
    }

    fn fcard(definition: &str, owner: SeatId, controller: SeatId, zone: Zone, tapped: bool) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller,
            zone,
            tapped,
            commander: false,
        }
    }

    fn make_state(catalog: &Catalog, cards: Vec<FixtureCard>) -> State {
        State::from_fixture(
            catalog,
            Fixture {
                game_id: "w6c-selection-targets".into(),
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
                cards,
            },
        )
        .unwrap()
    }

    fn make_entry(state: &mut State, targets: Vec<Target>) -> StackEntry {
        let id = state.objects_in(CASTER, Zone::Hand)[0];
        let source = state.card(id).unwrap().reference();
        let stack_source = state.move_object(source, Zone::Stack, Some(CASTER)).unwrap();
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
                source: Some(stack_source),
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

    #[test]
    fn same_name_as_target_modifies_target_and_matching_copies_only() {
        let selector = TargetBoundSelection::SameNameAsTarget {
            target: 0,
            predicate: creature_predicate(),
        };
        let modifier = Modifier {
            power: -3,
            toughness: -3,
            ..Modifier::default()
        };
        let catalog = build_catalog(
            vec![TargetRequirement::Creature],
            selector.clone(),
            modifier.clone(),
            false,
        );
        let mut state = make_state(
            &catalog,
            vec![
                fcard(SPELL, CASTER, CASTER, Zone::Hand, false),
                fcard(BEAR, CASTER, CASTER, Zone::Battlefield, false),
                fcard(BEAR, OPPONENT, OPPONENT, Zone::Battlefield, false),
                fcard(ELF, CASTER, CASTER, Zone::Battlefield, false),
            ],
        );
        let p0_objs = state.objects_in(CASTER, Zone::Battlefield);
        let bear_a = state.card(p0_objs[0]).unwrap().reference();
        let elf = state.card(p0_objs[1]).unwrap().reference();
        let bear_b = state
            .card(state.objects_in(OPPONENT, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let entry = make_entry(&mut state, vec![Target::Object { object: bear_a }]);

        let changed =
            modify_target_bound_selection(&mut state, &catalog, &entry, &selector, &modifier, false)
                .expect("same-name selection modifier should succeed");
        assert!(changed);

        let fa = layers::current_characteristics(&state, &catalog, bear_a)
            .unwrap()
            .unwrap();
        let fb = layers::current_characteristics(&state, &catalog, bear_b)
            .unwrap()
            .unwrap();
        let fe = layers::current_characteristics(&state, &catalog, elf)
            .unwrap()
            .unwrap();
        assert_eq!((fa.power, fa.toughness), (Some(-1), Some(-1)));
        assert_eq!((fb.power, fb.toughness), (Some(-1), Some(-1)));
        assert_eq!((fe.power, fe.toughness), (Some(1), Some(1)));
    }

    #[test]
    fn same_name_as_target_fizzles_when_target_leaves_battlefield() {
        let selector = TargetBoundSelection::SameNameAsTarget {
            target: 0,
            predicate: creature_predicate(),
        };
        let modifier = Modifier {
            power: 2,
            toughness: 2,
            ..Modifier::default()
        };
        let catalog = build_catalog(
            vec![TargetRequirement::Creature],
            selector.clone(),
            modifier.clone(),
            false,
        );
        let mut state = make_state(
            &catalog,
            vec![
                fcard(SPELL, CASTER, CASTER, Zone::Hand, false),
                fcard(BEAR, CASTER, CASTER, Zone::Battlefield, false),
                fcard(BEAR, OPPONENT, OPPONENT, Zone::Battlefield, false),
            ],
        );
        let bear_a = state
            .card(state.objects_in(CASTER, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let bear_b = state
            .card(state.objects_in(OPPONENT, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        state
            .move_object(bear_a, Zone::Graveyard, Some(CASTER))
            .unwrap();
        let entry = make_entry(&mut state, vec![Target::Object { object: bear_a }]);

        let changed =
            modify_target_bound_selection(&mut state, &catalog, &entry, &selector, &modifier, false)
                .expect("fizzled same-name modifier should return Ok(false)");
        assert!(!changed);

        let fb = layers::current_characteristics(&state, &catalog, bear_b)
            .unwrap()
            .unwrap();
        assert_eq!((fb.power, fb.toughness), (Some(2), Some(2)));
    }

    #[test]
    fn controlled_by_target_player_modifies_only_targeted_player_creatures() {
        let selector = TargetBoundSelection::ControlledByTargetPlayer {
            target: 0,
            predicate: creature_predicate(),
        };
        let modifier = Modifier {
            power: -1,
            toughness: -1,
            keywords: vec![Keyword::Trample],
            ..Modifier::default()
        };
        let catalog = build_catalog(
            vec![TargetRequirement::OpponentPlayer],
            selector.clone(),
            modifier.clone(),
            false,
        );
        let mut state = make_state(
            &catalog,
            vec![
                fcard(SPELL, CASTER, CASTER, Zone::Hand, false),
                fcard(BEAR, CASTER, CASTER, Zone::Battlefield, false),
                fcard(ELF, OPPONENT, OPPONENT, Zone::Battlefield, false),
            ],
        );
        let p0_bear = state
            .card(state.objects_in(CASTER, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let p1_elf = state
            .card(state.objects_in(OPPONENT, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let entry = make_entry(&mut state, vec![Target::Player { seat: OPPONENT }]);

        let changed =
            modify_target_bound_selection(&mut state, &catalog, &entry, &selector, &modifier, false)
                .expect("target-player selection modifier should succeed");
        assert!(changed);

        let f0 = layers::current_characteristics(&state, &catalog, p0_bear)
            .unwrap()
            .unwrap();
        let f1 = layers::current_characteristics(&state, &catalog, p1_elf)
            .unwrap()
            .unwrap();
        assert_eq!((f0.power, f0.toughness), (Some(2), Some(2)));
        assert!(!f0.has_keyword(Keyword::Trample));
        assert_eq!((f1.power, f1.toughness), (Some(0), Some(0)));
        assert!(f1.has_keyword(Keyword::Trample));
    }

    #[test]
    fn controller_stats_then_untap_locks_recipients_and_respects_stun() {
        let spell = make_def(SPELL, "Rally", CardType::Instant, None, None, vec![],
            vec![Operation::ModifyControllerCreaturesThenUntap { power: 2, toughness: 1 }]);
        let bear = make_def(BEAR, "Bear", CardType::Creature, Some(2), Some(2), vec![], vec![]);
        let catalog = fixture_catalog_v6_with_tokens(vec![spell, bear], vec![]).unwrap();
        let mut state = make_state(&catalog, vec![
            fcard(SPELL, CASTER, CASTER, Zone::Hand, false),
            fcard(BEAR, CASTER, CASTER, Zone::Battlefield, true),
            fcard(BEAR, CASTER, CASTER, Zone::Battlefield, true),
            fcard(BEAR, OPPONENT, OPPONENT, Zone::Battlefield, true),
        ]);
        let ours = state.objects_in(CASTER, Zone::Battlefield);
        let free = state.card(ours[0]).unwrap().reference();
        let stunned = state.card(ours[1]).unwrap().reference();
        let other = state.card(state.objects_in(OPPONENT, Zone::Battlefield)[0]).unwrap().reference();
        let stun = events::counter_name(CounterKind::Stun);
        state.object_mut(stunned).unwrap().counters.insert(stun.to_string(), 1);
        let entry = make_entry(&mut state, vec![]);
        assert!(modify_controller_then_untap(&mut state, &catalog, &entry, 2, 1, None).unwrap());
        assert!(!state.card(free.id).unwrap().tapped);
        assert!(state.card(stunned.id).unwrap().tapped);
        assert_eq!(state.card(stunned.id).unwrap().counters.get(stun).copied().unwrap_or(0), 0);
        assert!(state.card(other.id).unwrap().tapped);
        for (obj, stats) in [(free, (4, 3)), (stunned, (4, 3)), (other, (2, 2))] {
            let facts = layers::current_characteristics(&state, &catalog, obj).unwrap().unwrap();
            assert_eq!((facts.power, facts.toughness), (Some(stats.0), Some(stats.1)));
        }
    }

    #[test]
    fn controlled_by_target_player_with_untap_untaps_affected_and_respects_stun() {
        let selector = TargetBoundSelection::ControlledByTargetPlayer {
            target: 0,
            predicate: creature_predicate(),
        };
        let modifier = Modifier {
            power: 3,
            toughness: 3,
            ..Modifier::default()
        };
        let catalog = build_catalog(
            vec![TargetRequirement::Player],
            selector.clone(),
            modifier.clone(),
            true,
        );
        let mut state = make_state(
            &catalog,
            vec![
                fcard(SPELL, CASTER, CASTER, Zone::Hand, false),
                fcard(BEAR, CASTER, CASTER, Zone::Battlefield, true),
                fcard(BEAR, CASTER, CASTER, Zone::Battlefield, true),
                fcard(BEAR, OPPONENT, OPPONENT, Zone::Battlefield, true),
            ],
        );
        let p0_objs = state.objects_in(CASTER, Zone::Battlefield);
        let p0_tapped = state.card(p0_objs[0]).unwrap().reference();
        let p0_stunned = state.card(p0_objs[1]).unwrap().reference();
        state
            .object_mut(p0_stunned)
            .unwrap()
            .counters
            .insert(
                crate::game::events::counter_name(CounterKind::Stun).to_string(),
                1,
            );
        let p1_tapped = state
            .card(state.objects_in(OPPONENT, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let entry = make_entry(&mut state, vec![Target::Player { seat: CASTER }]);

        let changed =
            modify_target_bound_selection(&mut state, &catalog, &entry, &selector, &modifier, true)
                .expect("target-player stat+untap should succeed");
        assert!(changed);

        assert!(!state.card(p0_tapped.id).unwrap().tapped);
        assert!(state.card(p0_stunned.id).unwrap().tapped);
        assert_eq!(
            state
                .card(p0_stunned.id)
                .unwrap()
                .counters
                .get(crate::game::events::counter_name(CounterKind::Stun))
                .copied()
                .unwrap_or(0),
            0
        );
        assert!(state.card(p1_tapped.id).unwrap().tapped);
        let f0 = layers::current_characteristics(&state, &catalog, p0_tapped)
            .unwrap()
            .unwrap();
        assert_eq!((f0.power, f0.toughness), (Some(5), Some(5)));
    }

    #[test]
    fn controlled_by_target_player_rejects_non_player_target() {
        let selector = TargetBoundSelection::ControlledByTargetPlayer {
            target: 0,
            predicate: creature_predicate(),
        };
        let modifier = Modifier {
            power: 1,
            toughness: 1,
            ..Modifier::default()
        };
        let catalog = build_catalog(
            vec![TargetRequirement::Player],
            selector.clone(),
            modifier.clone(),
            false,
        );
        let mut state = make_state(
            &catalog,
            vec![
                fcard(SPELL, CASTER, CASTER, Zone::Hand, false),
                fcard(BEAR, CASTER, CASTER, Zone::Battlefield, false),
            ],
        );
        let bear = state
            .card(state.objects_in(CASTER, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let entry = make_entry(&mut state, vec![Target::Object { object: bear }]);

        let err =
            modify_target_bound_selection(&mut state, &catalog, &entry, &selector, &modifier, false)
                .expect_err("non-player target must fail closed");
        assert!(err.to_string().contains("player target"));
    }
}
