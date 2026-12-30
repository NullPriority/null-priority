use super::occurrences::{
    DamageDeparture, capture_attack_departures, capture_damage_departures, capture_entry,
    discover_entry,
};
use super::{EventError, EventId, EventKind, emit, tail};
use crate::game::artifacts::{CardId, Catalog};
use crate::game::scheduler::apnap_order;
use crate::game::state::{CommanderDesignationId, ObjectRef, PhysicalCardId, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneProposal {
    pub object: ObjectRef,
    pub origin: Zone,
    pub owner: SeatId,
    pub destination: Zone,
    pub controller: Option<SeatId>,
}

impl ZoneProposal {
    pub fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, EventError> {
        let card = state.object(object)?;
        Ok(Self {
            object,
            origin: card.zone,
            owner: card.owner,
            destination,
            controller,
        })
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ZoneSelection {
    Normal,
    Command,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneChoice {
    pub actor: SeatId,
    pub object: ObjectRef,
    pub destination: Zone,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneDeparture {
    pub object: ObjectRef,
    pub origin: Zone,
    pub definition: CardId,
    pub owner: SeatId,
    pub controller: SeatId,
    pub physical: Option<PhysicalCardId>,
    pub commander: Option<CommanderDesignationId>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ZoneArrival {
    pub previous: ObjectRef,
    pub object: ObjectRef,
    pub destination: Zone,
    pub event: EventId,
    pub departure: ZoneDeparture,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct ZoneBasis {
    prior: Vec<ZoneDeparture>,
    apnap: Vec<SeatId>,
}

impl ZoneBasis {
    fn capture(state: &State, proposals: &[ZoneProposal]) -> Result<Self, EventError> {
        let apnap = apnap_order(state);
        let mut prior = Vec::with_capacity(proposals.len());
        let mut seen = BTreeSet::new();
        for proposal in proposals {
            let card = state.object(proposal.object)?;
            if card.owner != proposal.owner || card.zone != proposal.origin {
                return Err(EventError::Invalid("zone proposal origin or owner changed"));
            }
            if !apnap.contains(&card.owner) {
                return Err(EventError::Invalid(
                    "zone proposal owner is not in the game",
                ));
            }
            if proposal.origin == proposal.destination
                && !matches!(proposal.origin, Zone::Exile | Zone::Command)
            {
                return Err(EventError::Invalid(
                    "zone proposal does not change the object",
                ));
            }
            if !seen.insert(card.id) {
                return Err(EventError::Invalid("zone batch repeats an object"));
            }
            if let Some(controller) = proposal.controller {
                if !apnap.contains(&controller) {
                    return Err(EventError::Invalid(
                        "zone proposal controller is not in the game",
                    ));
                }
                if !matches!(proposal.destination, Zone::Battlefield | Zone::Stack)
                    && controller != card.owner
                {
                    return Err(EventError::Invalid("destination belongs to the owner"));
                }
            }
            if card.commander.is_some() && card.physical.is_none() {
                return Err(EventError::Invalid(
                    "commander movement requires a physical card",
                ));
            }
            prior.push(ZoneDeparture {
                object: proposal.object,
                origin: card.zone,
                definition: card.definition.clone(),
                owner: card.owner,
                controller: card.controller,
                physical: card.physical,
                commander: card.commander,
            });
        }
        Ok(Self { prior, apnap })
    }

    fn ordered_choices(&self, proposals: &[ZoneProposal]) -> Vec<ZoneChoice> {
        // Different objects have independent choices. Ask owners in APNAP
        // order, and retain the producer's occurrence order within an owner.
        self.apnap
            .iter()
            .flat_map(|seat| {
                proposals
                    .iter()
                    .zip(&self.prior)
                    .filter_map(move |(proposal, prior)| {
                        (prior.owner == *seat
                            && prior.commander.is_some()
                            && matches!(proposal.destination, Zone::Hand | Zone::Library))
                        .then_some(ZoneChoice {
                            actor: *seat,
                            object: prior.object,
                            destination: proposal.destination,
                        })
                    })
            })
            .collect()
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct DecisionReceipt {
    choice: ZoneChoice,
    selected: ZoneSelection,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneContinuation {
    proposals: Vec<ZoneProposal>,
    basis: ZoneBasis,
    accepted: Vec<DecisionReceipt>,
    choice: ZoneChoice,
}

impl ZoneContinuation {
    pub fn choice(&self) -> &ZoneChoice {
        &self.choice
    }

    pub fn proposals(&self) -> &[ZoneProposal] {
        &self.proposals
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ZoneDraft {
    proposals: Vec<ZoneProposal>,
    basis: ZoneBasis,
    resolved: ResolvedZoneMoves,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum ZoneProgress {
    Complete(ZoneDraft),
    Awaiting(ZoneContinuation),
}

/// An opaque rules approval for mutation, including sensitive commander moves.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ResolvedZoneMoves(Vec<ResolvedZoneMove>);

impl ResolvedZoneMoves {
    pub(crate) fn movements(&self) -> &[ResolvedZoneMove] {
        &self.0
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ResolvedZoneMove {
    proposal: ZoneProposal,
    commander: Option<CommanderDesignationId>,
    destination: Zone,
}

impl ResolvedZoneMove {
    pub(crate) fn reference(&self) -> ObjectRef {
        self.proposal.object
    }

    pub(crate) fn origin(&self) -> Zone {
        self.proposal.origin
    }

    pub(crate) fn owner(&self) -> SeatId {
        self.proposal.owner
    }

    pub(crate) fn commander(&self) -> Option<CommanderDesignationId> {
        self.commander
    }

    pub(crate) fn destination(&self) -> Zone {
        self.destination
    }

    pub(crate) fn controller(&self) -> Option<SeatId> {
        if self.proposal.destination == self.destination {
            self.proposal.controller
        } else {
            None
        }
    }
}

fn check_prefix(choices: &[ZoneChoice], accepted: &[DecisionReceipt]) -> Result<(), EventError> {
    if accepted.len() > choices.len()
        || accepted
            .iter()
            .zip(choices)
            .any(|(receipt, choice)| receipt.choice != *choice)
    {
        return Err(EventError::Invalid(
            "zone replacement choice prefix diverged",
        ));
    }
    Ok(())
}

fn progress(
    proposals: Vec<ZoneProposal>,
    basis: ZoneBasis,
    accepted: Vec<DecisionReceipt>,
    choices: &[ZoneChoice],
) -> ZoneProgress {
    if let Some(choice) = choices.get(accepted.len()).copied() {
        return ZoneProgress::Awaiting(ZoneContinuation {
            proposals,
            basis,
            accepted,
            choice,
        });
    }
    let command: BTreeSet<_> = accepted
        .iter()
        .filter_map(|receipt| {
            (receipt.selected == ZoneSelection::Command).then_some(receipt.choice.object)
        })
        .collect();
    let resolved = ResolvedZoneMoves(
        proposals
            .iter()
            .zip(&basis.prior)
            .map(|(proposal, prior)| ResolvedZoneMove {
                commander: prior.commander,
                proposal: *proposal,
                destination: if command.contains(&proposal.object) {
                    Zone::Command
                } else {
                    proposal.destination
                },
            })
            .collect(),
    );
    ZoneProgress::Complete(ZoneDraft {
        proposals,
        basis,
        resolved,
    })
}

/// Capture the simultaneous departure facts and ask the first optional owner.
pub fn prepare_zone_change(
    state: &State,
    proposals: Vec<ZoneProposal>,
) -> Result<ZoneProgress, EventError> {
    let basis = ZoneBasis::capture(state, &proposals)?;
    let choices = basis.ordered_choices(&proposals);
    Ok(progress(proposals, basis, Vec::new(), &choices))
}

fn rebind_zone_choice(
    state: &State,
    continuation: &ZoneContinuation,
) -> Result<Vec<ZoneChoice>, EventError> {
    let basis = ZoneBasis::capture(state, &continuation.proposals)?;
    if basis != continuation.basis {
        return Err(EventError::Invalid(
            "zone departure facts changed during the decision",
        ));
    }
    let choices = basis.ordered_choices(&continuation.proposals);
    check_prefix(&choices, &continuation.accepted)?;
    if choices.get(continuation.accepted.len()) != Some(&continuation.choice) {
        return Err(EventError::Invalid(
            "zone continuation does not reproduce its offer",
        ));
    }
    Ok(choices)
}

pub fn validate_zone_continuation(
    state: &State,
    continuation: &ZoneContinuation,
) -> Result<(), EventError> {
    rebind_zone_choice(state, continuation).map(|_| ())
}

pub fn resume_zone_change(
    state: &State,
    mut continuation: ZoneContinuation,
    selection: ZoneSelection,
) -> Result<ZoneProgress, EventError> {
    let choices = rebind_zone_choice(state, &continuation)?;
    continuation.accepted.push(DecisionReceipt {
        choice: continuation.choice,
        selected: selection,
    });
    Ok(progress(
        continuation.proposals,
        continuation.basis,
        continuation.accepted,
        &choices,
    ))
}

struct ZonePublication {
    from: Option<ObjectRef>,
    origin: Zone,
    destination: Zone,
    definition: CardId,
    observes_entry: bool,
}

impl ZonePublication {
    fn plan(
        catalog: &Catalog,
        from: Option<ObjectRef>,
        origin: Zone,
        destination: Zone,
        definition: &str,
        observes_entry: bool,
    ) -> Result<Self, EventError> {
        if destination == Zone::Battlefield && catalog.card(definition).is_none() {
            return Err(EventError::Unsupported(
                "entered card has no native definition",
            ));
        }
        Ok(Self {
            from,
            origin,
            destination,
            definition: definition.into(),
            observes_entry,
        })
    }

    fn publish(
        self,
        state: &mut State,
        catalog: &Catalog,
        to: ObjectRef,
    ) -> Result<EventId, EventError> {
        let arrived = state.object(to)?;
        if arrived.zone != self.destination
            || arrived.definition != self.definition
            || self.from.is_some_and(|previous| {
                previous.id != to.id || previous.incarnation.checked_add(1) != Some(to.incarnation)
            })
        {
            return Err(EventError::Invalid(
                "zone publication lost its committed arrival",
            ));
        }
        let entry = if self.destination == Zone::Battlefield && self.observes_entry {
            capture_entry(state, catalog, to)?
        } else {
            None
        };
        let event = emit(
            state,
            EventKind::ZoneChanged {
                from: if public_object_zone(self.origin) {
                    self.from
                } else {
                    None
                },
                origin: self.origin,
                to: public_object_zone(self.destination).then_some(to),
                destination: self.destination,
                entry: entry.clone(),
            },
        )?;
        if let Some(facts) = entry.as_ref() {
            discover_entry(state, catalog, event, facts)?;
        }
        Ok(event)
    }
}

fn public_object_zone(zone: Zone) -> bool {
    // Exile can contain face-down objects. The shared journal has no
    // explicit reveal receipt for those incarnations yet.
    matches!(
        zone,
        Zone::Battlefield | Zone::Graveyard | Zone::Stack | Zone::Command
    )
}

fn reserve_publications(state: &State, publications: &[ZonePublication]) -> Result<(), EventError> {
    let count = u64::try_from(publications.len())
        .map_err(|_| EventError::Invalid("too many zone publications"))?;
    tail(state)
        .0
        .checked_add(count)
        .ok_or(EventError::Invalid("event ID exhausted"))?;
    Ok(())
}

/// Commit every final move before publishing the simultaneous batch in its
/// original occurrence order. For Library the represented insertion is top.
/// A shuffle, ordered partition or bottom insertion remains producer-owned.
pub fn commit_zone_change(
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
) -> Result<Vec<ZoneArrival>, EventError> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("events.zone_commit");
    if ZoneBasis::capture(state, &draft.proposals)? != draft.basis {
        return Err(EventError::Invalid("zone draft is stale"));
    }
    let publications = draft
        .resolved
        .movements()
        .iter()
        .zip(&draft.basis.prior)
        .map(|(movement, prior)| {
            ZonePublication::plan(
                catalog,
                Some(prior.object),
                prior.origin,
                movement.destination(),
                &prior.definition,
                true,
            )
        })
        .collect::<Result<Vec<_>, _>>()?;
    reserve_publications(state, &publications)?;
    let departure_relationships = capture_attack_departures(state, &draft.basis.prior);
    let mut damage_sources = capture_damage_departures(state, catalog, &draft.basis.prior)?;
    let arrived = state.commit_resolved_zone_moves(&draft.resolved)?;
    state
        .events
        .attack_departures
        .extend(departure_relationships);
    crate::game::layers::prune_stale_modifiers(state);
    if arrived.len() != publications.len() {
        return Err(EventError::Invalid("zone commit is missing an arrival"));
    }
    let mut results = Vec::with_capacity(arrived.len());
    for ((object, departure), publication) in
        arrived.into_iter().zip(draft.basis.prior).zip(publications)
    {
        let destination = publication.destination;
        let event = publication.publish(state, catalog, object)?;
        if let Some(source) = damage_sources.remove(&departure.object) {
            state
                .events
                .damage_departures
                .push(DamageDeparture { source, event });
        }
        results.push(ZoneArrival {
            previous: departure.object,
            object,
            destination,
            event,
            departure,
        });
    }

    Ok(results)
}

/// Apply a known non-interactive batch. The caller must route an optional
/// commander move through the typed continuation instead of declining it.
pub fn move_zones(
    state: &mut State,
    catalog: &Catalog,
    proposals: Vec<ZoneProposal>,
) -> Result<Vec<ZoneArrival>, EventError> {
    let ZoneProgress::Complete(draft) = prepare_zone_change(state, proposals)? else {
        return Err(EventError::Unsupported(
            "this zone movement requires a commander owner decision",
        ));
    };
    commit_zone_change(state, catalog, draft)
}

pub fn move_zone(
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
) -> Result<ZoneArrival, EventError> {
    move_zones(state, catalog, vec![proposal])?
        .pop()
        .ok_or(EventError::Invalid(
            "single zone movement did not produce an arrival",
        ))
}

fn publish_existing_arrival(
    state: &mut State,
    catalog: &Catalog,
    from: Option<ObjectRef>,
    origin: Zone,
    to: ObjectRef,
) -> Result<EventId, EventError> {
    let card = state.object(to)?;
    let publication = ZonePublication::plan(
        catalog,
        from,
        origin,
        card.zone,
        &card.definition,
        !card.face_down && !card.phased_out,
    )?;
    reserve_publications(state, std::slice::from_ref(&publication))?;
    publication.publish(state, catalog, to)
}

/// Compatibility for a producer with separately committed movement.
pub fn publish_zone_change(
    state: &mut State,
    catalog: &Catalog,
    from: ObjectRef,
    origin: Zone,
    to: ObjectRef,
) -> Result<EventId, EventError> {
    publish_existing_arrival(state, catalog, Some(from), origin, to)
}

/// Publish a token's first arrival without inventing a prior incarnation.
pub fn publish_token_entry(
    state: &mut State,
    catalog: &Catalog,
    to: ObjectRef,
) -> Result<EventId, EventError> {
    if state.object(to)?.zone != Zone::Battlefield {
        return Err(EventError::Invalid(
            "token entry requires a battlefield arrival",
        ));
    }
    publish_existing_arrival(state, catalog, None, Zone::Outside, to)
}
