use super::departures::{DepartureRequests, capture_batch, record_captured};
use super::entry::{commit_entry, prepare_entry};
use super::occurrences::{capture_entry, capture_zone_before, publish_zone_subscriptions};
use super::replacement_order::{
    self, Candidate, EventPath, IntrinsicRule, ReplacementClass, RuleOccurrence,
};
use super::{DepartureCause, DepartureDemand};
use super::{EventError, EventId, EventKind, emit, tail};
use crate::game::artifacts::attachment::AuraEnchant;
use crate::game::artifacts::{CardId, Catalog};
use crate::game::attachments::{PreparedAuraAttachment, validate_prepared_aura_attachment};
use crate::game::scheduler::apnap_order;
use crate::game::state::{CommanderDesignationId, ObjectRef, PhysicalCardId, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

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

    fn ordered_choices(&self, proposals: &[ZoneProposal]) -> Result<Vec<ZoneChoice>, EventError> {
        let mut candidates = Vec::new();
        for (index, (proposal, prior)) in proposals.iter().zip(&self.prior).enumerate() {
            if prior.commander.is_none()
                || !self.apnap.contains(&prior.owner)
                || !matches!(proposal.destination, Zone::Hand | Zone::Library)
            {
                continue;
            }
            candidates.push(Candidate {
                application: replacement_order::Application {
                    event: EventPath {
                        root: EventId(index as u64 + 1),
                        members: Vec::new(),
                    },
                    rule: RuleOccurrence::Intrinsic {
                        subject: prior.object,
                        rule: IntrinsicRule::CommanderDestination,
                    },
                },
                affected: prior.owner,
                class: ReplacementClass::Other,
                optional: true,
                shared_use: None,
            });
        }

        let mut applied = BTreeSet::new();
        let mut choices = Vec::new();
        while let Some(offer) =
            replacement_order::next_offer(candidates.iter().cloned(), &self.apnap, &applied)?
        {
            let application = offer
                .choices
                .first()
                .ok_or(EventError::Invalid("zone replacement has no choice"))?
                .application
                .clone();
            let proposal = &proposals[application.event.root.0 as usize - 1];
            choices.push(ZoneChoice {
                actor: offer.actor,
                object: proposal.object,
                destination: proposal.destination,
            });
            // Redirecting or declining one commander does not affect the other members.
            applied.insert(application);
        }
        Ok(choices)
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
    let choices = basis.ordered_choices(&proposals)?;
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
    let choices = basis.ordered_choices(&continuation.proposals)?;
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
        before: Option<crate::game::layers::CharacteristicFacts>,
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
        let is_token = arrived.kind == crate::game::state::ObjectKind::Token;
        let mana_value = if self.destination == Zone::Battlefield {
            Some(
                catalog
                    .card(&self.definition)
                    .and_then(|card| card.mana_cost.as_ref())
                    .map_or(0, |cost| {
                        u32::from(cost.generic)
                            + cost
                                .colored
                                .iter()
                                .map(|&amount| u32::from(amount))
                                .sum::<u32>()
                    }),
            )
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
                entry,
                details: Some(super::ZoneDetails {
                    before,
                    token: is_token,
                    mana_value,
                }),
            },
        )?;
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
    commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
}

/// Capture the exact demanded prior operands of the same ordinary ZoneDraft
/// immediately before its resolved batch mutates the active state.
pub fn commit_zone_change_with_demands(
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    demands: BTreeMap<ObjectRef, DepartureDemand>,
) -> Result<Vec<ZoneArrival>, EventError> {
    let requests = demands
        .into_iter()
        .map(|(object, demand)| (object, (DepartureCause::Move, demand)))
        .collect();
    commit_zone_change_inner(
        state,
        catalog,
        draft,
        requests,
        None,
        super::EntryRequirement::Normal,
    )
}

fn commit_zone_change_inner(
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    requests: DepartureRequests,
    attachment: Option<(&AuraEnchant, PreparedAuraAttachment)>,
    entry_requirement: super::EntryRequirement,
) -> Result<Vec<ZoneArrival>, EventError> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("events.zone_commit");
    if ZoneBasis::capture(state, &draft.proposals)? != draft.basis {
        return Err(EventError::Invalid("zone draft is stale"));
    }
    if let Some((enchant, prepared)) = attachment {
        let [movement] = draft.resolved.movements() else {
            return Err(EventError::Invalid(
                "Aura attachment is sealed for one actual arrival",
            ));
        };
        let [before] = draft.basis.prior.as_slice() else {
            return Err(EventError::Invalid(
                "Aura attachment has no exact prior object",
            ));
        };
        let controller = movement
            .controller()
            .unwrap_or(if before.origin == Zone::Stack {
                before.controller
            } else {
                before.owner
            });
        if before.object != prepared.source
            || before.origin != prepared.origin
            || prepared.controller != controller
            || movement.destination() != Zone::Battlefield
            || catalog
                .card(&before.definition)
                .and_then(|card| card.aura_enchant.as_ref())
                != Some(enchant)
        {
            return Err(EventError::Invalid(
                "Aura attachment does not bind this zone transition",
            ));
        }
        validate_prepared_aura_attachment(state, catalog, enchant, &prepared)
            .map_err(EventError::Dependency)?;
    }

    let mut entry_rules = Vec::with_capacity(draft.basis.prior.len());
    let mut publications = Vec::with_capacity(draft.basis.prior.len());
    for (movement, before) in draft.resolved.movements().iter().zip(&draft.basis.prior) {
        let destination = movement.destination();
        if destination == Zone::Battlefield
            && attachment.is_none()
            && catalog
                .card(&before.definition)
                .is_some_and(|card| card.aura_enchant.is_some())
        {
            return Err(EventError::Unsupported(
                "Aura requires exact precommit attachment",
            ));
        }
        entry_rules.push(prepare_entry(catalog, before, destination)?);
        publications.push(ZonePublication::plan(
            catalog,
            Some(before.object),
            before.origin,
            destination,
            &before.definition,
            true,
        )?);
    }
    if entry_requirement == super::EntryRequirement::Tapped
        && publications
            .iter()
            .any(|row| row.destination != Zone::Battlefield)
    {
        return Err(EventError::Invalid(
            "tapped entry requires an actual battlefield arrival",
        ));
    }
    reserve_publications(state, &publications)?;
    let mut observations = capture_zone_before(state, catalog, &draft.basis.prior)?;
    let mut captures = capture_batch(state, catalog, &draft.basis.prior, requests)?;
    let arrived = state.commit_resolved_zone_moves(&draft.resolved)?;
    if arrived.len() != publications.len() {
        return Err(EventError::Invalid("zone commit is missing an arrival"));
    }
    if let Some((_, prepared)) = attachment {
        let [object] = arrived.as_slice() else {
            return Err(EventError::Invalid("Aura has no actual new incarnation"));
        };
        state.attach_to_object(*object, prepared.recipient)?;
    }
    for (&object, &entry) in arrived.iter().zip(&entry_rules) {
        commit_entry(state, object, entry)?;
        if entry_requirement == super::EntryRequirement::Tapped {
            state.set_tapped(object, true)?;
        }
    }
    crate::game::layers::prune_stale_modifiers(state);

    let mut results = Vec::with_capacity(arrived.len());
    for (((object, departure), publication), entry_rule) in arrived
        .into_iter()
        .zip(draft.basis.prior)
        .zip(publications)
        .zip(entry_rules)
    {
        let destination = publication.destination;
        let event =
            publication.publish(state, catalog, object, observations.facts(departure.object))?;
        super::entry::record_entry_counters(state, object, event, entry_rule)?;
        if let Some(capture) = captures.remove(&departure.object) {
            record_captured(state, capture, event, destination, object)?;
        }
        results.push(ZoneArrival {
            previous: departure.object,
            object,
            destination,
            event,
            departure,
        });
    }
    let events: Vec<_> = results.iter().map(|arrival| arrival.event).collect();
    publish_zone_subscriptions(state, catalog, observations, &events)?;
    Ok(results)
}

pub fn commit_zone_change_attached(
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    enchant: &AuraEnchant,
    prepared: PreparedAuraAttachment,
) -> Result<ZoneArrival, EventError> {
    commit_zone_change_inner(
        state,
        catalog,
        draft,
        BTreeMap::new(),
        Some((enchant, prepared)),
        super::EntryRequirement::Normal,
    )?
    .pop()
    .ok_or(EventError::Invalid(
        "Aura zone transaction did not produce an arrival",
    ))
}

pub fn move_zone_attached(
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
    enchant: &AuraEnchant,
    prepared: PreparedAuraAttachment,
) -> Result<ZoneArrival, EventError> {
    let ZoneProgress::Complete(draft) = prepare_zone_change(state, vec![proposal])? else {
        return Err(EventError::Unsupported(
            "Aura entry still requires an owner choice",
        ));
    };
    commit_zone_change_attached(state, catalog, draft, enchant, prepared)
}

pub fn move_zone_for_cost(
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
    cause: DepartureCause,
    demand: DepartureDemand,
) -> Result<ZoneArrival, EventError> {
    if !matches!(cause, DepartureCause::PaidCost { .. }) {
        return Err(EventError::Invalid(
            "a cost departure requires an authenticated paid cause",
        ));
    }
    let ZoneProgress::Complete(draft) = prepare_zone_change(state, vec![proposal])? else {
        return Err(EventError::Unsupported(
            "paid zone movement still requires an owner choice",
        ));
    };
    let requests = BTreeMap::from([(proposal.object, (cause, demand))]);
    commit_zone_change_inner(
        state,
        catalog,
        draft,
        requests,
        None,
        super::EntryRequirement::Normal,
    )?
    .pop()
    .ok_or(EventError::Invalid(
        "paid zone transaction did not produce an arrival",
    ))
}
pub(super) fn move_zone_with_entry(
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
    entry: super::EntryRequirement,
) -> Result<ZoneArrival, EventError> {
    let ZoneProgress::Complete(draft) = prepare_zone_change(state, vec![proposal])? else {
        return Err(EventError::Unsupported(
            "library arrival still requires its zone choice",
        ));
    };
    commit_zone_change_inner(state, catalog, draft, BTreeMap::new(), None, entry)?
        .pop()
        .ok_or(EventError::Invalid(
            "library arrival has no committed object",
        ))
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
    let empty = capture_zone_before(state, catalog, &[])?;
    let event = publication.publish(state, catalog, to, None)?;
    publish_zone_subscriptions(state, catalog, empty, &[event])?;
    Ok(event)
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
    publish_token_entries(state, catalog, &[to])?
        .pop()
        .ok_or(EventError::Invalid(
            "token introduction has no actual event",
        ))
}

/// State creates all tokens before calling this once for the simultaneous cohort.
pub fn publish_token_entries(
    state: &mut State,
    catalog: &Catalog,
    arrivals: &[ObjectRef],
) -> Result<Vec<EventId>, EventError> {
    let mut seen = BTreeSet::new();
    let mut publications = Vec::with_capacity(arrivals.len());
    for &reference in arrivals {
        let card = state.object(reference)?;
        if card.zone != Zone::Battlefield
            || card.kind != crate::game::state::ObjectKind::Token
            || !seen.insert(reference)
        {
            return Err(EventError::Invalid(
                "token batch must identify distinct actual battlefield arrivals",
            ));
        }
        publications.push(ZonePublication::plan(
            catalog,
            None,
            Zone::Outside,
            card.zone,
            &card.definition,
            !card.face_down && !card.phased_out,
        )?);
    }
    reserve_publications(state, &publications)?;
    let observations = capture_zone_before(state, catalog, &[])?;
    let events = arrivals
        .iter()
        .copied()
        .zip(publications)
        .map(|(reference, publication)| publication.publish(state, catalog, reference, None))
        .collect::<Result<Vec<_>, _>>()?;
    publish_zone_subscriptions(state, catalog, observations, &events)?;
    Ok(events)
}
