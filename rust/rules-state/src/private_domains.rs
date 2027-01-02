//! Exact private domains and checked post-movement library partition.

use crate::ext_prelude::*;
pub use np_game_state::private_domains::{PrivateZoneScope, PrivateDomain, PreparedLibraryParcel};

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

use super::{ObjectRef, SeatId, State, StateError, Zone};

pub trait StatePrivateDomainsExt: Sized {
    fn hand_objects(&self, owner: SeatId) -> Result<Vec<ObjectRef>, StateError>;
    fn inspect_private_domain(&self, actor: SeatId, owner: SeatId, scope: PrivateZoneScope) -> Result<PrivateDomain, StateError>;
    fn inspect_cross_seat_library_top(&self, actor: SeatId, owner: SeatId, requested: usize) -> Result<PrivateDomain, StateError>;
    fn validate_cross_seat_library_selection(&self, domain: &PrivateDomain, selected: &[ObjectRef]) -> Result<(), StateError>;
    fn validate_private_selection(&self, domain: &PrivateDomain, selected: &[ObjectRef]) -> Result<(), StateError>;
    fn prepare_library_parcel(&self, domain: &PrivateDomain, removals: &[ObjectRef], keep_top: &[ObjectRef], put_bottom: &[ObjectRef]) -> Result<PreparedLibraryParcel, StateError>;
    fn finish_library_parcel(&mut self, parcel: PreparedLibraryParcel, actual_arrivals: &[ObjectRef]) -> Result<(), StateError>;
}

impl StatePrivateDomainsExt for State {
    fn hand_objects(&self, owner: SeatId) -> Result<Vec<ObjectRef>, StateError> {
        self.require_live_seat(owner, "private hand owner is out of the game")?;
        self.objects_in(owner, Zone::Hand)
            .iter()
            .map(|&id| {
                self.require_owned_zone_card(
                    id,
                    owner,
                    Zone::Hand,
                    "private hand membership is invalid",
                )
                .map(super::Card::reference)
            })
            .collect()
    }
    fn inspect_private_domain(&self, actor: SeatId, owner: SeatId, scope: PrivateZoneScope) -> Result<PrivateDomain, StateError> {
        if actor != owner {
            return Err(StateError::Unsupported("private inspection of another seat needs a proved permission"));
        }
        let subjects = match scope {
            PrivateZoneScope::Hand => self.hand_objects(owner)?,
            PrivateZoneScope::Library => self.library_objects(owner)?,
            PrivateZoneScope::LibraryTop { requested } => self.scry_candidates(owner, requested)?,
        };
        Ok(PrivateDomain {
            actor,
            owner,
            scope,
            subjects,
        })
    }
    fn inspect_cross_seat_library_top(&self, actor: SeatId, owner: SeatId, requested: usize) -> Result<PrivateDomain, StateError> {
        self.require_live_seat(actor, "library viewer is out of the game")?;
        let subjects = self.scry_candidates(owner, requested)?;
        Ok(PrivateDomain {
            actor,
            owner,
            scope: PrivateZoneScope::LibraryTop { requested },
            subjects,
        })
    }
    fn validate_cross_seat_library_selection(&self, domain: &PrivateDomain, selected: &[ObjectRef]) -> Result<(), StateError> {
        let PrivateZoneScope::LibraryTop { requested } = domain.scope else {
            return Err(StateError::InvalidMutation("cross-seat library selection requires a LibraryTop scope"));
        };
        if self.inspect_cross_seat_library_top(domain.actor, domain.owner, requested)? != *domain {
            return Err(StateError::InvalidMutation("cross-seat library selection domain has changed"));
        }
        let allowed = domain.subjects.iter().copied().collect::<BTreeSet<_>>();
        let requested_set = selected.iter().copied().collect::<BTreeSet<_>>();
        if requested_set.len() != selected.len() || !requested_set.is_subset(&allowed) {
            return Err(StateError::InvalidMutation("selection repeats or leaves its authorized library-top domain"));
        }
        Ok(())
    }
    fn validate_private_selection(&self, domain: &PrivateDomain, selected: &[ObjectRef]) -> Result<(), StateError> {
        if self.inspect_private_domain(domain.actor, domain.owner, domain.scope)? != *domain {
            return Err(StateError::InvalidMutation("private selection domain has changed"));
        }
        let allowed = domain.subjects.iter().copied().collect::<BTreeSet<_>>();
        let requested = selected.iter().copied().collect::<BTreeSet<_>>();
        if requested.len() != selected.len() || !requested.is_subset(&allowed) {
            return Err(StateError::InvalidMutation("selection repeats or leaves its authorized private domain"));
        }
        Ok(())
    }
    fn prepare_library_parcel(
        &self,
        domain: &PrivateDomain,
        removals: &[ObjectRef],
        keep_top: &[ObjectRef],
        put_bottom: &[ObjectRef],
    ) -> Result<PreparedLibraryParcel, StateError> {
        if !matches!(domain.scope, PrivateZoneScope::LibraryTop { .. }) {
            return Err(StateError::InvalidMutation("a top parcel requires a sealed exact library prefix"));
        }
        let selected = removals
            .iter()
            .chain(keep_top)
            .chain(put_bottom)
            .copied()
            .collect::<Vec<_>>();
        self.validate_private_selection(domain, &selected)?;
        if selected.len() != domain.subjects.len() {
            return Err(StateError::InvalidMutation("the parcel does not account for every inspected occurrence"));
        }
        Ok(PreparedLibraryParcel {
            owner: domain.owner,
            inspected: domain.subjects.clone(),
            removals: removals.to_vec(),
            keep_top: keep_top.to_vec(),
            put_bottom: put_bottom.to_vec(),
        })
    }
    fn finish_library_parcel(&mut self, parcel: PreparedLibraryParcel, actual_arrivals: &[ObjectRef]) -> Result<(), StateError> {
        self.require_live_seat(parcel.owner, "library parcel owner is out of the game")?;
        if parcel.removals.len() != actual_arrivals.len() {
            return Err(StateError::InvalidMutation("library parcel has missing actual departures"));
        }
        let mut seen_arrivals = BTreeSet::new();
        for (&before, &arrival) in parcel.removals.iter().zip(actual_arrivals) {
            if !seen_arrivals.insert(arrival) {
                return Err(StateError::InvalidMutation("library parcel repeats an actual departure"));
            }
            let card = self.object(arrival)?;
            if before.id != arrival.id
                || before.incarnation.checked_add(1) != Some(arrival.incarnation)
                || card.owner != parcel.owner
                || matches!(card.zone, Zone::Library | Zone::Outside)
            {
                return Err(StateError::InvalidMutation("library parcel has a foreign or uncommitted departure"));
            }
        }
        let departed = parcel.removals.into_iter().collect::<BTreeSet<_>>();
        let remaining = parcel
            .inspected
            .into_iter()
            .filter(|reference| !departed.contains(reference))
            .collect::<Vec<_>>();
        self.finish_scry(
            parcel.owner,
            remaining.len(),
            &remaining,
            &parcel.keep_top,
            &parcel.put_bottom,
        )?;
        self.remember_chosen_library_remainder(parcel.owner, &parcel.keep_top);
        self.remember_chosen_library_remainder(parcel.owner, &parcel.put_bottom);
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{FixtureCard, ObjectKind};

    fn place(state: &mut State, owner: SeatId, zone: Zone) -> ObjectRef {
        state
            .insert_card(
                FixtureCard {
                    definition: "fixture-definition".into(),
                    owner,
                    controller: owner,
                    zone,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap()
    }

    #[test]
    fn private_domains_refuse_foreign_or_stale_occurrences_before_movement() {
        let mut state = super::super::tests::match_state(29, 2);
        let a = SeatId(0);
        let b = SeatId(1);
        let own = place(&mut state, a, Zone::Hand);
        let other = place(&mut state, b, Zone::Hand);
        let domain = state
            .inspect_private_domain(a, a, PrivateZoneScope::Hand)
            .unwrap();
        assert_eq!(domain.subjects(), &[own]);
        assert!(
            state
                .inspect_private_domain(b, a, PrivateZoneScope::Hand)
                .is_err()
        );
        assert!(state.validate_private_selection(&domain, &[other]).is_err());
        assert!(
            state
                .validate_private_selection(&domain, &[own, own])
                .is_err()
        );
        state.move_object(&crate::host::StubHost, own, Zone::Graveyard, None).unwrap();
        assert!(state.validate_private_selection(&domain, &[]).is_err());
    }

    #[test]
    fn parcel_finalizes_only_authenticated_removal_and_the_remaining_order() {
        let mut state = super::super::tests::match_state(31, 2);
        let a = SeatId(0);
        let untouched = place(&mut state, a, Zone::Library);
        let bottom = place(&mut state, a, Zone::Library);
        let picked = place(&mut state, a, Zone::Library);
        let domain = state
            .inspect_private_domain(a, a, PrivateZoneScope::LibraryTop { requested: 2 })
            .unwrap();
        let missing = state
            .prepare_library_parcel(&domain, &[picked], &[], &[bottom])
            .unwrap();
        assert!(state.finish_library_parcel(missing, &[picked]).is_err());
        assert_eq!(state.top_of_library(a), Some(picked));
        let prepared = state
            .prepare_library_parcel(&domain, &[picked], &[], &[bottom])
            .unwrap();
        let arrived = state.move_object(&crate::host::StubHost, picked, Zone::Hand, None).unwrap();
        state.finish_library_parcel(prepared, &[arrived]).unwrap();
        assert_eq!(state.library_objects(a).unwrap(), [untouched, bottom]);
        assert_eq!(state.hand_objects(a).unwrap(), [arrived]);
        assert!(state.library_known_to(a, bottom));
        assert!(!state.library_known_to(SeatId(1), bottom));
        assert!(!state.library_known_to(a, untouched));
    }

    #[test]
    fn parcel_rejects_wrong_scope_incomplete_partition_and_outside_arrival() {
        let mut state = super::super::tests::match_state(37, 2);
        let a = SeatId(0);
        let _hand_card = place(&mut state, a, Zone::Hand);
        let hand_domain = state
            .inspect_private_domain(a, a, PrivateZoneScope::Hand)
            .unwrap();
        let json = serde_json::to_string(&hand_domain).unwrap();
        let round: PrivateDomain = serde_json::from_str(&json).unwrap();
        assert_eq!(round, hand_domain);
        assert!(state.prepare_library_parcel(&hand_domain, &[], &[], &[]).is_err());

        let bottom = place(&mut state, a, Zone::Library);
        let top = place(&mut state, a, Zone::Library);
        let top_domain = state
            .inspect_private_domain(a, a, PrivateZoneScope::LibraryTop { requested: 2 })
            .unwrap();
        assert!(state.prepare_library_parcel(&top_domain, &[top], &[], &[]).is_err());
        assert!(
            state
                .prepare_library_parcel(&top_domain, &[top], &[top], &[bottom])
                .is_err()
        );

        let prepared = state
            .prepare_library_parcel(&top_domain, &[top], &[], &[bottom])
            .unwrap();
        let outside = state.move_object(&crate::host::StubHost, top, Zone::Outside, None).unwrap();
        assert!(state.finish_library_parcel(prepared, &[outside]).is_err());
    }

    #[test]
    fn cross_seat_library_top_preserves_private_domain_restriction_and_empty_library() {
        let mut state = super::super::tests::match_state(31, 2);
        let a = SeatId(0);
        let b = SeatId(1);
        assert!(
            state
                .inspect_private_domain(a, b, PrivateZoneScope::LibraryTop { requested: 1 })
                .is_err()
        );
        let empty = state.inspect_cross_seat_library_top(a, b, 2).unwrap();
        assert!(empty.subjects().is_empty());
        let bottom = place(&mut state, b, Zone::Library);
        let top = place(&mut state, b, Zone::Library);
        let domain = state.inspect_cross_seat_library_top(a, b, 2).unwrap();
        assert_eq!(domain.actor(), a);
        assert_eq!(domain.owner(), b);
        assert_eq!(domain.subjects(), &[top, bottom]);
        assert!(state.validate_cross_seat_library_selection(&domain, &[top]).is_ok());
        assert!(state.validate_cross_seat_library_selection(&domain, &[top, top]).is_err());
    }
}
