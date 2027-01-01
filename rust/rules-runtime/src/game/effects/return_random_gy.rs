//! Deterministic random own-graveyard return (`Operation::ReturnRandomGraveyardCards`).
//!
//! Resolves `count` (fixed positive integer or `cast_x_effect_amount` scaled by
//! the authenticated spell announcement's `X`), collects matching cards in the
//! controller's graveyard in deterministic `ObjectRef` order, selects up to
//! `count` uniformly at random via `State::random_below` on the dedicated
//! `"return-random-graveyard-cards"` stream (partial Fisher-Yates without
//! replacement), and commits the moves as one zone-change batch to `Zone::Hand`
//! (or to `Zone::Battlefield` under the controller when
//! `creature_to_battlefield` is enabled and the selected card is a creature,
//! e.g. Deadbridge Chant).
//!
//! Empty matching sets and `X = 0` return `completed(false)` without advancing
//! the RNG. When fewer than or equal to `count` matching cards exist, all
//! matching cards are returned without advancing the RNG.

use std::collections::BTreeMap;

use super::{completed, effect_error, invalid_state, EffectProgress};
use crate::game::artifacts::instruction::{RandomGraveyardCount, RandomGraveyardSubject};
use crate::game::artifacts::{CardType, Catalog};
use crate::game::events::{self, ZoneOptions, ZoneProgress, ZoneProposal};
use crate::game::layers::CharacteristicRead;
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, State, Zone};
use crate::game::wire::Error;

pub(crate) const RANDOM_GRAVEYARD_RETURN_STREAM: &str = "return-random-graveyard-cards";

fn resolve_count(
    catalog: &Catalog,
    entry: &StackEntry,
    count: RandomGraveyardCount,
) -> Result<usize, Error> {
    let raw = match count {
        RandomGraveyardCount::Fixed(n) => n,
        RandomGraveyardCount::CastXEffectAmount { coefficient } => {
            let (costs, declaration) = super::bindings::paid_spell_declaration(catalog, entry)?;
            if costs.x_units == 0 && !costs.has_announced_x_life() {
                return Err(invalid_state(
                    "random graveyard return X amount lacks its authored variable cost",
                ));
            }
            let x = declaration.announced_x.ok_or_else(|| {
                invalid_state("random graveyard return X quantity is missing its announced value")
            })?;
            x.checked_mul(coefficient).ok_or_else(|| {
                invalid_state("random graveyard return X quantity overflowed u32")
            })?
        }
    };
    usize::try_from(raw)
        .map_err(|_| invalid_state("random graveyard return count exceeds addressable size"))
}

fn subject_matches(
    subject: RandomGraveyardSubject,
    subtype: Option<&str>,
    has_type: impl Fn(CardType) -> bool,
    subtypes: &[String],
) -> bool {
    let type_ok = match subject {
        RandomGraveyardSubject::Card => true,
        RandomGraveyardSubject::CreatureCard => has_type(CardType::Creature),
        RandomGraveyardSubject::InstantCard => has_type(CardType::Instant),
        RandomGraveyardSubject::InstantOrSorceryCard => {
            has_type(CardType::Instant) || has_type(CardType::Sorcery)
        }
    };
    if !type_ok {
        return false;
    }
    match subtype {
        None => true,
        Some(expected) => subtypes
            .iter()
            .any(|actual| actual.eq_ignore_ascii_case(expected)),
    }
}

pub(crate) fn execute(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    count: RandomGraveyardCount,
    subject: RandomGraveyardSubject,
    subtype: Option<&str>,
    creature_to_battlefield: bool,
) -> Result<EffectProgress, Error> {
    let take_limit = resolve_count(catalog, entry, count)?;
    if take_limit == 0 {
        return Ok(completed(false));
    }

    let controller = entry.object.controller;
    let mut matching: Vec<(ObjectRef, bool)> = Vec::new();
    {
        let frame = CharacteristicRead::new(state, catalog);
        for &id in state.objects_in(controller, Zone::Graveyard) {
            let card = state
                .card(id)
                .ok_or_else(|| invalid_state("graveyard object is missing from state"))?;
            if card.owner != controller || card.zone != Zone::Graveyard {
                return Err(invalid_state(
                    "graveyard membership disagrees with card owner or zone",
                ));
            }
            let reference = card.reference();
            let Some(facts) = frame.current(reference)? else {
                continue;
            };
            if subject_matches(subject, subtype, |t| facts.has_type(t), &facts.subtypes) {
                matching.push((reference, facts.has_type(CardType::Creature)));
            }
        }
    }
    matching.sort_unstable_by_key(|(reference, _)| *reference);

    if matching.is_empty() {
        return Ok(completed(false));
    }

    let take = take_limit.min(matching.len());
    if take < matching.len() {
        for index in 0..take {
            let remaining = (matching.len() - index) as u64;
            let offset = state
                .random_below(Some(RANDOM_GRAVEYARD_RETURN_STREAM), remaining)
                .map_err(|error| effect_error(entry, error))? as usize;
            matching.swap(index, index + offset);
        }
        matching.truncate(take);
    }

    let mut proposals = Vec::with_capacity(matching.len());
    for (object, is_creature) in matching {
        let (destination, dest_controller) = if creature_to_battlefield && is_creature {
            (Zone::Battlefield, Some(controller))
        } else {
            (Zone::Hand, None)
        };
        let proposal = ZoneProposal::for_object(state, object, destination, dest_controller)
            .map_err(|error| effect_error(entry, error))?;
        proposals.push(proposal);
    }

    let ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
        state,
        catalog,
        proposals,
        ZoneOptions {
            cause: super::cause(entry),
            ..ZoneOptions::default()
        },
    )
    .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state(
            "return random graveyard cards encountered an unrepresented destination choice",
        ));
    };
    events::commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, ManaColor, ManaCost,
        Operation, fixture_catalog_with_tokens,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, StackId};

    fn test_def(id: &str, name: &str, types: Vec<CardType>, subtypes: Vec<&str>) -> CardDefinition {
        let pin = "1".repeat(64);
        let is_creature = types.contains(&CardType::Creature);
        let is_instant_or_sorcery =
            types.contains(&CardType::Instant) || types.contains(&CardType::Sorcery);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: types,
            legendary: false,
            basic: false,
            token: false,
            subtypes: subtypes.into_iter().map(str::to_owned).collect(),
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: if is_instant_or_sorcery {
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

    fn test_entry(card_id: &str, controller: SeatId) -> StackEntry {
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller,
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: card_id.into(),
                    ability: Some(format!("{card_id}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn build_fixture(seed: u64, gy_defs: &[&str]) -> (Catalog, State, String) {
        let spell_id = "90000000-0000-0000-0000-000000000001";
        let creature_id = "90000000-0000-0000-0000-000000000002";
        let zombie_id = "90000000-0000-0000-0000-000000000003";
        let instant_id = "90000000-0000-0000-0000-000000000004";
        let sorcery_id = "90000000-0000-0000-0000-000000000005";

        let catalog = fixture_catalog_with_tokens(
            vec![
                test_def(spell_id, "Caller", vec![CardType::Sorcery], vec![]),
                test_def(creature_id, "Bear", vec![CardType::Creature], vec!["Bear"]),
                test_def(zombie_id, "Ghoul", vec![CardType::Creature], vec!["Zombie"]),
                test_def(instant_id, "Bolt", vec![CardType::Instant], vec![]),
                test_def(sorcery_id, "Divination", vec![CardType::Sorcery], vec![]),
            ],
            vec![],
        )
        .unwrap();

        let cards = gy_defs
            .iter()
            .map(|def| FixtureCard {
                definition: (*def).into(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Graveyard,
                tapped: false,
                commander: false,
            })
            .collect();

        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "return-random-gy-test".into(),
                seed,
                first_player: SeatId(0),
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
        .unwrap();

        (catalog, state, spell_id.into())
    }

    #[test]
    fn empty_graveyard_returns_not_applied_without_rng_advance() {
        let (catalog, mut state, spell_id) = build_fixture(11, &[]);
        let before = state.rng_position(Some(RANDOM_GRAVEYARD_RETURN_STREAM));
        let entry = test_entry(&spell_id, SeatId(0));
        let progress = execute(
            &mut state,
            &catalog,
            &entry,
            RandomGraveyardCount::Fixed(2),
            RandomGraveyardSubject::Card,
            None,
            false,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(
            state.rng_position(Some(RANDOM_GRAVEYARD_RETURN_STREAM)),
            before
        );
    }

    #[test]
    fn fewer_than_n_matching_cards_returns_all_without_rng_advance() {
        let creature_id = "90000000-0000-0000-0000-000000000002";
        let instant_id = "90000000-0000-0000-0000-000000000004";
        let (catalog, mut state, spell_id) = build_fixture(19, &[creature_id, instant_id]);
        let before = state.rng_position(Some(RANDOM_GRAVEYARD_RETURN_STREAM));
        let entry = test_entry(&spell_id, SeatId(0));
        let progress = execute(
            &mut state,
            &catalog,
            &entry,
            RandomGraveyardCount::Fixed(3),
            RandomGraveyardSubject::InstantOrSorceryCard,
            None,
            false,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 1);
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 1);
        assert_eq!(
            state.rng_position(Some(RANDOM_GRAVEYARD_RETURN_STREAM)),
            before
        );
    }

    #[test]
    fn same_seed_selects_identical_cards_deterministically() {
        let creature_id = "90000000-0000-0000-0000-000000000002";
        let zombie_id = "90000000-0000-0000-0000-000000000003";
        let instant_id = "90000000-0000-0000-0000-000000000004";
        let sorcery_id = "90000000-0000-0000-0000-000000000005";
        let gy = [creature_id, zombie_id, instant_id, sorcery_id];

        let (catalog_a, mut state_a, spell_id) = build_fixture(42, &gy);
        let (catalog_b, mut state_b, _) = build_fixture(42, &gy);
        let entry = test_entry(&spell_id, SeatId(0));

        execute(
            &mut state_a,
            &catalog_a,
            &entry,
            RandomGraveyardCount::Fixed(2),
            RandomGraveyardSubject::Card,
            None,
            false,
        )
        .unwrap();
        execute(
            &mut state_b,
            &catalog_b,
            &entry,
            RandomGraveyardCount::Fixed(2),
            RandomGraveyardSubject::Card,
            None,
            false,
        )
        .unwrap();

        let mut hand_a = state_a.objects_in(SeatId(0), Zone::Hand).to_vec();
        let mut hand_b = state_b.objects_in(SeatId(0), Zone::Hand).to_vec();
        hand_a.sort_unstable();
        hand_b.sort_unstable();
        assert_eq!(hand_a.len(), 2);
        assert_eq!(hand_a, hand_b);
        assert_eq!(
            state_a.rng_position(Some(RANDOM_GRAVEYARD_RETURN_STREAM)),
            state_b.rng_position(Some(RANDOM_GRAVEYARD_RETURN_STREAM))
        );
    }

    #[test]
    fn subtype_filter_matches_zombie_only() {
        let creature_id = "90000000-0000-0000-0000-000000000002";
        let zombie_id = "90000000-0000-0000-0000-000000000003";
        let (catalog, mut state, spell_id) = build_fixture(7, &[creature_id, zombie_id]);
        let entry = test_entry(&spell_id, SeatId(0));
        let progress = execute(
            &mut state,
            &catalog,
            &entry,
            RandomGraveyardCount::Fixed(1),
            RandomGraveyardSubject::CreatureCard,
            Some("zombie"),
            false,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let hand = state.objects_in(SeatId(0), Zone::Hand);
        assert_eq!(hand.len(), 1);
        let moved_def = state.card(hand[0]).unwrap().definition.as_str();
        assert_eq!(moved_def, zombie_id);
    }

    #[test]
    fn creature_branch_puts_creature_on_battlefield() {
        let creature_id = "90000000-0000-0000-0000-000000000002";
        let (catalog, mut state, spell_id) = build_fixture(3, &[creature_id]);
        let entry = test_entry(&spell_id, SeatId(0));
        let progress = execute(
            &mut state,
            &catalog,
            &entry,
            RandomGraveyardCount::Fixed(1),
            RandomGraveyardSubject::Card,
            None,
            true,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(SeatId(0), Zone::Battlefield).len(), 1);
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 0);
    }
}
