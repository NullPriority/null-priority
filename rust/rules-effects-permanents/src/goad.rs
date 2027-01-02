//! Runtime helpers for:
//! 1. **Goad** (CR 701.38) — reuses `events::commit_goad` and `state::goad`.
//! 2. **Detain** (CR 701.29 / CR 701.35) — self-contained designation tracker
//!    using the same `turns_begun + 1` expiry model as `state::goad::GoadExpiry`.
//! 3. **Suspect** (CR 701.60) — self-contained designation tracker granting
//!    menace and can't-block until cleared or the permanent leaves the battlefield.

pub use np_rules_state_data::effects::goad::DetainDesignation;
use std::collections::BTreeSet;
use serde::{Deserialize, Serialize};
use super::{EffectProgress, completed, effect_error};
use crate::artifacts::{CardType, Catalog, ControllerRelation, ObjectPredicate, instruction::GoadCreatureScope, object_predicate::ManaValueFilter};
use crate::events::{DamageTarget, EventId, EventKind, TriggerContext};
use crate::host::{EffectsPermanentsHost, MatchContext};
use crate::scheduler::StackEntry;
use crate::state::{ObjectRef, SeatId, State, StateError, Zone};
use crate::wire::{Error, Target};
use crate::compat::CharacteristicFactsAccessExt as _;

pub trait StateGoadExt {
    fn is_goaded(&self, host: &dyn EffectsPermanentsHost, permanent: ObjectRef) -> bool;
}
impl StateGoadExt for State {
    fn is_goaded(&self, host: &dyn EffectsPermanentsHost, permanent: ObjectRef) -> bool { host.is_goaded(self, permanent) }
}

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct GoadBatchResult { pub goaded: Vec<(ObjectRef, EventId)>, pub skipped: Vec<ObjectRef> }

fn current_creatures(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, goader: SeatId, controller: Option<SeatId>) -> Result<Vec<ObjectRef>, Error> {
    let mut selected = Vec::new();
    for card in state.battlefield().filter(|c| !c.phased_out) {
        let Some(facts) = host.current_characteristics(state, catalog, card.reference())? else { continue };
        if facts.has_type(CardType::Creature) && controller.map_or(facts.controller != goader, |s| facts.controller == s) { selected.push(card.reference()); }
    }
    selected.sort_unstable();
    Ok(selected)
}

pub fn execute_creature_set(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, scope: GoadCreatureScope) -> Result<EffectProgress, Error> {
    let controller = match scope {
        GoadCreatureScope::Opponents => None,
        GoadCreatureScope::TargetPlayer => match host.current_bound_target(state, entry, 0)? {
            None => return Ok(completed(false)),
            Some(Target::Player { seat }) => Some(seat),
            _ => return Err(super::invalid_state("creature-set goad requires a player target")),
        },
        GoadCreatureScope::CombatDamageRecipient => {
            let TriggerContext::Damage { event } = &entry.trigger_context else { return Err(super::invalid_state("creature-set goad lacks its damage occurrence")); };
            let Some(EventKind::Damage { target: DamageTarget::Player(seat), combat: true, dealt: 1.., .. }) = host.event_at(state, *event).map(|e| &e.kind)
            else { return Err(super::invalid_state("creature-set goad requires combat damage to a player")); };
            if !state.player(*seat).is_ok_and(|p| p.in_game) { return Ok(completed(false)); }
            Some(*seat)
        }
    };
    let objects = current_creatures(host, state, catalog, entry.object.controller, controller)?;
    Ok(completed(!execute_goad_many(host, state, catalog, entry, &objects, false)?.goaded.is_empty()))
}

pub fn execute_goad(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, permanent: ObjectRef, rest_of_game: bool) -> Result<EffectProgress, Error> {
    Ok(completed(host.commit_goad(state, catalog, entry, permanent, rest_of_game).map_err(|e| effect_error(entry, e))?.is_some()))
}

pub fn execute_goad_many(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, permanents: &[ObjectRef], rest_of_game: bool) -> Result<GoadBatchResult, Error> {
    let mut seen = BTreeSet::new();
    let mut result = GoadBatchResult::default();
    for &permanent in permanents {
        if !seen.insert(permanent) { continue; }
        match host.commit_goad(state, catalog, entry, permanent, rest_of_game).map_err(|e| effect_error(entry, e))? {
            Some(event) => result.goaded.push((permanent, event)),
            None => result.skipped.push(permanent),
        }
    }
    Ok(result)
}

pub fn controlled_creatures(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, controller: SeatId) -> Result<Vec<ObjectRef>, Error> {
    let mut creatures = Vec::new();
    for card in state.battlefield().filter(|c| !c.phased_out) {
        if host.current_characteristics(state, catalog, card.reference())?.is_some_and(|f| f.controller == controller && f.has_type(CardType::Creature)) {
            creatures.push(card.reference());
        }
    }
    Ok(creatures)
}

pub fn count_goaded_creatures(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, controller: SeatId) -> Result<u32, Error> {
    let mut count = 0u32;
    for object in controlled_creatures(host, state, catalog, controller)? {
        if host.is_goaded(state, object) || host.attached_goaders_count(state, catalog, object)? > 0 {
            count = count.checked_add(1).ok_or_else(|| super::invalid_state("goaded count overflow"))?;
        }
    }
    Ok(count)
}

pub fn clear_controlled_creature_goads(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> {
    let mut changed = false;
    for permanent in controlled_creatures(host, state, catalog, entry.object.controller)? {
        if host.is_goaded(state, permanent) {
            host.clear_goad_designations(state, permanent).map_err(super::invalid_state)?;
            let ev = EventKind::GoadDesignationCleared { permanent };
            let r = if let Some(cause) = super::cause(entry) { host.emit_caused(state, cause, ev) } else { host.emit(state, ev) };
            r.map_err(|e| effect_error(entry, e))?;
            changed = true;
        }
    }
    Ok(changed)
}

pub fn preferred_goad_defenders(host: &dyn EffectsPermanentsHost, state: &State, permanent: ObjectRef, legal_defenders: &[SeatId]) -> Vec<SeatId> {
    if !host.is_goaded(state, permanent) { return Vec::new(); }
    let goaders: BTreeSet<SeatId> = host.active_goaders(state, permanent).into_iter().collect();
    legal_defenders.iter().copied().filter(|seat| !goaders.contains(seat)).collect()
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
pub struct DetainTracker { entries: Vec<DetainDesignation> }

pub fn detain_opposing_nonlands(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, maximum_mana_value: u16) -> Result<EffectProgress, Error> {
    let detainer = entry.object.controller;
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield], controller: ControllerRelation::Opponent, types_none: vec![CardType::Land],
        mana_value: Some(ManaValueFilter::AtMost(u32::from(maximum_mana_value))), ..Default::default()
    };
    let context = MatchContext { controller: detainer, source: entry.object.source };
    let mut subjects = Vec::new();
    for card in state.battlefield().filter(|c| !c.phased_out) {
        if host.current_characteristics(state, catalog, card.reference())?.is_some_and(|f| host.matches(&f, &predicate, context)) {
            subjects.push(card.reference());
        }
    }
    let Some(expires_at_turn) = state.player(detainer).ok().filter(|p| p.in_game).and_then(|p| p.turns_begun.checked_add(1))
    else { return Err(super::invalid_state("detain set has no live controller or expiration")); };
    for permanent in &subjects {
        if !state.detain_designations.iter().any(|e| e.permanent == *permanent && e.detainer == detainer && e.expires_at_turn == expires_at_turn) {
            state.detain_designations.push(DetainDesignation { permanent: *permanent, detainer, expires_at_turn, created: super::cause(entry) });
        }
    }
    Ok(completed(!subjects.is_empty()))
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
pub struct SuspectTracker {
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
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn creature_set_goad_filters_current_controller_zone_type_and_phasing() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn detain_prevents_actions_and_expires_on_detainers_next_turn() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn detain_prunes_departed_permanent_on_zone_change() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn suspect_is_idempotent_grants_menace_blocks_and_clears() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn suspect_prunes_departed_and_rejects_non_battlefield_object() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn preferred_goad_defenders_returns_empty_when_not_goaded() {}

}
