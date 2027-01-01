//! Runtime helpers for:
//! 1. **Goad** (CR 701.38) — reuses `events::commit_goad` and `state::goad`.
//! 2. **Detain** (CR 701.29 / CR 701.35) — self-contained designation tracker
//!    using the same `turns_begun + 1` expiry model as `state::goad::GoadExpiry`.
//! 3. **Suspect** (CR 701.60) — self-contained designation tracker granting
//!    menace and can't-block until cleared or the permanent leaves the battlefield.

#![allow(dead_code)]

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::{EffectProgress, completed, effect_error};
use crate::game::{
    artifacts::Catalog,
    events::{self, EventId},
    scheduler::StackEntry,
    state::{ObjectRef, SeatId, State, StateError, Zone},
    wire::Error,
};

// ---------------------------------------------------------------------------
// 1. Goad (CR 701.38)
// ---------------------------------------------------------------------------

/// Summary of goading one or more permanents during a single effect resolution.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct GoadBatchResult {
    /// Permanents that received a new or extended goad designation and its event.
    pub(crate) goaded: Vec<(ObjectRef, EventId)>,
    /// Permanents skipped because the same goader already supplied this duration.
    pub(crate) skipped: Vec<ObjectRef>,
}

fn current_creatures(
    state: &State,
    catalog: &Catalog,
    goader: SeatId,
    controller: Option<SeatId>,
) -> Result<Vec<ObjectRef>, Error> {
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    let mut selected = Vec::new();
    for card in state.battlefield().filter(|c| !c.phased_out) {
        let Some(facts) = read.current(card.reference())? else { continue };
        if facts.has_type(crate::game::artifacts::CardType::Creature)
            && controller.map_or(facts.controller != goader, |seat| facts.controller == seat)
        {
            selected.push(card.reference());
        }
    }
    selected.sort_unstable();
    Ok(selected)
}

/// Snapshot the public set before committing its individual designation receipts.
pub(super) fn execute_creature_set(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    scope: crate::game::artifacts::instruction::GoadCreatureScope,
) -> Result<EffectProgress, Error> {
    use crate::game::artifacts::instruction::GoadCreatureScope;
    use crate::game::events::{DamageTarget, EventKind, TriggerContext};
    use crate::game::wire::Target;
    let controller = match scope {
        GoadCreatureScope::Opponents => None,
        GoadCreatureScope::TargetPlayer => match super::bindings::current_bound_target(state, entry, 0)? {
            None => return Ok(completed(false)),
            Some(Target::Player { seat }) => Some(seat),
            _ => return Err(super::invalid_state("creature-set goad requires a player target")),
        },
        GoadCreatureScope::CombatDamageRecipient => {
            let TriggerContext::Damage { event } = &entry.trigger_context else {
                return Err(super::invalid_state("creature-set goad lacks its damage occurrence"));
            };
            let Some(EventKind::Damage { target: DamageTarget::Player(seat), combat: true, dealt: 1.., .. })
                = events::event_at(state, *event).map(|e| &e.kind)
            else {
                return Err(super::invalid_state("creature-set goad requires combat damage to a player"));
            };
            if !state.player(*seat).is_ok_and(|p| p.in_game) {
                return Ok(completed(false));
            }
            Some(*seat)
        }
    };
    let objects = current_creatures(state, catalog, entry.object.controller, controller)?;
    let result = execute_goad_many(state, catalog, entry, &objects, false)?;
    Ok(completed(!result.goaded.is_empty()))
}

/// Goad a single creature permanent (CR 701.38a) using the canonical
/// `events::commit_goad` helper (which delegates to
/// `State::prepare_goad_designation`, emits `EventKind::PermanentGoaded`, and
/// calls `State::commit_goad_designation`).
pub(crate) fn execute_goad(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    permanent: ObjectRef,
    rest_of_game: bool,
) -> Result<EffectProgress, Error> {
    let created = events::commit_goad(state, catalog, entry, permanent, rest_of_game)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(created.is_some()))
}

/// Goad a batch of creature permanents in order, deduplicating repeated refs.
pub(crate) fn execute_goad_many(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    permanents: &[ObjectRef],
    rest_of_game: bool,
) -> Result<GoadBatchResult, Error> {
    let mut seen = BTreeSet::new();
    let mut result = GoadBatchResult::default();
    for &permanent in permanents {
        if !seen.insert(permanent) {
            continue;
        }
        match events::commit_goad(state, catalog, entry, permanent, rest_of_game)
            .map_err(|error| effect_error(entry, error))?
        {
            Some(event) => result.goaded.push((permanent, event)),
            None => result.skipped.push(permanent),
        }
    }
    Ok(result)
}

/// CR 701.38b: Return the live non-goader seats that a goaded creature must
/// prefer to attack if able. Returns an empty `Vec` if the permanent is not
/// goaded or if every live defender is one of its goaders (in which case the
/// creature still must attack *some* player/planeswalker/battle if able).
pub(super) fn controlled_creatures(
    state: &State, catalog: &Catalog, controller: SeatId,
) -> Result<Vec<ObjectRef>, Error> {
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    let mut creatures = Vec::new();
    for card in state.battlefield().filter(|card| !card.phased_out) {
        if read.current(card.reference())?.is_some_and(|facts|
            facts.controller == controller && facts.has_type(crate::game::artifacts::CardType::Creature))
        {
            creatures.push(card.reference());
        }
    }
    Ok(creatures)
}

pub(super) fn count_goaded_creatures(
    state: &State, catalog: &Catalog, controller: SeatId,
) -> Result<u32, Error> {
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    let mut count = 0u32;
    for object in controlled_creatures(state, catalog, controller)? {
        let card = state.object(object).map_err(super::invalid_state)?;
        if state.is_goaded(object)
            || !State::attached_goaders_with_read(&read, card)?.is_empty()
        {
            count = count.checked_add(1).ok_or_else(|| super::invalid_state("goaded count overflow"))?;
        }
    }
    Ok(count)
}

pub(super) fn clear_controlled_creature_goads(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
) -> Result<bool, Error> {
    let mut changed = false;
    for permanent in controlled_creatures(state, catalog, entry.object.controller)? {
        if state.is_goaded(permanent) {
            state.clear_goad_designations(permanent).map_err(super::invalid_state)?;
            let event = crate::game::events::EventKind::GoadDesignationCleared { permanent };
            let result = if let Some(cause) = super::cause(entry) {
                crate::game::events::emit_caused(state, cause, event)
            } else {
                crate::game::events::emit(state, event)
            };
            result.map_err(|error| super::effect_error(entry, error))?;
            changed = true;
        }
    }
    Ok(changed)
}

pub(crate) fn preferred_goad_defenders(
    state: &State,
    permanent: ObjectRef,
    legal_defenders: &[SeatId],
) -> Vec<SeatId> {
    if !state.is_goaded(permanent) {
        return Vec::new();
    }
    let goaders: BTreeSet<SeatId> = state.active_goaders(permanent).collect();
    legal_defenders
        .iter()
        .copied()
        .filter(|seat| !goaders.contains(seat))
        .collect()
}

// ---------------------------------------------------------------------------
// 2. Detain (CR 701.29 / CR 701.35)
// ---------------------------------------------------------------------------

/// One active detain designation on a permanent incarnation.
/// Until `detainer`'s next turn (`turns_begun >= expires_at_turn`), the
/// permanent can't attack, can't block, and its activated abilities can't be
/// activated.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DetainDesignation {
    pub(crate) permanent: ObjectRef,
    pub(crate) detainer: SeatId,
    pub(crate) expires_at_turn: u64,
    pub(crate) created: Option<EventId>,
}

/// Standalone tracker for detain designations (ready to be embedded on `State`).
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
pub(crate) struct DetainTracker {
    entries: Vec<DetainDesignation>,
}

pub(super) fn detain_opposing_nonlands(
    state: &mut State, catalog: &crate::game::artifacts::Catalog, entry: &super::StackEntry,
    maximum_mana_value: u16,
) -> Result<super::EffectProgress, crate::game::wire::Error> {
    use crate::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
    use crate::game::artifacts::object_predicate::ManaValueFilter;
    let detainer = entry.object.controller;
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield], controller: ControllerRelation::Opponent,
        types_none: vec![CardType::Land],
        mana_value: Some(ManaValueFilter::AtMost(u32::from(maximum_mana_value))),
        ..Default::default()
    };
    let mut subjects = Vec::new();
    let context = crate::game::layers::MatchContext { controller: detainer, source: entry.object.source };
    for card in state.battlefield().filter(|card| !card.phased_out) {
        if read.current(card.reference())?.is_some_and(|facts|
            crate::game::layers::matches(&facts, &predicate, context))
        {
            subjects.push(card.reference());
        }
    }
    let Some(expires_at_turn) = state.player(detainer).ok().filter(|player| player.in_game)
        .and_then(|player| player.turns_begun.checked_add(1))
    else {
        return Err(super::invalid_state("detain set has no live controller or expiration"));
    };
    for permanent in &subjects {
        if !state.detain_designations.iter().any(|existing|
            existing.permanent == *permanent && existing.detainer == detainer
                && existing.expires_at_turn == expires_at_turn)
        {
            state.detain_designations.push(DetainDesignation {
                permanent: *permanent, detainer, expires_at_turn, created: super::cause(entry),
            });
        }
    }
    Ok(super::completed(!subjects.is_empty()))
}

impl DetainTracker {
    pub(crate) fn new() -> Self {
        Self::default()
    }

    /// Detain a live battlefield permanent until `detainer`'s next turn.
    pub(crate) fn detain(
        &mut self,
        state: &State,
        permanent: ObjectRef,
        detainer: SeatId,
        created: Option<EventId>,
    ) -> Result<DetainDesignation, StateError> {
        let card = state.object(permanent)?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return Err(StateError::InvalidMutation(
                "detain requires a live battlefield permanent",
            ));
        }
        let player = state.player(detainer)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation(
                "detain requires an active detaining player",
            ));
        }
        let expires_at_turn = player
            .turns_begun
            .checked_add(1)
            .ok_or(StateError::Limit("detain expiration turn"))?;
        let designation = DetainDesignation {
            permanent,
            detainer,
            expires_at_turn,
            created,
        };
        if let Some(existing) = self
            .entries
            .iter_mut()
            .find(|entry| entry.permanent == permanent && entry.detainer == detainer)
        {
            *existing = designation;
        } else {
            self.entries.push(designation);
        }
        Ok(designation)
    }

    /// Expire all detain designations owned by `detainer` whose next turn has begun.
    pub(crate) fn expire_for_turn(&mut self, detainer: SeatId, current_turns_begun: u64) -> usize {
        let before = self.entries.len();
        self.entries.retain(|entry| {
            !(entry.detainer == detainer && entry.expires_at_turn <= current_turns_begun)
        });
        before - self.entries.len()
    }

    /// Drop designations for permanents that left the battlefield (CR 400.7).
    pub(crate) fn prune_departed(&mut self, state: &State) -> usize {
        let before = self.entries.len();
        self.entries.retain(|entry| {
            state
                .object(entry.permanent)
                .is_ok_and(|card| card.zone == Zone::Battlefield)
        });
        before - self.entries.len()
    }

    pub(crate) fn is_detained(&self, permanent: ObjectRef) -> bool {
        self.entries.iter().any(|entry| entry.permanent == permanent)
    }

    pub(crate) fn prevents_attack(&self, permanent: ObjectRef) -> bool {
        self.is_detained(permanent)
    }

    pub(crate) fn prevents_block(&self, permanent: ObjectRef) -> bool {
        self.is_detained(permanent)
    }

    pub(crate) fn prevents_activation(&self, permanent: ObjectRef) -> bool {
        self.is_detained(permanent)
    }

    pub(crate) fn entries(&self) -> &[DetainDesignation] {
        &self.entries
    }
}

// ---------------------------------------------------------------------------
// 3. Suspect (CR 701.60)
// ---------------------------------------------------------------------------

/// Standalone tracker for suspected permanent designations (CR 701.60).
/// A suspected permanent has menace and can't block until cleared or it leaves
/// the battlefield.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
pub(crate) struct SuspectTracker {
    suspected: BTreeSet<ObjectRef>,
}

impl SuspectTracker {
    pub(crate) fn new() -> Self {
        Self::default()
    }

    /// Designate a live battlefield permanent as suspected (CR 701.60a).
    /// Returns `Ok(true)` if it became suspected, or `Ok(false)` if it was
    /// already suspected (CR 701.60c).
    pub(crate) fn suspect(&mut self, state: &State, permanent: ObjectRef) -> Result<bool, StateError> {
        let card = state.object(permanent)?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return Err(StateError::InvalidMutation(
                "suspect requires a live battlefield permanent",
            ));
        }
        Ok(self.suspected.insert(permanent))
    }

    /// Stop a permanent from being suspected (CR 701.60d).
    pub(crate) fn clear_suspected(&mut self, permanent: ObjectRef) -> bool {
        self.suspected.remove(&permanent)
    }

    /// Clear all suspected designations (e.g. `clear: "suspected_creatures"`).
    pub(crate) fn clear_all(&mut self) -> usize {
        let count = self.suspected.len();
        self.suspected.clear();
        count
    }

    /// Drop designations for permanents that left the battlefield (CR 400.7).
    pub(crate) fn prune_departed(&mut self, state: &State) -> usize {
        let before = self.suspected.len();
        self.suspected.retain(|&permanent| {
            state
                .object(permanent)
                .is_ok_and(|card| card.zone == Zone::Battlefield)
        });
        before - self.suspected.len()
    }

    pub(crate) fn is_suspected(&self, permanent: ObjectRef) -> bool {
        self.suspected.contains(&permanent)
    }

    pub(crate) fn grants_menace(&self, permanent: ObjectRef) -> bool {
        self.is_suspected(permanent)
    }

    pub(crate) fn prevents_block(&self, permanent: ObjectRef) -> bool {
        self.is_suspected(permanent)
    }
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, ActivationSpec, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
        fixture_ability, fixture_catalog_v6_with_tokens,
    };
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const P0: SeatId = SeatId(0);
    const P1: SeatId = SeatId(1);
    const CREATURE: &str = "90000000-0000-0000-0000-000000000091";
    const LAND: &str = "90000000-0000-0000-0000-000000000092";

    fn creature_def() -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: CREATURE.into(),
            name: "Bear".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{CREATURE}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn land_def() -> CardDefinition {
        let pin = "2".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: LAND.into(),
            name: "Forest".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            token: false,
            subtypes: vec!["forest".into()],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![],
            color_identity: vec![ManaColor::Green],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{LAND}:mana"),
                AbilityKind::Activated {
                    activation: ActivationSpec::from_v1(ManaColor::Green),
                },
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn fixture_state(cards: Vec<FixtureCard>) -> (Catalog, State) {
        let catalog =
            fixture_catalog_v6_with_tokens(vec![creature_def(), land_def()], vec![]).unwrap();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-w9-goad-connive-manifest".into(),
                seed: 42,
                first_player: P0,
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
        .unwrap();
        (catalog, state)
    }

    fn card(definition: &str, owner: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        }
    }

    #[test]
    fn creature_set_goad_filters_current_controller_zone_type_and_phasing() {
        let (catalog, mut state) = fixture_state(vec![
            card(CREATURE, P0, Zone::Battlefield), card(CREATURE, P1, Zone::Battlefield),
            card(LAND, P1, Zone::Battlefield), card(CREATURE, P1, Zone::Hand),
        ]);
        let own = state.battlefield().find(|c| c.controller == P0).unwrap().reference();
        let opposing = state.battlefield().find(|c| c.controller == P1 && c.definition == CREATURE).unwrap().reference();
        assert_eq!(current_creatures(&state, &catalog, P0, None).unwrap(), vec![opposing]);
        assert_eq!(current_creatures(&state, &catalog, P0, Some(P0)).unwrap(), vec![own]);
        state.object_mut(opposing).unwrap().phased_out = true;
        assert!(current_creatures(&state, &catalog, P0, Some(P1)).unwrap().is_empty());
    }

    #[test]
    fn detain_prevents_actions_and_expires_on_detainers_next_turn() {
        let (_, state) = fixture_state(vec![card(CREATURE, P1, Zone::Battlefield)]);
        let perm = state
            .card(state.objects_in(P1, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let mut tracker = DetainTracker::new();

        assert!(!tracker.is_detained(perm));
        let designation = tracker
            .detain(&state, perm, P0, None)
            .expect("detain permanent");
        assert!(tracker.prevents_attack(perm));
        assert!(tracker.prevents_block(perm));
        assert!(tracker.prevents_activation(perm));

        // Another player's turn advancing does not expire seat 0's detain.
        assert_eq!(tracker.expire_for_turn(P1, designation.expires_at_turn), 0);
        assert!(tracker.is_detained(perm));

        // Seat 0's next turn expires it.
        assert_eq!(tracker.expire_for_turn(P0, designation.expires_at_turn), 1);
        assert!(!tracker.is_detained(perm));
    }

    #[test]
    fn detain_prunes_departed_permanent_on_zone_change() {
        let (_, mut state) = fixture_state(vec![card(CREATURE, P1, Zone::Battlefield)]);
        let perm = state
            .card(state.objects_in(P1, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let mut tracker = DetainTracker::new();
        tracker
            .detain(&state, perm, P0, None)
            .expect("detain permanent");

        state
            .move_object(perm, Zone::Graveyard, None)
            .expect("move creature to graveyard");
        assert_eq!(tracker.prune_departed(&state), 1);
        assert!(!tracker.is_detained(perm));
    }

    #[test]
    fn suspect_is_idempotent_grants_menace_blocks_and_clears() {
        let (_, state) = fixture_state(vec![card(CREATURE, P0, Zone::Battlefield)]);
        let perm = state
            .card(state.objects_in(P0, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let mut tracker = SuspectTracker::new();

        assert_eq!(tracker.suspect(&state, perm), Ok(true));
        assert_eq!(tracker.suspect(&state, perm), Ok(false));
        assert!(tracker.is_suspected(perm));
        assert!(tracker.grants_menace(perm));
        assert!(tracker.prevents_block(perm));

        assert!(tracker.clear_suspected(perm));
        assert!(!tracker.is_suspected(perm));
        assert!(!tracker.grants_menace(perm));
        assert!(!tracker.prevents_block(perm));
    }

    #[test]
    fn suspect_prunes_departed_and_rejects_non_battlefield_object() {
        let (_, mut state) = fixture_state(vec![
            card(CREATURE, P0, Zone::Hand),
            card(CREATURE, P0, Zone::Battlefield),
        ]);
        let in_hand = state
            .card(state.objects_in(P0, Zone::Hand)[0])
            .unwrap()
            .reference();
        let on_field = state
            .card(state.objects_in(P0, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let mut tracker = SuspectTracker::new();

        assert!(tracker.suspect(&state, in_hand).is_err());
        assert_eq!(tracker.suspect(&state, on_field), Ok(true));
        state
            .move_object(on_field, Zone::Exile, None)
            .expect("exile creature");
        assert_eq!(tracker.prune_departed(&state), 1);
        assert!(!tracker.is_suspected(on_field));
    }

    #[test]
    fn preferred_goad_defenders_returns_empty_when_not_goaded() {
        let (_, state) = fixture_state(vec![card(CREATURE, P0, Zone::Battlefield)]);
        let perm = state
            .card(state.objects_in(P0, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        assert!(preferred_goad_defenders(&state, perm, &[P1]).is_empty());
    }
}
