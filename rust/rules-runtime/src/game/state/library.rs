//! Checked library order and exact hidden-occurrence reads.
//!
//! These helpers are for a current native effect, event, or authorized view.
//! Scheduler owns the actor and opportunity binding for a private decision.

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use super::{Card, CardType, Catalog, ObjectId, ObjectRef, SeatId, State, StateError, Zone};

/// Non-mutating classification of the top library card for explore (CR 701.40).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ExplorePeek {
    pub owner: SeatId,
    pub card: Option<ObjectRef>,
    pub is_land: bool,
}

/// Checked outcome of a filtered or unrestricted library search, including CR 701.19b fail-to-find.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct LibrarySearchReceipt {
    pub owner: SeatId,
    pub issued_domain: Vec<ObjectRef>,
    pub selected: Vec<ObjectRef>,
    pub failed_to_find: bool,
    pub filtered: bool,
    pub max_matches: usize,
}

/// Private knowledge of an exact occurrence created by an authorized library look.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct LibraryKnowledge {
    pub(super) viewer: SeatId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) owner: Option<SeatId>,
    incarnation: u32,
    issued_revision: u64,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    other_viewers: BTreeMap<SeatId, u64>,
}

/// Private knowledge of an exact hand occurrence created by an authorized hand look.
///
/// Stored in `State::hand_knowledge` (`BTreeMap<ObjectId, HandKnowledge>`,
/// `#[serde(default, skip_serializing_if = "BTreeMap::is_empty")]`) so legacy
/// states round-trip identically.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct HandKnowledge {
    pub(super) viewer: SeatId,
    pub(super) owner: SeatId,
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
        self.require_live_seat(owner, "library owner is out of the game")?;
        self.objects_in(owner, Zone::Library)
            .iter()
            .rev()
            .take(count)
            .map(|&id| {
                let card = self.require_owned_zone_card(
                    id,
                    owner,
                    Zone::Library,
                    "invalid library membership",
                )?;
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
        self.require_live_seat(owner, "library owner is out of the game")?;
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
        self.record_library_knowledge(owner, owner, inspected)
    }

    /// Record private knowledge of the exact `inspected` occurrences currently in
    /// `owner`'s library for `viewer` (including cross-seat target-library looks).
    pub(crate) fn record_library_knowledge(
        &mut self,
        viewer: SeatId,
        owner: SeatId,
        inspected: &[ObjectRef],
    ) -> Result<(), StateError> {
        self.require_live_seat(viewer, "library knowledge viewer is out of the game")?;
        self.require_live_seat(owner, "library owner is out of the game")?;
        for &reference in inspected {
            self.library_candidate(owner, reference)?;
        }
        let issued_revision = self.revision();
        for &reference in inspected {
            if let Some(look) = self.library_knowledge.get_mut(&reference.id)
                && look.incarnation == reference.incarnation
                && look.owner.unwrap_or(look.viewer) == owner
            {
                if look.viewer == viewer { look.issued_revision = issued_revision; }
                else { look.other_viewers.insert(viewer, issued_revision); }
                continue;
            }
            self.library_knowledge.insert(
                reference.id,
                LibraryKnowledge {
                    viewer,
                    owner: (viewer != owner).then_some(owner),
                    incarnation: reference.incarnation,
                    issued_revision,
                    other_viewers: BTreeMap::new(),
                },
            );
        }
        Ok(())
    }

    pub(crate) fn library_known_to(&self, viewer: SeatId, reference: ObjectRef) -> bool {
        self.library_knowledge
            .get(&reference.id)
            .is_some_and(|look| {
                let owner = look.owner.unwrap_or(look.viewer);
                (look.viewer == viewer || look.other_viewers.contains_key(&viewer))
                    && look.incarnation == reference.incarnation
                    && self.library_candidate(owner, reference).is_ok()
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
                    owner: None,
                    incarnation,
                    issued_revision,
                    other_viewers: BTreeMap::new(),
                },
            );
        }
    }

    /// The controller saw which cards remained, but not the randomized order.
    pub(crate) fn forget_random_bottom(&mut self, cards: &[ObjectRef]) {
        if cards.len() > 1 {
            for card in cards {
                self.library_knowledge.remove(&card.id);
            }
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
                || look.other_viewers.iter().any(|(&viewer, &issued)| viewer == look.viewer
                    || issued > self.revision() || !self.library_known_to(viewer, reference))
            {
                return Err(StateError::InvalidSnapshot(
                    "private library look has no exact current authorized occurrence",
                ));
            }
        }
        Ok(())
    }

    /// Record private knowledge of the exact `inspected` occurrences currently in
    /// `owner`'s hand for `viewer`.
    pub(crate) fn record_hand_knowledge(
        &mut self,
        viewer: SeatId,
        owner: SeatId,
        inspected: &[ObjectRef],
    ) -> Result<(), StateError> {
        self.require_live_seat(viewer, "hand knowledge viewer is out of the game")?;
        self.require_live_seat(owner, "hand owner is out of the game")?;
        for &reference in inspected {
            let card = self.object(reference)?;
            if card.owner != owner
                || card.zone != Zone::Hand
                || !self.objects_in(owner, Zone::Hand).contains(&reference.id)
            {
                return Err(StateError::InvalidMutation(
                    "hand knowledge candidate is outside the specified hand",
                ));
            }
        }
        let issued_revision = self.revision();
        for &reference in inspected {
            self.hand_knowledge.insert(
                reference.id,
                HandKnowledge {
                    viewer,
                    owner,
                    incarnation: reference.incarnation,
                    issued_revision,
                },
            );
        }
        Ok(())
    }

    /// Clear all private hand snapshots recorded for `viewer`.
    pub(crate) fn clear_hand_knowledge_for_viewer(&mut self, viewer: SeatId) {
        self.hand_knowledge.retain(|_, entry| entry.viewer != viewer);
    }

    /// Clear all private hand snapshots referencing cards owned by `owner`.
    pub(crate) fn clear_hand_knowledge_for_owner(&mut self, owner: SeatId) {
        self.hand_knowledge.retain(|_, entry| entry.owner != owner);
    }

    /// Remove any private hand snapshot for a specific object (e.g. on zone departure).
    pub(crate) fn remove_hand_knowledge(&mut self, object: ObjectId) {
        self.hand_knowledge.remove(&object);
    }

    /// Return whether `viewer` currently holds private knowledge of the exact
    /// hand occurrence `reference`.
    pub(crate) fn hand_known_to(&self, viewer: SeatId, reference: ObjectRef) -> bool {
        self.hand_knowledge.get(&reference.id).is_some_and(|entry| {
            entry.viewer == viewer
                && entry.incarnation == reference.incarnation
                && self.object(reference).is_ok_and(|card| {
                    card.owner == entry.owner
                        && card.zone == Zone::Hand
                        && self
                            .objects_in(entry.owner, Zone::Hand)
                            .contains(&reference.id)
                })
        })
    }

    /// Query the exact live hand occurrences in `owner`'s hand privately known
    /// to `viewer`. Rejects any `caller` other than `viewer` or `owner` with
    /// `ErrorCode::ForeignPilot`.
    pub(crate) fn query_hand_knowledge(
        &self,
        caller: SeatId,
        viewer: SeatId,
        owner: SeatId,
    ) -> Result<Vec<ObjectRef>, crate::game::wire::Error> {
        if caller != viewer && caller != owner {
            return Err(crate::game::wire::Error::new(
                crate::game::wire::ErrorCode::ForeignPilot,
                "private hand knowledge belongs to another pilot",
            ));
        }
        Ok(self
            .hand_knowledge
            .iter()
            .filter_map(|(&id, entry)| {
                if entry.viewer != viewer || entry.owner != owner {
                    return None;
                }
                let reference = ObjectRef {
                    id,
                    incarnation: entry.incarnation,
                };
                self.hand_known_to(viewer, reference).then_some(reference)
            })
            .collect())
    }

    pub(super) fn validate_hand_knowledge(&self) -> Result<(), StateError> {
        for (&id, entry) in &self.hand_knowledge {
            let reference = ObjectRef {
                id,
                incarnation: entry.incarnation,
            };
            if entry.issued_revision > self.revision()
                || !self.hand_known_to(entry.viewer, reference)
            {
                return Err(StateError::InvalidSnapshot(
                    "private hand look has no exact current authorized occurrence",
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

    /// Install a private look for surveil (CR 701.42) over the exact current requested prefix.
    pub(crate) fn begin_surveil_knowledge(
        &mut self,
        owner: SeatId,
        requested: usize,
        inspected: &[ObjectRef],
    ) -> Result<(), StateError> {
        self.begin_scry_knowledge(owner, requested, inspected)
    }

    /// Complete surveil (CR 701.42) over the exact original top prefix.
    /// `keep_top` is ordered top-to-bottom (first drawn to last drawn).
    /// `to_graveyard` is moved to `owner`'s graveyard in slice order (last element on top of graveyard).
    /// Returns the new graveyard occurrences in the order they were placed.
    pub(crate) fn surveil_top(
        &mut self,
        owner: SeatId,
        requested: usize,
        original_top: &[ObjectRef],
        keep_top: &[ObjectRef],
        to_graveyard: &[ObjectRef],
    ) -> Result<Vec<ObjectRef>, StateError> {
        if self.scry_candidates(owner, requested)? != original_top {
            return Err(StateError::InvalidMutation(
                "surveil prefix no longer matches the requested library window",
            ));
        }
        let original = original_top.iter().copied().collect::<BTreeSet<_>>();
        let submitted = keep_top
            .iter()
            .chain(to_graveyard)
            .copied()
            .collect::<BTreeSet<_>>();
        if original.len() != original_top.len()
            || submitted.len() != keep_top.len() + to_graveyard.len()
            || submitted != original
        {
            return Err(StateError::InvalidMutation(
                "surveil orders must partition the original prefix",
            ));
        }
        if original.is_empty() {
            return Ok(Vec::new());
        }
        for reference in to_graveyard {
            let card = self.library_candidate(owner, *reference)?;
            if card.kind.is_synthetic() && card.has_left_battlefield {
                return Err(StateError::InvalidMutation(
                    "surveil graveyard card is not a movable library card",
                ));
            }
            card.incarnation
                .checked_add(1)
                .ok_or(StateError::Limit("object incarnation"))?;
        }
        let moved_ids = to_graveyard
            .iter()
            .map(|reference| reference.id)
            .collect::<BTreeSet<_>>();
        let library = self.objects_in(owner, Zone::Library);
        let post_removal = library
            .iter()
            .copied()
            .filter(|id| !moved_ids.contains(id))
            .collect::<Vec<_>>();
        let post_positions = post_removal
            .iter()
            .enumerate()
            .map(|(index, &id)| (id, index))
            .collect::<BTreeMap<_, _>>();
        let kept_len = keep_top.len();
        let half = post_removal.len() - kept_len;
        let mut remaining_library = Vec::with_capacity(post_removal.len());
        remaining_library.extend_from_slice(&post_removal[..half]);
        remaining_library.extend(keep_top.iter().rev().map(|reference| reference.id));
        let obscured = self
            .library_top_disclosures
            .get(&owner)
            .map(|disclosure| disclosure.occurrence.id)
            .filter(|id| !moved_ids.contains(id) && remaining_library.last() != Some(id));
        let mut renewals = Vec::new();
        for (index, id) in remaining_library.iter().copied().enumerate() {
            let card = self.card(id).ok_or(StateError::UnknownObject(id))?;
            if Some(id) == obscured
                || (post_positions[&id] != index
                    && original.contains(&card.reference())
                    && !card.revealed_to.is_empty())
            {
                card.incarnation
                    .checked_add(1)
                    .ok_or(StateError::Limit("object incarnation"))?;
                renewals.push(id);
            }
        }
        self.check_zone_timestamps(to_graveyard.len() + renewals.len())?;

        let mut moved = Vec::with_capacity(to_graveyard.len());
        for &reference in to_graveyard {
            moved.push(self.move_object(reference, Zone::Graveyard, None)?);
        }
        self.player_mut(owner)?
            .zones
            .insert(Zone::Library, remaining_library);
        for id in renewals {
            self.renew_revealed_library_occurrence(id);
        }
        for reference in keep_top {
            let outsiders_remember = self
                .card(reference.id)
                .expect("surveilled library object")
                .known_to
                .iter()
                .any(|&seat| seat != owner);
            if outsiders_remember {
                self.cards
                    .get_mut(&reference.id)
                    .expect("surveilled library object")
                    .known_to
                    .retain(|&seat| seat == owner);
            }
        }
        Ok(moved)
    }

    /// Mill up to `count` cards from the top of `owner`'s library (CR 701.13),
    /// moving them to `owner`'s graveyard in draw order (last milled ends on top).
    /// Returns the new graveyard occurrences in milled order.
    pub(crate) fn mill_top(
        &mut self,
        owner: SeatId,
        count: usize,
    ) -> Result<Vec<ObjectRef>, StateError> {
        let targets = self.scry_candidates(owner, count)?;
        if targets.is_empty() {
            return Ok(Vec::new());
        }
        for &reference in &targets {
            let card = self.library_candidate(owner, reference)?;
            if card.kind.is_synthetic() && card.has_left_battlefield {
                return Err(StateError::InvalidMutation(
                    "departed token cannot be milled",
                ));
            }
            card.incarnation
                .checked_add(1)
                .ok_or(StateError::Limit("object incarnation"))?;
        }
        self.check_zone_timestamps(targets.len())?;
        let mut milled = Vec::with_capacity(targets.len());
        for reference in targets {
            milled.push(self.move_object(reference, Zone::Graveyard, None)?);
        }
        Ok(milled)
    }

    /// Peek and classify the top card of `owner`'s library for explore (CR 701.40)
    /// without mutating zone state, disclosures, incarnation, or RNG.
    pub(crate) fn explore_top(
        &self,
        owner: SeatId,
        catalog: &Catalog,
    ) -> Result<ExplorePeek, StateError> {
        self.require_live_seat(owner, "library owner is out of the game")?;
        let Some(reference) = self.top_of_library(owner) else {
            return Ok(ExplorePeek {
                owner,
                card: None,
                is_land: false,
            });
        };
        let card = self.library_candidate(owner, reference)?;
        let definition = catalog.card(&card.definition).ok_or(StateError::InvalidSnapshot(
            "explored library card lacks its catalog definition",
        ))?;
        Ok(ExplorePeek {
            owner,
            card: Some(reference),
            is_land: definition.has_type(CardType::Land),
        })
    }

    /// Validate a library search selection and emit a receipt recording whether
    /// CR 701.19b fail-to-find occurred. Unrestricted searches (`filtered == false`)
    /// must select `max_matches.min(issued.len())` cards.
    pub(crate) fn validate_filtered_library_search(
        &self,
        owner: SeatId,
        issued: &[ObjectRef],
        selected: &[ObjectRef],
        max_matches: usize,
        filtered: bool,
    ) -> Result<LibrarySearchReceipt, StateError> {
        self.validate_library_selection(owner, issued, selected)?;
        if selected.len() > max_matches {
            return Err(StateError::InvalidMutation(
                "library search selection exceeds maximum allowed count",
            ));
        }
        let required_if_unfiltered = max_matches.min(issued.len());
        if !filtered && selected.len() < required_if_unfiltered {
            return Err(StateError::InvalidMutation(
                "unrestricted library search cannot fail to find",
            ));
        }
        Ok(LibrarySearchReceipt {
            owner,
            issued_domain: issued.to_vec(),
            selected: selected.to_vec(),
            failed_to_find: filtered && selected.len() < required_if_unfiltered,
            filtered,
            max_matches,
        })
    }

    /// Construct a validated CR 701.19b fail-to-find receipt for a filtered search.
    pub(crate) fn fail_to_find_receipt(
        &self,
        owner: SeatId,
        issued: &[ObjectRef],
        max_matches: usize,
    ) -> Result<LibrarySearchReceipt, StateError> {
        self.validate_filtered_library_search(owner, issued, &[], max_matches, true)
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

    #[test]
    fn cross_seat_library_knowledge_is_private_to_viewer_and_clears_on_shuffle_or_move() {
        let mut state = super::super::tests::match_state(109, 3);
        let viewer = SeatId(0);
        let owner = SeatId(1);
        let bystander = SeatId(2);
        let bottom = library_card(&mut state, owner);
        let top = library_card(&mut state, owner);
        let looked = state.scry_candidates(owner, 1).unwrap();
        assert_eq!(looked, vec![top]);
        state.record_library_knowledge(viewer, owner, &looked).unwrap();
        assert!(state.library_known_to(viewer, top));
        assert!(!state.library_known_to(owner, top));
        assert!(!state.library_known_to(bystander, top));
        let bytes = serde_json::to_vec(&state).unwrap();
        let mut restored: State = serde_json::from_slice(&bytes).unwrap();
        restored.validate_library_knowledge().unwrap();
        assert!(restored.library_known_to(viewer, top));
        assert!(!restored.library_known_to(owner, top));
        assert!(!restored.library_known_to(bystander, top));

        restored.begin_scry_knowledge(owner, 1, &looked).unwrap();
        let bytes = serde_json::to_vec(&restored).unwrap();
        let mut both: State = serde_json::from_slice(&bytes).unwrap();
        both.validate_library_knowledge().unwrap();
        assert!(both.library_known_to(owner, top));
        assert!(both.library_known_to(viewer, top));
        assert!(!both.library_known_to(bystander, top));
        for seat in [owner, viewer, bystander] {
            assert!(!both.library_known_to(seat, bottom));
        }

        let mut shuffled = both.clone();
        shuffled.shuffle_library(owner).unwrap();
        let shuffled_card = shuffled.card(top.id).unwrap().reference();
        assert_eq!(shuffled.object(shuffled_card).unwrap().zone, Zone::Library);
        let moved = both.move_object(top, Zone::Graveyard, None).unwrap();
        assert_ne!(moved, top);
        for seat in [owner, viewer, bystander] {
            assert!(!shuffled.library_known_to(seat, shuffled_card));
            assert!(!both.library_known_to(seat, top));
            assert!(!both.library_known_to(seat, moved));
        }
        shuffled.validate_library_knowledge().unwrap();
        both.validate_library_knowledge().unwrap();
    }
}
