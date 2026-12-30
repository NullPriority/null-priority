//! Resolve `Operation::SearchNamedLibraryOrGraveyard` through the shared State,
//! Events, and library-search privacy owners.
//!
//! Searches the controller's library and graveyard for up to one card with the
//! authored exact name. Because the search is restricted by card name, failing
//! to find is legal (CR 701.19b) regardless of `optional`. Choosing a card from
//! the graveyard moves it to hand without shuffling the library; searching the
//! library (whether a card is chosen or the actor fails to find) shuffles the
//! library deterministically through `effects::library::finish_search`.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

use super::{cause, effect_error, invalid_state, library, path};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{Catalog, Operation};
use crate::game::events::{self, ZoneOptions, ZoneProgress, ZoneProposal};
use crate::game::scheduler::{StackEntry, replies};
use crate::game::state::{
    ObjectRef, PrivateDomain, PrivateZoneScope, SeatId, StackId, State, Zone,
};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

#[derive(Clone, Debug)]
pub(super) enum SearchNamedProgress {
    Complete,
    Pending(SearchNamedRequest),
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SearchNamedRequest {
    stack: StackId,
    actor: SeatId,
    path: InstructionPath,
    name: String,
    optional: bool,
    library_domain: PrivateDomain,
    graveyard: Vec<ObjectRef>,
}

fn current_instruction(
    catalog: &Catalog,
    entry: &StackEntry,
    instruction_path: &InstructionPath,
    expected_name: &str,
    expected_optional: bool,
) -> Result<(), Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "named library search has not reached its authenticated resolution stage",
        ));
    }
    if expected_name.trim().is_empty() {
        return Err(invalid_state(
            "named library search requires a non-empty card name",
        ));
    }
    match path::operation_at(catalog, entry, instruction_path)? {
        Operation::SearchNamedLibraryOrGraveyard { name, optional }
            if name == expected_name && *optional == expected_optional =>
        {
            Ok(())
        }
        _ => Err(invalid_state(
            "named library search request names another authored instruction",
        )),
    }
}

fn graveyard_objects(
    state: &State,
    entry: &StackEntry,
    owner: SeatId,
) -> Result<Vec<ObjectRef>, Error> {
    let mut cards = Vec::new();
    for &id in state.objects_in(owner, Zone::Graveyard) {
        let card = state
            .card(id)
            .ok_or_else(|| invalid_state("graveyard object is missing from state"))?;
        if card.owner != owner || card.zone != Zone::Graveyard {
            return Err(invalid_state(
                "graveyard membership disagrees with card owner or zone",
            ));
        }
        cards.push(card.reference());
    }
    cards.sort_unstable();
    let _ = entry;
    Ok(cards)
}

fn move_card_to_hand(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    object: ObjectRef,
    move_cause: Option<events::EventId>,
) -> Result<(), Error> {
    let proposal = ZoneProposal::for_object(state, object, Zone::Hand, None)
        .map_err(|error| effect_error(entry, error))?;
    let ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
        state,
        catalog,
        vec![proposal],
        ZoneOptions {
            cause: move_cause,
            ..ZoneOptions::default()
        },
    )
    .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state(
            "named search zone move encountered an unrepresented destination choice",
        ));
    };
    events::commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
        .map_err(|error| effect_error(entry, error))?;
    Ok(())
}

pub(super) fn begin(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    instruction_path: InstructionPath,
    name: String,
    optional: bool,
) -> Result<SearchNamedProgress, Error> {
    current_instruction(catalog, entry, &instruction_path, &name, optional)?;
    let actor = entry.object.controller;
    if !state
        .player(actor)
        .map_err(|error| effect_error(entry, error))?
        .in_game
    {
        return Ok(SearchNamedProgress::Complete);
    }
    let library_domain = state
        .inspect_private_domain(actor, actor, PrivateZoneScope::Library)
        .map_err(|error| effect_error(entry, error))?;
    let graveyard = graveyard_objects(state, entry, actor)?;
    Ok(SearchNamedProgress::Pending(SearchNamedRequest {
        stack: entry.id,
        actor,
        path: instruction_path,
        name,
        optional,
        library_domain,
        graveyard,
    }))
}

impl SearchNamedRequest {
    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        current_instruction(catalog, entry, &self.path, &self.name, self.optional)?;
        if entry.id != self.stack
            || entry.object.controller != self.actor
            || self.library_domain.actor() != self.actor
            || self.library_domain.owner() != self.actor
            || self.library_domain.scope() != PrivateZoneScope::Library
        {
            return Err(invalid_state(
                "named library search no longer matches its stack frame or actor",
            ));
        }
        state
            .validate_private_selection(&self.library_domain, &[])
            .map_err(|error| effect_error(entry, error))?;
        if graveyard_objects(state, entry, self.actor)? != self.graveyard {
            return Err(invalid_state(
                "named library search graveyard domain has changed",
            ));
        }
        Ok(())
    }

    /// Return the authorized private library object refs for `viewer`, sorted so
    /// the offer never leaks previous library order. Any viewer other than the
    /// searching controller is rejected.
    pub(crate) fn authorized_inspection(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Vec<ObjectRef>, Error> {
        if viewer != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "named library search belongs to another pilot",
            ));
        }
        self.validate(state, catalog, entry)?;
        let mut refs = self.library_domain.subjects().to_vec();
        refs.sort_unstable();
        Ok(refs)
    }

    fn matches_name(&self, catalog: &Catalog, definition_id: &str) -> Result<bool, Error> {
        let definition = catalog
            .card(definition_id)
            .ok_or_else(|| invalid_state("search candidate lacks its immutable definition"))?;
        Ok(definition.name.eq_ignore_ascii_case(&self.name))
    }

    fn candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ObjectRef>, Error> {
        let mut matches = Vec::new();
        let mut library_refs = self.library_domain.subjects().to_vec();
        library_refs.sort_unstable();
        for reference in library_refs {
            let card = state
                .object(reference)
                .map_err(|error| effect_error(entry, error))?;
            if card.owner != self.actor || card.zone != Zone::Library {
                return Err(invalid_state(
                    "search reference is outside the authorized library",
                ));
            }
            if self.matches_name(catalog, &card.definition)? {
                matches.push(reference);
            }
        }
        for &reference in &self.graveyard {
            let card = state
                .object(reference)
                .map_err(|error| effect_error(entry, error))?;
            if card.owner != self.actor || card.zone != Zone::Graveyard {
                return Err(invalid_state(
                    "search reference is outside the controller's graveyard",
                ));
            }
            if self.matches_name(catalog, &card.definition)? {
                matches.push(reference);
            }
        }
        Ok(matches)
    }

    pub(crate) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(state, catalog, entry)?;
        let offered = self.candidates(state, catalog, entry)?;
        // CR 701.19b: searching for a card with a stated name is restricted, so
        // failing to find (min = 0) is always legal.
        Ok(ChoiceSlot {
            id: replies::SEARCH_CARDS.into(),
            min: 0,
            max: u16::from(!offered.is_empty()),
            options: offered
                .into_iter()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        })
    }

    pub(crate) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<bool, Error> {
        self.validate(state, catalog, entry)?;
        let offered = self.candidates(state, catalog, entry)?;
        let chosen = replies::decode_search_cards(
            selection,
            &offered,
            0,
            usize::from(!offered.is_empty()),
        )?;
        match chosen.into_iter().next() {
            Some(object) => {
                let zone = state
                    .object(object)
                    .map_err(|error| effect_error(entry, error))?
                    .zone;
                match zone {
                    Zone::Library => {
                        state
                            .validate_private_selection(&self.library_domain, &[object])
                            .map_err(|error| effect_error(entry, error))?;
                        events::publish_selected_library_reveal(
                            state,
                            self.actor,
                            &[object],
                            cause(entry),
                        )
                        .map_err(|error| effect_error(entry, error))?;
                        move_card_to_hand(state, catalog, entry, object, cause(entry))?;
                        library::finish_search(state, catalog, entry, self.actor, self.actor, 1)?;
                    }
                    Zone::Graveyard => {
                        // Graveyard-only fulfillment does not shuffle the library.
                        move_card_to_hand(state, catalog, entry, object, cause(entry))?;
                    }
                    _ => {
                        return Err(invalid_state(
                            "chosen named-search object is neither in library nor graveyard",
                        ));
                    }
                }
            }
            None => {
                // Fail-to-find after searching the library still shuffles it.
                library::finish_search(state, catalog, entry, self.actor, self.actor, 0)?;
            }
        }
        Ok(true)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
        ManaCost, fixture_catalog_v6_with_tokens,
    };
    use crate::game::events::EventKind;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
    use crate::game::wire::ChoiceInput;

    const SEARCH_SPELL: &str = "30000000-0000-0000-0000-000000000001";
    const TARGET_CARD: &str = "30000000-0000-0000-0000-000000000002";
    const OTHER_CARD: &str = "30000000-0000-0000-0000-000000000003";
    const PREFIX_CARD: &str = "30000000-0000-0000-0000-000000000004";

    fn card_def(
        id: &str,
        name: &str,
        card_type: CardType,
        instructions: Vec<Operation>,
    ) -> CardDefinition {
        let pin = "2".repeat(64);
        let is_creature = card_type == CardType::Creature;
        let abilities = vec![AbilityDefinition {
            id: format!("{id}:spell"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        }];
        CardDefinition {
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
                generic: 1,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn search_fixture(
        seed: u64,
        optional: bool,
        library_defs: &[&str],
        graveyard_defs: &[&str],
    ) -> (Catalog, State, StackEntry) {
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                card_def(
                    SEARCH_SPELL,
                    "Named Tutor",
                    CardType::Sorcery,
                    vec![Operation::SearchNamedLibraryOrGraveyard {
                        name: "Chosen One".into(),
                        optional,
                    }],
                ),
                card_def(TARGET_CARD, "Chosen One", CardType::Creature, vec![]),
                card_def(OTHER_CARD, "Decoy", CardType::Artifact, vec![]),
                card_def(PREFIX_CARD, "Chosen One Jr.", CardType::Creature, vec![]),
            ],
            vec![],
        )
        .unwrap();
        let mut cards = vec![FixtureCard {
            definition: SEARCH_SPELL.into(),
            owner: SeatId(0),
            controller: SeatId(0),
            zone: Zone::Hand,
            tapped: false,
            commander: false,
        }];
        for &def in library_defs {
            cards.push(FixtureCard {
                definition: def.into(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Library,
                tapped: false,
                commander: false,
            });
        }
        for &def in graveyard_defs {
            cards.push(FixtureCard {
                definition: def.into(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Graveyard,
                tapped: false,
                commander: false,
            });
        }
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-search-named".into(),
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
        let spell_id = state.objects_in(SeatId(0), Zone::Hand)[0];
        let spell_ref = state.card(spell_id).unwrap().reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(SeatId(0)))
            .unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            object: StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SEARCH_SPELL.into(),
                    ability: Some(format!("{SEARCH_SPELL}:spell")),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
        };
        (catalog, state, entry)
    }

    fn pick_selection(object: Option<ObjectRef>) -> Selection {
        let values = object
            .into_iter()
            .map(|object| ChoiceValue::Target {
                target: Target::Object { object },
            })
            .collect();
        Selection {
            choices: vec![ChoiceInput {
                slot: replies::SEARCH_CARDS.into(),
                values,
            }],
        }
    }

    fn shuffle_event_count(state: &State, owner: SeatId) -> usize {
        events::events_after(state, events::EventId(0))
            .iter()
            .filter(|row| matches!(row.kind, EventKind::LibraryShuffled { owner: seat } if seat == owner))
            .count()
    }

    #[test]
    fn finds_matching_card_by_exact_name_and_moves_to_hand() {
        let (catalog, mut state, entry) = search_fixture(
            7,
            false,
            &[OTHER_CARD, PREFIX_CARD, TARGET_CARD, OTHER_CARD],
            &[],
        );
        let SearchNamedProgress::Pending(request) = begin(
            &state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            "Chosen One".into(),
            false,
        )
        .unwrap() else {
            panic!("expected pending search request");
        };
        let slot = request.slot(&state, &catalog, &entry).unwrap();
        assert_eq!(slot.min, 0);
        assert_eq!(slot.max, 1);
        assert_eq!(
            slot.options.len(),
            1,
            "only the exact name match should be offered"
        );
        let ChoiceValue::Target {
            target: Target::Object { object: chosen },
        } = slot.options[0].clone()
        else {
            panic!("expected offered object target");
        };
        assert_eq!(state.object(chosen).unwrap().definition, TARGET_CARD);

        let applied = request
            .resume(&mut state, &catalog, &entry, &pick_selection(Some(chosen)))
            .unwrap();
        assert!(applied);
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 1);
        let hand_id = state.objects_in(SeatId(0), Zone::Hand)[0];
        assert_eq!(state.card(hand_id).unwrap().definition, TARGET_CARD);
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 3);
        assert_eq!(shuffle_event_count(&state, SeatId(0)), 1);
    }

    #[test]
    fn fail_to_find_is_allowed_and_shuffles_library() {
        let (catalog, mut state, entry) = search_fixture(
            13,
            false,
            &[OTHER_CARD, TARGET_CARD, OTHER_CARD, OTHER_CARD],
            &[],
        );
        let SearchNamedProgress::Pending(request) = begin(
            &state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            "Chosen One".into(),
            false,
        )
        .unwrap() else {
            panic!("expected pending search request");
        };
        let slot = request.slot(&state, &catalog, &entry).unwrap();
        assert_eq!(slot.min, 0);
        assert_eq!(slot.max, 1);

        let applied = request
            .resume(&mut state, &catalog, &entry, &pick_selection(None))
            .unwrap();
        assert!(applied);
        assert!(state.objects_in(SeatId(0), Zone::Hand).is_empty());
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 4);
        assert_eq!(shuffle_event_count(&state, SeatId(0)), 1);
    }

    #[test]
    fn graveyard_search_moves_card_to_hand_without_shuffle() {
        let (catalog, mut state, entry) = search_fixture(
            19,
            true,
            &[OTHER_CARD, PREFIX_CARD, OTHER_CARD, OTHER_CARD],
            &[TARGET_CARD],
        );
        let before_library = state.objects_in(SeatId(0), Zone::Library).to_vec();
        let SearchNamedProgress::Pending(request) = begin(
            &state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            "Chosen One".into(),
            true,
        )
        .unwrap() else {
            panic!("expected pending search request");
        };
        let slot = request.slot(&state, &catalog, &entry).unwrap();
        assert_eq!(slot.options.len(), 1);
        let ChoiceValue::Target {
            target: Target::Object { object: chosen },
        } = slot.options[0].clone()
        else {
            panic!("expected offered object target");
        };
        assert_eq!(state.object(chosen).unwrap().zone, Zone::Graveyard);

        let applied = request
            .resume(&mut state, &catalog, &entry, &pick_selection(Some(chosen)))
            .unwrap();
        assert!(applied);
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 0);
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 1);
        assert_eq!(
            state.objects_in(SeatId(0), Zone::Library),
            before_library.as_slice(),
            "graveyard fulfillment must not reorder the library"
        );
        assert_eq!(shuffle_event_count(&state, SeatId(0)), 0);
    }

    #[test]
    fn library_search_shuffles_deterministically() {
        let lib = [
            OTHER_CARD,
            PREFIX_CARD,
            OTHER_CARD,
            TARGET_CARD,
            OTHER_CARD,
            PREFIX_CARD,
            OTHER_CARD,
        ];
        let run = |seed: u64| {
            let (catalog, mut state, entry) = search_fixture(seed, false, &lib, &[]);
            let SearchNamedProgress::Pending(request) = begin(
                &state,
                &catalog,
                &entry,
                InstructionPath::flat(0).unwrap(),
                "Chosen One".into(),
                false,
            )
            .unwrap() else {
                panic!("expected pending search request");
            };
            let slot = request.slot(&state, &catalog, &entry).unwrap();
            let ChoiceValue::Target {
                target: Target::Object { object: chosen },
            } = slot.options[0].clone()
            else {
                panic!("expected offered object target");
            };
            request
                .resume(&mut state, &catalog, &entry, &pick_selection(Some(chosen)))
                .unwrap();
            state
                .objects_in(SeatId(0), Zone::Library)
                .iter()
                .map(|&id| state.card(id).unwrap().definition.clone())
                .collect::<Vec<_>>()
        };

        assert_eq!(run(42), run(42));
        assert_ne!(run(42), run(99));
    }

    #[test]
    fn wrong_viewer_cannot_inspect_library() {
        let (catalog, state, entry) = search_fixture(
            23,
            false,
            &[OTHER_CARD, TARGET_CARD, PREFIX_CARD],
            &[],
        );
        let SearchNamedProgress::Pending(request) = begin(
            &state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            "Chosen One".into(),
            false,
        )
        .unwrap() else {
            panic!("expected pending search request");
        };
        let err = request
            .authorized_inspection(&state, &catalog, &entry, SeatId(1))
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::ForeignPilot);

        let mut inspected = request
            .authorized_inspection(&state, &catalog, &entry, SeatId(0))
            .unwrap();
        let mut sorted = inspected.clone();
        sorted.sort_unstable();
        assert_eq!(inspected, sorted, "inspection must not leak library order");
        assert_eq!(inspected.drain(..).count(), 3);
    }
}
