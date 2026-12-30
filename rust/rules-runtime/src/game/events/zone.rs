use super::departures::{DepartureRequests, capture_batch, record_captured};
use super::entry_precommit::{EntryPlan, EntryResult, prepare_entry_plan};
use super::occurrences::{capture_entry, capture_zone_before, publish_zone_subscriptions};
use super::replacement_order::{
    self, Candidate, EventPath, IntrinsicRule, ReplacementClass, RuleOccurrence,
};
use super::{DepartureCause, DepartureDemand};
use super::{EventError, EventId, EventKind, emit, tail};
use crate::game::artifacts::attachment::AuraEnchant;
use crate::game::artifacts::{CardId, Catalog, ManaColor};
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub discard_actor: Option<SeatId>,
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
            discard_actor: None,
        })
    }

    /// Record the seat whose effect or action is causing this hand-to-graveyard discard.
    #[allow(dead_code)]
    pub fn with_discard_actor(mut self, actor: SeatId) -> Result<Self, EventError> {
        if self.origin != Zone::Hand || self.destination != Zone::Graveyard {
            return Err(EventError::Invalid(
                "discard actor requires a hand-to-graveyard proposal",
            ));
        }
        self.discard_actor = Some(actor);
        Ok(self)
    }

    /// True when this proposal discards from the owner's hand due to an opponent's effect.
    #[allow(dead_code)]
    pub fn is_opponent_discard(&self) -> bool {
        self.origin == Zone::Hand
            && self.destination == Zone::Graveyard
            && self.discard_actor.is_some_and(|actor| actor != self.owner)
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ZoneSelection {
    Normal,
    Command,
    PayLife,
    EnterTapped,
    ChooseColor { color: ManaColor },
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ZoneChoiceKind {
    #[default]
    CommanderDestination,
    EntryPayLife {
        amount: u32,
    },
    EntryColor {
        colors: [ManaColor; 5],
    },
}

impl ZoneChoiceKind {
    fn is_commander(&self) -> bool {
        *self == Self::CommanderDestination
    }

    fn accepts(self, selection: ZoneSelection) -> bool {
        match (self, selection) {
            (Self::CommanderDestination, ZoneSelection::Normal | ZoneSelection::Command)
            | (Self::EntryPayLife { .. }, ZoneSelection::PayLife | ZoneSelection::EnterTapped) => {
                true
            }
            (Self::EntryColor { colors }, ZoneSelection::ChooseColor { color }) => {
                colors.contains(&color)
            }
            _ => false,
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneChoice {
    pub actor: SeatId,
    pub object: ObjectRef,
    pub destination: Zone,
    #[serde(default, skip_serializing_if = "ZoneChoiceKind::is_commander")]
    pub kind: ZoneChoiceKind,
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub discard_actor: Option<SeatId>,
}

impl ZoneDeparture {
    pub(super) fn from_card(
        card: &crate::game::state::Card,
        discard_actor: Option<SeatId>,
    ) -> Self {
        Self {
            object: card.reference(),
            origin: card.zone,
            definition: card.definition.clone(),
            owner: card.owner,
            controller: card.controller,
            physical: card.physical,
            commander: card.commander,
            discard_actor,
        }
    }

    /// True when this departure originated as a discard caused by an opponent.
    #[allow(dead_code)]
    pub fn is_opponent_discard(&self) -> bool {
        self.origin == Zone::Hand && self.discard_actor.is_some_and(|actor| actor != self.owner)
    }
}

/// Play-permission metadata preserved when a discarded madness card is redirected to exile.
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MadnessRedirect {
    pub mana: crate::game::artifacts::ManaCost,
    pub entry_ability: crate::game::artifacts::AbilityId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cast_ability: Option<crate::game::artifacts::AbilityId>,
}

/// Inspect a card definition for an authored madness discard replacement cost.
/// Fails closed on zero mana costs, duplicate madness rules, or entry/cast cost mismatch.
#[allow(dead_code)]
pub fn madness_discard_redirect(
    definition: &crate::game::artifacts::CardDefinition,
) -> Result<Option<MadnessRedirect>, EventError> {
    use crate::game::artifacts::AbilityKind;
    use crate::game::artifacts::cast_permissions::CastPermission;
    use crate::game::artifacts::entry::EntryRule;

    let mut entry_rule: Option<(crate::game::artifacts::ManaCost, &str)> = None;
    let mut cast_perm: Option<(crate::game::artifacts::ManaCost, &str)> = None;
    for ability in &definition.abilities {
        match &ability.kind {
            AbilityKind::Entry {
                rule: EntryRule::MadnessDiscard { mana },
            } => {
                if mana.generic == 0 && mana.colored == [0; 6] {
                    return Err(EventError::Invalid(
                        "madness discard replacement requires a positive mana cost",
                    ));
                }
                if entry_rule.replace((*mana, ability.id.as_str())).is_some() {
                    return Err(EventError::Unsupported(
                        "competing madness discard replacements on card",
                    ));
                }
            }
            AbilityKind::CastPermission {
                permission: CastPermission::Madness { mana },
            } => {
                if mana.generic == 0 && mana.colored == [0; 6] {
                    return Err(EventError::Invalid(
                        "madness cast permission requires a positive mana cost",
                    ));
                }
                if cast_perm.replace((*mana, ability.id.as_str())).is_some() {
                    return Err(EventError::Unsupported(
                        "competing madness cast permissions on card",
                    ));
                }
            }
            _ => {}
        }
    }
    match (entry_rule, cast_perm) {
        (None, None) => Ok(None),
        (None, Some(_)) => Err(EventError::Invalid(
            "madness cast permission lacks its discard replacement rule",
        )),
        (Some((mana, entry_id)), None) => Ok(Some(MadnessRedirect {
            mana,
            entry_ability: entry_id.into(),
            cast_ability: None,
        })),
        (Some((mana, entry_id)), Some((perm_mana, cast_id))) => {
            if mana != perm_mana {
                return Err(EventError::Invalid(
                    "madness discard cost disagrees with cast permission cost",
                ));
            }
            Ok(Some(MadnessRedirect {
                mana,
                entry_ability: entry_id.into(),
                cast_ability: Some(cast_id.into()),
            }))
        }
    }
}

/// Redirect a discarded madness card to `Zone::Exile` while preserving its madness
/// play-permission metadata and any `discard_actor` origin fact.
#[allow(dead_code)]
pub fn redirect_madness_discard(
    catalog: &Catalog,
    before: &ZoneDeparture,
    proposal: ZoneProposal,
) -> Result<Option<(ZoneProposal, MadnessRedirect)>, EventError> {
    if before.object != proposal.object || before.origin != proposal.origin {
        return Err(EventError::Invalid(
            "madness discard departure does not match its proposal",
        ));
    }
    if proposal.origin != Zone::Hand || proposal.destination != Zone::Graveyard {
        return Ok(None);
    }
    let definition = catalog
        .card(&before.definition)
        .ok_or(EventError::Invalid("discard source has no loaded definition"))?;
    let Some(redirect) = madness_discard_redirect(definition)? else {
        return Ok(None);
    };
    Ok(Some((
        ZoneProposal {
            destination: Zone::Exile,
            controller: None,
            ..proposal
        },
        redirect,
    )))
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
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    entries: Vec<EntryPlan>,
}

impl ZoneBasis {
    fn capture(
        state: &State,
        catalog: &Catalog,
        proposals: &[ZoneProposal],
    ) -> Result<Self, EventError> {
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
            if let Some(actor) = proposal.discard_actor {
                if !apnap.contains(&actor) {
                    return Err(EventError::Invalid(
                        "zone proposal discard actor is not in the game",
                    ));
                }
                if proposal.origin != Zone::Hand || proposal.destination != Zone::Graveyard {
                    return Err(EventError::Invalid(
                        "discard actor requires a hand-to-graveyard proposal",
                    ));
                }
            }
            if card.commander.is_some() && card.physical.is_none() {
                return Err(EventError::Invalid(
                    "commander movement requires a physical card",
                ));
            }
            prior.push(ZoneDeparture::from_card(card, proposal.discard_actor));
        }
        let mut entries = Vec::new();
        for (proposal, before) in proposals.iter().zip(&prior) {
            if let Some(entry) = prepare_entry_plan(state, catalog, proposal, before)? {
                if entry.extended {
                    entries.push(entry);
                }
            }
        }
        Ok(Self {
            prior,
            apnap,
            entries,
        })
    }

    fn next_choice(
        &self,
        proposals: &[ZoneProposal],
        accepted: &[DecisionReceipt],
    ) -> Result<Option<ZoneChoice>, EventError> {
        let mut reserved = BTreeMap::<SeatId, u32>::new();
        for receipt in accepted {
            if let (ZoneChoiceKind::EntryPayLife { amount }, ZoneSelection::PayLife) =
                (receipt.choice.kind, receipt.selected)
            {
                let paid = reserved.entry(receipt.choice.actor).or_default();
                *paid = paid
                    .checked_add(amount)
                    .ok_or(EventError::Invalid("entry payment total overflow"))?;
            }
        }

        let mut all = Vec::new();
        for (index, (proposal, prior)) in proposals.iter().zip(&self.prior).enumerate() {
            let mut add = |actor, kind, rule, optional| {
                let choice = ZoneChoice {
                    actor,
                    object: proposal.object,
                    destination: proposal.destination,
                    kind,
                };
                if accepted.iter().any(|receipt| receipt.choice == choice) {
                    return;
                }
                all.push((
                    Candidate {
                        application: replacement_order::Application {
                            event: EventPath {
                                root: EventId(index as u64 + 1),
                                members: Vec::new(),
                            },
                            rule,
                        },
                        affected: actor,
                        class: ReplacementClass::Other,
                        optional,
                        shared_use: None,
                    },
                    choice,
                ));
            };
            if prior.commander.is_some()
                && self.apnap.contains(&prior.owner)
                && matches!(proposal.destination, Zone::Hand | Zone::Library)
            {
                add(
                    prior.owner,
                    ZoneChoiceKind::CommanderDestination,
                    RuleOccurrence::Intrinsic {
                        subject: prior.object,
                        rule: IntrinsicRule::CommanderDestination,
                    },
                    true,
                );
            }
            if let Some(entry) = self
                .entries
                .iter()
                .find(|entry| entry.subject == proposal.object)
            {
                for (ability, kind) in
                    entry.choices(reserved.get(&entry.controller).copied().unwrap_or(0))
                {
                    add(
                        entry.controller,
                        kind,
                        RuleOccurrence::Artifact {
                            provider: entry.subject,
                            ability: ability.clone(),
                        },
                        matches!(kind, ZoneChoiceKind::EntryPayLife { .. }),
                    );
                }
            }
        }
        if all.is_empty() {
            return Ok(None);
        }
        let applications = all.iter().map(|(candidate, _)| candidate.clone());
        let Some(offer) =
            replacement_order::next_offer(applications, &self.apnap, &BTreeSet::new())?
        else {
            return Ok(None);
        };
        let application = &offer
            .choices
            .first()
            .ok_or(EventError::Invalid("zone replacement has no choice"))?
            .application;
        all.iter()
            .find_map(|(candidate, choice)| {
                (&candidate.application == application).then_some(*choice)
            })
            .map(Some)
            .ok_or(EventError::Invalid(
                "zone replacement lost its exact occurrence",
            ))
    }

    fn verify_prefix(
        &self,
        proposals: &[ZoneProposal],
        accepted: &[DecisionReceipt],
    ) -> Result<(), EventError> {
        for (index, receipt) in accepted.iter().enumerate() {
            if self.next_choice(proposals, &accepted[..index])? != Some(receipt.choice)
                || !receipt.choice.kind.accepts(receipt.selected)
            {
                return Err(EventError::Invalid(
                    "zone replacement choice prefix diverged",
                ));
            }
        }
        Ok(())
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
    #[serde(default, skip_serializing_if = "ZoneOptions::is_empty")]
    options: ZoneOptions,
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

    pub fn options(&self) -> &ZoneOptions {
        &self.options
    }
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneOptions {
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub enters_tapped: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub entry_counters: Vec<ConditionalEntryCounter>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cause: Option<EventId>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ConditionalEntryCounter {
    pub object: ObjectRef,
    pub kind: crate::game::artifacts::CounterKind,
    pub count: u32,
    pub required_type: crate::game::artifacts::CardType,
}

fn is_proposed_battlefield_entry(proposals: &[ZoneProposal], object: ObjectRef) -> bool {
    proposals.iter().any(|proposal| {
        proposal.object == object
            && proposal.origin != Zone::Battlefield
            && proposal.destination == Zone::Battlefield
    })
}

impl ZoneOptions {
    fn is_empty(&self) -> bool {
        self.enters_tapped.is_empty() && self.cause.is_none() && self.entry_counters.is_empty()
    }

    fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: &[ZoneProposal],
    ) -> Result<(), EventError> {
        let mut conditional = BTreeSet::new();
        if !self.entry_counters.is_empty()
            && (catalog.schema_version() < 5
                || self.entry_counters.iter().any(|counter| {
                    counter.count == 0
                        || !conditional.insert(counter.object)
                        || !is_proposed_battlefield_entry(proposals, counter.object)
                }))
        {
            return Err(EventError::Invalid(
                "conditional counters require an exact proposed V5 entry",
            ));
        }
        if self
            .cause
            .is_some_and(|id| super::event_at(state, id).is_none())
        {
            return Err(EventError::Invalid("zone options lack a committed cause"));
        }
        let mut seen = BTreeSet::new();
        if self.enters_tapped.iter().any(|object| {
            !seen.insert(*object) || !is_proposed_battlefield_entry(proposals, *object)
        }) {
            return Err(EventError::Invalid(
                "tapped entry requires an exact proposed arrival",
            ));
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ZoneDraft {
    proposals: Vec<ZoneProposal>,
    basis: ZoneBasis,
    options: ZoneOptions,
    accepted: Vec<DecisionReceipt>,
    resolved: ResolvedZoneMoves,
    kicked_entry: Option<EventId>,
}

impl ZoneDraft {
    pub(super) fn proposals(&self) -> &[ZoneProposal] {
        &self.proposals
    }

    pub(super) fn options(&self) -> &ZoneOptions {
        &self.options
    }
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

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ResolvedZoneMove {
    proposal: ZoneProposal,
    commander: Option<CommanderDesignationId>,
    destination: Zone,
    play_permission: Option<crate::game::state::ConsumedPlayPermission>,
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

    pub(crate) fn play_permission(&self) -> Option<&crate::game::state::ConsumedPlayPermission> {
        self.play_permission.as_ref()
    }

    pub(crate) fn controller(&self) -> Option<SeatId> {
        if self.proposal.destination == self.destination {
            self.proposal.controller
        } else {
            None
        }
    }
}

fn progress(
    proposals: Vec<ZoneProposal>,
    basis: ZoneBasis,
    options: ZoneOptions,
    accepted: Vec<DecisionReceipt>,
) -> Result<ZoneProgress, EventError> {
    if let Some(choice) = basis.next_choice(&proposals, &accepted)? {
        return Ok(ZoneProgress::Awaiting(ZoneContinuation {
            proposals,
            basis,
            options,
            accepted,
            choice,
        }));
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
                play_permission: None,
            })
            .collect(),
    );
    Ok(ZoneProgress::Complete(ZoneDraft {
        proposals,
        basis,
        options,
        accepted,
        resolved,
        kicked_entry: None,
    }))
}

/// Capture actual departures and prospective entry choices without mutation.
pub fn prepare_zone_change(
    state: &State,
    catalog: &Catalog,
    proposals: Vec<ZoneProposal>,
) -> Result<ZoneProgress, EventError> {
    prepare_zone_with_options(state, catalog, proposals, ZoneOptions::default())
}

pub fn prepare_zone_with_options(
    state: &State,
    catalog: &Catalog,
    proposals: Vec<ZoneProposal>,
    options: ZoneOptions,
) -> Result<ZoneProgress, EventError> {
    options.validate(state, catalog, &proposals)?;
    let basis = ZoneBasis::capture(state, catalog, &proposals)?;
    progress(proposals, basis, options, Vec::new())
}

pub fn validate_zone_continuation(
    state: &State,
    catalog: &Catalog,
    continuation: &ZoneContinuation,
) -> Result<(), EventError> {
    continuation
        .options
        .validate(state, catalog, &continuation.proposals)?;
    let basis = ZoneBasis::capture(state, catalog, &continuation.proposals)?;
    if basis != continuation.basis {
        return Err(EventError::Invalid(
            "zone departure or entry facts changed during decision",
        ));
    }
    basis.verify_prefix(&continuation.proposals, &continuation.accepted)?;
    if basis.next_choice(&continuation.proposals, &continuation.accepted)?
        != Some(continuation.choice)
    {
        return Err(EventError::Invalid(
            "zone continuation does not reproduce its offer",
        ));
    }
    Ok(())
}

pub fn resume_zone_change(
    state: &State,
    catalog: &Catalog,
    mut continuation: ZoneContinuation,
    selection: ZoneSelection,
) -> Result<ZoneProgress, EventError> {
    validate_zone_continuation(state, catalog, &continuation)?;
    if !continuation.choice.kind.accepts(selection) {
        return Err(EventError::Invalid(
            "zone answer is outside the actual choice",
        ));
    }
    continuation.accepted.push(DecisionReceipt {
        choice: continuation.choice,
        selected: selection,
    });
    progress(
        continuation.proposals,
        continuation.basis,
        continuation.options,
        continuation.accepted,
    )
}

struct ZonePublication {
    from: Option<ObjectRef>,
    origin: Zone,
    destination: Zone,
    definition: CardId,
    observes_entry: bool,
    departing_controller: Option<SeatId>,
    kicked_entry: Option<EventId>,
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
            departing_controller: None,
            kicked_entry: None,
        })
    }

    fn publish(
        self,
        state: &mut State,
        catalog: &Catalog,
        to: ObjectRef,
        before: Option<crate::game::layers::CharacteristicFacts>,
    ) -> Result<EventId, EventError> {
        self.publish_with_cause(state, catalog, to, before, None, None)
    }

    fn publish_with_cause(
        self,
        state: &mut State,
        catalog: &Catalog,
        to: ObjectRef,
        before: Option<crate::game::layers::CharacteristicFacts>,
        equipped: Option<bool>,
        cause: Option<EventId>,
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
        let participants = if super::has_event_time(state) {
            let controller = if self.origin == Zone::Battlefield {
                self.departing_controller.ok_or(EventError::Invalid(
                    "battlefield movement lacks its pre-commit controller",
                ))?
            } else {
                arrived.controller
            };
            Some(super::event_context::ZoneChangeParticipants { owner: arrived.owner, controller })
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
        let commander = if catalog.schema_version() >= 5 && self.destination == Zone::Battlefield {
            arrived
                .commander
                .map(|designation| crate::game::combat::DeclaredCommander {
                    designation,
                    owner: arrived.owner,
                })
        } else {
            None
        };
        let kind = EventKind::ZoneChanged {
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
                mana_value,
                kicked_entry: self.kicked_entry,
                commander,
                ..super::ZoneDetails::departure(participants, before, is_token, equipped)
            }),
        };
        let event = if let Some(cause) = cause {
            super::emit_caused(state, cause, kind)?
        } else {
            emit(state, kind)?
        };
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

pub(crate) fn commit_permitted_zone_change(
    state: &mut State,
    catalog: &Catalog,
    mut draft: ZoneDraft,
    permission: crate::game::state::ConsumedPlayPermission,
) -> Result<Vec<ZoneArrival>, EventError> {
    let [movement] = draft.resolved.0.as_mut_slice() else {
        return Err(EventError::Invalid("a play grant binds one actual arrival"));
    };
    if movement.origin() != Zone::Exile
        || !matches!(movement.destination(), Zone::Stack | Zone::Battlefield)
        || movement.reference() != permission.object()
        || movement.controller() != Some(permission.actor())
        || super::event_at(state, permission.cause()).is_none()
        || !state.valid_play_permission_departure(&permission)
    {
        return Err(EventError::Invalid(
            "play grant does not bind this exile departure",
        ));
    }
    let original = permission.object();
    movement.play_permission = Some(permission);
    commit_zone_change_with_demands(
        state,
        catalog,
        draft,
        BTreeMap::from([(original, DepartureDemand::default())]),
    )
}

pub(crate) fn validate_permitted_zone_arrival(
    state: &State,
    permission: &crate::game::state::ConsumedPlayPermission,
    arrival: EventId,
    successor: ObjectRef,
) -> Result<(), EventError> {
    if !state.play_permission_consumed(permission) {
        return Err(EventError::Invalid(
            "played exile permission is not an actual spent grant",
        ));
    }
    let departure = super::departure(state, permission.object()).ok_or(EventError::Invalid(
        "spent grant lacks its exact original exile departure",
    ))?;
    let occurred = super::event_at(state, arrival).ok_or(EventError::Invalid(
        "spent grant lacks its actual arrival event",
    ))?;
    let card = state.object(successor)?;
    let parent = occurred.cause.and_then(|id| super::event_at(state, id));
    let child_of_grant = occurred.cause == Some(permission.cause())
        || parent.is_some_and(|row| row.cause == Some(permission.cause())
            && matches!(&row.kind, EventKind::EntryLifePaid {seat,..} if *seat == permission.actor()));
    if departure.before.origin != Zone::Exile
        || departure.event != arrival
        || departure.arrival != successor
        || card.controller != permission.actor()
        || card.zone != departure.destination
        || !child_of_grant
        || !matches!(&occurred.kind,
            EventKind::ZoneChanged {origin:Zone::Exile, destination:Zone::Stack | Zone::Battlefield, to:Some(target),..}
                if *target == successor)
    {
        return Err(EventError::Invalid(
            "spent grant does not match the committed exact arrival",
        ));
    }
    Ok(())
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
    commit_zone_transaction(
        state,
        catalog,
        draft,
        requests,
        attachment,
        entry_requirement,
        |_| Ok(()),
    )
}

pub(super) fn commit_zone_change_before_publication(
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    together: impl FnOnce(&mut State) -> Result<(), EventError>,
) -> Result<Vec<ZoneArrival>, EventError> {
    commit_zone_transaction(
        state,
        catalog,
        draft,
        BTreeMap::new(),
        None,
        super::EntryRequirement::Normal,
        together,
    )
}

fn merge_entry_counters(
    placed: &mut Vec<super::entry_precommit::EntryCounters>,
    incoming: super::entry_precommit::EntryCounters,
) -> Result<(), EventError> {
    if incoming.amount == 0 {
        return Ok(());
    }
    if let Some(existing) = placed
        .iter_mut()
        .find(|existing| existing.kind == incoming.kind)
    {
        existing.amount = existing
            .amount
            .checked_add(incoming.amount)
            .ok_or(EventError::Invalid("entry counter result overflow"))?;
    } else {
        placed.push(incoming);
    }
    Ok(())
}

fn build_entry_counter_updates(
    state: &State,
    object: ObjectRef,
    placed: &[super::entry_precommit::EntryCounters],
) -> Result<Vec<super::CounterAmountUpdate>, EventError> {
    let card = state.object(object)?;
    let mut updates = Vec::with_capacity(placed.len());
    for counters in placed {
        let before = card
            .counters
            .get(super::counter_name(counters.kind))
            .copied()
            .unwrap_or(0);
        let after = before
            .checked_add(counters.amount)
            .ok_or(EventError::Invalid("entry counter count overflow"))?;
        updates.push(super::CounterAmountUpdate {
            object,
            counter: counters.kind,
            before,
            after,
        });
    }
    Ok(updates)
}

fn commit_zone_transaction(
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    mut requests: DepartureRequests,
    attachment: Option<(&AuraEnchant, PreparedAuraAttachment)>,
    entry_requirement: super::EntryRequirement,
    together: impl FnOnce(&mut State) -> Result<(), EventError>,
) -> Result<Vec<ZoneArrival>, EventError> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("events.zone_commit");
    if ZoneBasis::capture(state, catalog, &draft.proposals)? != draft.basis {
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

    let mut entries = Vec::with_capacity(draft.basis.prior.len());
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
        let proposal = ZoneProposal {
            destination,
            ..movement.proposal
        };
        let plan = prepare_entry_plan(state, catalog, &proposal, before)?;
        let keyword_counter = plan.as_ref().and_then(EntryPlan::keyword_counter);
        let result = if let Some(plan) = &plan {
            plan.result(draft.accepted.iter().filter_map(|receipt| {
                (receipt.choice.object == proposal.object && !receipt.choice.kind.is_commander())
                    .then_some(receipt.selected)
            }))?
        } else {
            EntryResult::default()
        };
        entries.push((plan.map(|entry| entry.controller), result, keyword_counter));
        let mut publication = ZonePublication::plan(
            catalog,
            Some(before.object),
            before.origin,
            destination,
            &before.definition,
            true,
        )?;
        publication.kicked_entry = draft.kicked_entry;
        if super::has_event_time(state) {
            if before.origin == Zone::Battlefield {
                publication.departing_controller = Some(before.controller);
            }
            if matches!(before.origin, Zone::Hand | Zone::Library | Zone::Exile)
                && matches!(movement.destination(), Zone::Hand | Zone::Library | Zone::Exile)
            {
                requests.entry(before.object)
                    .or_insert_with(|| (DepartureCause::Move, DepartureDemand::default()));
            }
        }
        publications.push(publication);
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
    let mut paid = Vec::with_capacity(entries.len());
    for &(controller, result, _) in &entries {
        let event = if result.life_paid > 0 {
            let controller =
                controller.ok_or(EventError::Invalid("entry payment has no authorized actor"))?;
            Some(super::life::apply_entry_life_payment(
                state,
                catalog,
                controller,
                result.life_paid,
                draft.options.cause,
            )?)
        } else {
            None
        };
        paid.push(event);
    }
    let arrived = state.commit_resolved_zone_moves(&draft.resolved)?;
    if arrived.len() != publications.len() {
        return Err(EventError::Invalid("zone commit is missing an arrival"));
    }
    if let Some((_, prepared)) = attachment {
        let [object] = arrived.as_slice() else {
            return Err(EventError::Invalid("Aura has no actual new incarnation"));
        };
        match prepared.recipient {
            crate::game::state::AttachmentTarget::Object(target) => state.attach_to_object(*object, target)?,
            crate::game::state::AttachmentTarget::Player(target) => state.attach_to_player(catalog, *object, target)?,
        }
    }
    let mut installed_counters = Vec::with_capacity(arrived.len());
    for ((&object, &(_, entry, keyword_counter)), movement) in
        arrived.iter().zip(&entries).zip(draft.resolved.movements())
    {
        if entry.tapped
            || entry_requirement == super::EntryRequirement::Tapped
            || draft.options.enters_tapped.contains(&movement.reference())
        {
            state.set_tapped(object, true)?;
        }
        if let Some(color) = entry.color {
            state.install_entry_color(object, color)?;
        }
        let mut placed = Vec::with_capacity(3);
        if let Some(counters) = entry.counters {
            merge_entry_counters(&mut placed, counters)?;
        }
        // Slice 7C: carry kicked keyword counters into the same multi-counter entry commit.
        if let Some(keyword) = keyword_counter {
            merge_entry_counters(&mut placed, keyword)?;
        }
        if let Some(counter) = draft
            .options
            .entry_counters
            .iter()
            .find(|row| row.object == movement.reference())
        {
            let facts = crate::game::layers::current_characteristics(state, catalog, object)
                .map_err(EventError::Dependency)?
                .ok_or(EventError::Invalid(
                    "conditional entry counter lacks actual arrived characteristics",
                ))?;
            if facts.has_type(counter.required_type) {
                merge_entry_counters(
                    &mut placed,
                    super::entry_precommit::EntryCounters {
                        kind: counter.kind,
                        amount: counter.count,
                    },
                )?;
            }
        }
        let updates = build_entry_counter_updates(state, object, &placed)?;
        if !updates.is_empty() {
            state.commit_counter_amounts(&updates)?;
        }
        installed_counters.push(placed);
    }
    crate::game::layers::prune_stale_modifiers(state);
    together(state)?;
    super::destruction_regeneration::prune_regeneration_shields(state);

    let mut results = Vec::with_capacity(arrived.len());
    for (((((object, departure), publication), counters), payment), movement) in arrived
        .into_iter()
        .zip(draft.basis.prior)
        .zip(publications)
        .zip(installed_counters)
        .zip(paid)
        .zip(draft.resolved.movements())
    {
        let destination = publication.destination;
        let cause = payment
            .or_else(|| movement.play_permission().map(|grant| grant.cause()))
            .or(draft.options.cause);
        let before_facts = observations.facts(departure.object);
        let before_equipped = observations.equipped(departure.object);
        let event = publication.publish_with_cause(
            state,
            catalog,
            object,
            before_facts,
            before_equipped,
            cause,
        )?;
        for counters in counters {
            super::entry::record_entry_counters(
                state,
                object,
                event,
                counters.kind,
                counters.amount,
            )?;
        }
        if let Some(capture) = captures.remove(&departure.object) {
            record_captured(
                state,
                capture,
                event,
                destination,
                object,
                catalog.schema_version() >= 5,
            )?;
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
    let ZoneProgress::Complete(draft) = prepare_zone_change(state, catalog, vec![proposal])? else {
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
    move_zones_for_cost(state,catalog,vec![(proposal,cause,demand)])?.pop()
        .ok_or(EventError::Invalid("paid zone transaction did not produce an arrival"))
}

pub fn move_zones_for_cost(
    state:&mut State,catalog:&Catalog,costs:Vec<(ZoneProposal,DepartureCause,DepartureDemand)>,
) -> Result<Vec<ZoneArrival>,EventError> {
    let mut proposals=Vec::with_capacity(costs.len());
    let mut requests=BTreeMap::new();
    for (proposal,cause,demand) in costs {
        if !matches!(cause, DepartureCause::PaidCost {..} | DepartureCause::SelectedPaidCost {..})
            || requests.insert(proposal.object,(cause,demand)).is_some() {
            return Err(EventError::Invalid("cost movements require distinct authenticated paid choices"));
        }
        proposals.push(proposal);
    }
    let ZoneProgress::Complete(draft) = prepare_zone_change(state, catalog, proposals)? else {
        return Err(EventError::Unsupported(
            "paid zone movement still requires an owner choice",
        ));
    };
    commit_zone_change_inner(
        state,
        catalog,
        draft,
        requests,
        None,
        super::EntryRequirement::Normal,
    )
}
pub(super) fn move_zone_with_entry(
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
    entry: super::EntryRequirement,
) -> Result<ZoneArrival, EventError> {
    let ZoneProgress::Complete(draft) = prepare_zone_change(state, catalog, vec![proposal])? else {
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
    let ZoneProgress::Complete(draft) = prepare_zone_change(state, catalog, proposals)? else {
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

/// Bind a leaving spell to its exact accepted cast method while the stack
/// entry still authenticates the originating receipt.
pub fn move_stack_spell_zone(
    state: &mut State,
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
    proposal: ZoneProposal,
) -> Result<ZoneArrival, EventError> {
    use crate::game::artifacts::cast_permissions::CastMethod;
    use crate::game::scheduler::{StackKind, stack};
    if entry.object.kind != StackKind::Spell
        || entry.object.source != Some(proposal.object)
        || proposal.origin != Zone::Stack
        || !stack(state).iter().any(|actual| actual == entry)
    {
        return Err(EventError::Invalid(
            "stack departure lacks its exact active spell",
        ));
    }
    let proposal = if entry
        .paid_cost
        .as_ref()
        .is_some_and(|paid| paid.declaration.cast_method == CastMethod::Flashback)
    {
        ZoneProposal {
            destination: Zone::Exile,
            controller: None,
            ..proposal
        }
    } else {
        proposal
    };
    let cause = if catalog.schema_version() >= 5 {
        entry.action_announcement
    } else {
        None
    };
    let ZoneProgress::Complete(draft) = prepare_zone_with_options(
        state,
        catalog,
        vec![proposal],
        ZoneOptions {
            cause,
            ..ZoneOptions::default()
        },
    )?
    else {
        return Err(EventError::Unsupported(
            "leaving stack spell still requires a zone choice",
        ));
    };
    commit_stack_spell_zone(state, catalog, entry, draft)?
        .pop()
        .ok_or(EventError::Invalid(
            "stack departure has no committed arrival",
        ))
}

pub(crate) fn commit_stack_spell_zone(
    state: &mut State,
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
    mut draft: ZoneDraft,
) -> Result<Vec<ZoneArrival>, EventError> {
    use crate::game::scheduler::{StackKind, stack};
    let [movement] = draft.resolved.movements() else {
        return Err(EventError::Invalid(
            "one resolving spell must bind one zone movement",
        ));
    };
    if entry.object.kind != StackKind::Spell
        || movement.origin() != Zone::Stack
        || entry.object.source != Some(movement.reference())
        || !stack(state).iter().any(|current| current == entry)
        || (movement.destination() == Zone::Battlefield && stack(state).last() != Some(entry))
    {
        return Err(EventError::Invalid(
            "zone draft differs from its active resolving spell",
        ));
    }
    if catalog.schema_version() >= 5 {
        draft.options.cause = entry.action_announcement;
        if movement.destination() == Zone::Battlefield
            && let Some(paid) = entry
                .paid_cost
                .as_ref()
                .filter(|paid| paid.declaration.kicker_paid)
        {
            let cast = entry
                .action_announcement
                .ok_or(EventError::Invalid("kicked entry lacks its cast receipt"))?;
            if paid.payer != entry.object.controller
                || paid.announced_source.id != movement.reference().id
                || paid.announced_source.incarnation.checked_add(1)
                    != Some(movement.reference().incarnation)
                || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
                || !matches!(super::event_at(state, cast).map(|row| &row.kind),
                    Some(EventKind::SpellCast { seat, source, ability, spent, kicker_paid: true, .. })
                        if *seat == paid.payer && *source == movement.reference()
                            && ability == &paid.ability && *spent == paid.mana_spent)
            {
                return Err(EventError::Invalid(
                    "kicked entry differs from its exact paid cast",
                ));
            }
            draft.kicked_entry = Some(cast);
        }
    }
    commit_zone_change(state, catalog, draft)
}

fn publish_external_arrivals(
    state: &mut State,
    catalog: &Catalog,
    arrivals: &[ObjectRef],
    publications: Vec<ZonePublication>,
    token_creator: Option<SeatId>,
) -> Result<Vec<EventId>, EventError> {
    reserve_publications(state, &publications)?;
    let observations = capture_zone_before(state, catalog, &[])?;
    let events = arrivals
        .iter()
        .copied()
        .zip(publications)
        .map(|(reference, publication)| publication.publish(state, catalog, reference, None))
        .collect::<Result<Vec<_>, _>>()?;
    if let Some(creator) = token_creator {
        let actual = arrivals
            .iter()
            .copied()
            .zip(events.iter().copied())
            .collect::<Vec<_>>();
        super::turn_occurrences::record_created_tokens(state, creator, &actual)?;
    }
    publish_zone_subscriptions(state, catalog, observations, &events)?;
    Ok(events)
}

fn publish_existing_arrival(
    state: &mut State,
    catalog: &Catalog,
    from: Option<ObjectRef>,
    origin: Zone,
    to: ObjectRef,
) -> Result<EventId, EventError> {
    if super::has_event_time(state) {
        return Err(EventError::Unsupported("native V6 moves require the canonical zone transaction"));
    }
    let card = state.object(to)?;
    let publication = ZonePublication::plan(
        catalog,
        from,
        origin,
        card.zone,
        &card.definition,
        !card.face_down && !card.phased_out,
    )?;
    publish_external_arrivals(state, catalog, &[to], vec![publication], None)?
        .pop()
        .ok_or(EventError::Invalid("zone arrival has no actual event"))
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
    publish_token_entries_with_creator(state, catalog, arrivals, None)
}

/// Called by an actual V-next token creation operation with its bound creator.
pub fn publish_created_token_entries(
    state: &mut State,
    catalog: &Catalog,
    creator: SeatId,
    arrivals: &[ObjectRef],
) -> Result<Vec<EventId>, EventError> {
    publish_token_entries_with_creator(state, catalog, arrivals, Some(creator))
}

fn publish_token_entries_with_creator(
    state: &mut State,
    catalog: &Catalog,
    arrivals: &[ObjectRef],
    creator: Option<SeatId>,
) -> Result<Vec<EventId>, EventError> {
    let mut seen = BTreeSet::new();
    let mut publications = Vec::with_capacity(arrivals.len());
    for &reference in arrivals {
        let card = state.object(reference)?;
        if card.zone != Zone::Battlefield
            || card.kind != crate::game::state::ObjectKind::Token
            || creator.is_some_and(|creator| creator != card.owner)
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
    publish_external_arrivals(state, catalog, arrivals, publications, creator)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::cast_permissions::CastPermission;
    use crate::game::artifacts::entry::EntryRule;
    use crate::game::artifacts::{AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, ManaCost};
    use crate::game::state::ObjectId;

    fn card_with_abilities(id: &str, abilities: Vec<AbilityDefinition>) -> CardDefinition {
        CardDefinition {
            id: id.into(),
            name: id.into(),
            card_types: Vec::new(),
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: "oracle".into(),
                rulings_source_hash: "rulings".into(),
                card_program_fingerprint: "fp".into(),
                commander_legal: true,
            },
        }
    }

    fn ability(id: &str, kind: AbilityKind) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        }
    }

    #[test]
    fn discard_actor_tracks_opponent_origin_and_omits_when_none() {
        let object = ObjectRef {
            id: ObjectId(3),
            incarnation: 1,
        };
        let owner = SeatId(0);
        let opponent = SeatId(1);
        let base = ZoneProposal {
            object,
            origin: Zone::Hand,
            owner,
            destination: Zone::Graveyard,
            controller: None,
            discard_actor: None,
        };
        assert!(!base.is_opponent_discard());
        assert!(serde_json::to_value(base).unwrap().get("discard_actor").is_none());

        let self_discard = base.with_discard_actor(owner).unwrap();
        assert!(!self_discard.is_opponent_discard());

        let opp_discard = base.with_discard_actor(opponent).unwrap();
        assert!(opp_discard.is_opponent_discard());
        let restored: ZoneProposal =
            serde_json::from_slice(&serde_json::to_vec(&opp_discard).unwrap()).unwrap();
        assert_eq!(restored, opp_discard);

        let non_hand = ZoneProposal {
            origin: Zone::Battlefield,
            ..base
        };
        assert!(non_hand.with_discard_actor(opponent).is_err());
    }

    #[test]
    fn madness_discard_redirect_preserves_metadata_and_fails_closed() {
        let cost = ManaCost {
            generic: 1,
            colored: [0, 0, 1, 0, 0, 0],
        };
        let wrong_cost = ManaCost {
            generic: 2,
            colored: [0, 0, 1, 0, 0, 0],
        };
        let zero_cost = ManaCost {
            generic: 0,
            colored: [0; 6],
        };

        let ordinary = card_with_abilities("plain", Vec::new());
        assert_eq!(madness_discard_redirect(&ordinary).unwrap(), None);

        let matched = card_with_abilities(
            "fiery",
            vec![
                ability(
                    "madness-entry",
                    AbilityKind::Entry {
                        rule: EntryRule::MadnessDiscard { mana: cost },
                    },
                ),
                ability(
                    "madness-cast",
                    AbilityKind::CastPermission {
                        permission: CastPermission::Madness { mana: cost },
                    },
                ),
            ],
        );
        let redirect = madness_discard_redirect(&matched).unwrap().unwrap();
        assert_eq!(redirect.mana, cost);
        assert_eq!(redirect.entry_ability, "madness-entry");
        assert_eq!(redirect.cast_ability.as_deref(), Some("madness-cast"));

        let mismatched = card_with_abilities(
            "bad-cost",
            vec![
                ability(
                    "madness-entry",
                    AbilityKind::Entry {
                        rule: EntryRule::MadnessDiscard { mana: cost },
                    },
                ),
                ability(
                    "madness-cast",
                    AbilityKind::CastPermission {
                        permission: CastPermission::Madness { mana: wrong_cost },
                    },
                ),
            ],
        );
        assert!(madness_discard_redirect(&mismatched).is_err());

        let zero = card_with_abilities(
            "zero",
            vec![ability(
                "madness-entry",
                AbilityKind::Entry {
                    rule: EntryRule::MadnessDiscard { mana: zero_cost },
                },
            )],
        );
        assert!(madness_discard_redirect(&zero).is_err());
    }
}
