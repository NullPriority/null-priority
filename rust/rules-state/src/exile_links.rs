//! Exact committed exile membership for linked effect instances.

use crate::ext_prelude::*;
pub use np_game_state::exile_links::{ExileLink};

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::{Catalog, ObjectKind, ObjectRef, SeatId, State, StateError, Zone};
use crate::host::{departure, event_at};
use np_rules_state_data::events::{Event, EventId, EventKind, TriggerContext, ZoneArrival};

pub use np_game_types::object::{ChampionPairKey, ExileLinkLifetime};

pub trait StateExileLinksPureExt: Sized {
    fn all_exile_links(&self) -> &[ExileLink];
    fn exile_link_for_subject(&self, subject: ObjectRef) -> Option<&ExileLink>;
    fn is_exile_link_subject(&self, subject: ObjectRef) -> bool;
    fn has_any_exile_links_for_source(&self, source: ObjectRef) -> bool;
    fn exile_links_for_source(&self, source: ObjectRef, lifetime: ExileLinkLifetime) -> impl Iterator<Item = &ExileLink>;
    fn has_exile_links_for_source(&self, source: ObjectRef, lifetime: ExileLinkLifetime) -> bool;
    fn public_encoded_host(&self, subject: ObjectRef) -> Option<ObjectRef>;
    fn encoded_cipher_at_damage(&self, damage: EventId) -> Vec<(ExileLink, SeatId)>;
    fn encoded_cipher_copy_source(&self, link: ExileLink, damage: EventId, actor: SeatId) -> Option<ObjectRef>;
    fn departed_return_on_departure_sources(&self) -> Vec<ObjectRef>;
    fn exile_link_subjects_for_source(&self, source: ObjectRef, lifetime: ExileLinkLifetime) -> Vec<ObjectRef>;
    fn linked_exile_return_targets(&self, source: ObjectRef, lifetime: ExileLinkLifetime) -> Vec<(ObjectRef, SeatId)>;
    fn return_linked_exiled_links(&self, source: ObjectRef, lifetime: ExileLinkLifetime) -> Result<Vec<(ExileLink, SeatId)>, StateError>;
    fn linked_exile_return_targets_checked(&self, source: ObjectRef, lifetime: ExileLinkLifetime) -> Result<Vec<(ObjectRef, SeatId)>, StateError>;
    fn drain_linked_exiled_for_return(&mut self, source: ObjectRef, lifetime: ExileLinkLifetime) -> Result<Vec<(ExileLink, SeatId)>, StateError>;
    fn drain_exile_link_for_subject(&mut self, subject: ObjectRef) -> Option<ExileLink>;
    fn drain_exile_links_matching(&mut self, source: ObjectRef, lifetime: Option<ExileLinkLifetime>, subjects: &[ObjectRef]) -> Result<Vec<ExileLink>, StateError>;
    fn verify_exile_link_occurrence(&self, source: ObjectRef, subject: ObjectRef, lifetime: ExileLinkLifetime, arrival_event: EventId) -> Result<ExileLink, StateError>;
    fn drain_exile_links_for_source(&mut self, source: ObjectRef, lifetime: ExileLinkLifetime) -> Vec<ExileLink>;
    fn drain_all_exile_links_for_source(&mut self, source: ObjectRef) -> Vec<ExileLink>;
    fn validate_distinct_opponent_battlefield_targets(&self, actor: SeatId, targets: &[ObjectRef]) -> Result<(), StateError>;
    fn bind_card_exile_links(&mut self, source: ObjectRef, lifetime: ExileLinkLifetime, arrivals: &[ZoneArrival]) -> Result<(), StateError>;
    fn bind_encoded_cipher(&mut self, creature: ObjectRef, actor: SeatId, choice: EventId, arrival: &ZoneArrival) -> Result<(), StateError>;
    fn bind_exile_links(&mut self, source: ObjectRef, lifetime: ExileLinkLifetime, arrivals: &[ZoneArrival]) -> Result<(), StateError>;
    fn bind_verified_exile_links(&mut self, source: ObjectRef, lifetime: ExileLinkLifetime, arrivals: &[ZoneArrival]) -> Result<(), StateError>;
    fn bind_exile_links_checked(&mut self, source: ObjectRef, lifetime: ExileLinkLifetime, arrivals: &[ZoneArrival], source_departed_in_batch: bool) -> Result<(), StateError>;
    fn forget_exile_link_subject(&mut self, subject: ObjectRef);
    fn champion_exile_receipt(&self, source: ObjectRef, pair: ChampionPairKey, arrival: &Event) -> bool;
    fn valid_cipher_custody(&self, link: ExileLink, choice: EventId) -> bool;
    fn valid_exile_link(&self, link: ExileLink) -> bool;
}

pub trait StateExileLinksExt: StateExileLinksPureExt {
    fn validate_exile_links(&self, host: &impl crate::host::StateHost, catalog: &Catalog) -> Result<(), StateError>;
}

impl StateExileLinksPureExt for State {
    fn all_exile_links(&self) -> &[ExileLink] {
        &self.exile_links
    }
    fn exile_link_for_subject(&self, subject: ObjectRef) -> Option<&ExileLink> {
        self.exile_links
            .iter()
            .find(|link| link.subject == subject)
    }
    fn is_exile_link_subject(&self, subject: ObjectRef) -> bool {
        self.exile_link_for_subject(subject).is_some()
    }
    fn has_any_exile_links_for_source(&self, source: ObjectRef) -> bool {
        self.exile_links.iter().any(|link| link.source == source)
    }
    fn exile_links_for_source(&self, source: ObjectRef, lifetime: ExileLinkLifetime) -> impl Iterator<Item = &ExileLink> {
        self.exile_links
            .iter()
            .filter(move |link| link.source == source && link.lifetime == lifetime
                && !matches!(lifetime, ExileLinkLifetime::Encoded { .. }))
    }
    fn has_exile_links_for_source(&self, source: ObjectRef, lifetime: ExileLinkLifetime) -> bool {
        self.exile_links_for_source(source, lifetime)
            .next()
            .is_some()
    }
    fn public_encoded_host(&self, subject: ObjectRef) -> Option<ObjectRef> {
        let link = *self.exile_link_for_subject(subject)?;
        if !matches!(link.lifetime, ExileLinkLifetime::Encoded { .. })
            || !self.valid_exile_link(link)
            || !self.object(link.source).is_ok_and(|card| card.zone == Zone::Battlefield)
        {
            return None;
        }
        Some(link.source)
    }
    fn encoded_cipher_at_damage(&self, damage: EventId) -> Vec<(ExileLink, SeatId)> {
        let Some(EventKind::Damage {
            source, target: np_rules_state_data::events::DamageTarget::Player(_), dealt: 1.., combat: true, ..
        }) = event_at(self, damage).map(|event| &event.kind) else {
            return Vec::new();
        };
        let Some(creature) = source.object else { return Vec::new() };
        self.exile_links.iter()
            .filter(|link| link.source == creature && link.arrival_event < damage
                && matches!(link.lifetime, ExileLinkLifetime::Encoded { .. })
                && self.valid_exile_link(**link))
            .map(|link| (*link, source.controller))
            .collect()
    }
    fn encoded_cipher_copy_source(&self, link: ExileLink, damage: EventId, actor: SeatId) -> Option<ObjectRef> {
        if !self.player(actor).is_ok_and(|player| player.in_game) {
            return None;
        }
        self.encoded_cipher_at_damage(damage).contains(&(link, actor))
            .then_some(link.subject)
    }
    fn departed_return_on_departure_sources(&self) -> Vec<ObjectRef> {
        let mut seen = BTreeSet::new();
        let mut departed = Vec::new();
        for link in &self.exile_links {
            if link.lifetime != ExileLinkLifetime::ReturnOnSourceDeparture
                || !seen.insert(link.source)
            {
                continue;
            }
            if self.require_battlefield_object(link.source).is_err() {
                departed.push(link.source);
            }
        }
        departed
    }
    fn exile_link_subjects_for_source(&self, source: ObjectRef, lifetime: ExileLinkLifetime) -> Vec<ObjectRef> {
        self.exile_links_for_source(source, lifetime)
            .map(|link| link.subject)
            .collect()
    }
    fn linked_exile_return_targets(&self, source: ObjectRef, lifetime: ExileLinkLifetime) -> Vec<(ObjectRef, SeatId)> {
        self.exile_links_for_source(source, lifetime)
            .filter_map(|link| {
                let card = self.object(link.subject).ok()?;
                (card.zone == Zone::Exile
                    && !card.face_down
                    && card.controller == card.owner
                    && self.player(card.owner).is_ok_and(|player| player.in_game))
                    .then_some((link.subject, card.owner))
            })
            .collect()
    }
    fn return_linked_exiled_links(&self, source: ObjectRef, lifetime: ExileLinkLifetime) -> Result<Vec<(ExileLink, SeatId)>, StateError> {
        if !self.recognized_incarnation(source) {
            return Err(StateError::InvalidMutation("linked exile query requires a recognized source occurrence"));
        }
        let mut seen_subjects = BTreeSet::new();
        let mut verified = Vec::new();
        for link in self.exile_links_for_source(source, lifetime) {
            if !seen_subjects.insert(link.subject) || !self.valid_exile_link(*link) {
                return Err(StateError::InvalidSnapshot("linked exile return failed occurrence-identity verification"));
            }
            let owner = self.object(link.subject)?.owner;
            verified.push((*link, owner));
        }
        Ok(verified)
    }
    fn linked_exile_return_targets_checked(&self, source: ObjectRef, lifetime: ExileLinkLifetime) -> Result<Vec<(ObjectRef, SeatId)>, StateError> {
        Ok(self
            .return_linked_exiled_links(source, lifetime)?
            .into_iter()
            .map(|(link, owner)| (link.subject, owner))
            .collect())
    }
    fn drain_linked_exiled_for_return(&mut self, source: ObjectRef, lifetime: ExileLinkLifetime) -> Result<Vec<(ExileLink, SeatId)>, StateError> {
        let verified = self.return_linked_exiled_links(source, lifetime)?;
        self.exile_links
            .retain(|link| !(link.source == source && link.lifetime == lifetime));
        Ok(verified)
    }
    fn drain_exile_link_for_subject(&mut self, subject: ObjectRef) -> Option<ExileLink> {
        let position = self
            .exile_links
            .iter()
            .position(|link| link.subject == subject)?;
        Some(self.exile_links.remove(position))
    }
    fn drain_exile_links_matching(&mut self, source: ObjectRef, lifetime: Option<ExileLinkLifetime>, subjects: &[ObjectRef]) -> Result<Vec<ExileLink>, StateError> {
        if !self.recognized_incarnation(source) {
            return Err(StateError::InvalidMutation("scoped exile drain requires a recognized source occurrence"));
        }
        let mut requested = BTreeSet::new();
        let mut drained = Vec::with_capacity(subjects.len());
        for &subject in subjects {
            if !requested.insert(subject) {
                return Err(StateError::InvalidMutation("scoped exile drain repeats a subject occurrence"));
            }
            let link = self
                .exile_links
                .iter()
                .copied()
                .find(|existing| {
                    existing.source == source
                        && !matches!(existing.lifetime, ExileLinkLifetime::Encoded { .. })
                        && existing.subject == subject
                        && lifetime.is_none_or(|expected| existing.lifetime == expected)
                })
                .ok_or(StateError::InvalidMutation(
                    "scoped exile drain subject is not linked to the requested source",
                ))?;
            if !self.valid_exile_link(link) {
                return Err(StateError::InvalidSnapshot("scoped exile drain failed occurrence-identity verification"));
            }
            drained.push(link);
        }
        self.exile_links.retain(|link| {
            !(link.source == source
                && lifetime.is_none_or(|expected| link.lifetime == expected)
                && requested.contains(&link.subject))
        });
        Ok(drained)
    }
    fn verify_exile_link_occurrence(&self, source: ObjectRef, subject: ObjectRef, lifetime: ExileLinkLifetime, arrival_event: EventId) -> Result<ExileLink, StateError> {
        let link = self
            .exile_links
            .iter()
            .copied()
            .find(|existing| {
                existing.source == source
                    && existing.subject == subject
                    && existing.lifetime == lifetime
                    && existing.arrival_event == arrival_event
            })
            .ok_or(StateError::InvalidMutation(
                "exact exile link occurrence is absent",
            ))?;
        if !self.valid_exile_link(link) {
            return Err(StateError::InvalidSnapshot("exile link occurrence failed identity verification"));
        }
        Ok(link)
    }
    fn drain_exile_links_for_source(&mut self, source: ObjectRef, lifetime: ExileLinkLifetime) -> Vec<ExileLink> {
        let mut drained = Vec::new();
        let mut remaining = Vec::with_capacity(self.exile_links.len());
        for link in self.exile_links.drain(..) {
            if link.source == source && link.lifetime == lifetime {
                drained.push(link);
            } else {
                remaining.push(link);
            }
        }
        self.exile_links = remaining;
        drained
    }
    fn drain_all_exile_links_for_source(&mut self, source: ObjectRef) -> Vec<ExileLink> {
        let mut drained = Vec::new();
        let mut remaining = Vec::with_capacity(self.exile_links.len());
        for link in self.exile_links.drain(..) {
            if link.source == source {
                drained.push(link);
            } else {
                remaining.push(link);
            }
        }
        self.exile_links = remaining;
        drained
    }
    fn validate_distinct_opponent_battlefield_targets(&self, actor: SeatId, targets: &[ObjectRef]) -> Result<(), StateError> {
        self.require_live_seat(actor, "opponent exile actor is out of the game")?;
        let mut seen_objects = BTreeSet::new();
        let mut seen_controllers = BTreeSet::new();
        for &target in targets {
            let card = self.require_present_permanent(
                target,
                "opponent exile target must be a present battlefield permanent controlled by an opponent",
            )?;
            self.require_live_seat(
                card.controller,
                "opponent exile target controller is out of the game",
            )?;
            if card.controller == actor {
                return Err(StateError::InvalidMutation("opponent exile target must be a battlefield permanent controlled by an opponent"));
            }
            if !seen_objects.insert(target) || !seen_controllers.insert(card.controller) {
                return Err(StateError::InvalidMutation("per-opponent exile targets must have distinct objects and controllers"));
            }
        }
        Ok(())
    }
    fn bind_card_exile_links(&mut self, source: ObjectRef, lifetime: ExileLinkLifetime, arrivals: &[ZoneArrival]) -> Result<(), StateError> {
        let card_arrivals: Vec<ZoneArrival> = arrivals
            .iter()
            .cloned()
            .filter(|arrival| {
                arrival.destination == Zone::Exile
                    && !self.object(arrival.object).is_ok_and(|card| {
                        matches!(card.kind, ObjectKind::Token | ObjectKind::Copy)
                    })
            })
            .collect();
        let source_departed_in_batch = arrivals.iter().any(|arrival| {
            arrival.previous == source
                && arrival.departure.origin == Zone::Battlefield
                && departure(self, source).is_some_and(|committed| {
                    committed.event == arrival.event && committed.arrival == arrival.object
                })
        });
        self.bind_exile_links_checked(source, lifetime, &card_arrivals, source_departed_in_batch)
    }
    fn bind_encoded_cipher(&mut self, creature: ObjectRef, actor: SeatId, choice: EventId, arrival: &ZoneArrival) -> Result<(), StateError> {
        if !self.object(creature).is_ok_and(|card| card.zone == Zone::Battlefield
            && !card.phased_out && card.controller == actor)
            || arrival.departure.controller != actor
        {
            return Err(StateError::InvalidMutation("Cipher encoding requires the exact chosen controlled creature"));
        }
        self.bind_verified_exile_links(
            creature,
            ExileLinkLifetime::Encoded { choice },
            std::slice::from_ref(arrival),
        )
    }
    fn bind_exile_links(&mut self, source: ObjectRef, lifetime: ExileLinkLifetime, arrivals: &[ZoneArrival]) -> Result<(), StateError> {
        if matches!(lifetime, ExileLinkLifetime::Encoded { .. }) {
            return Err(StateError::InvalidMutation("Only a committed encoding decision can bind a cipher member"));
        }
        self.bind_verified_exile_links(source, lifetime, arrivals)
    }
    fn bind_verified_exile_links(&mut self, source: ObjectRef, lifetime: ExileLinkLifetime, arrivals: &[ZoneArrival]) -> Result<(), StateError> {
        self.bind_exile_links_checked(source, lifetime, arrivals, false)
    }
    fn bind_exile_links_checked(&mut self, source: ObjectRef, lifetime: ExileLinkLifetime, arrivals: &[ZoneArrival], source_departed_in_batch: bool) -> Result<(), StateError> {
        if !self.recognized_incarnation(source)
            || (lifetime == ExileLinkLifetime::ReturnOnSourceDeparture
                && !source_departed_in_batch
                && self.require_battlefield_object(source).is_err())
        {
            return Err(StateError::InvalidMutation("linked exile requires its authorized source occurrence"));
        }
        let mut members = BTreeSet::new();
        let mut staged = Vec::new();
        for arrival in arrivals {
            if arrival.destination != Zone::Exile {
                continue;
            }
            let link = ExileLink {
                source,
                subject: arrival.object,
                arrival_event: arrival.event,
                lifetime,
            };
            if !members.insert(link.subject)
                || self
                    .exile_links
                    .iter()
                    .any(|existing| existing.subject == link.subject)
                || !self.valid_exile_link(link)
                || !departure(self, arrival.previous).is_some_and(|committed| {
                    committed.event == arrival.event
                        && committed.arrival == arrival.object
                        && committed.before == arrival.departure
                })
            {
                return Err(StateError::InvalidMutation("linked exile lacks a distinct exact committed arrival"));
            }
            staged.push(link);
        }
        self.exile_links.extend(staged);
        Ok(())
    }
    fn forget_exile_link_subject(&mut self, subject: ObjectRef) {
        self.exile_links.retain(|link| link.subject != subject);
    }
    fn champion_exile_receipt(&self, source: ObjectRef, pair: ChampionPairKey, arrival: &Event) -> bool {
        if !matches!(arrival.kind, EventKind::ZoneChanged {
            origin: Zone::Battlefield, from: Some(previous), ..
        } if previous != source) {
            return false;
        }
        let Some(discovery) = arrival.cause.and_then(|id| event_at(self, id)) else {
            return false;
        };
        let EventKind::TriggerDiscovered { occurrence } = &discovery.kind else {
            return false;
        };
        let suffix = format!(":trigger:front:n{}:champion:enter", pair.line());
        occurrence.source == Some(source)
            && occurrence.discovery == Some(discovery.id)
            && occurrence.ability.strip_suffix(&suffix)
                .and_then(|oracle_id| ChampionPairKey::new(oracle_id, pair.line())) == Some(pair)
            && matches!(occurrence.context, TriggerContext::SubscribedZone { subject, event }
                if subject == source && event == occurrence.cause)
            && matches!(event_at(self, occurrence.cause).map(|event| &event.kind),
                Some(EventKind::ZoneChanged { origin, to: Some(object), destination: Zone::Battlefield, .. })
                    if *origin != Zone::Battlefield && *object == source)
    }
    fn valid_cipher_custody(&self, link: ExileLink, choice: EventId) -> bool {
        use np_rules_state_data::scheduler::SchedulerEvent;
        let Some(arrival) = event_at(self, link.arrival_event) else { return false };
        let EventKind::ZoneChanged {
            from: Some(source), origin: Zone::Stack,
            to: Some(subject), destination: Zone::Exile, ..
        } = &arrival.kind else { return false };
        if arrival.cause != Some(choice) || *subject != link.subject {
            return false;
        }
        let Some(dep) = departure(self, *source) else { return false };
        let Some(EventKind::Scheduler(SchedulerEvent::EffectObjectsAccepted { actor, objects, .. })) =
            event_at(self, choice).map(|event| &event.kind) else { return false };
        objects.as_slice() == [link.source]
            && dep.event == arrival.id
            && dep.arrival == *subject
            && dep.before.object == *source
            && dep.before.origin == Zone::Stack
            && dep.before.physical.is_some()
            && dep.before.controller == *actor
            && self.card(subject.id).is_some_and(|card| card.kind == ObjectKind::Card
                && card.incarnation >= subject.incarnation
                && card.physical == dep.before.physical
                && card.definition == dep.before.definition)
    }
    fn valid_exile_link(&self, link: ExileLink) -> bool {
        link.subject != link.source
            && self.recognized_incarnation(link.source)
            && self.object(link.subject).is_ok_and(|card| {
                card.zone == Zone::Exile
                    && !card.face_down
                    && card.controller == card.owner
                    && self.player(card.owner).is_ok_and(|player| player.in_game)
            })
            && event_at(self, link.arrival_event).is_some_and(|event| {
                matches!(&event.kind, EventKind::ZoneChanged { to: Some(member), destination: Zone::Exile, .. }
                    if *member == link.subject)
                    && match link.lifetime {
                        ExileLinkLifetime::Champion { pair } => {
                            self.champion_exile_receipt(link.source, pair, event)
                        }
                        ExileLinkLifetime::Encoded { choice } => self.valid_cipher_custody(link, choice),
                        _ => true,
                    }
            })
    }
}

impl StateExileLinksExt for State {
    fn validate_exile_links(&self, host: &impl crate::host::StateHost, catalog: &Catalog) -> Result<(), StateError> {
        let mut members = BTreeSet::new();
        if !self.exile_links.is_empty()
            && (catalog.schema_version() < 6
                || self
                    .exile_links
                    .iter()
                    .any(|link| !members.insert(link.subject) || !self.valid_exile_link(*link)
                        || matches!(link.lifetime, ExileLinkLifetime::Encoded { .. })
                            && !host.valid_cipher_encoding(self, catalog, *link)))
        {
            return Err(StateError::InvalidSnapshot("invalid source-bound exile membership"));
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{FixtureCard, ObjectKind};

    fn fixture_card(state: &mut State, owner: SeatId, zone: Zone) -> ObjectRef {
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
    fn exile_links_track_source_departure_and_subject_cleanup() {
        let mut state = super::super::tests::match_state(401, 2);
        let alice = SeatId(0);
        let bob = SeatId(1);
        let source = fixture_card(&mut state, alice, Zone::Battlefield);
        let victim = fixture_card(&mut state, bob, Zone::Battlefield);
        let exiled = state.move_object(&crate::host::StubHost, victim, Zone::Exile, None).unwrap();

        let link = ExileLink {
            source,
            subject: exiled,
            arrival_event: EventId(1),
            lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
        };
        let json = serde_json::to_string(&link).unwrap();
        let round: ExileLink = serde_json::from_str(&json).unwrap();
        assert_eq!(round, link);

        state.exile_links.push(link);
        assert!(state.is_exile_link_subject(exiled));
        assert!(state.has_any_exile_links_for_source(source));
        assert!(state.has_exile_links_for_source(source, ExileLinkLifetime::ReturnOnSourceDeparture));
        assert!(!state.has_exile_links_for_source(source, ExileLinkLifetime::LinkedSourceEffect));
        assert_eq!(
            state.linked_exile_return_targets(source, ExileLinkLifetime::ReturnOnSourceDeparture),
            vec![(exiled, bob)]
        );
        assert_eq!(
            state.exile_link_subjects_for_source(source, ExileLinkLifetime::ReturnOnSourceDeparture),
            vec![exiled]
        );
        assert_eq!(state.exile_link_for_subject(exiled), Some(&link));

        // Moving the exiled card out of exile clears the subject link automatically.
        let returned = state
            .move_object(&crate::host::StubHost, exiled, Zone::Battlefield, Some(bob))
            .unwrap();
        assert!(!state.is_exile_link_subject(exiled));
        assert!(!state.is_exile_link_subject(returned));
        assert!(!state.has_any_exile_links_for_source(source));

        // Drain all links for source regardless of lifetime.
        let victim2 = fixture_card(&mut state, bob, Zone::Exile);
        let victim3 = fixture_card(&mut state, bob, Zone::Exile);
        state.exile_links.push(ExileLink {
            source,
            subject: victim2,
            arrival_event: EventId(2),
            lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
        });
        state.exile_links.push(ExileLink {
            source,
            subject: victim3,
            arrival_event: EventId(3),
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
        });
        let drained = state.drain_all_exile_links_for_source(source);
        assert_eq!(drained.len(), 2);
        assert!(state.all_exile_links().is_empty());
    }

    #[test]
    fn distinct_opponent_targets_reject_self_duplicates_and_shared_controllers() {
        let mut state = super::super::tests::match_state(402, 3);
        let alice = SeatId(0);
        let bob = SeatId(1);
        let carol = SeatId(2);
        let own = fixture_card(&mut state, alice, Zone::Battlefield);
        let bob_1 = fixture_card(&mut state, bob, Zone::Battlefield);
        let bob_2 = fixture_card(&mut state, bob, Zone::Battlefield);
        let carol_1 = fixture_card(&mut state, carol, Zone::Battlefield);

        assert!(
            state
                .validate_distinct_opponent_battlefield_targets(alice, &[bob_1, carol_1])
                .is_ok()
        );
        assert!(
            state
                .validate_distinct_opponent_battlefield_targets(alice, &[own])
                .is_err()
        );
        assert!(
            state
                .validate_distinct_opponent_battlefield_targets(alice, &[bob_1, bob_1])
                .is_err()
        );
        assert!(
            state
                .validate_distinct_opponent_battlefield_targets(alice, &[bob_1, bob_2])
                .is_err()
        );
    }

    #[test]
    #[ignore = "requires np-rules-native events::emit"]
    fn return_linked_exiled_and_scoped_drain_verify_exact_occurrences() {}

    #[test]
    fn departed_return_on_departure_sources_preserves_phased_out_permanents() {
        let mut state = super::super::tests::match_state(404, 2);
        let alice = SeatId(0);
        let bob = SeatId(1);
        let phased_source = fixture_card(&mut state, alice, Zone::Battlefield);
        let departed_source = fixture_card(&mut state, alice, Zone::Battlefield);
        let linked_effect_source = fixture_card(&mut state, alice, Zone::Battlefield);
        let victim_a = fixture_card(&mut state, bob, Zone::Exile);
        let victim_b = fixture_card(&mut state, bob, Zone::Exile);
        let victim_c = fixture_card(&mut state, bob, Zone::Exile);

        state.object_mut(phased_source).unwrap().phased_out = true;
        let _moved_source = state
            .move_object(&crate::host::StubHost, departed_source, Zone::Graveyard, None)
            .unwrap();
        let _moved_linked = state
            .move_object(&crate::host::StubHost, linked_effect_source, Zone::Graveyard, None)
            .unwrap();

        state.exile_links.push(ExileLink {
            source: phased_source,
            subject: victim_a,
            arrival_event: EventId(1),
            lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
        });
        state.exile_links.push(ExileLink {
            source: departed_source,
            subject: victim_b,
            arrival_event: EventId(2),
            lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
        });
        state.exile_links.push(ExileLink {
            source: linked_effect_source,
            subject: victim_c,
            arrival_event: EventId(3),
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
        });

        assert_eq!(
            state.departed_return_on_departure_sources(),
            vec![departed_source]
        );
    }

    #[test]
    fn bind_card_exile_links_skips_tokens_and_copies() {
        let mut state = super::super::tests::match_state(405, 2);
        let alice = SeatId(0);
        let bob = SeatId(1);
        let source = fixture_card(&mut state, alice, Zone::Battlefield);
        let card_victim = fixture_card(&mut state, bob, Zone::Battlefield);
        let token_victim = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-token".into(),
                    owner: bob,
                    controller: bob,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Token,
            )
            .unwrap();
        let copy_victim = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-copy".into(),
                    owner: bob,
                    controller: bob,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Copy,
            )
            .unwrap();

        let token_arrival = ZoneArrival {
            event: EventId(999),
            previous: token_victim,
            object: token_victim,
            destination: Zone::Exile,
            departure: np_rules_state_data::events::ZoneDeparture {
                object: token_victim,
                origin: Zone::Battlefield,
                definition: "fixture-token".into(),
                owner: bob,
                controller: bob,
                physical: None,
                commander: None,
                discard_actor: None,
            },
        };
        let copy_arrival = ZoneArrival {
            event: EventId(998),
            previous: copy_victim,
            object: copy_victim,
            destination: Zone::Exile,
            departure: np_rules_state_data::events::ZoneDeparture {
                object: copy_victim,
                origin: Zone::Battlefield,
                definition: "fixture-copy".into(),
                owner: bob,
                controller: bob,
                physical: None,
                commander: None,
                discard_actor: None,
            },
        };
        let _ = card_victim;

        // Tokens and copies are skipped before bind_exile_links validates committed events.
        state
            .bind_card_exile_links(
                source,
                ExileLinkLifetime::ReturnOnSourceDeparture,
                &[token_arrival, copy_arrival],
            )
            .unwrap();

        assert!(state.all_exile_links().is_empty());
    }
}
