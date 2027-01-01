//! Exact committed exile membership for linked effect instances.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::{Catalog, ObjectKind, ObjectRef, SeatId, State, StateError, Zone};
use crate::game::events::{self, EventId, EventKind, ZoneArrival};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ExileLinkLifetime {
    ReturnOnSourceDeparture,
    LinkedSourceEffect,
    Champion { pair: ChampionPairKey },
    Encoded { choice: EventId },
}

/// The printed card identity and source line of one pair of champion abilities.
/// Zone occurrence identity remains in the containing exile link.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ChampionPairKey {
    oracle: [u8; 16],
    line: u32,
}

impl ChampionPairKey {
    pub fn new(oracle_id: &str, line: u32) -> Option<Self> {
        let parts: Vec<_> = oracle_id.split('-').collect();
        if line == 0
            || parts.iter().map(|part| part.len()).ne([8, 4, 4, 4, 12])
            || !parts.iter().all(|part| part.bytes().all(|e| e.is_ascii_hexdigit()))
        {
            return None;
        }
        let uuid = u128::from_str_radix(&parts.concat(), 16).ok()?;
        Some(Self { oracle: uuid.to_be_bytes(), line })
    }

    pub fn line(self) -> u32 {
        self.line
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExileLink {
    pub source: ObjectRef,
    pub subject: ObjectRef,
    pub arrival_event: EventId,
    pub lifetime: ExileLinkLifetime,
}

impl State {
    pub(crate) fn all_exile_links(&self) -> &[ExileLink] {
        &self.exile_links
    }

    pub(crate) fn exile_link_for_subject(&self, subject: ObjectRef) -> Option<&ExileLink> {
        self.exile_links
            .iter()
            .find(|link| link.subject == subject)
    }

    pub(crate) fn is_exile_link_subject(&self, subject: ObjectRef) -> bool {
        self.exile_link_for_subject(subject).is_some()
    }

    pub(crate) fn has_any_exile_links_for_source(&self, source: ObjectRef) -> bool {
        self.exile_links.iter().any(|link| link.source == source)
    }

    pub(crate) fn exile_links_for_source(
        &self,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
    ) -> impl Iterator<Item = &ExileLink> {
        self.exile_links
            .iter()
            .filter(move |link| link.source == source && link.lifetime == lifetime
                && !matches!(lifetime, ExileLinkLifetime::Encoded { .. }))
    }

    pub(crate) fn has_exile_links_for_source(
        &self,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
    ) -> bool {
        self.exile_links_for_source(source, lifetime)
            .next()
            .is_some()
    }

    /// Visible association of a face-up exiled card and its current battlefield
    /// host. This is the Cipher rules relationship and confers no attachment.
    pub(crate) fn public_encoded_host(&self, subject: ObjectRef) -> Option<ObjectRef> {
        let link = *self.exile_link_for_subject(subject)?;
        if !matches!(link.lifetime, ExileLinkLifetime::Encoded { .. })
            || !self.valid_exile_link(link)
            || !self.object(link.source).is_ok_and(|card| card.zone == Zone::Battlefield)
        {
            return None;
        }
        Some(link.source)
    }

    /// Derive one independent trigger per encoding from committed combat damage.
    /// The triggered ability belongs to the creature's controller at damage,
    /// even if the creature changes controllers before the trigger resolves.
    pub(crate) fn encoded_cipher_at_damage(
        &self,
        damage: EventId,
    ) -> Vec<(ExileLink, SeatId)> {
        let Some(EventKind::Damage {
            source, target: events::DamageTarget::Player(_), dealt: 1.., combat: true, ..
        }) = events::event_at(self, damage).map(|event| &event.kind) else {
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

    /// Validate the retained member again at the eventual cast decision.
    /// The grant belongs to the damage controller even when its source left.
    pub(crate) fn encoded_cipher_copy_source(
        &self,
        link: ExileLink,
        damage: EventId,
        actor: SeatId,
    ) -> Option<ObjectRef> {
        if !self.player(actor).is_ok_and(|player| player.in_game) {
            return None;
        }
        self.encoded_cipher_at_damage(damage).contains(&(link, actor))
            .then_some(link.subject)
    }

    /// Return every unique source with `ReturnOnSourceDeparture` links that is
    /// no longer on the battlefield. Phased-out permanents remain on the
    /// battlefield per CR 702.26d and are not treated as departed.
    pub(crate) fn departed_return_on_departure_sources(&self) -> Vec<ObjectRef> {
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

    pub(crate) fn exile_link_subjects_for_source(
        &self,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
    ) -> Vec<ObjectRef> {
        self.exile_links_for_source(source, lifetime)
            .map(|link| link.subject)
            .collect()
    }

    /// Return `(subject, owner)` for every live face-up exiled object currently
    /// bound to `(source, lifetime)` whose owner is still in the game.
    pub(crate) fn linked_exile_return_targets(
        &self,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
    ) -> Vec<(ObjectRef, SeatId)> {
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

    /// Strict `ReturnLinkedExiled` query: verifies source occurrence identity,
    /// distinct subject occurrences, exact exile membership, face-up orientation,
    /// live owner, and committed `ZoneChanged` arrival event for every matching
    /// link before returning `(link, owner)` pairs.
    pub(crate) fn return_linked_exiled_links(
        &self,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
    ) -> Result<Vec<(ExileLink, SeatId)>, StateError> {
        if !self.recognized_incarnation(source) {
            return Err(StateError::InvalidMutation(
                "linked exile query requires a recognized source occurrence",
            ));
        }
        let mut seen_subjects = BTreeSet::new();
        let mut verified = Vec::new();
        for link in self.exile_links_for_source(source, lifetime) {
            if !seen_subjects.insert(link.subject) || !self.valid_exile_link(*link) {
                return Err(StateError::InvalidSnapshot(
                    "linked exile return failed occurrence-identity verification",
                ));
            }
            let owner = self.object(link.subject)?.owner;
            verified.push((*link, owner));
        }
        Ok(verified)
    }

    /// Checked convenience view for `ReturnLinkedExiled` returning verified
    /// `(subject, owner)` pairs for `(source, lifetime)`.
    pub(crate) fn linked_exile_return_targets_checked(
        &self,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
    ) -> Result<Vec<(ObjectRef, SeatId)>, StateError> {
        Ok(self
            .return_linked_exiled_links(source, lifetime)?
            .into_iter()
            .map(|(link, owner)| (link.subject, owner))
            .collect())
    }

    /// Atomically verify and drain every link bound to `(source, lifetime)` for
    /// `ReturnLinkedExiled`. Returns an error without mutating state if any
    /// matching link fails occurrence-identity verification.
    pub(crate) fn drain_linked_exiled_for_return(
        &mut self,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
    ) -> Result<Vec<(ExileLink, SeatId)>, StateError> {
        let verified = self.return_linked_exiled_links(source, lifetime)?;
        self.exile_links
            .retain(|link| !(link.source == source && link.lifetime == lifetime));
        Ok(verified)
    }

    /// Remove and return the exile link bound to the exact `subject` occurrence.
    pub(crate) fn drain_exile_link_for_subject(&mut self, subject: ObjectRef) -> Option<ExileLink> {
        let position = self
            .exile_links
            .iter()
            .position(|link| link.subject == subject)?;
        Some(self.exile_links.remove(position))
    }

    /// Atomically verify and drain only the exact requested `subjects` bound to
    /// `source` (and `lifetime` when provided). Fails closed without mutating
    /// state on duplicates, stale incarnations, missing links, or invalid proofs.
    pub(crate) fn drain_exile_links_matching(
        &mut self,
        source: ObjectRef,
        lifetime: Option<ExileLinkLifetime>,
        subjects: &[ObjectRef],
    ) -> Result<Vec<ExileLink>, StateError> {
        if !self.recognized_incarnation(source) {
            return Err(StateError::InvalidMutation(
                "scoped exile drain requires a recognized source occurrence",
            ));
        }
        let mut requested = BTreeSet::new();
        let mut drained = Vec::with_capacity(subjects.len());
        for &subject in subjects {
            if !requested.insert(subject) {
                return Err(StateError::InvalidMutation(
                    "scoped exile drain repeats a subject occurrence",
                ));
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
                return Err(StateError::InvalidSnapshot(
                    "scoped exile drain failed occurrence-identity verification",
                ));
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

    /// Verify that an exact `(source, subject, lifetime, arrival_event)` exile
    /// link is currently live and backed by its committed arrival event.
    pub(crate) fn verify_exile_link_occurrence(
        &self,
        source: ObjectRef,
        subject: ObjectRef,
        lifetime: ExileLinkLifetime,
        arrival_event: EventId,
    ) -> Result<ExileLink, StateError> {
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
            return Err(StateError::InvalidSnapshot(
                "exile link occurrence failed identity verification",
            ));
        }
        Ok(link)
    }

    pub(crate) fn drain_exile_links_for_source(
        &mut self,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
    ) -> Vec<ExileLink> {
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

    /// Remove and return every exile link bound to `source` regardless of lifetime.
    /// Used after a departing source's return trigger/cleanup completes (e.g.,
    /// Oblivion Ring / Banishing Light / Fiend Hunter).
    pub(crate) fn drain_all_exile_links_for_source(&mut self, source: ObjectRef) -> Vec<ExileLink> {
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

    /// Validate that every target is a distinct present battlefield permanent
    /// controlled by a live opponent and that no two targets share the same
    /// controller.
    pub(crate) fn validate_distinct_opponent_battlefield_targets(
        &self,
        actor: SeatId,
        targets: &[ObjectRef],
    ) -> Result<(), StateError> {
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
                return Err(StateError::InvalidMutation(
                    "opponent exile target must be a battlefield permanent controlled by an opponent",
                ));
            }
            if !seen_objects.insert(target) || !seen_controllers.insert(card.controller) {
                return Err(StateError::InvalidMutation(
                    "per-opponent exile targets must have distinct objects and controllers",
                ));
            }
        }
        Ok(())
    }

    /// Bind exile links for `arrivals`, skipping tokens and copies (CR 111.7 /
    /// 111.8) while delegating all source/occurrence validation to
    /// `bind_exile_links`.
    pub(crate) fn bind_card_exile_links(
        &mut self,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
        arrivals: &[ZoneArrival],
    ) -> Result<(), StateError> {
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
                && events::departure(self, source).is_some_and(|committed| {
                    committed.event == arrival.event && committed.arrival == arrival.object
                })
        });
        self.bind_exile_links_checked(source, lifetime, &card_arrivals, source_departed_in_batch)
    }

    /// Called by the effect which produced the actual exile arrivals. A source
    /// which had to remain on the battlefield must have been checked before
    /// starting movement, and is rechecked here before linking any member.
    pub(crate) fn bind_encoded_cipher(
        &mut self,
        creature: ObjectRef,
        actor: SeatId,
        choice: EventId,
        arrival: &ZoneArrival,
    ) -> Result<(), StateError> {
        if !self.object(creature).is_ok_and(|card| card.zone == Zone::Battlefield
            && !card.phased_out && card.controller == actor)
            || arrival.departure.controller != actor
        {
            return Err(StateError::InvalidMutation(
                "Cipher encoding requires the exact chosen controlled creature",
            ));
        }
        self.bind_verified_exile_links(
            creature,
            ExileLinkLifetime::Encoded { choice },
            std::slice::from_ref(arrival),
        )
    }

    pub(crate) fn bind_exile_links(
        &mut self,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
        arrivals: &[ZoneArrival],
    ) -> Result<(), StateError> {
        if matches!(lifetime, ExileLinkLifetime::Encoded { .. }) {
            return Err(StateError::InvalidMutation(
                "Only a committed encoding decision can bind a cipher member",
            ));
        }
        self.bind_verified_exile_links(source, lifetime, arrivals)
    }

    fn bind_verified_exile_links(
        &mut self,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
        arrivals: &[ZoneArrival],
    ) -> Result<(), StateError> {
        self.bind_exile_links_checked(source, lifetime, arrivals, false)
    }

    fn bind_exile_links_checked(
        &mut self,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
        arrivals: &[ZoneArrival],
        source_departed_in_batch: bool,
    ) -> Result<(), StateError> {
        if !self.recognized_incarnation(source)
            || (lifetime == ExileLinkLifetime::ReturnOnSourceDeparture
                && !source_departed_in_batch
                && self.require_battlefield_object(source).is_err())
        {
            return Err(StateError::InvalidMutation(
                "linked exile requires its authorized source occurrence",
            ));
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
                || !events::departure(self, arrival.previous).is_some_and(|committed| {
                    committed.event == arrival.event
                        && committed.arrival == arrival.object
                        && committed.before == arrival.departure
                })
            {
                return Err(StateError::InvalidMutation(
                    "linked exile lacks a distinct exact committed arrival",
                ));
            }
            staged.push(link);
        }
        self.exile_links.extend(staged);
        Ok(())
    }

    pub(super) fn forget_exile_link_subject(&mut self, subject: ObjectRef) {
        self.exile_links.retain(|link| link.subject != subject);
    }

    pub(super) fn validate_exile_links(&self, catalog: &Catalog) -> Result<(), StateError> {
        let mut members = BTreeSet::new();
        if !self.exile_links.is_empty()
            && (catalog.schema_version() < 6
                || self
                    .exile_links
                    .iter()
                    .any(|link| !members.insert(link.subject) || !self.valid_exile_link(*link)
                        || matches!(link.lifetime, ExileLinkLifetime::Encoded { .. })
                            && !crate::game::effects::cipher::valid_encoding(self, catalog, *link)))
        {
            return Err(StateError::InvalidSnapshot(
                "invalid source-bound exile membership",
            ));
        }
        Ok(())
    }

    fn champion_exile_receipt(
        &self, source: ObjectRef, pair: ChampionPairKey, arrival: &events::Event,
    ) -> bool {
        if !matches!(arrival.kind, EventKind::ZoneChanged {
            origin: Zone::Battlefield, from: Some(previous), ..
        } if previous != source) {
            return false;
        }
        let Some(discovery) = arrival.cause.and_then(|id| events::event_at(self, id)) else {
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
            && matches!(occurrence.context, events::TriggerContext::SubscribedZone { subject, event }
                if subject == source && event == occurrence.cause)
            && matches!(events::event_at(self, occurrence.cause).map(|event| &event.kind),
                Some(EventKind::ZoneChanged { origin, to: Some(object), destination: Zone::Battlefield, .. })
                    if *origin != Zone::Battlefield && *object == source)
    }

    pub(crate) fn valid_cipher_custody(&self, link: ExileLink, choice: EventId) -> bool {
        use crate::game::scheduler::SchedulerEvent;
        let Some(arrival) = events::event_at(self, link.arrival_event) else { return false };
        let EventKind::ZoneChanged {
            from: Some(source), origin: Zone::Stack,
            to: Some(subject), destination: Zone::Exile, ..
        } = &arrival.kind else { return false };
        if arrival.cause != Some(choice) || *subject != link.subject {
            return false;
        }
        let Some(departure) = events::departure(self, *source) else { return false };
        let Some(EventKind::Scheduler(SchedulerEvent::EffectObjectsAccepted { actor, objects, .. })) =
            events::event_at(self, choice).map(|event| &event.kind) else { return false };
        objects.as_slice() == [link.source]
            && departure.event == arrival.id
            && departure.arrival == *subject
            && departure.before.object == *source
            && departure.before.origin == Zone::Stack
            && departure.before.physical.is_some()
            && departure.before.controller == *actor
            && self.card(subject.id).is_some_and(|card| card.kind == ObjectKind::Card
                && card.incarnation >= subject.incarnation
                && card.physical == departure.before.physical
                && card.definition == departure.before.definition)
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
            && events::event_at(self, link.arrival_event).is_some_and(|event| {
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::{FixtureCard, ObjectKind};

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
        let exiled = state.move_object(victim, Zone::Exile, None).unwrap();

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
            .move_object(exiled, Zone::Battlefield, Some(bob))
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
    fn return_linked_exiled_and_scoped_drain_verify_exact_occurrences() {
        let mut state = super::super::tests::match_state(403, 2);
        let alice = SeatId(0);
        let bob = SeatId(1);
        let source = fixture_card(&mut state, alice, Zone::Battlefield);
        let other_source = fixture_card(&mut state, alice, Zone::Battlefield);
        let victim_a = fixture_card(&mut state, bob, Zone::Battlefield);
        let victim_b = fixture_card(&mut state, bob, Zone::Battlefield);
        let exiled_a = state.move_object(victim_a, Zone::Exile, None).unwrap();
        let exiled_b = state.move_object(victim_b, Zone::Exile, None).unwrap();

        let event_a = events::emit(
            &mut state,
            EventKind::ZoneChanged {
                from: Some(victim_a),
                origin: Zone::Battlefield,
                to: Some(exiled_a),
                destination: Zone::Exile,
                entry: None,
                details: None,
            },
        )
        .unwrap();
        let event_b = events::emit(
            &mut state,
            EventKind::ZoneChanged {
                from: Some(victim_b),
                origin: Zone::Battlefield,
                to: Some(exiled_b),
                destination: Zone::Exile,
                entry: None,
                details: None,
            },
        )
        .unwrap();

        state.exile_links.push(ExileLink {
            source,
            subject: exiled_a,
            arrival_event: event_a,
            lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
        });
        state.exile_links.push(ExileLink {
            source,
            subject: exiled_b,
            arrival_event: event_b,
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
        });

        // Strict query verifies occurrence identity and arrival event.
        assert!(
            state
                .verify_exile_link_occurrence(
                    source,
                    exiled_a,
                    ExileLinkLifetime::ReturnOnSourceDeparture,
                    event_a,
                )
                .is_ok()
        );
        assert!(
            state
                .verify_exile_link_occurrence(
                    source,
                    exiled_a,
                    ExileLinkLifetime::ReturnOnSourceDeparture,
                    event_b,
                )
                .is_err()
        );
        assert!(
            state
                .verify_exile_link_occurrence(
                    source,
                    victim_a,
                    ExileLinkLifetime::ReturnOnSourceDeparture,
                    event_a,
                )
                .is_err()
        );
        assert_eq!(
            state
                .linked_exile_return_targets_checked(
                    source,
                    ExileLinkLifetime::ReturnOnSourceDeparture,
                )
                .unwrap(),
            vec![(exiled_a, bob)]
        );

        // Wrong source, wrong lifetime, stale incarnation, and duplicates fail without mutating.
        assert!(
            state
                .drain_exile_links_matching(other_source, None, &[exiled_a])
                .is_err()
        );
        assert!(
            state
                .drain_exile_links_matching(
                    source,
                    Some(ExileLinkLifetime::LinkedSourceEffect),
                    &[exiled_a],
                )
                .is_err()
        );
        assert!(
            state
                .drain_exile_links_matching(source, None, &[victim_a])
                .is_err()
        );
        assert!(
            state
                .drain_exile_links_matching(source, None, &[exiled_a, exiled_a])
                .is_err()
        );
        assert_eq!(state.all_exile_links().len(), 2);

        // Return-scoped drain removes only the requested lifetime.
        let drained = state
            .drain_linked_exiled_for_return(source, ExileLinkLifetime::ReturnOnSourceDeparture)
            .unwrap();
        assert_eq!(drained.len(), 1);
        assert_eq!(drained[0].0.subject, exiled_a);
        assert_eq!(drained[0].1, bob);
        assert_eq!(state.all_exile_links().len(), 1);

        // Exact subject drain removes the remaining link.
        let single = state.drain_exile_link_for_subject(exiled_b).unwrap();
        assert_eq!(single.subject, exiled_b);
        assert!(state.all_exile_links().is_empty());
    }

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
            .move_object(departed_source, Zone::Graveyard, None)
            .unwrap();
        let _moved_linked = state
            .move_object(linked_effect_source, Zone::Graveyard, None)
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
            departure: crate::game::events::ZoneDeparture {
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
            departure: crate::game::events::ZoneDeparture {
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
