//! Exact committed exile membership for linked effect instances.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::{Catalog, ObjectRef, State, StateError, Zone};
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
                && !self
                    .object(source)
                    .is_ok_and(|card| card.zone == Zone::Battlefield))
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
        self.recognized_incarnation(link.source)
            && self
                .object(link.subject)
                .is_ok_and(|card| card.zone == Zone::Exile && !card.face_down)
            && matches!(events::event_at(self, link.arrival_event).map(|event| &event.kind),
                Some(EventKind::ZoneChanged { to: Some(member), destination: Zone::Exile, .. })
                    if *member == link.subject)
    }
}
