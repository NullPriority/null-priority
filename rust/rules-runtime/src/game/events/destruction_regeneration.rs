//! Shared destruction preparation, finite regeneration and actual departures.

use super::library_disclosure::emit_optional_cause;
use super::replacement_order::{
    self, Application, Candidate, EventPath, ReplacementClass, RuleOccurrence,
    require_nonzero_event,
};
use super::tap::{CommittedTapCause, TapPlan, append_committed_tap, publish_tap_observers};
use super::zone::commit_zone_change_before_publication_with_demands;
use super::{
    CounterAmountUpdate, DepartureDemand, Event, EventError, EventId, EventKind, ZoneArrival,
    ZoneDraft, ZoneOptions, ZoneProgress, ZoneProposal, emit_caused, event_at,
    prepare_zone_with_options, tail,
};
use crate::game::artifacts::instruction::DeathExileScope;
use crate::game::artifacts::recipient::RegenerationPolicy;
use crate::game::artifacts::{AbilityKind, CardType, Catalog, CounterKind, Keyword, Operation};
use crate::game::combat;
use crate::game::layers::{CharacteristicRead, current_characteristics};
use crate::game::scheduler::{
    SchedulerEvent, StackDisclosureBasis, StackEntry, StackKind, apnap_order, stack,
};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::Target;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum DestructionCause {
    Effect { event: Option<EventId> },
    LethalDamage,
    Deathtouch,
}

impl DestructionCause {
    fn event(self) -> Option<EventId> {
        match self {
            Self::Effect { event } => event,
            Self::LethalDamage | Self::Deathtouch => None,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DestructionProposal {
    pub subject: ObjectRef,
    pub cause: DestructionCause,
    pub regeneration: RegenerationPolicy,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct Shield {
    created: EventId,
    subject: ObjectRef,
    expires_in_turn: u64,
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(transparent)]
pub(super) struct RegenerationState(Vec<Shield>);

impl RegenerationState {
    pub(super) fn is_empty(&self) -> bool {
        self.0.is_empty()
    }

    pub(super) fn validate(&self, journal: &[Event]) -> Result<(), EventError> {
        if self.0.is_empty() {
            return Ok(());
        }
        if self
            .0
            .windows(2)
            .any(|pair| pair[0].created >= pair[1].created)
        {
            return Err(EventError::Invalid(
                "regeneration shield creation order is stale",
            ));
        }
        let mut active = BTreeSet::new();
        for row in &self.0 {
            if require_nonzero_event(
                row.created,
                "duplicate or invalid active regeneration shield",
            )
            .is_err()
                || row.expires_in_turn == 0
                || !active.insert(row.created)
            {
                return Err(EventError::Invalid(
                    "duplicate or invalid active regeneration shield",
                ));
            }
            let Some(created) = journal
                .binary_search_by_key(&row.created, |event| event.id)
                .ok()
                .map(|index| &journal[index])
            else {
                return Err(EventError::Invalid(
                    "active regeneration shield lacks its creation receipt",
                ));
            };
            let (subject, expires_in_turn, creator, slot, controlled_creature) = match &created.kind {
                EventKind::RegenerationShieldCreated { subject, expires_in_turn, creator, slot, .. } =>
                    (*subject, *expires_in_turn, *creator, Some(*slot), false),
                EventKind::RegenerationSourceShieldCreated { subject, expires_in_turn, creator, controlled_creature, .. } =>
                    (*subject, *expires_in_turn, *creator, None, controlled_creature.as_ref().is_some_and(|facts|
                        facts.reference == *subject && facts.controller == *creator
                            && facts.zone == Zone::Battlefield && facts.has_type(CardType::Creature))),
                _ => return Err(EventError::Invalid("shield receipt is not a regeneration grant")),
            };
            let announced = created.cause.and_then(|cause| {
                journal
                    .binary_search_by_key(&cause, |event| event.id)
                    .ok()
                    .map(|index| &journal[index].kind)
            });
            let valid_recipient = match announced {
                Some(EventKind::AbilityActivated { seat, source, targets, .. })
                | Some(EventKind::SpellCast { seat, source, targets, .. })
                    if *seat == creator =>
                {
                    match slot {
                        Some(slot) => targets.get(usize::from(slot)) == Some(&Target::Object { object: subject }),
                        None => targets.is_empty() && (controlled_creature || *source == subject),
                    }
                }
                Some(EventKind::Scheduler(SchedulerEvent::StackAdded {
                    controller, ..
                })) if *controller == creator && created.cause.is_some() => true,
                _ => false,
            };
            if subject != row.subject || expires_in_turn != row.expires_in_turn || !valid_recipient {
                return Err(EventError::Invalid("shield receipt lost its exact authorized recipient"));
            }
        }
        if journal.iter().any(|row| {
            matches!(row.kind,
            EventKind::RegenerationApplied { shield, .. } if active.contains(&shield))
        }) {
            return Err(EventError::Invalid(
                "spent regeneration shield cannot remain active",
            ));
        }
        Ok(())
    }

    pub(super) fn validate_turn(&self, turn: u64) -> Result<(), EventError> {
        if self.0.iter().any(|shield| shield.expires_in_turn != turn) {
            return Err(EventError::Invalid(
                "active regeneration shield is outside its turn",
            ));
        }
        Ok(())
    }

    fn first_for(&self, subject: ObjectRef, turn: u64) -> Option<Shield> {
        self.0
            .iter()
            .find(|row| row.subject == subject && row.expires_in_turn == turn)
            .copied()
    }

    fn consume(&mut self, shield: Shield) -> Result<(), EventError> {
        let index = self
            .0
            .binary_search_by_key(&shield.created, |row| row.created)
            .map_err(|_| EventError::Invalid("regeneration shield was already consumed"))?;
        if self.0[index] != shield {
            return Err(EventError::Invalid("regeneration shield changed subjects"));
        }
        self.0.remove(index);
        Ok(())
    }
}

pub fn expire_regeneration_shields(state: &mut State) {
    state.regeneration_prohibited.clear();
    let turn = state.turn_sequence();
    state
        .events
        .regeneration
        .0
        .retain(|row| row.expires_in_turn > turn);
}

pub(crate) fn prune_regeneration_shields(state: &mut State) {
    let mut shields = std::mem::take(&mut state.events.regeneration.0);
    shields.retain(|row| {
        state
            .object(row.subject)
            .is_ok_and(|card| card.zone == Zone::Battlefield)
    });
    state.events.regeneration.0 = shields;
}

/// Incarnation-scoped death-replacement-with-exile mark (for `Operation::DamageWithDeathExile`).
///
/// Tracks an exact `ObjectRef` incarnation whose death during `expires_in_turn`
/// is replaced with exile.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeathExileMark {
    pub subject: ObjectRef,
    pub scope: DeathExileScope,
    pub expires_in_turn: u64,
}

/// Returns `true` if `subject` (exact incarnation) has an active death-to-exile mark for `turn`.
#[allow(dead_code)]
pub fn has_death_exile_mark(marks: &[DeathExileMark], subject: ObjectRef, turn: u64) -> bool {
    marks
        .iter()
        .any(|mark| mark.subject == subject && mark.expires_in_turn == turn)
}

/// Records an incarnation-scoped death-to-exile mark for `turn`.
///
/// Returns `true` if a new mark was inserted, or `false` if an identical mark
/// for `(subject, scope, turn)` was already present.
#[allow(dead_code)]
pub fn mark_death_exile(
    marks: &mut Vec<DeathExileMark>,
    subject: ObjectRef,
    scope: DeathExileScope,
    expires_in_turn: u64,
) -> bool {
    let entry = DeathExileMark {
        subject,
        scope,
        expires_in_turn,
    };
    if marks.contains(&entry) {
        return false;
    }
    marks.push(entry);
    true
}

/// Removes death-to-exile marks that have expired on or before `turn`.
#[allow(dead_code)]
pub fn expire_death_exile_marks(marks: &mut Vec<DeathExileMark>, turn: u64) {
    marks.retain(|mark| mark.expires_in_turn > turn);
}

/// Removes death-to-exile marks whose incarnation is no longer live on the battlefield.
#[allow(dead_code)]
pub fn prune_death_exile_marks(state: &State, marks: &mut Vec<DeathExileMark>) {
    marks.retain(|mark| {
        state
            .object(mark.subject)
            .is_ok_and(|card| card.zone == Zone::Battlefield)
    });
}

fn contains_regenerate_op(ops: &[Operation], target_slot: Option<usize>) -> bool {
    ops.iter().any(|op| match (target_slot, op) {
        (Some(slot), Operation::Regenerate { target }) => usize::from(*target) == slot,
        (None, Operation::RegenerateSource | Operation::RegenerateSourceAttachment { .. }) => true,
        (_, Operation::Sequence { body }) => contains_regenerate_op(body, target_slot),
        (
            _,
            Operation::Conditional {
                then_body,
                else_body,
                ..
            },
        ) => {
            contains_regenerate_op(then_body, target_slot)
                || contains_regenerate_op(else_body, target_slot)
        }
        _ => false,
    })
}

pub(super) fn validate_source_regeneration_receipts(
    journal: &[Event],
    catalog: &Catalog,
) -> Result<(), EventError> {
    for event in journal {
        let EventKind::RegenerationSourceShieldCreated {
            subject, creator, stack, ref controlled_creature, ..
        } = event.kind else { continue; };
        if controlled_creature.as_ref().is_some_and(|facts|
            facts.reference != subject || facts.controller != creator
                || facts.zone != Zone::Battlefield || !facts.has_type(CardType::Creature))
        {
            return Err(EventError::Invalid("cohort regeneration lost its qualifying creature snapshot"));
        }
        if catalog.schema_version() < 6 {
            return Err(EventError::Invalid("source regeneration receipt requires artifact schema 6"));
        }
        let Some(activation) = event.cause else {
            return Err(EventError::Invalid("source regeneration lacks its activation provenance"));
        };
        let cause = journal.binary_search_by_key(&activation, |candidate| candidate.id).ok()
            .map(|position| &journal[position].kind);
        match cause {
            Some(EventKind::AbilityActivated { seat, source, ability, targets, .. })
            | Some(EventKind::SpellCast { seat, source, ability, targets, .. }) => {
                let is_spell = matches!(cause, Some(EventKind::SpellCast { .. }));
                let mut placements = journal.iter().filter(|row| matches!(
                    row.kind,
                    EventKind::Scheduler(SchedulerEvent::StackAdded { stack: placed, .. }) if placed == stack
                ));
                let placed = placements.next().is_some_and(|row| {
                    activation < row.id && row.id < event.id
                        && matches!(&row.kind,
                            EventKind::Scheduler(SchedulerEvent::StackAdded {
                                controller, disclosure: Some(disclosure), ..
                            }) if *controller == creator && disclosure.source == *source
                                && (controlled_creature.is_some() || disclosure.source == subject)
                                && disclosure.program.ability.as_deref() == Some(ability.as_str())
                                && (if is_spell {
                                    true
                                } else {
                                    disclosure.basis == StackDisclosureBasis::PublicActivation { event: activation }
                                }))
                });
                if !placed || placements.next().is_some() {
                    return Err(EventError::Invalid("source regeneration changed its exact activated stack item"));
                }
                if *seat != creator || (controlled_creature.is_none() && *source != subject) || !targets.is_empty()
                    || !catalog.ability(ability).is_some_and(|authorized| {
                        let kind_ok = if is_spell {
                            matches!(authorized.kind, AbilityKind::Spell | AbilityKind::OverloadedSpell { .. } | AbilityKind::CleavedSpell { .. } | AbilityKind::AwakenedSpell { .. })
                        } else {
                            matches!(authorized.kind, AbilityKind::Activated { .. })
                        };
                        kind_ok && if controlled_creature.is_some() {
                            authorized.instructions == [Operation::RegenerateControlledCreatures]
                        } else {
                            contains_regenerate_op(&authorized.instructions, None)
                        }
                    })
                {
                    return Err(EventError::Invalid("source regeneration receipt changed its exact admitted ability"));
                }
            }
            Some(EventKind::Scheduler(SchedulerEvent::StackAdded {
                stack: placed,
                controller,
                disclosure: Some(disclosure),
            })) => {
                if controlled_creature.is_some() || *placed != stack || *controller != creator || disclosure.source != subject {
                    return Err(EventError::Invalid("source regeneration changed its exact triggered stack item"));
                }
                let Some(ability_id) = disclosure.program.ability.as_deref() else {
                    return Err(EventError::Invalid("source regeneration lacks its triggered ability"));
                };
                if !catalog.ability(ability_id).is_some_and(|authorized| {
                    matches!(authorized.kind, AbilityKind::Triggered { .. })
                        && contains_regenerate_op(&authorized.instructions, None)
                }) {
                    return Err(EventError::Invalid("source regeneration receipt changed its exact admitted ability"));
                }
            }
            _ => {
                return Err(EventError::Invalid("source regeneration lacks its activation provenance"));
            }
        }
    }
    Ok(())
}

pub(crate) fn validate_regeneration_targets(state: &State) -> Result<(), EventError> {
    for (index, subject) in state.regeneration_prohibited.iter().enumerate() {
        if state.object(*subject)?.zone != Zone::Battlefield
            || state.regeneration_prohibited[..index].contains(subject)
        {
            return Err(EventError::Invalid("regeneration prohibition has stale or duplicate subject"));
        }
    }
    for shield in &state.events.regeneration.0 {
        if state.object(shield.subject)?.zone != Zone::Battlefield {
            return Err(EventError::Invalid(
                "regeneration shield retained a departed incarnation",
            ));
        }
    }
    Ok(())
}

/// Create a shield for the exactly announced object of a targeted activation.
pub fn grant_regeneration_shield(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
) -> Result<EventId, EventError> {
    grant_regeneration(state, catalog, entry, Some(slot))?
        .ok_or(EventError::Invalid("regeneration target is no longer live"))
}

/// Create a shield for the original activating occurrence if it is still present.
pub fn grant_source_regeneration_shield(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, EventError> {
    grant_regeneration(state, catalog, entry, None).map(|created| created.is_some())
}

/// Create a shield for the live attached host of an untargeted activation if it is still present.
///
/// NOTE: `events.rs` does not yet define `EventKind::RegenerationAttachedShieldCreated`
/// (nor re-export this helper for `effects::attached_permanent`), so this currently emits
/// `EventKind::RegenerationSourceShieldCreated` with `subject: host`.
#[allow(dead_code)]
pub(super) fn grant_attached_regeneration_shield(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    host: ObjectRef,
) -> Result<bool, EventError> {
    grant_regeneration_with_subject(state, catalog, entry, RegenerationRecipient::Attached(host))
        .map(|created| created.is_some())
}

enum RegenerationRecipient {
    Target(usize),
    Source,
    Attached(ObjectRef),
    ControlledCreature(crate::game::layers::CharacteristicFacts),
}

pub fn grant_controlled_regeneration_shields(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
) -> Result<bool, EventError> {
    // Capture the entire qualifying roster before publishing any shield.
    let read = CharacteristicRead::new(state, catalog);
    let mut creatures = Vec::new();
    for card in state.battlefield().filter(|card| !card.phased_out) {
        if let Some(facts) = read.current(card.reference()).map_err(EventError::Dependency)?
            && facts.controller == entry.object.controller && facts.has_type(CardType::Creature)
        {
            creatures.push(facts);
        }
    }
    let mut created = false;
    for creature in creatures {
        created |= grant_regeneration_with_subject(state, catalog, entry,
            RegenerationRecipient::ControlledCreature(creature))?.is_some();
    }
    Ok(created)
}

fn grant_regeneration(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target_slot: Option<usize>,
) -> Result<Option<EventId>, EventError> {
    let recipient = target_slot.map_or(RegenerationRecipient::Source, RegenerationRecipient::Target);
    grant_regeneration_with_subject(state, catalog, entry, recipient)
}

fn grant_regeneration_with_subject(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipient: RegenerationRecipient,
) -> Result<Option<EventId>, EventError> {
    let binding = &entry.object;
    let mut target_slot = None;
    let mut controlled_creature = None;
    let subject = match recipient {
        RegenerationRecipient::Target(slot) => match binding.targets.get(slot).copied() {
            Some(Target::Object { object }) => {
                target_slot = Some(slot);
                object
            }
            _ => return Err(EventError::Invalid("regeneration lacks its announced object")),
        },
        RegenerationRecipient::Attached(host) => {
            let source = binding
                .source
                .ok_or(EventError::Invalid("regeneration lacks its activating source"))?;
            if !state.object(source).is_ok_and(|card| {
                card.zone == Zone::Battlefield
                    && !card.phased_out
                    && card.attached_to
                        == Some(crate::game::state::AttachmentTarget::Object(host))
            }) {
                return Ok(None);
            }
            host
        }
        RegenerationRecipient::Source => binding
            .source
            .ok_or(EventError::Invalid("regeneration lacks its activating source"))?,
        RegenerationRecipient::ControlledCreature(facts) => {
            let subject = facts.reference;
            controlled_creature = Some(facts);
            subject
        }
    };
    let Some(ability) = binding
        .program
        .ability
        .as_deref()
        .and_then(|id| catalog.ability(id))
    else {
        return Err(EventError::Invalid(
            "regeneration lacks its authored ability",
        ));
    };
    let authored_instruction = match (target_slot, ability.instructions.get(entry.instruction)) {
        (Some(slot), Some(op)) => contains_regenerate_op(std::slice::from_ref(op), Some(slot)),
        (None, Some(op)) => {
            binding.targets.is_empty() && if controlled_creature.is_some() {
                matches!(binding.kind, StackKind::Spell | StackKind::ActivatedAbility)
                    && *op == Operation::RegenerateControlledCreatures
            } else {
                contains_regenerate_op(std::slice::from_ref(op), None)
            }
        }
        _ => false,
    };
    let matching_kind = matches!(
        (&binding.kind, &ability.kind),
        (StackKind::ActivatedAbility, AbilityKind::Activated { .. })
            | (
                StackKind::Spell,
                AbilityKind::Spell
                    | AbilityKind::OverloadedSpell { .. }
                    | AbilityKind::CleavedSpell { .. }
                    | AbilityKind::AwakenedSpell { .. }
            )
            | (StackKind::TriggeredAbility, AbilityKind::Triggered { .. })
    );
    if stack(state).last() != Some(entry)
        || !entry.targets_checked
        || !matching_kind
        || !catalog
            .card(&binding.program.card)
            .is_some_and(|card| card.abilities.iter().any(|member| member.id == ability.id))
        || !authored_instruction
    {
        return Err(EventError::Invalid(
            "regeneration needs the exact resolving instruction",
        ));
    }
    let cause = match binding.kind {
        StackKind::ActivatedAbility => {
            let cause = entry.action_announcement.ok_or(EventError::Invalid(
                "regeneration lacks an actual activation receipt",
            ))?;
            if !matches!(event_at(state, cause).map(|row| &row.kind), Some(EventKind::AbilityActivated {
                seat, source, ability: id, targets, ..
            }) if *seat == binding.controller && Some(*source) == binding.source && id == &ability.id && targets == &binding.targets)
            {
                return Err(EventError::Invalid(
                    "regeneration activation receipt changed its exact source or target",
                ));
            }
            cause
        }
        StackKind::Spell => {
            let cause = entry.action_announcement.ok_or(EventError::Invalid(
                "regeneration lacks an actual spell cast receipt",
            ))?;
            if !matches!(event_at(state, cause).map(|row| &row.kind), Some(EventKind::SpellCast {
                seat, source, ability: id, targets, ..
            }) if *seat == binding.controller && Some(*source) == binding.source && id == &ability.id && targets == &binding.targets)
            {
                return Err(EventError::Invalid(
                    "regeneration spell cast receipt changed its exact source or target",
                ));
            }
            cause
        }
        StackKind::TriggeredAbility => {
            let receipt = entry.trigger_occurrence.ok_or(EventError::Invalid(
                "regeneration lacks an actual trigger occurrence receipt",
            ))?;
            let announced = entry.public_announcement.ok_or(EventError::Invalid(
                "regeneration lacks an actual trigger stack announcement",
            ))?;
            let Some(event) = event_at(state, announced) else {
                return Err(EventError::Invalid(
                    "regeneration trigger stack announcement is missing",
                ));
            };
            if event.cause != Some(receipt.cause)
                || !matches!(&event.kind, EventKind::Scheduler(SchedulerEvent::StackAdded {
                    stack, controller, disclosure: Some(disclosure),
                }) if *stack == entry.id
                    && *controller == binding.controller
                    && Some(disclosure.source) == binding.source
                    && disclosure.program.ability.as_deref() == Some(ability.id.as_str()))
            {
                return Err(EventError::Invalid(
                    "regeneration trigger announcement changed its exact stack item",
                ));
            }
            announced
        }
    };
    let expires_in_turn = state.turn_sequence();
    let receipt = if let Some(slot) = target_slot {
        let Some(facts) = current_characteristics(state, catalog, subject).map_err(EventError::Dependency)? else {
            return Err(EventError::Invalid("regeneration target is no longer live"));
        };
        if facts.zone != Zone::Battlefield {
            return Err(EventError::Invalid("regeneration target is no longer on the battlefield"));
        }
        if matches!(
            ability.targets.get(slot),
            Some(crate::game::artifacts::TargetRequirement::Creature)
        ) && !facts.has_type(CardType::Creature)
        {
            return Err(EventError::Invalid("regeneration target is no longer a creature"));
        }
        let slot = u16::try_from(slot)
            .map_err(|_| EventError::Invalid("regeneration target slot overflow"))?;
        EventKind::RegenerationShieldCreated {
            subject, creator: binding.controller, stack: entry.id, slot, expires_in_turn,
        }
    } else {
        if !state.object(subject).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
            return Ok(None);
        }
        EventKind::RegenerationSourceShieldCreated {
            subject, creator: binding.controller, stack: entry.id, expires_in_turn,
            controlled_creature,
        }
    };
    let event = emit_caused(state, cause, receipt)?;
    state.events.regeneration.0.push(Shield {
        created: event,
        subject,
        expires_in_turn,
    });
    Ok(Some(event))
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct Replaced {
    proposal: DestructionProposal,
    replacement: DestructionReplacement,
    controller: SeatId,
    was_tapped: bool,
    marked_damage: u32,
    deathtouch_damage: bool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DestructionDraft {
    revision: u64,
    turn: u64,
    apnap: Vec<SeatId>,
    proposals: Vec<DestructionProposal>,
    companions: Vec<ZoneProposal>,
    selections: Vec<DestructionSelection>,
    zone: Option<ZoneDraft>,
    replaced: Vec<Replaced>,
}

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct DestructionOutcome {
    pub arrivals: Vec<ZoneArrival>,
    pub regenerated: Vec<ObjectRef>,
    pub umbra_protected: Vec<ObjectRef>,
    pub shield_protected: Vec<ObjectRef>,
}

impl DestructionOutcome {
    /// Returns the actual arrivals that correspond to a qualifying original
    /// proposal, excluding protected subjects, substituted Umbra Auras that
    /// were not in `proposals`, and duplicates, irrespective of destination
    /// (graveyard, exile, command, etc.).
    pub fn destroyed_matching_proposals(&self, proposals: &[DestructionProposal]) -> Vec<ZoneArrival> {
        let eligible: BTreeSet<ObjectRef> = proposals.iter().map(|proposal| proposal.subject).collect();
        let mut seen = BTreeSet::new();
        self.arrivals
            .iter()
            .filter(|arrival| {
                eligible.contains(&arrival.previous)
                    && !self.regenerated.contains(&arrival.previous)
                    && !self.umbra_protected.contains(&arrival.previous)
                    && !self.shield_protected.contains(&arrival.previous)
                    && seen.insert(arrival.previous)
            })
            .cloned()
            .collect()
    }
}

const SHIELD_COUNTER_RULE_ID: &str = "counter:shield";

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DestructionReplacement {
    Regeneration { shield: EventId },
    UmbraArmor { aura: ObjectRef, stamp: u64 },
    ShieldCounter,
}

enum DestructionDisposition {
    /// CR 702.12b: indestructible prevents destruction before replacement effects.
    PreventedByIndestructible,
    /// CR 614 / 616: one or more applicable replacement effects apply.
    Replaceable(Vec<(RuleOccurrence, DestructionReplacement)>),
    /// No replacement applied; move to graveyard or exile if a finality counter is present (CR 122.1h).
    DestroyTo(Zone),
}

fn shield_counter_replaces_cause(cause: DestructionCause) -> bool {
    // CR 122.1c: the destruction-replacement half of a shield counter applies
    // only to destruction caused by an effect, not to lethal/deathtouch SBAs
    // (which are instead protected by the damage-prevention half when allowed).
    matches!(cause, DestructionCause::Effect { .. })
}

/// Unified CR 701.8 / 614 / 122.1c / 122.1h destruction disposition classifier.
#[allow(clippy::too_many_arguments)]
fn classify_destruction_disposition(
    state: &State,
    catalog: &Catalog,
    read: &CharacteristicRead<'_>,
    proposal: DestructionProposal,
    facts: &crate::game::layers::CharacteristicFacts,
    turn: u64,
    used_shields: &BTreeSet<EventId>,
    used_shield_counters: &BTreeMap<ObjectRef, u32>,
    inherited: &BTreeSet<RuleOccurrence>,
) -> Result<DestructionDisposition, EventError> {
    if facts.has_keyword(Keyword::Indestructible) {
        return Ok(DestructionDisposition::PreventedByIndestructible);
    }
    let card = state.object(proposal.subject)?;
    let mut options = Vec::new();
    if proposal.regeneration == RegenerationPolicy::Allowed
        && !state.regeneration_prohibited.contains(&proposal.subject)
        && let Some(shield) = state.events.regeneration.0.iter().find(|shield| {
            shield.subject == proposal.subject
                && shield.expires_in_turn == turn
                && !used_shields.contains(&shield.created)
        })
    {
        options.push((
            RuleOccurrence::Receipt {
                event: shield.created,
            },
            DestructionReplacement::Regeneration {
                shield: shield.created,
            },
        ));
    }
    // CR 122.1c: shield counters replace destruction caused by an effect by
    // removing one shield counter instead of destroying (even if regeneration
    // is denied). Lethal/deathtouch SBA destruction is not an effect.
    let available_shield_counters = if state.rules_profile().edition()
        == crate::game::rules_profile::RulesEdition::StateAuthority
    {
        card.counters
            .get(CounterKind::Shield.name())
            .copied()
            .unwrap_or(0)
    } else {
        0
    };
    let spent_shield_counters = used_shield_counters
        .get(&proposal.subject)
        .copied()
        .unwrap_or(0);
    if shield_counter_replaces_cause(proposal.cause)
        && available_shield_counters > spent_shield_counters
    {
        options.push((
            RuleOccurrence::Artifact {
                provider: proposal.subject,
                ability: SHIELD_COUNTER_RULE_ID.into(),
            },
            DestructionReplacement::ShieldCounter,
        ));
    }
    if catalog.schema_version() >= 6 {
        for link in crate::game::attachments::current_umbra_sources(read, proposal.subject)
            .map_err(EventError::Dependency)?
        {
            let rule = RuleOccurrence::Artifact {
                provider: link.aura,
                ability: link.ability,
            };
            if link.wearer != proposal.subject || link.affected_controller != card.controller {
                return Err(EventError::Invalid(
                    "Umbra replacement belongs to a foreign wearer",
                ));
            }
            if !inherited.contains(&rule) {
                options.push((
                    rule,
                    DestructionReplacement::UmbraArmor {
                        aura: link.aura,
                        stamp: link.attachment_timestamp,
                    },
                ));
            }
        }
    }
    if !options.is_empty() {
        return Ok(DestructionDisposition::Replaceable(options));
    }
    // CR 122.1h / CR 702.84a: a permanent with a finality counter, unearthed status,
    // or an active death-to-exile mark put into a graveyard from the battlefield is exiled instead.
    Ok(DestructionDisposition::DestroyTo(
        destruction_destination_for_object(state, proposal.subject),
    ))
}

fn destruction_destination_for_object(state: &State, subject: ObjectRef) -> Zone {
    let unearthed = state
        .object(subject)
        .is_ok_and(|card| card.permanent_statuses().unearthed);
    let death_exile_marked =
        has_death_exile_mark(&state.death_exile_marks, subject, state.turn_sequence());
    destruction_destination(
        state.has_finality_counter(subject) || unearthed || death_exile_marked
            || super::has_leave_to_exile(state, subject),
    )
}

fn destruction_destination(has_finality_counter: bool) -> Zone {
    if has_finality_counter {
        Zone::Exile
    } else {
        Zone::Graveyard
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DestructionSelection {
    pub subject: ObjectRef,
    pub replacement: DestructionReplacement,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DestructionOption {
    pub label: String,
    pub selection: DestructionSelection,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DestructionChoice {
    pub actor: SeatId,
    pub options: Vec<DestructionOption>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DestructionContinuation {
    proposals: Vec<DestructionProposal>,
    companions: Vec<ZoneProposal>,
    selections: Vec<DestructionSelection>,
    choice: DestructionChoice,
    before: Vec<Replaced>,
}

impl DestructionContinuation {
    pub fn choice(&self) -> &DestructionChoice { &self.choice }
    pub fn proposals(&self) -> &[DestructionProposal] { &self.proposals }
    pub fn companions(&self) -> &[ZoneProposal] { &self.companions }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum DestructionProgress {
    Complete(DestructionDraft),
    Awaiting(DestructionContinuation),
}

struct DestructionLane {
    proposal: DestructionProposal,
    path: EventPath,
    inherited: BTreeSet<RuleOccurrence>,
}

pub fn prepare_destructions(
    state: &State, catalog: &Catalog, proposals: Vec<DestructionProposal>,
    companions: Vec<ZoneProposal>,
) -> Result<DestructionDraft, EventError> {
    let DestructionProgress::Complete(draft) = prepare_destruction_progress(state, catalog, proposals, companions)? else {
        return Err(EventError::Unsupported("destruction requires its exact replacement selection"));
    };
    Ok(draft)
}

pub fn prepare_destruction_progress(
    state: &State, catalog: &Catalog, proposals: Vec<DestructionProposal>,
    companions: Vec<ZoneProposal>,
) -> Result<DestructionProgress, EventError> {
    plan_destruction(state,catalog,proposals,companions,Vec::new())
}

pub fn validate_destruction_continuation(
    state:&State,catalog:&Catalog,held:&DestructionContinuation,
) -> Result<(),EventError> {
    let expected=plan_destruction(state,catalog,held.proposals.clone(),held.companions.clone(),held.selections.clone())?;
    if !matches!(expected,DestructionProgress::Awaiting(actual) if actual==*held) {
        return Err(EventError::Invalid("destruction replacement continuation is stale"));
    }
    Ok(())
}

pub fn resume_destruction(
    state:&State,catalog:&Catalog,mut held:DestructionContinuation, selection:DestructionSelection,
) -> Result<DestructionProgress,EventError> {
    validate_destruction_continuation(state,catalog,&held)?;
    if !held.choice.options.iter().any(|option| option.selection==selection) {
        return Err(EventError::Invalid("destruction replacement choice was not offered"));
    }
    held.selections.push(selection);
    plan_destruction(state,catalog,held.proposals,held.companions,held.selections)
}

fn plan_destruction(
    state:&State,catalog:&Catalog,proposals:Vec<DestructionProposal>,
    companions:Vec<ZoneProposal>, selections:Vec<DestructionSelection>,
) -> Result<DestructionProgress,EventError> {
    let turn=state.turn_sequence();
    let apnap=apnap_order(state);
    let read=CharacteristicRead::new(state,catalog);
    let mut companion_subjects=BTreeSet::new();
    for movement in &companions {
        if !matches!(movement.destination,Zone::Graveyard | Zone::Command)
            || !companion_subjects.insert(movement.object) {
            return Err(EventError::Invalid("destruction companion must have one unconditional destination"));
        }
    }
    let mut seen=BTreeSet::new();
    let mut lanes=Vec::new();
    for (index,&proposal) in proposals.iter().enumerate() {
        if !seen.insert(proposal.subject) || proposal.cause.event().is_some_and(|event| event_at(state,event).is_none()) {
            return Err(EventError::Invalid("unexpected duplicate destruction subject or missing cause"));
        }
        lanes.push(DestructionLane {
            proposal,
            path: EventPath{root:EventId(index as u64+1),members:Vec::new()},
            inherited:BTreeSet::new(),
        });
    }

    let mut moved=BTreeSet::new();
    let mut moves=Vec::new();
    let mut used_shields=BTreeSet::new();
    let mut used_shield_counters=BTreeMap::<ObjectRef, u32>::new();
    let mut replaced=Vec::new();
    let mut replay=selections.iter().copied();
    while !lanes.is_empty() {
        let mut waiting=Vec::new();
        let mut candidates=Vec::new();
        let mut replacements=BTreeMap::new();
        for lane in lanes {
            let proposal=lane.proposal;
            if companion_subjects.contains(&proposal.subject) || moved.contains(&proposal.subject) {
                continue;
            }
            let card=state.object(proposal.subject)?;
            let facts=read.current(proposal.subject).map_err(EventError::Dependency)?
                .filter(|facts|facts.zone==Zone::Battlefield)
                .ok_or(EventError::Invalid("destruction lacks a current permanent"))?;
            let actual=match proposal.cause {
                DestructionCause::Effect{..}=>true,
                DestructionCause::LethalDamage=>facts.toughness.is_some_and(|value|value>0 && i64::from(value)<=i64::from(card.marked_damage)),
                DestructionCause::Deathtouch=>facts.toughness.is_some_and(|value|value>0) && card.deathtouch_damage,
            };
            if !actual {return Err(EventError::Invalid("destruction SBA does not match actual lethal state"));}
            let options = match classify_destruction_disposition(
                state,
                catalog,
                &read,
                proposal,
                &facts,
                turn,
                &used_shields,
                &used_shield_counters,
                &lane.inherited,
            )? {
                DestructionDisposition::PreventedByIndestructible => continue,
                DestructionDisposition::DestroyTo(destination) => {
                    moved.insert(proposal.subject);
                    moves.push(ZoneProposal::for_object(state, proposal.subject, destination, None)?);
                    continue;
                }
                DestructionDisposition::Replaceable(options) => options,
            };
            for (rule,replacement) in options {
                let application=Application{event:lane.path.clone(),rule};
                candidates.push(Candidate {
                    application:application.clone(), affected:card.controller,class:ReplacementClass::Other,
                    optional:false, shared_use:None,
                });
                replacements.insert(application,Replaced {
                    proposal,replacement,controller:card.controller,was_tapped:card.tapped,
                    marked_damage:card.marked_damage,deathtouch_damage:card.deathtouch_damage,
                });
            }
            waiting.push(lane);
        }
        if waiting.is_empty() {
            break;
        }
        let offer=replacement_order::next_offer(candidates,&apnap,&BTreeSet::new())?
            .ok_or(EventError::Invalid("destruction replacement lost its exact affected player"))?;
        let selected=if let Some(forced)=offer.forced() {
            forced.clone()
        } else {
            let choice = DestructionChoice { actor:offer.actor, options:offer.choices.iter().map(|offered| {
                let actual=replacements.get(&offered.application).ok_or(EventError::Invalid("destruction choice is not on its exact member"))?;
                let selection=DestructionSelection{subject:actual.proposal.subject,replacement:actual.replacement};
                let label=match actual.replacement {
                    DestructionReplacement::Regeneration{..}=>"Use a regeneration shield".into(),
                    DestructionReplacement::ShieldCounter=>"Remove a shield counter".into(),
                    DestructionReplacement::UmbraArmor{aura,..}=>{
                        let card=state.object(aura)?;
                        let definition=catalog.card(&card.definition).ok_or(EventError::Invalid("Umbra source definition is absent"))?;
                        format!("Use umbra armor from {}",definition.name)
                    }
                };
                Ok(DestructionOption{label,selection})
            }).collect::<Result<Vec<_>,EventError>>()? };
            let Some(answer)=replay.next() else {
                return Ok(DestructionProgress::Awaiting(DestructionContinuation{
                    proposals,companions,selections,choice,before:replacements.into_values().collect(),
                }));
            };
            let Some(index)=choice.options.iter().position(|option|option.selection==answer) else {
                return Err(EventError::Invalid("supplied destruction replacement is not the current offer"));
            };
            offer.choices[index].clone()
        };
        let actual=replacements.remove(&selected.application)
            .ok_or(EventError::Invalid("destruction selection lost its exact member"))?;
        let index=waiting.iter().position(|lane|lane.path==selected.application.event)
            .ok_or(EventError::Invalid("destruction selection lost its staged lane"))?;
        let mut lane=waiting.remove(index);
        match actual.replacement {
            DestructionReplacement::Regeneration{shield} => { used_shields.insert(shield); }
            DestructionReplacement::ShieldCounter => {
                *used_shield_counters.entry(actual.proposal.subject).or_default() += 1;
            }
            DestructionReplacement::UmbraArmor{aura,..} => {
                // An already doomed Aura has one physical departure. Its
                // existing simultaneous destruction or departure retains its authority.
                if !moved.contains(&aura) && !companion_subjects.contains(&aura)
                    && !waiting.iter().any(|other|other.proposal.subject==aura) {
                    lane.inherited.insert(selected.application.rule);
                    lane.path.members.push(0);
                    lane.proposal=DestructionProposal{subject:aura,
                        cause:DestructionCause::Effect{event:actual.proposal.cause.event()},
                        regeneration:RegenerationPolicy::Allowed};
                    waiting.push(lane);
                }
            }
        }
        replaced.push(actual);
        lanes=waiting;
    }
    if replay.next().is_some() {return Err(EventError::Invalid("unused destruction replacement selection"));}
    moves.extend(companions.iter().copied());
    if proposals.iter().all(|proposal|!matches!(proposal.cause,DestructionCause::Effect{..})) {
        moves.sort_by_key(|movement|movement.object);
    }
    let zone=if moves.is_empty(){None}else{
        let cause=if catalog.schema_version()>=5 {proposals.iter().find_map(|proposal|proposal.cause.event())}else{None};
        let ZoneProgress::Complete(draft)=prepare_zone_with_options(state,catalog,moves,ZoneOptions{cause,..ZoneOptions::default()})? else {
            return Err(EventError::Unsupported("destruction has a separate destination replacement choice"));
        };
        Some(draft)
    };
    Ok(DestructionProgress::Complete(DestructionDraft{
        revision:state.revision(),turn,apnap,proposals,companions,selections,zone,replaced,
    }))
}

impl DestructionDraft {
    /// Commit this prepared destruction draft while retaining exact
    /// pre-departure facts for the demanded objects that actually depart.
    pub fn commit_with_demands(
        self,
        state: &mut State,
        catalog: &Catalog,
        demands: BTreeMap<ObjectRef, DepartureDemand>,
    ) -> Result<DestructionOutcome, EventError> {
        commit_destructions_with_demands(state, catalog, self, demands)
    }
}

fn filter_demands_for_zone(
    demands: BTreeMap<ObjectRef, DepartureDemand>,
    proposals: &[ZoneProposal],
) -> BTreeMap<ObjectRef, DepartureDemand> {
    if demands.is_empty() {
        return BTreeMap::new();
    }
    let moving: BTreeSet<ObjectRef> = proposals
        .iter()
        .map(|proposal| proposal.object)
        .collect();
    demands
        .into_iter()
        .filter(|(object, _)| moving.contains(object))
        .collect()
}

pub fn commit_destructions(
    state: &mut State,
    catalog: &Catalog,
    draft: DestructionDraft,
) -> Result<DestructionOutcome, EventError> {
    commit_destructions_with_demands(state, catalog, draft, BTreeMap::new())
}

pub fn commit_destructions_with_demands(
    state: &mut State,
    catalog: &Catalog,
    draft: DestructionDraft,
    demands: BTreeMap<ObjectRef, DepartureDemand>,
) -> Result<DestructionOutcome, EventError> {
    let expected = plan_destruction(
        state,
        catalog,
        draft.proposals.clone(),
        draft.companions.clone(),
        draft.selections.clone(),
    )?;
    if !matches!(expected, DestructionProgress::Complete(actual) if actual == draft) {
        return Err(EventError::Invalid("destruction draft is stale"));
    }
    let mut taps = Vec::with_capacity(draft.replaced.len());
    for row in &draft.replaced {
        let tap = if matches!(row.replacement, DestructionReplacement::Regeneration { .. }) {
            combat::validate_removal_from_combat(state, row.proposal.subject)
                .map_err(EventError::Dependency)?;
            TapPlan::prepare(state, catalog, row.proposal.subject, true)?
        } else {
            None
        };
        taps.push(tap);
    }
    if draft
        .replaced
        .len()
        .checked_add(taps.iter().flatten().count())
        .and_then(|count| tail(state).0.checked_add(count as u64))
        .is_none()
    {
        return Err(EventError::Invalid(
            "regeneration event allocation overflow",
        ));
    }
    let shield_counter_updates: Vec<CounterAmountUpdate> =
        super::counters::ordered_removal_updates(
            state,
            CounterKind::Shield,
            draft.replaced.iter().filter_map(|row| {
                matches!(row.replacement, DestructionReplacement::ShieldCounter)
                    .then_some(row.proposal.subject)
            }),
        )?;
    let mut applied = Vec::new();
    let mut apply_replacements = |state: &mut State| {
        state.commit_ordered_counter_amounts(&shield_counter_updates)?;
        for (row, tap) in draft.replaced.iter().zip(&taps) {
            let subject = row.proposal.subject;
            let removed = match row.replacement {
                DestructionReplacement::Regeneration { shield } => {
                    state.events.regeneration.consume(Shield {
                        created: shield,
                        subject,
                        expires_in_turn: draft.turn,
                    })?;
                    if tap.is_some() {
                        state.set_tapped(subject, true)?;
                    }
                    let removed = combat::remove_from_combat(state, subject)
                        .map_err(EventError::Dependency)?;
                    state.clear_regeneration_damage(subject)?;
                    removed
                }
                DestructionReplacement::UmbraArmor { .. } => {
                    state.clear_regeneration_damage(subject)?;
                    false
                }
                // CR 122.1c: removing a shield counter does not remove marked damage.
                DestructionReplacement::ShieldCounter => false,
            };
            applied.push(removed);
        }
        Ok(())
    };
    let arrivals = if let Some(zone) = draft.zone {
        let zone_demands = filter_demands_for_zone(demands, zone.proposals());
        commit_zone_change_before_publication_with_demands(
            state,
            catalog,
            zone,
            zone_demands,
            apply_replacements,
        )?
    } else {
        apply_replacements(state)?;
        Vec::new()
    };

    let mut regenerated = Vec::new();
    let mut umbra_protected = Vec::new();
    let mut shield_protected = Vec::new();
    for ((row, tap), removed_from_combat) in draft.replaced.iter().zip(taps).zip(applied) {
        let subject = row.proposal.subject;
        let kind = match row.replacement {
            DestructionReplacement::Regeneration { shield } => {
                regenerated.push(subject);
                EventKind::RegenerationApplied {
                    subject, shield, cause: row.proposal.cause, marked_damage: row.marked_damage,
                    deathtouch_damage: row.deathtouch_damage, removed_from_combat,
                }
            }
            DestructionReplacement::UmbraArmor { aura, stamp } => {
                umbra_protected.push(subject);
                EventKind::UmbraArmorApplied {
                    subject, aura, stamp, cause: row.proposal.cause, marked_damage: row.marked_damage,
                    deathtouch_damage: row.deathtouch_damage,
                    aura_departure: arrivals.iter().find(|arrival| arrival.previous == aura).map(|arrival| arrival.event),
                }
            }
            DestructionReplacement::ShieldCounter => {
                shield_protected.push(subject);
                EventKind::CounterRemoved {
                    subject,
                    counter: CounterKind::Shield.name().into(),
                    amount: 1,
                    payment: None, actor: None,
                }
            }
        };
        let consumed = emit_optional_cause(state, row.proposal.cause.event(), kind)?;
        if let Some(tap) = tap {
            let cause = CommittedTapCause::Regeneration { receipt: consumed };
            let event = append_committed_tap(state, &tap, cause)?;
            publish_tap_observers(state, catalog, event, &tap, cause)?;
        }
    }
    Ok(DestructionOutcome {
        arrivals,
        regenerated,
        umbra_protected,
        shield_protected,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn finality_counter_redirects_destruction_to_exile() {
        assert_eq!(destruction_destination(false), Zone::Graveyard);
        assert_eq!(destruction_destination(true), Zone::Exile);
    }

    #[test]
    fn shield_counter_replaces_effect_destruction_only() {
        assert!(shield_counter_replaces_cause(DestructionCause::Effect {
            event: None
        }));
        assert!(shield_counter_replaces_cause(DestructionCause::Effect {
            event: Some(EventId(5))
        }));
        assert!(!shield_counter_replaces_cause(DestructionCause::LethalDamage));
        assert!(!shield_counter_replaces_cause(DestructionCause::Deathtouch));
    }

    #[test]
    fn destruction_replacement_serde_roundtrips_all_variants() {
        let variants = [
            DestructionReplacement::Regeneration {
                shield: EventId(42),
            },
            DestructionReplacement::UmbraArmor {
                aura: ObjectRef {
                    id: crate::game::state::ObjectId(7),
                    incarnation: 2,
                },
                stamp: 99,
            },
            DestructionReplacement::ShieldCounter,
        ];
        for variant in variants {
            let encoded = serde_json::to_vec(&variant).unwrap();
            let decoded: DestructionReplacement = serde_json::from_slice(&encoded).unwrap();
            assert_eq!(decoded, variant);
        }
    }

    #[test]
    fn filter_demands_for_zone_keeps_only_departing_objects() {
        let departing = ObjectRef {
            id: crate::game::state::ObjectId(1),
            incarnation: 1,
        };
        let protected = ObjectRef {
            id: crate::game::state::ObjectId(2),
            incarnation: 1,
        };
        let expected_demand = DepartureDemand {
            effective: true,
            counters: true,
            ..DepartureDemand::default()
        };
        let demands = BTreeMap::from([
            (departing, expected_demand.clone()),
            (protected, DepartureDemand::default()),
        ]);
        let proposals = [ZoneProposal {
            object: departing,
            origin: Zone::Battlefield,
            owner: SeatId(1),
            destination: Zone::Graveyard,
            controller: None,
            discard_actor: None,
        }];
        let filtered = filter_demands_for_zone(demands, &proposals);
        assert_eq!(filtered.len(), 1);
        assert_eq!(filtered.get(&departing), Some(&expected_demand));
        assert!(!filtered.contains_key(&protected));
        assert!(filter_demands_for_zone(BTreeMap::new(), &proposals).is_empty());
    }

    #[test]
    fn death_exile_mark_matches_exact_incarnation_and_turn() {
        let first = ObjectRef {
            id: crate::game::state::ObjectId(10),
            incarnation: 1,
        };
        let second_incarnation = ObjectRef {
            id: crate::game::state::ObjectId(10),
            incarnation: 2,
        };
        let mut marks = Vec::new();

        assert!(mark_death_exile(
            &mut marks,
            first,
            DeathExileScope::TargetIncarnation,
            3,
        ));
        assert!(!mark_death_exile(
            &mut marks,
            first,
            DeathExileScope::TargetIncarnation,
            3,
        ));
        assert!(has_death_exile_mark(&marks, first, 3));
        assert!(!has_death_exile_mark(&marks, first, 4));
        assert!(!has_death_exile_mark(&marks, second_incarnation, 3));

        expire_death_exile_marks(&mut marks, 2);
        assert_eq!(marks.len(), 1);
        expire_death_exile_marks(&mut marks, 3);
        assert!(marks.is_empty());
    }

    #[test]
    fn death_exile_mark_serde_roundtrips() {
        let mark = DeathExileMark {
            subject: ObjectRef {
                id: crate::game::state::ObjectId(21),
                incarnation: 4,
            },
            scope: DeathExileScope::DealtCreatureIncarnations,
            expires_in_turn: 7,
        };
        let encoded = serde_json::to_vec(&mark).unwrap();
        let decoded: DeathExileMark = serde_json::from_slice(&encoded).unwrap();
        assert_eq!(decoded, mark);
    }

    #[test]
    fn death_exile_mark_redirects_destruction_to_exile() {
        let mut state = State::empty(
            "death-exile-disposition-test".into(),
            1,
            SeatId(0),
            crate::game::state::GameConfig::default(),
            [("p0".into(), 40), ("p1".into(), 40)],
        )
        .expect("empty state");
        let subject = ObjectRef {
            id: crate::game::state::ObjectId(33),
            incarnation: 1,
        };
        let other_incarnation = ObjectRef {
            id: crate::game::state::ObjectId(33),
            incarnation: 2,
        };
        let turn = state.turn_sequence();

        assert_eq!(
            destruction_destination_for_object(&state, subject),
            Zone::Graveyard
        );

        assert!(mark_death_exile(
            &mut state.death_exile_marks,
            subject,
            DeathExileScope::TargetIncarnation,
            turn + 1,
        ));
        assert_eq!(
            destruction_destination_for_object(&state, subject),
            Zone::Graveyard
        );

        assert!(mark_death_exile(
            &mut state.death_exile_marks,
            subject,
            DeathExileScope::TargetIncarnation,
            turn,
        ));
        assert_eq!(
            destruction_destination_for_object(&state, subject),
            Zone::Exile
        );
        assert_eq!(
            destruction_destination_for_object(&state, other_incarnation),
            Zone::Graveyard
        );
    }

    #[test]
    fn destroyed_matching_proposals_excludes_protected_and_substituted_auras() {
        let destroyed_gy = ObjectRef {
            id: crate::game::state::ObjectId(1),
            incarnation: 1,
        };
        let destroyed_exile = ObjectRef {
            id: crate::game::state::ObjectId(2),
            incarnation: 1,
        };
        let umbra_aura = ObjectRef {
            id: crate::game::state::ObjectId(3),
            incarnation: 1,
        };
        let protected_regen = ObjectRef {
            id: crate::game::state::ObjectId(4),
            incarnation: 1,
        };
        let protected_shield = ObjectRef {
            id: crate::game::state::ObjectId(5),
            incarnation: 1,
        };
        let protected_umbra = ObjectRef {
            id: crate::game::state::ObjectId(6),
            incarnation: 1,
        };
        let proposals = [
            DestructionProposal {
                subject: destroyed_gy,
                cause: DestructionCause::Effect { event: None },
                regeneration: RegenerationPolicy::Allowed,
            },
            DestructionProposal {
                subject: destroyed_exile,
                cause: DestructionCause::Effect { event: None },
                regeneration: RegenerationPolicy::Allowed,
            },
            DestructionProposal {
                subject: protected_regen,
                cause: DestructionCause::Effect { event: None },
                regeneration: RegenerationPolicy::Allowed,
            },
            DestructionProposal {
                subject: protected_shield,
                cause: DestructionCause::Effect { event: None },
                regeneration: RegenerationPolicy::Allowed,
            },
            DestructionProposal {
                subject: protected_umbra,
                cause: DestructionCause::Effect { event: None },
                regeneration: RegenerationPolicy::Allowed,
            },
        ];
        let arrival = |previous: ObjectRef, destination: Zone, id: u64| ZoneArrival {
            previous,
            object: ObjectRef {
                id: previous.id,
                incarnation: previous.incarnation + 1,
            },
            destination,
            event: EventId(id),
            departure: crate::game::events::zone::ZoneDeparture {
                object: previous,
                origin: Zone::Battlefield,
                definition: "card:test".into(),
                owner: SeatId(0),
                controller: SeatId(0),
                physical: None,
                commander: None,
                discard_actor: None,
            },
        };
        let outcome = DestructionOutcome {
            arrivals: vec![
                arrival(destroyed_gy, Zone::Graveyard, 1),
                arrival(destroyed_gy, Zone::Graveyard, 2),
                arrival(destroyed_exile, Zone::Exile, 3),
                arrival(umbra_aura, Zone::Graveyard, 4),
                arrival(protected_regen, Zone::Graveyard, 5),
                arrival(protected_shield, Zone::Graveyard, 6),
                arrival(protected_umbra, Zone::Graveyard, 7),
            ],
            regenerated: vec![protected_regen],
            umbra_protected: vec![protected_umbra],
            shield_protected: vec![protected_shield],
        };
        let counted = outcome.destroyed_matching_proposals(&proposals);
        let ids: Vec<ObjectRef> = counted.iter().map(|entry| entry.previous).collect();
        assert_eq!(ids, vec![destroyed_gy, destroyed_exile]);
    }
}
