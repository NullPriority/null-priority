//! Exact committed exile membership for linked effect instances.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::{Catalog, ObjectRef, SeatId, State, StateError, Zone};
use crate::game::events::{self, EventId, EventKind, ZoneArrival};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ExileLinkLifetime {
    ReturnOnSourceDeparture,
    LinkedSourceEffect,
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
    pub(crate) fn exile_links_for_source(
        &self,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
    ) -> impl Iterator<Item = &ExileLink> {
        self.exile_links
            .iter()
            .filter(move |link| link.source == source && link.lifetime == lifetime)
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

    /// Called by the effect which produced the actual exile arrivals. A source
    /// which had to remain on the battlefield must have been checked before
    /// starting movement, and is rechecked here before linking any member.
    pub(crate) fn bind_exile_links(
        &mut self,
        source: ObjectRef,
        lifetime: ExileLinkLifetime,
        arrivals: &[ZoneArrival],
    ) -> Result<(), StateError> {
        if !self.recognized_incarnation(source)
            || (lifetime == ExileLinkLifetime::ReturnOnSourceDeparture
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
                    .any(|link| !members.insert(link.subject) || !self.valid_exile_link(*link)))
        {
            return Err(StateError::InvalidSnapshot(
                "invalid source-bound exile membership",
            ));
        }
        Ok(())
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
            && matches!(events::event_at(self, link.arrival_event).map(|event| &event.kind),
                Some(EventKind::ZoneChanged { to: Some(member), destination: Zone::Exile, .. })
                    if *member == link.subject)
    }
}
