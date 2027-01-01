//! CR 701.52: "The Ring tempts you" — advances the controller's Ring emblem
//! level (`1..=4`, capped from total `temptation_count`) and performs the
//! optional/mandatory-when-nonempty Ring-bearer choice among creatures currently
//! controlled by that player.
//!
//! When the controller has no live, phased-in creatures on the battlefield, the
//! temptation still increments `temptation_count` and completes cleanly without
//! prompting (leaving any existing designation untouched per CR 701.52a).

use super::invalid_state;
use crate::game::artifacts::{CardType, Catalog};
use crate::game::layers;
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

pub(crate) const RING_BEARER_SLOT: &str = "ring_bearer";
pub(crate) const MAX_EMBLEM_LEVEL: u32 = 4;

/// Per-player Ring temptation emblem state (CR 701.52).
///
/// Intended to be stored as `#[serde(default, skip_serializing_if = "Option::is_none")] pub ring_state: Option<RingState>`
/// on `state::Player` (or in `DesignationState` keyed by `SeatId`).
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RingState {
    pub temptation_count: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub bearer: Option<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub bearer_control_since: Option<u64>,
}

impl RingState {
    pub fn is_empty(&self) -> bool {
        self.temptation_count == 0 && self.bearer.is_none()
    }

    /// Ring emblem ability level (0 before first temptation, clamped to `1..=4`).
    pub fn emblem_level(&self) -> u32 {
        self.temptation_count.min(MAX_EMBLEM_LEVEL)
    }

    /// Increment `temptation_count` and return the new total count.
    pub fn advance_temptation(&mut self) -> Result<u32, Error> {
        let next = self
            .temptation_count
            .checked_add(1)
            .ok_or_else(|| invalid_state("ring temptation count overflow"))?;
        self.temptation_count = next;
        Ok(next)
    }

    /// Record a newly chosen Ring-bearer along with its `control_since` timestamp.
    pub fn assign_bearer(&mut self, object: ObjectRef, control_since: u64) {
        self.bearer = Some(object);
        self.bearer_control_since = Some(control_since);
    }

    /// Return the live Ring-bearer for `seat`, or `None` if it left the
    /// battlefield, phased out, or changed control (`control_since` mismatch).
    pub fn current_ring_bearer(&self, state: &State, seat: SeatId) -> Option<ObjectRef> {
        let bearer = self.bearer?;
        let expected_control_since = self.bearer_control_since?;
        let card = state.object(bearer).ok()?;
        if card.zone != Zone::Battlefield
            || card.phased_out
            || card.controller != seat
            || card.control_since != expected_control_since
        {
            return None;
        }
        Some(bearer)
    }
}

/// Completed outcome of a single `Operation::TemptWithTheRing` resolution.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TemptOutcome {
    pub player: SeatId,
    pub temptation_count: u32,
    pub emblem_level: u32,
    pub chosen_bearer: Option<ObjectRef>,
}

/// Intermediate result returned by [`begin_tempt_with_ring`].
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum TemptProgress {
    Complete(TemptOutcome),
    Pending(RingBearerRequest),
}

/// Enumerate all live, phased-in creatures currently controlled by `controller`
/// on the battlefield, paired with each creature's `control_since` timestamp.
pub(crate) fn ring_bearer_candidates(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<Vec<(ObjectRef, u64)>, Error> {
    if !state.player(controller)?.in_game {
        return Ok(Vec::new());
    }
    let mut candidates = Vec::new();
    for card in state.battlefield() {
        if card.controller != controller || card.phased_out {
            continue;
        }
        let reference = card.reference();
        let is_creature = layers::current_characteristics(state, catalog, reference)?
            .is_some_and(|facts| facts.has_type(CardType::Creature));
        if is_creature {
            candidates.push((reference, card.control_since));
        }
    }
    candidates.sort_by_key(|(object, _)| *object);
    candidates.dedup_by_key(|(object, _)| *object);
    Ok(candidates)
}

/// Serialized pending choice for choosing a Ring-bearer during resolution of
/// `Operation::TemptWithTheRing`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct RingBearerRequest {
    controller: SeatId,
    temptation_count: u32,
    candidates: Vec<(ObjectRef, u64)>,
}

impl RingBearerRequest {
    /// Advance `ring_state.temptation_count` and build a choice request when
    /// `controller` controls at least one eligible creature.
    ///
    /// Returns `Ok(None)` when no eligible creatures exist so the caller can
    /// complete cleanly with `chosen_bearer = None` while keeping the new
    /// temptation count / emblem level.
    pub(crate) fn prepare(
        ring_state: &mut RingState,
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
    ) -> Result<Option<Self>, Error> {
        let temptation_count = ring_state.advance_temptation()?;
        let candidates = ring_bearer_candidates(state, catalog, controller)?;
        Ok((!candidates.is_empty()).then_some(Self {
            controller,
            temptation_count,
            candidates,
        }))
    }

    pub(crate) fn actor(&self) -> SeatId {
        self.controller
    }

    pub(crate) fn temptation_count(&self) -> u32 {
        self.temptation_count
    }

    pub(crate) fn candidates(&self) -> &[(ObjectRef, u64)] {
        &self.candidates
    }

    /// Re-verify that the offered candidates still match the live battlefield.
    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        expected_controller: SeatId,
    ) -> Result<(), Error> {
        if self.controller != expected_controller {
            return Err(invalid_state(
                "ring-bearer choice belongs to a different controller",
            ));
        }
        let current = ring_bearer_candidates(state, catalog, self.controller)?;
        if current != self.candidates {
            return Err(invalid_state(
                "ring-bearer offer differs from the current controlled creatures",
            ));
        }
        Ok(())
    }

    /// Build the wire `ChoiceSlot` offering each controlled creature once.
    pub(crate) fn slot(&self) -> ChoiceSlot {
        let options = self
            .candidates
            .iter()
            .map(|&(object, _)| ChoiceValue::Target {
                target: Target::Object { object },
            })
            .collect();
        ChoiceSlot {
            id: RING_BEARER_SLOT.into(),
            min: 1,
            max: 1,
            options,
        }
    }

    /// Validate and commit the player's selected Ring-bearer.
    pub(crate) fn resume(
        self,
        ring_state: &mut RingState,
        state: &State,
        catalog: &Catalog,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<TemptOutcome, Error> {
        let invalid = || {
            Error::new(
                ErrorCode::InvalidSelection,
                "Select one controlled creature to be your Ring-bearer",
            )
        };
        if actor != self.controller {
            return Err(invalid());
        }
        let [choice] = selection.choices.as_slice() else {
            return Err(invalid());
        };
        if choice.slot != RING_BEARER_SLOT {
            return Err(invalid());
        }
        let [value] = choice.values.as_slice() else {
            return Err(invalid());
        };
        let ChoiceValue::Target {
            target: Target::Object { object },
        } = value
        else {
            return Err(invalid());
        };
        let Some(&(_, snapshot_control_since)) = self
            .candidates
            .iter()
            .find(|(candidate, _)| candidate == object)
        else {
            return Err(invalid());
        };
        let Ok(card) = state.object(*object) else {
            return Err(invalid());
        };
        if card.zone != Zone::Battlefield
            || card.phased_out
            || card.controller != self.controller
            || card.control_since != snapshot_control_since
        {
            return Err(invalid());
        }
        let is_creature = layers::current_characteristics(state, catalog, *object)?
            .is_some_and(|facts| facts.has_type(CardType::Creature));
        if !is_creature {
            return Err(invalid());
        }

        ring_state.assign_bearer(*object, snapshot_control_since);
        Ok(TemptOutcome {
            player: self.controller,
            temptation_count: self.temptation_count,
            emblem_level: self.temptation_count.min(MAX_EMBLEM_LEVEL),
            chosen_bearer: Some(*object),
        })
    }
}

/// Entry point for executing `Operation::TemptWithTheRing` for `entry`'s
/// controller.
pub(crate) fn begin_tempt_with_ring(
    ring_state: &mut RingState,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<TemptProgress, Error> {
    let controller = entry.object.controller;
    match RingBearerRequest::prepare(ring_state, state, catalog, controller)? {
        Some(request) => Ok(TemptProgress::Pending(request)),
        None => Ok(TemptProgress::Complete(TemptOutcome {
            player: controller,
            temptation_count: ring_state.temptation_count,
            emblem_level: ring_state.emblem_level(),
            chosen_bearer: None,
        })),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationRequirements,
        ActivationResult, ActivationSpec, ActivationTiming, CardDefinition, CardProvenance,
        Catalog, ManaColor, ManaCost, ManaOutput, Operation, fixture_catalog_v6,
    };
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectId, SeatId, State, Zone,
    };
    use crate::game::wire::{ChoiceInput, ChoiceValue, Selection, Target};

    const CONTROLLER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const CREATURE_ID: &str = "20000000-0000-0000-0000-000000000001";
    const LAND_ID: &str = "20000000-0000-0000-0000-000000000002";
    const SPELL_ID: &str = "20000000-0000-0000-0000-000000000003";

    fn fixture_def(id: &str, name: &str, card_type: CardType) -> CardDefinition {
        let is_creature = card_type == CardType::Creature;
        let is_spell = matches!(card_type, CardType::Instant | CardType::Sorcery);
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
            mana_cost: if card_type == CardType::Land {
                None
            } else {
                Some(ManaCost {
                    generic: 1,
                    colored: [0, 0, 1, 0, 0, 0],
                })
            },
            aura_enchant: None,
            abilities: if is_spell {
                vec![AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: vec![],
                    instructions: vec![Operation::TemptWithTheRing],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                }]
            } else if is_creature {
                vec![AbilityDefinition {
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
                }]
            } else {
                vec![AbilityDefinition {
                    id: format!("{id}:mana"),
                    kind: AbilityKind::Activated {
                        activation: ActivationSpec {
                            access: ActivationAccess::BattlefieldController,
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
                                0, 0, 1, 0, 0, 0,
                            ])),
                            spend_restriction: None,
                            requirements: ActivationRequirements::default(),
                        },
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

    fn setup(cards: Vec<FixtureCard>) -> (Catalog, State) {
        let catalog = fixture_catalog_v6(vec![
            fixture_def(CREATURE_ID, "Bearer Creature", CardType::Creature),
            fixture_def(LAND_ID, "Swamp Fixture", CardType::Land),
            fixture_def(SPELL_ID, "Tempt Spell", CardType::Sorcery),
        ])
        .unwrap();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-tempt-with-the-ring".into(),
                seed: 19,
                first_player: CONTROLLER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 20,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 20,
                    },
                ],
                cards,
            },
        )
        .unwrap();
        (catalog, state)
    }

    fn card(definition: &str, owner: SeatId, controller: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller,
            zone,
            tapped: false,
            commander: false,
        }
    }

    fn select_object(object: ObjectRef) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: RING_BEARER_SLOT.into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            }],
        }
    }

    #[test]
    fn no_creature_still_advances_ring_level() {
        let (catalog, state) = setup(vec![card(LAND_ID, CONTROLLER, CONTROLLER, Zone::Battlefield)]);
        let mut ring = RingState::default();
        assert!(ring.is_empty());
        assert_eq!(ring.emblem_level(), 0);

        for expected in 1..=5u32 {
            let pending =
                RingBearerRequest::prepare(&mut ring, &state, &catalog, CONTROLLER).unwrap();
            assert!(pending.is_none());
            assert_eq!(ring.temptation_count, expected);
            assert_eq!(ring.emblem_level(), expected.min(MAX_EMBLEM_LEVEL));
            assert_eq!(ring.current_ring_bearer(&state, CONTROLLER), None);
        }
    }

    #[test]
    fn valid_ring_bearer_assigned() {
        let (catalog, state) = setup(vec![
            card(CREATURE_ID, CONTROLLER, CONTROLLER, Zone::Battlefield),
            card(LAND_ID, CONTROLLER, CONTROLLER, Zone::Battlefield),
            card(CREATURE_ID, OPPONENT, OPPONENT, Zone::Battlefield),
        ]);
        let own_creature = state
            .objects_in(CONTROLLER, Zone::Battlefield)
            .iter()
            .filter_map(|&id| state.card(id))
            .find(|c| c.definition == CREATURE_ID)
            .unwrap()
            .reference();

        let mut ring = RingState::default();
        let request = RingBearerRequest::prepare(&mut ring, &state, &catalog, CONTROLLER)
            .unwrap()
            .expect("controller has one creature");
        assert_eq!(request.actor(), CONTROLLER);
        assert_eq!(request.temptation_count(), 1);
        assert_eq!(request.candidates().len(), 1);
        assert_eq!(request.candidates()[0].0, own_creature);

        let slot = request.slot();
        assert_eq!(slot.id, RING_BEARER_SLOT);
        assert_eq!(slot.min, 1);
        assert_eq!(slot.max, 1);
        assert_eq!(slot.options.len(), 1);

        let outcome = request
            .resume(
                &mut ring,
                &state,
                &catalog,
                &select_object(own_creature),
                CONTROLLER,
            )
            .unwrap();
        assert_eq!(
            outcome,
            TemptOutcome {
                player: CONTROLLER,
                temptation_count: 1,
                emblem_level: 1,
                chosen_bearer: Some(own_creature),
            }
        );
        assert_eq!(
            ring.current_ring_bearer(&state, CONTROLLER),
            Some(own_creature)
        );
    }

    #[test]
    fn opponent_and_non_creature_rejected() {
        let (catalog, state) = setup(vec![
            card(CREATURE_ID, CONTROLLER, CONTROLLER, Zone::Battlefield),
            card(LAND_ID, CONTROLLER, CONTROLLER, Zone::Battlefield),
            card(CREATURE_ID, OPPONENT, OPPONENT, Zone::Battlefield),
        ]);
        let own_land = state
            .objects_in(CONTROLLER, Zone::Battlefield)
            .iter()
            .filter_map(|&id| state.card(id))
            .find(|c| c.definition == LAND_ID)
            .unwrap()
            .reference();
        let opp_creature = state
            .objects_in(OPPONENT, Zone::Battlefield)
            .iter()
            .filter_map(|&id| state.card(id))
            .find(|c| c.definition == CREATURE_ID)
            .unwrap()
            .reference();
        let forged = ObjectRef {
            id: ObjectId(999),
            incarnation: 1,
        };

        let mut ring = RingState::default();
        let request = RingBearerRequest::prepare(&mut ring, &state, &catalog, CONTROLLER)
            .unwrap()
            .unwrap();

        for rejected in [opp_creature, own_land, forged] {
            let err = request
                .clone()
                .resume(
                    &mut ring,
                    &state,
                    &catalog,
                    &select_object(rejected),
                    CONTROLLER,
                )
                .unwrap_err();
            assert_eq!(err.code, ErrorCode::InvalidSelection);
            assert_eq!(ring.bearer, None);
        }

        // Wrong actor rejected.
        let own_creature = request.candidates()[0].0;
        let err = request
            .clone()
            .resume(
                &mut ring,
                &state,
                &catalog,
                &select_object(own_creature),
                OPPONENT,
            )
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidSelection);
        assert_eq!(ring.bearer, None);

        // Empty selection rejected when a creature is controlled.
        let err = request
            .resume(
                &mut ring,
                &state,
                &catalog,
                &Selection { choices: vec![] },
                CONTROLLER,
            )
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidSelection);
        assert_eq!(ring.bearer, None);
    }

    #[test]
    fn save_reopen_round_trip() {
        let (catalog, state) = setup(vec![card(
            CREATURE_ID,
            CONTROLLER,
            CONTROLLER,
            Zone::Battlefield,
        )]);
        let own_creature = state
            .objects_in(CONTROLLER, Zone::Battlefield)
            .iter()
            .filter_map(|&id| state.card(id))
            .find(|c| c.definition == CREATURE_ID)
            .unwrap()
            .reference();

        let mut ring = RingState::default();
        let request = RingBearerRequest::prepare(&mut ring, &state, &catalog, CONTROLLER)
            .unwrap()
            .unwrap();

        // Save/reopen while choice is pending.
        let saved_ring = serde_json::to_string(&ring).unwrap();
        let saved_req = serde_json::to_string(&request).unwrap();
        let mut reopened_ring: RingState = serde_json::from_str(&saved_ring).unwrap();
        let reopened_req: RingBearerRequest = serde_json::from_str(&saved_req).unwrap();
        assert_eq!(reopened_ring, ring);
        assert_eq!(reopened_req, request);

        reopened_req
            .validate(&state, &catalog, CONTROLLER)
            .unwrap();
        let outcome = reopened_req
            .resume(
                &mut reopened_ring,
                &state,
                &catalog,
                &select_object(own_creature),
                CONTROLLER,
            )
            .unwrap();
        assert_eq!(outcome.chosen_bearer, Some(own_creature));

        // Save/reopen after assignment.
        let saved_after = serde_json::to_string(&reopened_ring).unwrap();
        let reopened_after: RingState = serde_json::from_str(&saved_after).unwrap();
        assert_eq!(reopened_after, reopened_ring);
        assert_eq!(
            reopened_after.current_ring_bearer(&state, CONTROLLER),
            Some(own_creature)
        );
    }

    #[test]
    fn ring_bearer_departure_clears_bearer_keeps_emblem_level() {
        let (catalog, mut state) = setup(vec![card(
            CREATURE_ID,
            CONTROLLER,
            CONTROLLER,
            Zone::Battlefield,
        )]);
        let own_creature = state
            .objects_in(CONTROLLER, Zone::Battlefield)
            .iter()
            .filter_map(|&id| state.card(id))
            .find(|c| c.definition == CREATURE_ID)
            .unwrap()
            .reference();

        let mut ring = RingState::default();
        let request = RingBearerRequest::prepare(&mut ring, &state, &catalog, CONTROLLER)
            .unwrap()
            .unwrap();
        request
            .resume(
                &mut ring,
                &state,
                &catalog,
                &select_object(own_creature),
                CONTROLLER,
            )
            .unwrap();
        assert_eq!(
            ring.current_ring_bearer(&state, CONTROLLER),
            Some(own_creature)
        );

        use crate::game::artifacts::quantity::PublicCondition;
        use crate::game::layers::{public_condition_holds, MatchContext};
        let lacks = |state: &State, controller| {
            public_condition_holds(
                state, &catalog, &PublicCondition::ControllerLacksRingBearer,
                MatchContext { controller, source: None }, None,
            ).unwrap()
        };
        assert!(lacks(&state, CONTROLLER));
        state.set_ring_state(CONTROLLER, ring.clone());
        assert!(!lacks(&state, CONTROLLER));
        assert!(lacks(&state, OPPONENT));

        // Move the Ring-bearer off the battlefield; emblem level persists.
        state.object_mut(own_creature).unwrap().zone = Zone::Graveyard;
        assert!(lacks(&state, CONTROLLER));
        assert_eq!(ring.current_ring_bearer(&state, CONTROLLER), None);
        assert_eq!(ring.temptation_count, 1);
        assert_eq!(ring.emblem_level(), 1);
    }
}
