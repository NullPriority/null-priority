//! Move legal surviving graveyard targets to their owners' libraries in chosen
//! order (`Operation::PutGraveyardTargetsInLibrary`, CR 400.3, CR 400.7, CR 608.2c).
//!
//! - When 0 targets survive in the graveyard matching `scope`, resolves as a
//!   no-op (`InstructionOutcome::Skipped`) with no interactive prompt.
//! - When 1 target survives, moves it directly to its owner's library at
//!   `position` with no interactive prompt.
//! - When 2 or more targets survive and `position == LibraryPosition::Shuffle`,
//!   moves all surviving targets directly into their owners' libraries and
//!   shuffles each affected owner's library once (no order prompt).
//! - When 2 or more targets survive and `position` is ordered (`Top`, `Bottom`,
//!   or `FromTop`), prompts the resolving controller via
//!   `GRAVEYARD_LIBRARY_ORDER_SLOT` to submit every surviving target exactly once
//!   in order. For `Top`, `ordered[0]` is placed on top (first drawn). For
//!   `Bottom`, `ordered[0]` is placed at index 0 (bottom-most).

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::{
    EffectProgress, PendingInstruction, bindings, cause, completed, effect_error, invalid_state,
    pending_effect, zone_results,
};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::instruction::GraveyardTargetScope;
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::events::{self, LibraryPlacement, ZoneOptions, ZoneProgress, ZoneProposal};
use crate::game::scheduler::StackEntry;
use crate::game::state::{LibraryPosition, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

pub(super) const GRAVEYARD_LIBRARY_ORDER_SLOT: &str = "graveyard_library_order";

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct PutGraveyardTargetsInLibraryChoice {
    actor: SeatId,
    position: LibraryPosition,
    scope: GraveyardTargetScope,
    candidates: Vec<ObjectRef>,
}

fn scope_matches(actor: SeatId, owner: SeatId, scope: GraveyardTargetScope) -> bool {
    match scope {
        GraveyardTargetScope::Own => owner == actor,
        GraveyardTargetScope::Opponent => owner != actor,
        // This scope uses the separate immutable player and card declarations.
        GraveyardTargetScope::AnnouncedPlayer => false,
    }
}

/// Collect distinct surviving graveyard target incarnations matching `scope`.
///
/// Targets that left the graveyard, changed CR 400.7 incarnation, or no longer
/// match `scope` are skipped cleanly (partial fizzle).
fn surviving_graveyard_targets(
    state: &State,
    entry: &StackEntry,
    scope: GraveyardTargetScope,
) -> Result<Vec<ObjectRef>, Error> {
    let actor = entry.object.controller;
    let mut seen = BTreeSet::new();
    let mut surviving = Vec::new();
    for slot in 0..entry.object.targets.len() {
        let Some(bound) = bindings::current_bound_target(state, entry, slot)? else {
            continue;
        };
        let Target::Object { object } = bound else {
            continue;
        };
        let Ok(card) = state.object(object) else {
            continue;
        };
        if card.zone != Zone::Graveyard || !scope_matches(actor, card.owner, scope) {
            continue;
        }
        if seen.insert(object) {
            surviving.push(object);
        }
    }
    Ok(surviving)
}

pub(super) fn announced_player(entry: &StackEntry) -> Result<SeatId, Error> {
    let [Target::Player { seat }] = bindings::bound_target_group(entry, 0)? else {
        return Err(invalid_state("graveyard shuffle lost its required player target"));
    };
    Ok(*seat)
}

pub(super) fn valid_announced_player(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Option<SeatId>, Error> {
    let seat = announced_player(entry)?;
    let legal = crate::game::actions::target_is_legal(
        state, catalog, bindings::target_context(entry),
        &crate::game::artifacts::TargetRequirement::Player, &Target::Player { seat },
    )?;
    Ok(legal.then_some(seat))
}

pub(super) fn announced_player_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ZoneProposal>, Error> {
    let Some(player) = valid_announced_player(state, catalog, entry)? else {
        return Ok(Vec::new());
    };
    let targets = bindings::bound_target_group(entry, 1)?;
    let mut proposals = Vec::with_capacity(targets.len());
    let mut seen = BTreeSet::new();
    for (index, target) in targets.iter().enumerate() {
        let Target::Object { object } = target else {
            return Err(invalid_state("graveyard shuffle lost an announced card target"));
        };
        if !seen.insert(*object) {
            return Err(invalid_state("graveyard shuffle repeats an announced card target"));
        }
        // The required player occupies the only slot preceding the card group.
        let Some(card) = bindings::legal_target_object(state, catalog, entry, index + 1)? else {
            continue;
        };
        if state.object(card).map_err(invalid_state)?.owner != player {
            return Err(invalid_state("graveyard shuffle card is owned by a different player"));
        }
        proposals.push(ZoneProposal::for_object(state, card, Zone::Library, None)
            .map_err(|error| effect_error(entry, error))?);
    }
    Ok(proposals)
}

fn commit_ordered_moves(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    ordered: &[ObjectRef],
    position: LibraryPosition,
    path: Option<&InstructionPath>,
) -> Result<EffectProgress, Error> {
    if ordered.is_empty() {
        return Ok(completed(false));
    }
    // `move_object_with_library_position` inserts sequentially using
    // `position.insertion_index(lib.len())`:
    // - Top: iterating in reverse pushes `ordered[0]` last -> top (first drawn).
    // - Bottom: iterating in reverse inserts `ordered[0]` at 0 last -> index 0.
    let mut proposals = Vec::with_capacity(ordered.len());
    let mut library_positions = Vec::with_capacity(ordered.len());
    let mut owners_to_shuffle = BTreeSet::new();

    for &object in ordered.iter().rev() {
        let owner = state
            .object(object)
            .map_err(|error| effect_error(entry, error))?
            .owner;
        owners_to_shuffle.insert(owner);
        proposals.push(
            ZoneProposal::for_object(state, object, Zone::Library, None)
                .map_err(|error| effect_error(entry, error))?,
        );
        library_positions.push(LibraryPlacement { object, position });
    }

    let options = ZoneOptions {
        library_positions,
        cause: if catalog.schema_version() >= 5 {
            cause(entry)
        } else {
            None
        },
        ..ZoneOptions::default()
    };

    let progress = events::prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    match progress {
        ZoneProgress::Complete(draft) => {
            let demands = zone_results::departure_demands(catalog, entry, path)?;
            let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
                .map_err(|error| effect_error(entry, error))?;
            if position == LibraryPosition::Shuffle && !arrivals.is_empty() {
                let shuffle_cause = arrivals
                    .first()
                    .map(|arrival| arrival.event)
                    .or_else(|| cause(entry));
                for owner in owners_to_shuffle {
                    if catalog.schema_version() >= 5 {
                        events::shuffle_library_for_effect(state, owner, shuffle_cause)
                            .map_err(|error| effect_error(entry, error))?;
                    } else {
                        state
                            .shuffle_library(owner)
                            .map_err(|error| effect_error(entry, error))?;
                    }
                }
            }
            Ok(completed(!arrivals.is_empty()))
        }
        ZoneProgress::Awaiting(continuation) => Ok(pending_effect(
            entry,
            PendingInstruction::Zone { continuation },
        )),
    }
}

/// Execute `Operation::PutGraveyardTargetsInLibrary { position, scope }`.
pub(super) fn execute(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    position: LibraryPosition,
    scope: GraveyardTargetScope,
    path: Option<&InstructionPath>,
) -> Result<EffectProgress, Error> {
    position.validate().map_err(invalid_state)?;
    let surviving = surviving_graveyard_targets(state, entry, scope)?;
    if surviving.is_empty() {
        return Ok(completed(false));
    }
    if surviving.len() == 1 || position == LibraryPosition::Shuffle {
        return commit_ordered_moves(state, catalog, entry, &surviving, position, path);
    }
    Ok(pending_effect(
        entry,
        PendingInstruction::PutGraveyardTargetsInLibrary {
            request: PutGraveyardTargetsInLibraryChoice {
                actor: entry.object.controller,
                position,
                scope,
                candidates: surviving,
            },
        },
    ))
}

impl PutGraveyardTargetsInLibraryChoice {
    pub(super) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(super) fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error> {
        self.position.validate().map_err(invalid_state)?;
        if entry.object.controller != self.actor
            || !state.player(self.actor).is_ok_and(|player| player.in_game)
        {
            return Err(invalid_state(
                "put_graveyard_targets_in_library lost its original controller",
            ));
        }
        if self.scope == GraveyardTargetScope::AnnouncedPlayer {
            return Err(invalid_state("target player shuffle has no library ordering choice"));
        }
        if self.candidates.len() < 2 {
            return Err(invalid_state(
                "put_graveyard_targets_in_library order prompt requires at least 2 candidates",
            ));
        }
        let current = surviving_graveyard_targets(state, entry, self.scope)?;
        if current != self.candidates {
            return Err(invalid_state(
                "put_graveyard_targets_in_library offer differs from current surviving targets",
            ));
        }
        Ok(())
    }

    pub(super) fn slot(&self, state: &State, entry: &StackEntry) -> Result<ChoiceSlot, Error> {
        self.validate(state, entry)?;
        let count = u16::try_from(self.candidates.len()).map_err(|_| {
            invalid_state("put_graveyard_targets_in_library choice exceeds its reply bound")
        })?;
        let options = self
            .candidates
            .iter()
            .copied()
            .map(|object| ChoiceValue::Target {
                target: Target::Object { object },
            })
            .collect();
        Ok(ChoiceSlot {
            id: GRAVEYARD_LIBRARY_ORDER_SLOT.to_owned(),
            min: count,
            max: count,
            options,
        })
    }

    pub(super) fn resolve(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
        path: Option<&InstructionPath>,
    ) -> Result<EffectProgress, Error> {
        if actor != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "only the resolving controller may order graveyard targets into a library",
            ));
        }
        self.validate(state, entry)?;
        let ordered = self.decode_selection(selection)?;
        commit_ordered_moves(state, catalog, entry, &ordered, self.position, path)
    }

    fn decode_selection(&self, selection: &Selection) -> Result<Vec<ObjectRef>, Error> {
        let invalid = |msg: &'static str| Error::new(ErrorCode::InvalidSelection, msg);
        let values = match selection.choices.as_slice() {
            [choice] if choice.slot == GRAVEYARD_LIBRARY_ORDER_SLOT => choice.values.as_slice(),
            _ => {
                return Err(invalid(
                    "expected a single graveyard_library_order choice slot",
                ));
            }
        };
        if values.len() != self.candidates.len() {
            return Err(invalid(
                "must submit every surviving graveyard target exactly once",
            ));
        }
        let mut seen = BTreeSet::new();
        let mut ordered = Vec::with_capacity(values.len());
        for value in values {
            match value {
                ChoiceValue::Target {
                    target: Target::Object { object },
                } => {
                    if !self.candidates.contains(object) {
                        return Err(invalid(
                            "ordered object is not a surviving graveyard target",
                        ));
                    }
                    if !seen.insert(*object) {
                        return Err(invalid(
                            "duplicate object in graveyard_library_order selection",
                        ));
                    }
                    ordered.push(*object);
                }
                _ => {
                    return Err(invalid(
                        "graveyard_library_order values must be object targets",
                    ));
                }
            }
        }
        Ok(ordered)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
        ManaCost, ObjectPredicate, Operation, TargetRequirement, fixture_catalog_v6_with_tokens,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::scheduler::{ProgramRef, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, StackId};
    use crate::game::wire::ChoiceInput;

    const OWNER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL: &str = "31000000-0000-0000-0000-000000000001";
    const CREATURE_A: &str = "31000000-0000-0000-0000-000000000002";
    const CREATURE_B: &str = "31000000-0000-0000-0000-000000000003";
    const CREATURE_C: &str = "31000000-0000-0000-0000-000000000004";
    const FILLER: &str = "31000000-0000-0000-0000-000000000005";

    fn card_def(id: &str, name: &str, card_type: CardType, ops: Vec<Operation>) -> CardDefinition {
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
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: if is_creature {
                    Vec::new()
                } else {
                    vec![TargetRequirement::OwnGraveyard {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        maximum_mana_value: None,
                    }]
                },
                instructions: if is_creature { Vec::new() } else { ops },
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

    fn fixture_card(definition: &str, owner: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        }
    }

    fn build_catalog(position: LibraryPosition, scope: GraveyardTargetScope) -> Catalog {
        fixture_catalog_v6_with_tokens(
            vec![
                card_def(
                    SPELL,
                    "Footbottom Feast Test",
                    CardType::Instant,
                    vec![Operation::PutGraveyardTargetsInLibrary { position, scope }],
                ),
                card_def(CREATURE_A, "Creature A", CardType::Creature, vec![]),
                card_def(CREATURE_B, "Creature B", CardType::Creature, vec![]),
                card_def(CREATURE_C, "Creature C", CardType::Creature, vec![]),
                card_def(FILLER, "Filler", CardType::Creature, vec![]),
            ],
            vec![],
        )
        .unwrap()
    }

    fn build_state(catalog: &Catalog, gy_cards: &[&str]) -> (State, Vec<ObjectRef>) {
        let mut cards = vec![
            fixture_card(SPELL, OWNER, Zone::Hand),
            fixture_card(FILLER, OWNER, Zone::Library),
        ];
        for &def in gy_cards {
            cards.push(fixture_card(def, OWNER, Zone::Graveyard));
        }
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "put-gy-targets-lib-tests".into(),
                seed: 17,
                first_player: OWNER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Owner".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Opponent".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap();
        let spell_ref = state
            .card(state.objects_in(OWNER, Zone::Hand)[0])
            .unwrap()
            .reference();
        state
            .move_object(spell_ref, Zone::Stack, Some(OWNER))
            .unwrap();
        let gy_refs = state
            .objects_in(OWNER, Zone::Graveyard)
            .iter()
            .map(|&id| state.card(id).unwrap().reference())
            .collect();
        (state, gy_refs)
    }

    fn make_entry(targets: Vec<ObjectRef>) -> StackEntry {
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
                controller: OWNER,
                kind: crate::game::scheduler::StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}:spell")),
                },
                targets: targets
                    .into_iter()
                    .map(|object| Target::Object { object })
                    .collect(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn order_selection(ordered: &[ObjectRef]) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: GRAVEYARD_LIBRARY_ORDER_SLOT.to_owned(),
                values: ordered
                    .iter()
                    .copied()
                    .map(|object| ChoiceValue::Target {
                        target: Target::Object { object },
                    })
                    .collect(),
            }],
        }
    }

    #[test]
    fn single_surviving_graveyard_target_moves_directly_without_prompt() {
        let catalog = build_catalog(LibraryPosition::Top, GraveyardTargetScope::Own);
        let (mut state, gy) = build_state(&catalog, &[CREATURE_A]);
        let entry = make_entry(gy.clone());

        let progress = execute(
            &mut state,
            &catalog,
            &entry,
            LibraryPosition::Top,
            GraveyardTargetScope::Own,
            None,
        )
        .unwrap();
        assert!(matches!(progress, EffectProgress::Complete(InstructionOutcome::Applied)));
        assert!(state.objects_in(OWNER, Zone::Graveyard).is_empty());
        let lib = state.objects_in(OWNER, Zone::Library);
        assert_eq!(lib.len(), 2);
        assert_eq!(state.card(*lib.last().unwrap()).unwrap().definition.as_str(), CREATURE_A);

        // Zero targets => no-op without prompt.
        let empty_entry = make_entry(vec![]);
        let empty_progress = execute(
            &mut state,
            &catalog,
            &empty_entry,
            LibraryPosition::Top,
            GraveyardTargetScope::Own,
            None,
        )
        .unwrap();
        assert!(matches!(
            empty_progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
    }

    #[test]
    fn multiple_surviving_targets_prompt_and_place_in_chosen_order_top_and_bottom() {
        // Top: submitted [C, A, B] -> C on top (last element of library vec), then A, then B.
        let top_catalog = build_catalog(LibraryPosition::Top, GraveyardTargetScope::Own);
        let (mut state, gy) = build_state(&top_catalog, &[CREATURE_A, CREATURE_B, CREATURE_C]);
        assert_eq!(gy.len(), 3);
        let entry = make_entry(gy.clone());

        let progress = execute(
            &mut state,
            &top_catalog,
            &entry,
            LibraryPosition::Top,
            GraveyardTargetScope::Own,
            None,
        )
        .unwrap();
        let PendingInstruction::PutGraveyardTargetsInLibrary { request } = (match progress {
            EffectProgress::Pending(pending) => pending.continuation.pending,
            _ => panic!("expected order prompt for 3 surviving graveyard targets"),
        }) else {
            panic!("expected PutGraveyardTargetsInLibrary pending instruction");
        };
        let slot = request.slot(&state, &entry).unwrap();
        assert_eq!(slot.id, GRAVEYARD_LIBRARY_ORDER_SLOT);
        assert_eq!(slot.min, 3);
        assert_eq!(slot.max, 3);

        // Foreign pilot rejected.
        let foreign = request.resolve(
            &mut state,
            &top_catalog,
            &entry,
            &order_selection(&[gy[2], gy[0], gy[1]]),
            OPPONENT,
            None,
        );
        assert_eq!(foreign.unwrap_err().code, ErrorCode::ForeignPilot);

        // Duplicate rejected.
        let dup = request.resolve(
            &mut state,
            &top_catalog,
            &entry,
            &order_selection(&[gy[0], gy[0], gy[1]]),
            OWNER,
            None,
        );
        assert_eq!(dup.unwrap_err().code, ErrorCode::InvalidSelection);

        // Valid order [C, A, B].
        let done = request
            .resolve(
                &mut state,
                &top_catalog,
                &entry,
                &order_selection(&[gy[2], gy[0], gy[1]]),
                OWNER,
                None,
            )
            .unwrap();
        assert!(matches!(done, EffectProgress::Complete(InstructionOutcome::Applied)));
        let lib_defs: Vec<&str> = state
            .objects_in(OWNER, Zone::Library)
            .iter()
            .map(|&id| state.card(id).unwrap().definition.as_str())
            .collect();
        // [FILLER, B, A, C] -> top is C, then A, then B.
        assert_eq!(lib_defs, vec![FILLER, CREATURE_B, CREATURE_A, CREATURE_C]);

        // Bottom: submitted [C, A, B] -> C at index 0, then A at 1, then B at 2.
        let bot_catalog = build_catalog(LibraryPosition::Bottom, GraveyardTargetScope::Own);
        let (mut bstate, bgy) = build_state(&bot_catalog, &[CREATURE_A, CREATURE_B, CREATURE_C]);
        let bentry = make_entry(bgy.clone());
        let bprog = execute(
            &mut bstate,
            &bot_catalog,
            &bentry,
            LibraryPosition::Bottom,
            GraveyardTargetScope::Own,
            None,
        )
        .unwrap();
        let PendingInstruction::PutGraveyardTargetsInLibrary { request: breq } = (match bprog {
            EffectProgress::Pending(pending) => pending.continuation.pending,
            _ => panic!("expected order prompt for bottom placement"),
        }) else {
            panic!("expected PutGraveyardTargetsInLibrary pending instruction");
        };
        breq.resolve(
            &mut bstate,
            &bot_catalog,
            &bentry,
            &order_selection(&[bgy[2], bgy[0], bgy[1]]),
            OWNER,
            None,
        )
        .unwrap();
        let blib_defs: Vec<&str> = bstate
            .objects_in(OWNER, Zone::Library)
            .iter()
            .map(|&id| bstate.card(id).unwrap().definition.as_str())
            .collect();
        assert_eq!(blib_defs, vec![CREATURE_C, CREATURE_A, CREATURE_B, FILLER]);
    }

    #[test]
    fn partial_fizzle_skips_missing_target_and_moves_remaining_directly() {
        let catalog = build_catalog(LibraryPosition::Top, GraveyardTargetScope::Own);
        let (mut state, gy) = build_state(&catalog, &[CREATURE_A, CREATURE_B]);
        let entry = make_entry(gy.clone());

        // Exile CREATURE_A before resolution so only CREATURE_B survives.
        let proposal = ZoneProposal::for_object(&state, gy[0], Zone::Exile, None).unwrap();
        let ZoneProgress::Complete(draft) =
            events::prepare_zone_change(&mut state, &catalog, vec![proposal]).unwrap()
        else {
            panic!("unexpected replacement prompt");
        };
        events::commit_zone_change(&mut state, &catalog, draft).unwrap();

        let progress = execute(
            &mut state,
            &catalog,
            &entry,
            LibraryPosition::Top,
            GraveyardTargetScope::Own,
            None,
        )
        .unwrap();
        // Only 1 survivor -> moves directly without prompting!
        assert!(matches!(progress, EffectProgress::Complete(InstructionOutcome::Applied)));
        let lib_defs: Vec<&str> = state
            .objects_in(OWNER, Zone::Library)
            .iter()
            .map(|&id| state.card(id).unwrap().definition.as_str())
            .collect();
        assert_eq!(lib_defs, vec![FILLER, CREATURE_B]);
    }

    #[test]
    fn shuffle_position_moves_multiple_targets_directly_without_prompt() {
        let catalog = build_catalog(LibraryPosition::Shuffle, GraveyardTargetScope::Own);
        let (mut state, gy) = build_state(&catalog, &[CREATURE_A, CREATURE_B]);
        let entry = make_entry(gy);

        let progress = execute(
            &mut state,
            &catalog,
            &entry,
            LibraryPosition::Shuffle,
            GraveyardTargetScope::Own,
            None,
        )
        .unwrap();
        assert!(matches!(progress, EffectProgress::Complete(InstructionOutcome::Applied)));
        assert!(state.objects_in(OWNER, Zone::Graveyard).is_empty());
        assert_eq!(state.objects_in(OWNER, Zone::Library).len(), 3);
    }
}
