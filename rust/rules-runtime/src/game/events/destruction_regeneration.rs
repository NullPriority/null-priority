//! Shared destruction preparation, finite regeneration and actual departures.

use super::replacement_order::{
    self, Application, Candidate, EventPath, ReplacementClass, RuleOccurrence,
};
use super::tap::{CommittedTapCause, TapPlan, append_committed_tap, publish_tap_observers};
use super::zone::commit_zone_change_before_publication;
use super::{
    Event, EventError, EventId, EventKind, ZoneArrival, ZoneDraft, ZoneOptions, ZoneProgress,
    ZoneProposal, emit, emit_caused, event_at, prepare_zone_with_options, tail,
};
use crate::game::artifacts::recipient::RegenerationPolicy;
use crate::game::artifacts::{CardType, Catalog, Keyword, Operation};
use crate::game::combat;
use crate::game::layers::current_characteristics;
use crate::game::scheduler::{StackEntry, StackKind, apnap_order, stack};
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
            if row.created.0 == 0 || row.expires_in_turn == 0 || !active.insert(row.created) {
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
            let EventKind::RegenerationShieldCreated {
                subject,
                expires_in_turn,
                slot,
                creator,
                ..
            } = created.kind
            else {
                return Err(EventError::Invalid(
                    "shield receipt is not a regeneration grant",
                ));
            };
            let announced = created.cause.and_then(|cause| {
                journal
                    .binary_search_by_key(&cause, |event| event.id)
                    .ok()
                    .map(|index| &journal[index].kind)
            });
            if subject != row.subject
                || expires_in_turn != row.expires_in_turn
                || !matches!(announced, Some(EventKind::AbilityActivated {seat,targets,..})
                    if *seat == creator && targets.get(usize::from(slot)) == Some(&Target::Object { object: subject }))
            {
                return Err(EventError::Invalid(
                    "shield receipt lost its exact authorized target",
                ));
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

pub(crate) fn validate_regeneration_targets(state: &State) -> Result<(), EventError> {
    for shield in &state.events.regeneration.0 {
        if state.object(shield.subject)?.zone != Zone::Battlefield {
            return Err(EventError::Invalid(
                "regeneration shield retained a departed incarnation",
            ));
        }
    }
    Ok(())
}

/// The first admitted grant is a checked activated ability with one exact
/// announced target and a fixed Regenerate operation at its live cursor.
pub fn grant_regeneration_shield(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
) -> Result<EventId, EventError> {
    let binding = &entry.object;
    let Some(Target::Object { object: subject }) = binding.targets.get(slot).copied() else {
        return Err(EventError::Invalid(
            "regeneration lacks its announced object",
        ));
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
    if stack(state).last() != Some(entry)
        || !entry.targets_checked
        || binding.kind != StackKind::ActivatedAbility
        || !catalog
            .card(&binding.program.card)
            .is_some_and(|card| card.abilities.iter().any(|member| member.id == ability.id))
        || !matches!(ability.instructions.get(entry.instruction), Some(Operation::Regenerate { target }) if usize::from(*target) == slot)
    {
        return Err(EventError::Invalid(
            "regeneration needs the exact resolving instruction",
        ));
    }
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
    let Some(facts) =
        current_characteristics(state, catalog, subject).map_err(EventError::Dependency)?
    else {
        return Err(EventError::Invalid("regeneration target is no longer live"));
    };
    if facts.zone != Zone::Battlefield || !facts.has_type(CardType::Creature) {
        return Err(EventError::Invalid(
            "regeneration target is no longer a creature",
        ));
    }
    let expires_in_turn = state.turn_sequence();
    let slot = u16::try_from(slot)
        .map_err(|_| EventError::Invalid("regeneration target slot overflow"))?;
    let event = emit_caused(
        state,
        cause,
        EventKind::RegenerationShieldCreated {
            subject,
            creator: binding.controller,
            stack: entry.id,
            slot,
            expires_in_turn,
        },
    )?;
    state.events.regeneration.0.push(Shield {
        created: event,
        subject,
        expires_in_turn,
    });
    Ok(event)
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Replaced {
    proposal: DestructionProposal,
    shield: Shield,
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
    zone: Option<ZoneDraft>,
    replaced: Vec<Replaced>,
}

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct DestructionOutcome {
    pub arrivals: Vec<ZoneArrival>,
    pub regenerated: Vec<ObjectRef>,
}

pub fn prepare_destructions(
    state: &State,
    catalog: &Catalog,
    proposals: Vec<DestructionProposal>,
    companions: Vec<ZoneProposal>,
) -> Result<DestructionDraft, EventError> {
    let turn = state.turn_sequence();
    let turn_order = apnap_order(state);
    let mut companion_subjects = BTreeSet::new();
    for movement in &companions {
        if !matches!(movement.destination, Zone::Graveyard | Zone::Command)
            || !companion_subjects.insert(movement.object)
        {
            return Err(EventError::Invalid(
                "destruction companion must have one unconditional destination",
            ));
        }
    }
    let mut seen = BTreeSet::new();
    let mut moves = Vec::new();
    let mut candidates = Vec::new();
    let mut replacements = BTreeMap::new();
    for (index, &proposal) in proposals.iter().enumerate() {
        if !seen.insert(proposal.subject)
            || proposal
                .cause
                .event()
                .is_some_and(|event| event_at(state, event).is_none())
        {
            return Err(EventError::Invalid(
                "unexpected duplicate destruction subject or missing cause",
            ));
        }
        if companion_subjects.contains(&proposal.subject) {
            // A genuine non-destruction SBA already moves this exact subject.
            continue;
        }
        let card = state.object(proposal.subject)?;
        let facts = current_characteristics(state, catalog, proposal.subject)
            .map_err(EventError::Dependency)?
            .filter(|facts| facts.zone == Zone::Battlefield)
            .ok_or(EventError::Invalid("destruction lacks a current permanent"))?;
        let is_lethal_sba = match proposal.cause {
            DestructionCause::Effect { .. } => true,
            DestructionCause::LethalDamage => facts.toughness.is_some_and(|value| {
                value > 0 && i64::from(value) <= i64::from(card.marked_damage)
            }),
            DestructionCause::Deathtouch => {
                facts.toughness.is_some_and(|value| value > 0) && card.deathtouch_damage
            }
        };
        if !is_lethal_sba {
            return Err(EventError::Invalid(
                "destruction SBA does not match its actual lethal state",
            ));
        }
        if facts.has_keyword(Keyword::Indestructible) {
            continue;
        }
        if matches!(proposal.cause, DestructionCause::Effect { .. })
            && card
                .counters
                .get("shield")
                .is_some_and(|&amount| amount > 0)
        {
            return Err(EventError::Unsupported(
                "shield counter destruction replacement is not admitted",
            ));
        }
        let shield = if proposal.regeneration == RegenerationPolicy::Allowed {
            state.events.regeneration.first_for(proposal.subject, turn)
        } else {
            None
        };
        if let Some(shield) = shield {
            // Stock counts equivalent shields created in the same turn. A
            // deterministic first exact receipt consumes exactly one of them.
            let rule = RuleOccurrence::Receipt {
                event: shield.created,
            };
            let application = Application {
                event: EventPath {
                    root: EventId(index as u64 + 1),
                    members: Vec::new(),
                },
                rule,
            };
            candidates.push(Candidate {
                application: application.clone(),
                affected: card.controller,
                class: ReplacementClass::Other,
                optional: false,
                shared_use: None,
            });
            replacements.insert(
                application,
                Replaced {
                    proposal,
                    shield,
                    controller: card.controller,
                    was_tapped: card.tapped,
                    marked_damage: card.marked_damage,
                    deathtouch_damage: card.deathtouch_damage,
                },
            );
        } else {
            moves.push(ZoneProposal::for_object(
                state,
                proposal.subject,
                Zone::Graveyard,
                None,
            )?);
        }
    }

    let mut applied = BTreeSet::new();
    let mut replaced = Vec::new();
    while applied.len() < candidates.len() {
        let offer =
            replacement_order::next_offer(candidates.iter().cloned(), &turn_order, &applied)?
                .ok_or(EventError::Invalid(
                    "regeneration candidate lost its affected player",
                ))?;
        let selected = offer.forced().ok_or(EventError::Unsupported(
            "competing destruction replacement choices",
        ))?;
        replaced.push(
            *replacements
                .get(&selected.application)
                .ok_or(EventError::Invalid(
                    "regeneration choice lacks its affected occurrence",
                ))?,
        );
        applied.insert(selected.application.clone());
    }
    moves.extend(companions.iter().copied());
    if proposals
        .iter()
        .all(|proposal| !matches!(proposal.cause, DestructionCause::Effect { .. }))
    {
        // The ordinary SBA plan already publishes its merged members in
        // exact object order. Effect batches keep their supplied row order.
        moves.sort_by_key(|movement| movement.object);
    }
    let zone = if moves.is_empty() {
        None
    } else {
        let cause = if catalog.schema_version() >= 5 {
            proposals.iter().find_map(|proposal| proposal.cause.event())
        } else {
            None
        };
        let ZoneProgress::Complete(draft) = prepare_zone_with_options(
            state,
            catalog,
            moves,
            ZoneOptions {
                cause,
                ..ZoneOptions::default()
            },
        )?
        else {
            return Err(EventError::Unsupported(
                "destruction has an additional destination replacement choice",
            ));
        };
        Some(draft)
    };
    Ok(DestructionDraft {
        revision: state.revision(),
        turn,
        apnap: turn_order,
        proposals,
        companions,
        zone,
        replaced,
    })
}

pub fn commit_destructions(
    state: &mut State,
    catalog: &Catalog,
    draft: DestructionDraft,
) -> Result<DestructionOutcome, EventError> {
    if prepare_destructions(
        state,
        catalog,
        draft.proposals.clone(),
        draft.companions.clone(),
    )? != draft
    {
        return Err(EventError::Invalid("destruction draft is stale"));
    }
    let mut taps = Vec::with_capacity(draft.replaced.len());
    for row in &draft.replaced {
        taps.push(TapPlan::prepare(
            state,
            catalog,
            row.proposal.subject,
            true,
        )?);
        combat::validate_removal_from_combat(state, row.proposal.subject)
            .map_err(EventError::Dependency)?;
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
    let mut applied = Vec::new();
    let mut apply_regeneration = |state: &mut State| {
        for (row, tap) in draft.replaced.iter().zip(&taps) {
            let subject = row.proposal.subject;
            state.events.regeneration.consume(row.shield)?;
            if tap.is_some() {
                state.set_tapped(subject, true)?;
            }
            state.clear_regeneration_damage(subject)?;
            let removed =
                combat::remove_from_combat(state, subject).map_err(EventError::Dependency)?;
            applied.push(removed);
        }
        Ok(())
    };
    let arrivals = if let Some(zone) = draft.zone {
        commit_zone_change_before_publication(state, catalog, zone, apply_regeneration)?
    } else {
        apply_regeneration(state)?;
        Vec::new()
    };

    let mut regenerated = Vec::new();
    for ((row, tap), removed_from_combat) in draft.replaced.iter().zip(taps).zip(applied) {
        let subject = row.proposal.subject;
        let kind = EventKind::RegenerationApplied {
            subject,
            shield: row.shield.created,
            cause: row.proposal.cause,
            marked_damage: row.marked_damage,
            deathtouch_damage: row.deathtouch_damage,
            removed_from_combat,
        };
        let consumed = if let Some(cause) = row.proposal.cause.event() {
            emit_caused(state, cause, kind)?
        } else {
            emit(state, kind)?
        };
        if let Some(tap) = tap {
            let cause = CommittedTapCause::Regeneration { receipt: consumed };
            let event = append_committed_tap(state, &tap, cause)?;
            publish_tap_observers(state, catalog, event, &tap, cause)?;
        }
        regenerated.push(subject);
    }
    Ok(DestructionOutcome {
        arrivals,
        regenerated,
    })
}
