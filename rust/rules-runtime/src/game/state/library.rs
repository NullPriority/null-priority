//! Checked library order and exact hidden-occurrence reads.
//!
//! These helpers are for a current native effect, event, or authorized view.
//! Scheduler owns the actor and opportunity binding for a private decision.

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use super::{Card, ObjectId, ObjectRef, SeatId, State, StateError, Zone};

/// Private knowledge of an exact occurrence created by an authorized library look.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct LibraryKnowledge {
    pub(super) viewer: SeatId,
    incarnation: u32,
    issued_revision: u64,
}

impl State {
    /// Review the actual current library in draw order, top first. Only a
    /// trusted selector may inspect this complete domain.
    pub(crate) fn library_objects(&self, owner: SeatId) -> Result<Vec<ObjectRef>, StateError> {
        self.scry_candidates(owner, self.objects_in(owner, Zone::Library).len())
    }

    /// The top `count` exact objects in draw order, or the whole smaller library.
    /// Reading this domain does not change disclosure, incarnation, or RNG.
    pub(crate) fn scry_candidates(
        &self,
        owner: SeatId,
        count: usize,
    ) -> Result<Vec<ObjectRef>, StateError> {
        let player = self.player(owner)?;
        if !player.in_game {
            return Err(StateError::InvalidMutation(
                "library owner is out of the game",
            ));
        }
        self.objects_in(owner, Zone::Library)
            .iter()
            .rev()
            .take(count)
            .map(|&id| {
                let card = self.card(id).ok_or(StateError::UnknownObject(id))?;
                if card.zone != Zone::Library || card.owner != owner {
                    return Err(StateError::InvalidSnapshot("invalid library membership"));
                }
                Ok(card.reference())
            })
            .collect()
    }

    /// Read one occurrence selected from an already-authorized private slot.
    /// Both index membership and current incarnation must still agree.
    pub(crate) fn library_candidate(
        &self,
        owner: SeatId,
        reference: ObjectRef,
    ) -> Result<&Card, StateError> {
        if !self.player(owner)?.in_game {
            return Err(StateError::InvalidMutation(
                "library owner is out of the game",
            ));
        }
        let card = self.object(reference)?;
        if card.owner != owner
            || card.zone != Zone::Library
            || !self
                .objects_in(owner, Zone::Library)
                .contains(&reference.id)
        {
            return Err(StateError::InvalidMutation(
                "candidate is outside the specified library",
            ));
        }
        Ok(card)
    }

    /// Check a prepared search domain and submitted distinct exact members.
    /// The owning instruction validates the required amount and predicate.
    pub(crate) fn validate_library_selection(
        &self,
        owner: SeatId,
        issued: &[ObjectRef],
        selected: &[ObjectRef],
    ) -> Result<(), StateError> {
        let current = self
            .library_objects(owner)?
            .into_iter()
            .collect::<BTreeSet<_>>();
        let domain = issued.iter().copied().collect::<BTreeSet<_>>();
        let chosen = selected.iter().copied().collect::<BTreeSet<_>>();
        if issued.len() != domain.len()
            || selected.len() != chosen.len()
            || !domain.is_subset(&current)
            || !chosen.is_subset(&domain)
        {
            return Err(StateError::InvalidMutation(
                "stale or invalid library selection",
            ));
        }
        Ok(())
    }

    /// Install a private look only over the exact current requested prefix.
    /// The invoking native continuation has already bound the authorized viewer.
    pub(crate) fn begin_scry_knowledge(
        &mut self,
        owner: SeatId,
        requested: usize,
        inspected: &[ObjectRef],
    ) -> Result<(), StateError> {
        if self.scry_candidates(owner, requested)? != inspected {
            return Err(StateError::InvalidMutation(
                "scry look no longer matches its requested prefix",
            ));
        }
        let revision = self.revision();
        for reference in inspected {
            self.library_knowledge.insert(
                reference.id,
                LibraryKnowledge {
                    viewer: owner,
                    incarnation: reference.incarnation,
                    issued_revision: revision,
                },
            );
        }
        Ok(())
    }

    pub(crate) fn library_known_to(&self, viewer: SeatId, reference: ObjectRef) -> bool {
        self.library_knowledge
            .get(&reference.id)
            .is_some_and(|look| {
                look.viewer == viewer
                    && look.incarnation == reference.incarnation
                    && self.library_candidate(viewer, reference).is_ok()
            })
    }

    /// A private parcel fixes its chosen order. If repositioning retired an
    /// exposed alias, the actor's knowledge applies to the checked successor.
    pub(super) fn remember_chosen_library_remainder(
        &mut self,
        owner: SeatId,
        placed: &[ObjectRef],
    ) {
        let issued_revision = self.revision();
        for old in placed {
            let current = self.card(old.id).expect("checked library remainder");
            debug_assert_eq!((current.owner, current.zone), (owner, Zone::Library));
            let incarnation = current.incarnation;
            self.library_knowledge.insert(
                old.id,
                LibraryKnowledge {
                    viewer: owner,
                    incarnation,
                    issued_revision,
                },
            );
        }
    }

    pub(super) fn validate_library_knowledge(&self) -> Result<(), StateError> {
        for (&id, look) in &self.library_knowledge {
            let reference = ObjectRef {
                id,
                incarnation: look.incarnation,
            };
            if look.issued_revision > self.revision()
                || !self.library_known_to(look.viewer, reference)
            {
                return Err(StateError::InvalidSnapshot(
                    "private library look has no exact current authorized occurrence",
                ));
            }
        }
        Ok(())
    }

    /// Reposition the original top exact occurrences. `original_top` and
    /// `keep_top` are first drawn to last drawn. `put_bottom` starts at the
    /// absolute bottom and goes upward. Unselected lower cards keep order.
    pub(crate) fn finish_scry(
        &mut self,
        owner: SeatId,
        requested: usize,
        original_top: &[ObjectRef],
        keep_top: &[ObjectRef],
        put_bottom: &[ObjectRef],
    ) -> Result<(), StateError> {
        if self.scry_candidates(owner, requested)? != original_top {
            return Err(StateError::InvalidMutation(
                "scry prefix no longer matches the requested library window",
            ));
        }
        let original = original_top.iter().copied().collect::<BTreeSet<_>>();
        let submitted = keep_top
            .iter()
            .chain(put_bottom)
            .copied()
            .collect::<BTreeSet<_>>();
        if original.len() != original_top.len()
            || submitted.len() != keep_top.len() + put_bottom.len()
            || submitted != original
        {
            return Err(StateError::InvalidMutation(
                "scry orders must partition the original prefix",
            ));
        }
        if original.is_empty() {
            return Ok(());
        }
        let library = self.objects_in(owner, Zone::Library);
        let positions = library
            .iter()
            .enumerate()
            .map(|(index, &id)| (id, index))
            .collect::<BTreeMap<_, _>>();
        let half = library.len() - original.len();
        let mut reordered = Vec::with_capacity(library.len());
        reordered.extend(put_bottom.iter().map(|reference| reference.id));
        reordered.extend_from_slice(&library[..half]);
        reordered.extend(keep_top.iter().rev().map(|reference| reference.id));
        let obscured = self
            .library_top_disclosures
            .get(&owner)
            .map(|disclosure| disclosure.occurrence.id)
            .filter(|id| reordered.last() != Some(id));
        let mut renewals = Vec::new();
        for (index, id) in reordered.iter().copied().enumerate() {
            let card = self.card(id).ok_or(StateError::UnknownObject(id))?;
            if Some(id) == obscured
                || (positions[&id] != index
                    && original.contains(&card.reference())
                    && !card.revealed_to.is_empty())
            {
                card.incarnation
                    .checked_add(1)
                    .ok_or(StateError::Limit("object incarnation"))?;
                renewals.push(id);
            }
        }
        self.check_zone_timestamps(renewals.len())?;
        self.player_mut(owner)?
            .zones
            .insert(Zone::Library, reordered);
        for id in renewals {
            self.renew_revealed_library_occurrence(id);
        }
        for reference in original_top {
            let outsiders_remember = self
                .card(reference.id)
                .expect("looked library object")
                .known_to
                .iter()
                .any(|&seat| seat != owner);
            if outsiders_remember {
                self.cards
                    .get_mut(&reference.id)
                    .expect("looked library object")
                    .known_to
                    .retain(|&seat| seat == owner);
            }
        }
        Ok(())
    }

    /// Retire a revealed identity after a private move or a shuffle. The
    /// caller has already reserved this exact number of renewal stamps.
    pub(super) fn renew_revealed_library_occurrence(&mut self, id: ObjectId) {
        let card = self.card(id).expect("verified current library object");
        self.remove_library_disclosure(card.owner, card.reference());
        let timestamp = self
            .next_timestamp()
            .expect("reserved library renewal timestamp");
        let alias = self.rng.reference_alias(&self.game_id, timestamp);
        let card = self
            .cards
            .get_mut(&id)
            .expect("verified current library object");
        card.incarnation += 1;
        card.timestamp = timestamp;
        card.public_ref = alias;
        card.known_to.clear();
        card.revealed_to.clear();
        self.library_knowledge.remove(&id);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::{FixtureCard, ObjectKind};

    fn library_card(state: &mut State, owner: SeatId) -> ObjectRef {
        state
            .insert_card(
                FixtureCard {
                    definition: "fixture-definition".into(),
                    owner,
                    controller: owner,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap()
    }

    #[test]
    fn scry_reorders_the_exact_prefix_and_keeps_all_incarnations_and_rng() {
        let mut state = super::super::tests::match_state(81, 2);
        let owner = SeatId(0);
        let cards = std::array::from_fn::<_, 6, _>(|_| library_card(&mut state, owner));
        let previous = state.clone();
        let [bottom, second, third, fourth, fifth, top] = cards;
        let prefix = state.scry_candidates(owner, 4).unwrap();
        assert_eq!(prefix, [top, fifth, fourth, third]);
        state
            .finish_scry(owner, 4, &prefix, &[fourth, top], &[fifth, third])
            .unwrap();
        assert_eq!(
            state.library_objects(owner).unwrap(),
            [fourth, top, second, bottom, third, fifth]
        );
        assert_eq!(state.rng_position(Some("library-shuffles:0")), 0);
        for reference in cards {
            assert_eq!(state.object(reference), previous.object(reference));
        }
    }

    #[test]
    fn scry_and_search_reject_wrong_owners_duplicates_and_former_incarnations() {
        let mut state = super::super::tests::match_state(91, 2);
        let owner = SeatId(0);
        let other = SeatId(1);
        let first = library_card(&mut state, owner);
        let second = library_card(&mut state, owner);
        let foreign = library_card(&mut state, other);
        let original = state.scry_candidates(owner, 2).unwrap();
        let stable = state.clone();
        assert!(
            state
                .finish_scry(owner, 2, &original, &[second, second], &[])
                .is_err()
        );
        assert!(
            state
                .finish_scry(owner, 2, &original, &[foreign], &[first])
                .is_err()
        );
        assert!(
            state
                .validate_library_selection(owner, &original, &[foreign])
                .is_err()
        );
        assert!(
            state
                .validate_library_selection(owner, &original, &[first, first])
                .is_err()
        );
        assert!(state.library_candidate(other, first).is_err());
        assert_eq!(state, stable);
        assert!(
            state
                .validate_library_selection(owner, &original, &[first])
                .is_ok()
        );
        state.move_object(second, Zone::Hand, None).unwrap();
        assert!(
            state
                .finish_scry(owner, 2, &original, &[second], &[first])
                .is_err()
        );
        assert!(
            state
                .validate_library_selection(owner, &original, &[first])
                .is_err()
        );
        assert!(matches!(
            state.library_candidate(owner, second),
            Err(StateError::StaleObject(_))
        ));
    }

    #[test]
    fn unchanged_scry_clears_outside_memory_and_retires_only_moved_live_reveals() {
        let mut state = super::super::tests::match_state(107, 2);
        let owner = SeatId(0);
        let other = SeatId(1);
        let bottom = library_card(&mut state, owner);
        let top = library_card(&mut state, owner);
        let current = state.object_mut(top).unwrap();
        current.known_to.insert(other);
        current.revealed_to.insert(other);
        let prefix = state.scry_candidates(owner, 1).unwrap();
        state.begin_scry_knowledge(owner, 1, &prefix).unwrap();
        assert!(state.library_known_to(owner, top));
        assert!(!state.library_known_to(other, top));
        state.finish_scry(owner, 1, &prefix, &prefix, &[]).unwrap();
        assert!(state.library_known_to(owner, top));
        assert!(state.object(top).unwrap().known_to.is_empty());
        assert!(state.object(top).unwrap().revealed_to.contains(&other));
        state.validate_library_knowledge().unwrap();
        state.finish_scry(owner, 1, &prefix, &[], &prefix).unwrap();
        assert_eq!(state.top_of_library(owner), Some(bottom));
        assert_eq!(state.object(top), Err(StateError::StaleObject(top)));
        assert!(!state.library_known_to(owner, state.card(top.id).unwrap().reference()));
    }

    #[test]
    fn short_held_look_rejects_new_cards_and_forged_private_knowledge() {
        let mut state = super::super::tests::match_state(108, 2);
        let owner = SeatId(0);
        library_card(&mut state, owner);
        library_card(&mut state, owner);
        let looked = state.scry_candidates(owner, 3).unwrap();
        state.begin_scry_knowledge(owner, 3, &looked).unwrap();
        library_card(&mut state, owner);
        state
            .player_mut(owner)
            .unwrap()
            .zones
            .get_mut(&Zone::Library)
            .unwrap()
            .rotate_right(1);
        assert_eq!(state.scry_candidates(owner, 2).unwrap(), looked);
        let before = state.clone();
        assert!(state.finish_scry(owner, 3, &looked, &looked, &[]).is_err());
        assert_eq!(state, before);
        let forged = state.library_knowledge.get_mut(&looked[0].id).unwrap();
        forged.viewer = SeatId(1);
        assert!(state.validate_library_knowledge().is_err());
    }
}
