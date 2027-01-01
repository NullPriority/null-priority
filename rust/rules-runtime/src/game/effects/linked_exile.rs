//! Executes `Operation::LinkedExileSetup` (CR 610.3 single-trigger duration
//! and CR 607.2a two-trigger linked abilities), plus immediate non-stack
//! source-departure returns for `scheduler/stabilization.rs` and optional
//! `next_end_step` delayed returns for `scheduler/execution.rs`.
//!
//! All link storage stays in `State::exile_links` (`state/exile_links.rs`) and
//! all zone movement runs through the ordinary `events::prepare_zone_with_options`
//! / `events::commit_zone_change_with_demands` pipeline.

pub(super) mod cohorts;

use crate::game::artifacts::Operation;
use std::collections::{BTreeMap, BTreeSet};

use super::bindings;
use super::zone_results;
use super::{
    EffectProgress, InstructionOutcome, cause, completed, effect_error, finish_zone_change,
    invalid_artifact, invalid_state,
};
use crate::game::artifacts::{CardType, Catalog};
use crate::game::layers;
use crate::game::artifacts::instruction::{
    LinkedBattlefieldSet, LinkedEntryCounter, LinkedExileSubject, LinkedReturnDestination, SameNameExileScope,
};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::events::{
    self, DepartureDemand, EventId, ZoneArrival, ZoneContinuation, ZoneOptions, ZoneProgress,
    ZoneProposal,
};
use crate::game::scheduler::{StackEntry, StackKind, Step};
use crate::game::state::{ExileLinkLifetime, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, Target};

/// Exact `(source, lifetime)` key for links drained after a return batch commits.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct LinkedReturnKey {
    pub(crate) source: ObjectRef,
    pub(crate) lifetime: ExileLinkLifetime,
}

/// Request describing one due delayed linked-exile return (e.g. `next_end_step`
/// slow blink executed at `Step::End`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct LinkedReturnRequest {
    pub(crate) source: ObjectRef,
    pub(crate) lifetime: ExileLinkLifetime,
    pub(crate) destination: LinkedReturnDestination,
    pub(crate) tapped: bool,
    pub(crate) controller: SeatId,
    pub(crate) entry_counters: Vec<LinkedEntryCounter>,
}

/// Outcome of an immediate CR 610.3 departure return or delayed `next_end_step`
/// linked-exile return batch.
///
/// Links for `links` are drained strictly after commit — never before an
/// awaiting entry replacement choice completes.
#[derive(Clone, Debug)]
pub(crate) enum LinkedReturnOutcome {
    None,
    Returned(Vec<ZoneArrival>),
    Awaiting {
        links: Vec<LinkedReturnKey>,
        continuation: ZoneContinuation,
    },
}

/// Returns true when `object` is currently on `Zone::Battlefield`.
///
/// Matches `State::require_battlefield_object` and CR 702.26d: phased-out
/// permanents remain on the battlefield and are not treated as departed.
fn source_on_battlefield(state: &State, object: ObjectRef) -> bool {
    state
        .object(object)
        .is_ok_and(|card| card.zone == Zone::Battlefield)
}

fn validate_subject(subject: &LinkedExileSubject, lifetime: ExileLinkLifetime) -> Result<(), Error> {
    match subject {
        LinkedExileSubject::SourceObject => Ok(()),
        LinkedExileSubject::AnnouncedOpponentNonlands | LinkedExileSubject::AnnouncedNonSagaNonlands => {
            if lifetime != ExileLinkLifetime::ReturnOnSourceDeparture {
                return Err(invalid_artifact("announced opponent exile requires source departure"));
            }
            Ok(())
        }
        LinkedExileSubject::GraveyardCreatures => {
            if lifetime != ExileLinkLifetime::LinkedSourceEffect {
                return Err(invalid_artifact("graveyard exile cohort requires linked source"));
            }
            Ok(())
        }
        LinkedExileSubject::ZoneEntrant => {
            if lifetime != ExileLinkLifetime::ReturnOnSourceDeparture {
                return Err(invalid_artifact("entrant link requires source departure"));
            }
            Ok(())
        }
        LinkedExileSubject::CombatDamageSource => {
            if lifetime != ExileLinkLifetime::LinkedSourceEffect {
                return Err(invalid_artifact("combat damage source blink requires linked source lifetime"));
            }
            Ok(())
        }
        LinkedExileSubject::SameNameNonlands { .. } => {
            if lifetime != ExileLinkLifetime::ReturnOnSourceDeparture {
                return Err(invalid_artifact("same-name linked exile requires a source-departure duration"));
            }
            Ok(())
        }
        LinkedExileSubject::DelayedBlinkSet { .. } => {
            if lifetime != ExileLinkLifetime::LinkedSourceEffect {
                return Err(invalid_artifact("delayed blink requires an independent cohort"));
            }
            Ok(())
        }
        LinkedExileSubject::BattlefieldSet { .. } => {
            if lifetime != ExileLinkLifetime::LinkedSourceEffect {
                return Err(invalid_artifact("battlefield-set linked exile requires linked source lifetime"));
            }
            Ok(())
        }
        LinkedExileSubject::Targets { slots } => {
            if slots.is_empty() {
                return Err(invalid_artifact(
                    "linked exile setup requires at least one target slot",
                ));
            }
            let mut seen = BTreeSet::new();
            for &slot in slots {
                if !seen.insert(slot) {
                    return Err(invalid_artifact(
                        "linked exile setup cannot repeat a target slot",
                    ));
                }
            }
            Ok(())
        }
    }
}

fn event_combat_damage_source(
    state: &State,
    entry: &StackEntry,
) -> Result<Option<ObjectRef>, Error> {
    if entry.object.kind != StackKind::TriggeredAbility || !entry.object.targets.is_empty() {
        return Err(invalid_artifact("combat damage source blink requires an untargeted trigger"));
    }
    let events::TriggerContext::Damage { event } = entry.trigger_context else {
        return Err(invalid_state("combat damage source blink requires a damage member receipt"));
    };
    if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
        return Err(invalid_state("combat damage source blink changed its damage occurrence"));
    }
    let Some(events::EventKind::Damage {
        combat: true, source, target: events::DamageTarget::Player(_), dealt,
        combat_source, ..
    }) = events::event_at(state, event).map(|row| &row.kind) else {
        return Err(invalid_state("combat damage source blink lacks the recorded combat damage"));
    };
    if *dealt == 0 || source.controller != entry.object.controller
        || !combat_source.as_ref().is_some_and(|facts| facts.creature)
    {
        return Err(invalid_state("combat damage source blink changed its creature or controller receipt"));
    }
    let reference = source.object.ok_or_else(|| invalid_state("combat damage source has no occurrence"))?;
    Ok(state.object(reference).is_ok_and(|card|
        card.zone == Zone::Battlefield && !card.phased_out
    ).then_some(reference))
}

fn same_name_nonland_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    scope: SameNameExileScope,
) -> Result<Vec<ZoneProposal>, Error> {
    if entry.object.kind != StackKind::TriggeredAbility || entry.object.targets.len() != 1 {
        return Err(invalid_artifact("same-name linked exile requires one announced trigger target"));
    }
    let Some(target) = bindings::current_bound_target(state, entry, 0)? else {
        return Ok(Vec::new());
    };
    let Target::Object { object: anchor } = target else {
        return Err(invalid_artifact("same-name linked exile needs a permanent anchor"));
    };
    let card = state.object(anchor).map_err(|error| effect_error(entry, error))?;
    if card.zone != Zone::Battlefield || card.phased_out {
        return Ok(Vec::new());
    }
    let read = layers::CharacteristicRead::new(state, catalog);
    let Some(anchor_facts) = read.current(anchor)? else {
        return Ok(Vec::new());
    };
    if anchor_facts.has_type(CardType::Land)
        || anchor_facts.controller == entry.object.controller
        || !state.player(anchor_facts.controller).is_ok_and(|player| player.in_game)
    {
        return Ok(Vec::new());
    }

    let mut proposals = Vec::new();
    for card in state.battlefield().filter(|card| !card.phased_out) {
        let object = card.reference();
        let Some(facts) = read.current(object)? else { continue };
        let eligible_controller = match scope {
            SameNameExileScope::Opponents =>
                facts.controller != entry.object.controller
                    && state.player(facts.controller).is_ok_and(|player| player.in_game),
            SameNameExileScope::AnchorController => facts.controller == anchor_facts.controller,
        };
        if eligible_controller && !facts.has_type(CardType::Land)
            && (object == anchor || crate::game::events::shares_public_name(&anchor_facts.name, &facts.name))
        {
            proposals.push(ZoneProposal::for_object(state, object, Zone::Exile, None)
                .map_err(|error| effect_error(entry, error))?);
        }
    }
    Ok(proposals)
}

/// Build the ordinary exile `ZoneProposal`s for `Operation::LinkedExileSetup`.
///
/// - Enforces schema v6+.
/// - Under CR 610.3 (`ExileLinkLifetime::ReturnOnSourceDeparture`):
///   - rejects `LinkedExileSubject::SourceObject` (cannot remain on battlefield
///     after exiling itself);
///   - returns an empty vector if the source left the battlefield before
///     resolution (no exile occurs);
///   - skips any target matching `source` itself.
/// - Under CR 607.2a (`ExileLinkLifetime::LinkedSourceEffect`):
///   - allows a departed source occurrence as long as `recognized_incarnation`
///     accepts it;
///   - supports both `$targets` and `$source.zone_object` self-blink.
pub(crate) fn linked_exile_setup_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    lifetime: ExileLinkLifetime,
    subject: &LinkedExileSubject,
) -> Result<Vec<ZoneProposal>, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state(
            "linked exile setup requires artifact schema 6",
        ));
    }
    validate_subject(subject, lifetime)?;
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("linked exile setup lost its source incarnation"))?;
    if !state.recognized_incarnation(source) {
        return Err(invalid_state(
            "linked exile setup references an unrecognized source incarnation",
        ));
    }

    match lifetime {
        ExileLinkLifetime::ReturnOnSourceDeparture => {
            if matches!(subject, LinkedExileSubject::SourceObject) {
                return Err(invalid_artifact(
                    "return_on_source_departure linked exile cannot target source_object",
                ));
            }
            // CR 610.3: if the source already left the battlefield before this
            // effect resolves, the specified duration event has already happened
            // and nothing is exiled.
            if !source_on_battlefield(state, source) {
                return Ok(Vec::new());
            }
        }
        ExileLinkLifetime::LinkedSourceEffect => {}
        ExileLinkLifetime::Encoded { .. } => {
            return Err(invalid_artifact("cipher requires its own encoding decision"));
        }
        ExileLinkLifetime::Champion { .. } => {
            return Err(invalid_artifact("champion links require the champion choice"));
        }
    }

    let mut seen_objects = BTreeSet::new();
    let mut proposals = Vec::new();
    match subject {
        LinkedExileSubject::AnnouncedOpponentNonlands | LinkedExileSubject::AnnouncedNonSagaNonlands => {
            return cohorts::announced_exile_proposals(
                state, catalog, entry, matches!(subject, LinkedExileSubject::AnnouncedNonSagaNonlands),
            );
        }
        LinkedExileSubject::GraveyardCreatures => {
            return cohorts::graveyard_creature_exile_proposals(state, catalog, entry);
        }
        LinkedExileSubject::ZoneEntrant => {
            let events::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
                return Err(invalid_state("entrant exile lacks its zone occurrence"));
            };
            if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
                || !matches!(events::event_at(state, event).map(|row| &row.kind),
                    Some(events::EventKind::ZoneChanged {
                        destination: Zone::Battlefield, to: Some(actual), entry: Some(facts), ..
                    }) if *actual == subject && facts.reference == subject && facts.has_type(CardType::Creature))
            {
                return Err(invalid_state("entrant exile changed its original creature arrival"));
            }
            if state.object(subject).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) {
                proposals.push(ZoneProposal::for_object(state, subject, Zone::Exile, None)
                    .map_err(|error| effect_error(entry, error))?);
            }
        }
        LinkedExileSubject::CombatDamageSource => {
            if let Some(object) = event_combat_damage_source(state, entry)? {
                proposals.push(ZoneProposal::for_object(state, object, Zone::Exile, None)
                    .map_err(|error| effect_error(entry, error))?);
            }
        }
        LinkedExileSubject::SameNameNonlands { scope } => {
            return same_name_nonland_proposals(state, catalog, entry, *scope);
        }
        LinkedExileSubject::DelayedBlinkSet { selection } => {
            return cohorts::delayed_blink_proposals(state, catalog, entry, *selection);
        }
        LinkedExileSubject::BattlefieldSet { selection } => {
            if !matches!(entry.object.kind, StackKind::TriggeredAbility)
                || !entry.object.targets.is_empty()
            {
                return Err(invalid_artifact("battlefield-set linked exile requires an untargeted trigger"));
            }
            for card in state.battlefield().filter(|card| !card.phased_out) {
                let object = card.reference();
                let Some(facts) = layers::current_characteristics(state, catalog, object)
                    .map_err(|error| effect_error(entry, error))? else {
                    continue;
                };
                let selected = match selection {
                    LinkedBattlefieldSet::AllLands => facts.has_type(CardType::Land),
                    LinkedBattlefieldSet::OtherControlledPermanents => {
                        object != source && facts.controller == entry.object.controller
                    }
                };
                if selected {
                    proposals.push(ZoneProposal::for_object(state, object, Zone::Exile, None)
                        .map_err(|error| effect_error(entry, error))?);
                }
            }
        }
        LinkedExileSubject::SourceObject => {
            let Some(live_source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(Vec::new());
            };
            proposals.push(
                ZoneProposal::for_object(state, live_source, Zone::Exile, None)
                    .map_err(|error| effect_error(entry, error))?,
            );
        }
        LinkedExileSubject::Targets { slots } => {
            for &slot in slots {
                let Some(target) = bindings::current_bound_target(state, entry, usize::from(slot))?
                else {
                    continue;
                };
                let Target::Object { object } = target else {
                    return Err(invalid_state(
                        "linked exile setup requires announced object targets",
                    ));
                };
                if lifetime == ExileLinkLifetime::ReturnOnSourceDeparture && object == source {
                    // CR 610.3: a source cannot be exiled until it leaves the
                    // battlefield without immediately ending its own duration.
                    continue;
                }
                if !seen_objects.insert(object) {
                    continue;
                }
                let Ok(card) = state.object(object) else {
                    continue;
                };
                if card.phased_out || matches!(card.zone, Zone::Exile | Zone::Outside) {
                    continue;
                }
                proposals.push(
                    ZoneProposal::for_object(state, object, Zone::Exile, None)
                        .map_err(|error| effect_error(entry, error))?,
                );
            }
        }
    }
    Ok(proposals)
}

/// Bind committed exile arrivals from `Operation::LinkedExileSetup` to
/// `(entry.object.source, lifetime)` using `State::bind_card_exile_links`.
///
/// Tokens and copies are skipped per CR 111.7 / 111.8. Returns `true` when at
/// least one arrival occurred (even if all arrivals were tokens/copies or were
/// redirected by a replacement effect).
pub(crate) fn commit_linked_exile_setup(
    state: &mut State,
    entry: &StackEntry,
    lifetime: ExileLinkLifetime,
    arrivals: &[ZoneArrival],
) -> Result<bool, Error> {
    if arrivals.is_empty() {
        return Ok(false);
    }
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("linked exile setup lost its source incarnation"))?;
    // CR 610.3: recheck on commit (including after any awaiting replacement
    // choice) before binding links.
    if lifetime == ExileLinkLifetime::ReturnOnSourceDeparture
        && !source_on_battlefield(state, source)
        && !arrivals.iter().any(|arrival| arrival.previous == source)
    {
        return Ok(true);
    }
    state
        .bind_card_exile_links(source, lifetime, arrivals)
        .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

/// Execute `Operation::LinkedExileSetup` through the ordinary zone-change
/// pipeline. Commits links synchronously when `ZoneProgress::Complete` is
/// returned; delegates `ZoneProgress::Awaiting` to `effects::finish_zone_change`.
pub(super) fn start_linked_exile_setup(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    lifetime: ExileLinkLifetime,
    subject: &LinkedExileSubject,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let proposals = linked_exile_setup_proposals(state, catalog, entry, lifetime, subject)?;
    if proposals.is_empty() {
        return Ok(completed(false));
    }
    let demands: BTreeMap<ObjectRef, DepartureDemand> = proposals
        .iter()
        .map(|proposal| (proposal.object, DepartureDemand::default()))
        .collect();
    let source_cause = if copied_subtype_return(catalog, entry) { entry.public_announcement }
        else { cause(entry) };
    let options = ZoneOptions {
        cause: if catalog.schema_version() >= 5 { source_cause } else { None },
        ..ZoneOptions::default()
    };
    let progress = events::prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    match progress {
        ZoneProgress::Complete(draft) => {
            let arrivals =
                events::commit_zone_change_with_demands(state, catalog, draft, demands)
                    .map_err(|error| effect_error(entry, error))?;
            let applied = commit_linked_exile_setup(state, entry, lifetime, &arrivals)?;
            Ok(EffectProgress::Complete(if applied {
                InstructionOutcome::Applied
            } else {
                InstructionOutcome::Skipped
            }))
        }
        awaiting @ ZoneProgress::Awaiting(_) => {
            finish_zone_change(state, catalog, entry, Some(path), awaiting)
        }
    }
}

/// Immediate non-stack CR 610.3 return helper for `scheduler/stabilization.rs`.
///
/// Finds every `ReturnOnSourceDeparture` source that has left the battlefield
/// (preserving phased-out permanents per CR 702.26d and treating blinked
/// higher incarnations as departed per CR 400.7), builds owner-controlled
/// battlefield return proposals via `zone_results::linked_exile_return_proposals`,
/// and commits them in a single ordinary zone-change batch without using the stack.
pub(crate) fn reconcile_linked_exile_departures(
    catalog: &Catalog,
    state: &mut State,
    cause: Option<EventId>,
) -> Result<LinkedReturnOutcome, Error> {
    let departed = state.departed_return_on_departure_sources();
    if departed.is_empty() {
        return Ok(LinkedReturnOutcome::None);
    }
    let links: Vec<LinkedReturnKey> = departed
        .iter()
        .copied()
        .map(|source| LinkedReturnKey {
            source,
            lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
        })
        .collect();
    let mut seen_subjects = BTreeSet::new();
    let mut proposals = Vec::new();
    for source in departed {
        // CR 610.3 returns the card to the zone it left. Read the
        // committed origin from the link, never the printed card type.
        for (link, owner) in state.return_linked_exiled_links(
            source, ExileLinkLifetime::ReturnOnSourceDeparture,
        ).map_err(Error::from)? {
            let hand = matches!(
                events::event_at(state, link.arrival_event).map(|event| &event.kind),
                Some(events::EventKind::ZoneChanged { origin: Zone::Hand, .. })
            );
            let proposal = if hand {
                ZoneProposal::for_object(state, link.subject, Zone::Hand, None)
            } else {
                ZoneProposal::for_object(state, link.subject, Zone::Battlefield, Some(owner))
            }.map_err(Error::from)?;
            if seen_subjects.insert(proposal.object) {
                proposals.push(proposal);
            }
        }
    }
    if proposals.is_empty() {
        drain_link_keys(state, &links);
        return Ok(LinkedReturnOutcome::None);
    }
    let options = ZoneOptions {
        cause,
        ..ZoneOptions::default()
    };
    let progress =
        events::prepare_zone_with_options(state, catalog, proposals, options).map_err(Error::from)?;
    finish_linked_return_batch(catalog, state, links, &BTreeMap::new(), None, progress)
}

pub(super) fn owner_return_proposals(
    state: &State,
    entry: &StackEntry,
) -> Result<Vec<ZoneProposal>, Error> {
    let source = entry.object.source
        .ok_or_else(|| invalid_state("linked owner return lost its source occurrence"))?;
    let targets = state.linked_exile_return_targets_checked(source, ExileLinkLifetime::LinkedSourceEffect)
        .map_err(|error| effect_error(entry, error))?;
    targets.into_iter().map(|(subject, owner)| {
        ZoneProposal::for_object(state, subject, Zone::Battlefield, Some(owner))
            .map_err(|error| effect_error(entry, error))
    }).collect()
}

/// Check the exact same-object exile and return receipt when a draw replacement
/// pauses the qualifying return. This also authenticates the ordinary path.
pub(super) fn copied_subtype_return(catalog: &Catalog, entry: &StackEntry) -> bool {
    entry.is_copy && entry.object.program.ability.as_deref()
        .and_then(|id| catalog.ability(id)).is_some_and(|ability| {
            ability.instructions.iter().any(|operation|
                matches!(operation, Operation::ReturnLinkedWithSubtypeDraw { .. }))
        })
}

pub(super) fn committed_subtype_draw(state: &State, entry: &StackEntry, subtypes: &[String]) -> Result<bool, Error> {
    let receipt = if entry.is_copy { entry.public_announcement } else { cause(entry) };
    let cause = receipt.ok_or_else(|| invalid_state("linked subtype draw lost its spell receipt"))?;
    let [crate::game::wire::Target::Object { object }] = entry.object.targets.as_slice() else {
        return Err(invalid_state("linked subtype draw lost its original target"));
    };
    let mut exiled = None;
    for row in events::events_after(state, cause).iter().filter(|row| row.cause == Some(cause)) {
        match &row.kind {
            events::EventKind::ZoneChanged { from: Some(from), to: Some(to), origin: Zone::Battlefield,
                destination: Zone::Exile, .. } if from == object
                    && to.id == object.id && object.incarnation.checked_add(1) == Some(to.incarnation) =>
                exiled = Some(*to),
            // Exile origins omit the old reference on the public event. The
            // face-up exile receipt above supplies it for this exact spell.
            events::EventKind::ZoneChanged { from, to: Some(to), origin: Zone::Exile,
                destination: Zone::Battlefield, entry: Some(facts), .. }
                if exiled.is_some_and(|original| from.is_none_or(|old| old == original)
                    && to.id == original.id
                    && original.incarnation.checked_add(1) == Some(to.incarnation))
                    && facts.reference == *to =>
            {
                return Ok(facts.has_type(CardType::Creature)
                    && (facts.all_creature_types || facts.subtypes.iter().any(|subtype|
                        subtypes.iter().any(|eligible| subtype.eq_ignore_ascii_case(eligible)))));
            }
            _ => {}
        }
    }
    Ok(false)
}

pub(super) fn grant_arrival_keyword(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
    arrivals: &[ZoneArrival], keyword: crate::game::artifacts::Keyword,
) -> Result<(), Error> {
    let modifier = crate::game::layers::Modifier { keywords: vec![keyword], ..Default::default() };
    for arrival in arrivals.iter().filter(|arrival| arrival.destination == Zone::Battlefield) {
        super::modifiers::modify_target(state, catalog, entry, arrival.object, &modifier, None)?;
    }
    Ok(())
}

pub(super) fn finish_subtype_counter_return(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    arrivals: &[ZoneArrival],
    subtype: &str,
    counter: &LinkedEntryCounter,
) -> Result<(), Error> {
    let predicate = crate::game::artifacts::ObjectPredicate {
        zones: vec![Zone::Battlefield], subtypes_all: vec![subtype.into()],
        ..Default::default()
    };
    let context = layers::MatchContext { controller: entry.object.controller, source: entry.object.source };
    let mut matched = Vec::new();
    for arrival in arrivals {
        if arrival.destination == Zone::Battlefield
            && let Some(facts) = layers::current_characteristics(state, catalog, arrival.object)?
            && layers::matches(&facts, &predicate, context)
        {
            matched.push(arrival.clone());
        }
    }
    place_return_entry_counters(state, catalog, &matched, std::slice::from_ref(counter), cause(entry))?;
    if let Some(source) = entry.object.source {
        state.drain_exile_links_for_source(source, ExileLinkLifetime::LinkedSourceEffect);
    }
    Ok(())
}

/// Place unconditional `entry_counters` on every battlefield arrival of a
/// `ReturnLinkedExiled` batch via `events::prepare_resolved_counters` and
/// `events::commit_counters` so counter replacement effects and observers run.
pub(crate) fn place_return_entry_counters(
    state: &mut State,
    catalog: &Catalog,
    arrivals: &[ZoneArrival],
    entry_counters: &[LinkedEntryCounter],
    cause: Option<EventId>,
) -> Result<(), Error> {
    if entry_counters.is_empty() {
        return Ok(());
    }
    let mut legs = Vec::new();
    for arrival in arrivals {
        if arrival.destination != Zone::Battlefield {
            continue;
        }
        for counter in entry_counters {
            legs.push(events::ResolvedCounterLeg {
                object: arrival.object,
                counter: counter.kind,
                direction: events::CounterDirection::Place,
                amount: counter.count,
                cause,
            });
        }
    }
    if legs.is_empty() {
        return Ok(());
    }
    let mut prepared = events::prepare_resolved_counters(state, legs).map_err(Error::from)?;
    prepared.bind_entry_actors(state)?;
    events::commit_counters_recording_types(state, Some(catalog), prepared).map_err(Error::from)?;
    Ok(())
}

/// Compute the `due_turn` for a delayed `next_end_step` linked-exile return.
///
/// CR 513.1a: if scheduled during `Step::End`, the "next end step" is the end
/// step of the following turn (`turn + 1`).
#[allow(dead_code)]
pub(crate) fn next_end_step_due_turn(state: &State) -> Result<u64, Error> {
    let turn = state.scheduler.turn.number;
    if turn == 0 {
        return Err(invalid_state(
            "delayed next-end-step linked return requires an active turn",
        ));
    }
    if state.scheduler.turn.step == Step::End {
        turn.checked_add(1)
            .ok_or_else(|| invalid_state("delayed next-end-step turn overflow"))
    } else {
        Ok(turn)
    }
}

/// Execute due `next_end_step` (slow blink) linked-exile returns at `Step::End`.
///
/// Drains each `(source, lifetime)` link key strictly after commit so any
/// awaiting entry replacement choice keeps its links intact until resolved.
#[allow(dead_code)]
pub(crate) fn execute_due_linked_returns(
    catalog: &Catalog,
    state: &mut State,
    due: &[LinkedReturnRequest],
    step_event: EventId,
) -> Result<LinkedReturnOutcome, Error> {
    if due.is_empty() {
        return Ok(LinkedReturnOutcome::None);
    }
    let mut links = Vec::with_capacity(due.len());
    let mut seen_links = Vec::new();
    let mut seen_subjects = BTreeSet::new();
    let mut proposals = Vec::new();
    let mut enters_tapped = Vec::new();
    let mut subject_counters: BTreeMap<ObjectRef, Vec<LinkedEntryCounter>> = BTreeMap::new();

    for request in due {
        if request.tapped && request.destination == LinkedReturnDestination::Hand {
            return Err(invalid_artifact(
                "linked exile returned to hand cannot enter tapped",
            ));
        }
        if !request.entry_counters.is_empty()
            && request.destination == LinkedReturnDestination::Hand
        {
            return Err(invalid_artifact(
                "linked exile returned to hand cannot enter with counters",
            ));
        }
        let key = LinkedReturnKey {
            source: request.source,
            lifetime: request.lifetime,
        };
        if !seen_links.contains(&key) {
            seen_links.push(key);
            links.push(key);
        }
        let targets = state
            .linked_exile_return_targets_checked(request.source, request.lifetime)
            .map_err(Error::from)?;
        if request.destination == LinkedReturnDestination::BattlefieldController
            && !state
                .player(request.controller)
                .map_err(Error::from)?
                .in_game
        {
            continue;
        }
        for (subject, owner) in targets {
            if !seen_subjects.insert(subject) {
                continue;
            }
            let (destination, controller) = match request.destination {
                LinkedReturnDestination::BattlefieldOwner => (Zone::Battlefield, Some(owner)),
                LinkedReturnDestination::BattlefieldController => {
                    (Zone::Battlefield, Some(request.controller))
                }
                LinkedReturnDestination::Hand => (Zone::Hand, None),
            };
            proposals.push(
                ZoneProposal::for_object(state, subject, destination, controller)
                    .map_err(Error::from)?,
            );
            if request.tapped && destination == Zone::Battlefield {
                enters_tapped.push(subject);
            }
            if !request.entry_counters.is_empty() && destination == Zone::Battlefield {
                subject_counters.insert(subject, request.entry_counters.clone());
            }
        }
    }

    if proposals.is_empty() {
        drain_link_keys(state, &links);
        return Ok(LinkedReturnOutcome::None);
    }
    let options = ZoneOptions {
        enters_tapped,
        cause: Some(step_event),
        ..ZoneOptions::default()
    };
    let progress =
        events::prepare_zone_with_options(state, catalog, proposals, options).map_err(Error::from)?;
    finish_linked_return_batch(
        catalog,
        state,
        links,
        &subject_counters,
        Some(step_event),
        progress,
    )
}

/// Complete a linked-exile return batch (either immediate CR 610.3 departure or
/// delayed `next_end_step` return) after `prepare_zone_with_options` or
/// `resume_zone_change`.
pub(crate) fn finish_linked_return_batch(
    catalog: &Catalog,
    state: &mut State,
    links: Vec<LinkedReturnKey>,
    subject_counters: &BTreeMap<ObjectRef, Vec<LinkedEntryCounter>>,
    cause: Option<EventId>,
    progress: ZoneProgress,
) -> Result<LinkedReturnOutcome, Error> {
    match progress {
        ZoneProgress::Complete(draft) => {
            let arrivals =
                events::commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
                    .map_err(Error::from)?;
            if !subject_counters.is_empty() {
                for arrival in &arrivals {
                    if let Some(counters) = subject_counters.get(&arrival.previous) {
                        place_return_entry_counters(
                            state, catalog,
                            std::slice::from_ref(arrival),
                            counters,
                            cause,
                        )?;
                    }
                }
            }
            drain_link_keys(state, &links);
            Ok(LinkedReturnOutcome::Returned(arrivals))
        }
        ZoneProgress::Awaiting(continuation) => Ok(LinkedReturnOutcome::Awaiting {
            links,
            continuation,
        }),
    }
}

fn drain_link_keys(state: &mut State, links: &[LinkedReturnKey]) {
    for key in links {
        let _ = state.drain_exile_links_for_source(key.source, key.lifetime);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, Keyword,
        ManaColor, ManaCost, Operation, TokenDefinition, fixture_catalog_v6_with_tokens,
        fixture_catalog_with_tokens,
    };
    use crate::game::events::EventKind;
    use crate::game::scheduler::{ProgramRef, SchedulerEvent, StackKind, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectKind, StackId,
    };

    const ALICE: SeatId = SeatId(0);
    const BOB: SeatId = SeatId(1);
    const SOURCE_CARD: &str = "70000000-0000-0000-0000-000000000001";
    const VICTIM_CARD: &str = "70000000-0000-0000-0000-000000000002";
    const TOKEN_MAKER: &str = "70000000-0000-0000-0000-000000000003";

    fn card_def(
        id: &str,
        name: &str,
        card_types: Vec<CardType>,
        instructions: Vec<Operation>,
    ) -> CardDefinition {
        let is_creature = card_types.contains(&CardType::Creature);
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types,
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions,
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn token_def(parent_ability: &str) -> TokenDefinition {
        TokenDefinition {
            instruction_path: None,
            id: format!("token:{parent_ability}:0"),
            parent_card: TOKEN_MAKER.into(),
            parent_ability: parent_ability.into(),
            definition_sha256: String::new(),
            name: "Soldier Token".into(),
            card_types: vec![CardType::Creature],
            subtypes: vec!["soldier".into()],
            colors: vec![ManaColor::White],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![Keyword::Vigilance],
            abilities: vec![],
            legendary: false,
        }
    }

    fn fixture_card(definition: &str, owner: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        }
    }

    fn build_v6_fixture(
        cards: Vec<FixtureCard>,
        include_token: bool,
    ) -> (Catalog, State, String) {
        let token_ability = format!("{TOKEN_MAKER}:spell");
        let tok = token_def(&token_ability);
        let token_id = tok.id.clone();
        let mut defs = vec![
            card_def(SOURCE_CARD, "Banisher", vec![CardType::Enchantment], vec![]),
            card_def(VICTIM_CARD, "Bear", vec![CardType::Creature], vec![]),
        ];
        let tokens = if include_token {
            defs.push(card_def(
                TOKEN_MAKER,
                "Raise Alarm",
                vec![CardType::Instant],
                vec![Operation::CreateToken {
                    token: token_id.clone(),
                    count: 1,
                    recipient: None,
                    tapped: false,
                    attacking: false,
                    cleanup: None,
                }],
            ));
            vec![tok]
        } else {
            vec![]
        };
        let catalog = fixture_catalog_v6_with_tokens(defs, tokens).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "linked-exile-unit".into(),
                seed: 11,
                first_player: ALICE,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Alice".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Bob".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.step = Step::PrecombatMain;
        (catalog, state, token_id)
    }

    fn stack_entry(
        controller: SeatId,
        source: ObjectRef,
        kind: StackKind,
        targets: Vec<Target>,
    ) -> StackEntry {
        StackEntry {
            id: StackId(1),
            trigger_context: Default::default(),
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: vec![],
            triggered_target_groups: vec![],
            triggered_damage_shares: vec![],
            trigger_declaration: None,
            ward_payment: None,
            counter_target_snapshot: None,
            is_copy: false,
            object: StackObject {
                controller,
                kind,
                source: Some(source),
                program: ProgramRef {
                    card: SOURCE_CARD.into(),
                    ability: Some(format!("{SOURCE_CARD}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn find_ref(state: &State, owner: SeatId, zone: Zone, definition: &str) -> ObjectRef {
        state
            .objects_in(owner, zone)
            .iter()
            .copied()
            .find_map(|id| {
                let card = state.card(id)?;
                (card.definition == definition).then_some(card.reference())
            })
            .expect("expected fixture card")
    }

    #[test]
    fn cipher_custody_tracks_combat_controller_and_exact_exile_occurrence() {
        use crate::game::effects::linked_exile::events::{DamageKeywords, DamageSource, DamageTarget, EventKind};
        use crate::game::scheduler::SchedulerEvent;
        use crate::game::wire::DecisionId;

        let (catalog, mut state, _) = build_v6_fixture(
            vec![
                fixture_card(TOKEN_MAKER, ALICE, Zone::Hand),
                fixture_card(VICTIM_CARD, ALICE, Zone::Battlefield),
            ],
            true,
        );
        let creature = find_ref(&state, ALICE, Zone::Battlefield, VICTIM_CARD);
        let hand = find_ref(&state, ALICE, Zone::Hand, TOKEN_MAKER);
        let spell = state.move_object(hand, Zone::Stack, Some(ALICE)).unwrap();
        let choice = events::emit(&mut state, EventKind::Scheduler(
            SchedulerEvent::EffectObjectsAccepted {
                actor: ALICE, decision: DecisionId(1), revision: 0, stack: StackId(1),
                path: InstructionPath::flat(0).unwrap(), objects: vec![creature],
            },
        )).unwrap();
        let proposal = ZoneProposal::for_object(&state, spell, Zone::Exile, None).unwrap();
        let ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
            &state, &catalog, vec![proposal], ZoneOptions {
                cause: Some(choice), ..ZoneOptions::default()
            },
        ).unwrap() else { panic!("no fixture replacement"); };
        let demands = BTreeMap::from([(spell, DepartureDemand::default())]);
        let arrival = events::commit_zone_change_with_demands(&mut state, &catalog, draft, demands)
            .unwrap().pop().unwrap();
        assert!(state.bind_encoded_cipher(creature, BOB, choice, &arrival).is_err());
        assert!(state.bind_encoded_cipher(creature, ALICE, arrival.event, &arrival).is_err());
        assert!(state.bind_exile_links(creature, ExileLinkLifetime::Encoded { choice },
            std::slice::from_ref(&arrival)).is_err());
        state.bind_encoded_cipher(creature, ALICE, choice, &arrival).unwrap();
        assert!(state.bind_encoded_cipher(creature, ALICE, choice, &arrival).is_err());
        let link = *state.exile_link_for_subject(arrival.object).unwrap();
        assert_eq!(state.public_encoded_host(arrival.object), Some(creature));
        assert!(state.linked_exile_return_targets(creature, link.lifetime).is_empty());
        state.change_control(creature, BOB).unwrap();

        let damage = |state: &mut State, target, combat, dealt| events::emit(state, EventKind::Damage {
            source: DamageSource {
                controller: BOB, object: Some(creature), keywords: DamageKeywords::default(),
                colors: Default::default(), protection_creature: Some(true),
            },
            target, combat, dealt, attempted: 1, combat_source: None,
            assigned_target: None, affected: Some(ALICE), equipment: Vec::new(),
        }).unwrap();
        for invalid in [
            damage(&mut state, DamageTarget::Player(ALICE), false, 1),
            damage(&mut state, DamageTarget::Player(ALICE), true, 0),
            damage(&mut state, DamageTarget::Object(creature), true, 1),
        ] {
            assert!(state.encoded_cipher_at_damage(invalid).is_empty());
        }
        let hit = damage(&mut state, DamageTarget::Player(ALICE), true, 1);
        assert_eq!(state.encoded_cipher_at_damage(hit), vec![(link, BOB)]);
        assert_eq!(state.encoded_cipher_copy_source(link, hit, ALICE), None);
        state.move_object(creature, Zone::Graveyard, None).unwrap();
        assert_eq!(state.public_encoded_host(arrival.object), None);
        assert_eq!(state.encoded_cipher_copy_source(link, hit, BOB), Some(arrival.object));
        state.move_object(arrival.object, Zone::Graveyard, None).unwrap();
        assert_eq!(state.encoded_cipher_copy_source(link, hit, BOB), None);
    }

    #[test]
    fn same_name_linked_exile_uses_live_anchor_controller_and_returns_the_batch() {
        let (catalog, _, _) = build_v6_fixture(Vec::new(), false);
        let charlie = SeatId(2);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "linked-exile-same-name".into(), seed: 33,
                first_player: ALICE, config: GameConfig::default(),
                players: ["Alice", "Bob", "Charlie"].into_iter().map(|label| FixturePlayer {
                    label: label.into(), life: 40,
                }).collect(),
                cards: vec![
                    fixture_card(SOURCE_CARD, ALICE, Zone::Battlefield),
                    fixture_card(VICTIM_CARD, ALICE, Zone::Battlefield),
                    fixture_card(VICTIM_CARD, BOB, Zone::Battlefield),
                    fixture_card(VICTIM_CARD, charlie, Zone::Battlefield),
                ],
            },
        ).unwrap();
        let source = find_ref(&state, ALICE, Zone::Battlefield, SOURCE_CARD);
        let own = find_ref(&state, ALICE, Zone::Battlefield, VICTIM_CARD);
        let anchor = find_ref(&state, BOB, Zone::Battlefield, VICTIM_CARD);
        let other = find_ref(&state, charlie, Zone::Battlefield, VICTIM_CARD);
        let entry = stack_entry(ALICE, source, StackKind::TriggeredAbility, vec![Target::Object { object: anchor }]);
        let lifetime = ExileLinkLifetime::ReturnOnSourceDeparture;
        let scope = |scope| LinkedExileSubject::SameNameNonlands { scope };
        let plan = |state: &State, scope| {
            linked_exile_setup_proposals(state, &catalog, &entry, lifetime, &scope)
                .unwrap().into_iter().map(|proposal| proposal.object).collect::<BTreeSet<_>>()
        };
        assert_eq!(plan(&state, scope(SameNameExileScope::AnchorController)), BTreeSet::from([anchor]));
        assert_eq!(plan(&state, scope(SameNameExileScope::Opponents)), BTreeSet::from([anchor, other]));
        let mut blinked_anchor = state.clone();
        blinked_anchor.move_object(anchor, Zone::Graveyard, None).unwrap();
        assert!(plan(&blinked_anchor, scope(SameNameExileScope::Opponents)).is_empty());
        let mut left_source = state.clone();
        left_source.move_object(source, Zone::Graveyard, None).unwrap();
        assert!(plan(&left_source, scope(SameNameExileScope::Opponents)).is_empty());

        let path = InstructionPath::flat(0).unwrap();
        assert!(matches!(
            start_linked_exile_setup(&mut state, &catalog, &entry, lifetime,
                &scope(SameNameExileScope::Opponents), &path).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.all_exile_links().len(), 2);
        assert_eq!(state.object(own).unwrap().zone, Zone::Battlefield);
        state.move_object(source, Zone::Graveyard, None).unwrap();
        let LinkedReturnOutcome::Returned(arrivals) =
            reconcile_linked_exile_departures(&catalog, &mut state, None).unwrap()
        else { panic!("same-name cohort should return when its source departs") };
        assert_eq!(arrivals.len(), 2);
        assert_eq!(arrivals.iter().map(|arrival|
            state.object(arrival.object).unwrap().controller).collect::<BTreeSet<_>>(), BTreeSet::from([BOB, charlie]));
        assert!(state.all_exile_links().is_empty());
    }

    #[test]
    fn damage_source_blink_preserves_the_event_member_after_control_changes() {
        use crate::game::events::{
            CombatDamageSourceFacts, DamageTarget, EventKind, TriggerContext, TriggerId, TriggerReceiptId,
        };
        let (catalog, mut state, _) = build_v6_fixture(vec![
            fixture_card(SOURCE_CARD, ALICE, Zone::Battlefield),
            fixture_card(VICTIM_CARD, ALICE, Zone::Battlefield),
        ], false);
        let source = find_ref(&state, ALICE, Zone::Battlefield, SOURCE_CARD);
        let dealer = find_ref(&state, ALICE, Zone::Battlefield, VICTIM_CARD);
        let combat_damage = events::damage_source_for_object(&state, &catalog, dealer).unwrap().unwrap();
        let event = events::emit(&mut state, EventKind::Damage {
            source: combat_damage, target: DamageTarget::Player(BOB), attempted: 2,
            dealt: 2, combat: true, assigned_target: None, affected: Some(BOB), equipment: Vec::new(),
            combat_source: Some(CombatDamageSourceFacts {
                creature: true, goaded: false, trample: false, subtypes: Vec::new(), all_creature_types: false,
            }),
        }).unwrap();
        let mut entry = stack_entry(ALICE, source, StackKind::TriggeredAbility, vec![]);
        entry.trigger_context = TriggerContext::Damage { event };
        entry.trigger_occurrence = Some(TriggerReceiptId { id: TriggerId(1), cause: event, discovery: None });
        state.change_control(dealer, BOB).unwrap();
        assert_eq!(event_combat_damage_source(&state, &entry).unwrap(), Some(dealer));
        let mut tampered = entry.clone();
        tampered.trigger_occurrence.as_mut().unwrap().cause = EventId(event.0 + 1);
        assert!(event_combat_damage_source(&state, &tampered).is_err());
        let departed = state.move_object(dealer, Zone::Graveyard, None).unwrap();
        assert_eq!(event_combat_damage_source(&state, &entry).unwrap(), None);
        let returned = state.move_object(departed, Zone::Battlefield, Some(BOB)).unwrap();
        assert_ne!(returned, dealer);
        assert_eq!(event_combat_damage_source(&state, &entry).unwrap(), None);
    }

    #[test]
    fn same_name_batch_can_end_its_own_source_departure_duration() {
        let mut changed_controller = fixture_card(SOURCE_CARD, ALICE, Zone::Battlefield);
        changed_controller.controller = BOB;
        let (catalog, mut state, _) = build_v6_fixture(
            vec![changed_controller, fixture_card(SOURCE_CARD, BOB, Zone::Battlefield)], false,
        );
        let source = state.battlefield().find(|card| card.owner == ALICE).unwrap().reference();
        let anchor = state.battlefield().find(|card| card.owner == BOB).unwrap().reference();
        let entry = stack_entry(ALICE, source, StackKind::TriggeredAbility, vec![Target::Object { object: anchor }]);
        let path = InstructionPath::flat(0).unwrap();
        assert!(matches!(start_linked_exile_setup(
            &mut state, &catalog, &entry, ExileLinkLifetime::ReturnOnSourceDeparture,
            &LinkedExileSubject::SameNameNonlands { scope: SameNameExileScope::AnchorController }, &path,
        ).unwrap(), EffectProgress::Complete(InstructionOutcome::Applied)));
        assert_eq!(state.all_exile_links().len(), 2);
        let LinkedReturnOutcome::Returned(arrivals) =
            reconcile_linked_exile_departures(&catalog, &mut state, None).unwrap()
        else { panic!("exiling the source in the same batch must end the duration") };
        assert_eq!(arrivals.len(), 2);
        assert!(state.all_exile_links().is_empty());
    }

    #[test]
    fn owner_return_counts_subtype_only_after_the_new_object_arrives() {
        use crate::game::artifacts::instruction::CounterKind;
        for (subtype, expected) in [("spirit", 1), ("bear", 0)] {
            let mut occupant = card_def(VICTIM_CARD, "Test Creature", vec![CardType::Creature], vec![]);
            occupant.subtypes = vec![subtype.into()];
            let catalog = fixture_catalog_v6_with_tokens(vec![
                card_def(SOURCE_CARD, "Return Source", vec![CardType::Enchantment], vec![]),
                occupant,
            ], vec![]).unwrap();
            let mut state = State::from_fixture(&catalog, Fixture {
                game_id: "after-return-subtype".into(), seed: 7, first_player: ALICE,
                config: GameConfig::default(),
                players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
                cards: vec![fixture_card(SOURCE_CARD, ALICE, Zone::Battlefield),
                    fixture_card(VICTIM_CARD, BOB, Zone::Battlefield)],
            }).unwrap();
            let source = find_ref(&state, ALICE, Zone::Battlefield, SOURCE_CARD);
            let victim = find_ref(&state, BOB, Zone::Battlefield, VICTIM_CARD);
            let entry = stack_entry(ALICE, source, StackKind::TriggeredAbility, vec![Target::Object { object: victim }]);
            let path = InstructionPath::flat(0).unwrap();
            start_linked_exile_setup(&mut state, &catalog, &entry, ExileLinkLifetime::LinkedSourceEffect,
                &LinkedExileSubject::Targets { slots: vec![0] }, &path).unwrap();
            let proposals = owner_return_proposals(&state, &entry).unwrap();
            let ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
                &state, &catalog, proposals, ZoneOptions::default(),
            ).unwrap() else { panic!("expected ordinary return") };
            let arrivals = events::commit_zone_change_with_demands(&mut state, &catalog, draft, BTreeMap::new()).unwrap();
            let returned = arrivals[0].object;
            assert_ne!(returned, victim);
            assert_eq!(state.counter_count(returned, "+1/+1").unwrap(), 0);
            finish_subtype_counter_return(&mut state, &catalog, &entry, &arrivals, "spirit",
                &LinkedEntryCounter { kind: CounterKind::PlusOnePlusOne, count: 1 }).unwrap();
            assert_eq!(state.counter_count(returned, "+1/+1").unwrap(), expected);
            assert_eq!(state.object(returned).unwrap().controller, BOB);
            assert!(state.all_exile_links().is_empty());
        }
    }

    #[test]
    fn graveyard_exchange_returns_only_the_pre_sacrifice_exile_cohort() {
        use crate::game::artifacts::instruction::LinkedReturnDestination;

        let lifetime = ExileLinkLifetime::LinkedSourceEffect;
        let instructions = vec![
            Operation::LinkedExileSetup { lifetime, subject: LinkedExileSubject::GraveyardCreatures },
            Operation::SacrificeAllBattlefieldCreatures,
            Operation::ReturnLinkedExiled { lifetime, destination: LinkedReturnDestination::BattlefieldOwner,
                tapped: false, delayed_next_end_step: false, entry_counters: Vec::new(), transformed: false },
        ];
        let catalog = fixture_catalog_v6_with_tokens(vec![
            card_def(SOURCE_CARD, "Public Exchange", vec![CardType::Sorcery], instructions.clone()),
            card_def(VICTIM_CARD, "Test Creature", vec![CardType::Creature], vec![]),
        ], vec![]).unwrap();
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "graveyard-exchange".into(), seed: 7, first_player: ALICE,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![
                fixture_card(SOURCE_CARD, ALICE, Zone::Hand),
                fixture_card(VICTIM_CARD, ALICE, Zone::Graveyard),
                fixture_card(VICTIM_CARD, BOB, Zone::Graveyard),
                fixture_card(VICTIM_CARD, BOB, Zone::Battlefield),
                fixture_card(VICTIM_CARD, ALICE, Zone::Exile),
            ],
        }).unwrap();
        let graveyard_a = find_ref(&state, ALICE, Zone::Graveyard, VICTIM_CARD);
        let graveyard_b = find_ref(&state, BOB, Zone::Graveyard, VICTIM_CARD);
        let battlefield = find_ref(&state, BOB, Zone::Battlefield, VICTIM_CARD);
        let unrelated = find_ref(&state, ALICE, Zone::Exile, VICTIM_CARD);
        let hand = find_ref(&state, ALICE, Zone::Hand, SOURCE_CARD);
        let source = state.move_object(hand, Zone::Stack, Some(ALICE)).unwrap();
        let mut entry = stack_entry(ALICE, source, StackKind::Spell, vec![]);

        for index in 0..instructions.len() {
            entry.instruction = index;
            assert!(matches!(
                super::super::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
                EffectProgress::Complete(InstructionOutcome::Applied)
            ));
        }
        assert!(state.all_exile_links().is_empty());
        assert_eq!(state.card(graveyard_a.id).unwrap().zone, Zone::Battlefield);
        assert_eq!(state.card(graveyard_b.id).unwrap().controller, BOB);
        assert_eq!(state.card(graveyard_b.id).unwrap().zone, Zone::Battlefield);
        assert_eq!(state.card(battlefield.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(state.object(unrelated).unwrap().zone, Zone::Exile);
        let mut invalid = catalog.card(SOURCE_CARD).unwrap().clone();
        invalid.abilities[0].instructions.swap(0, 1);
        assert!(fixture_catalog_v6_with_tokens(vec![invalid], vec![]).is_err());
    }

    #[test]
    fn announced_linked_nonlands_retain_the_sealed_opposing_controller() {
        use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
        use crate::game::artifacts::{TriggerEvent, fixture_ability};

        let mut definition = card_def(SOURCE_CARD, "Per-Controller Exile", vec![CardType::Enchantment], vec![]);
        let ability = format!("{SOURCE_CARD}:entry");
        let lifetime = ExileLinkLifetime::ReturnOnSourceDeparture;
        let subject = LinkedExileSubject::AnnouncedOpponentNonlands;
        let mut trigger = fixture_ability(
            ability.clone(), AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
            vec![], vec![Operation::LinkedExileSetup { lifetime, subject: subject.clone() }],
        );
        trigger.target_groups = vec![TargetGroup::opposing_nonlands_per_controller()];
        definition.abilities.push(trigger);
        let catalog = fixture_catalog_v6_with_tokens(vec![
            definition, card_def(VICTIM_CARD, "Protected Creature", vec![CardType::Creature], vec![]),
        ], vec![]).unwrap();
        let charlie = SeatId(2);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "retained-opposing-exile".into(), seed: 7, first_player: ALICE,
            config: GameConfig::default(),
            players: ["A", "B", "C"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![
                fixture_card(SOURCE_CARD, ALICE, Zone::Battlefield),
                fixture_card(VICTIM_CARD, BOB, Zone::Battlefield),
                fixture_card(VICTIM_CARD, charlie, Zone::Battlefield),
            ],
        }).unwrap();
        let source = find_ref(&state, ALICE, Zone::Battlefield, SOURCE_CARD);
        let bob_target = find_ref(&state, BOB, Zone::Battlefield, VICTIM_CARD);
        let charlie_target = find_ref(&state, charlie, Zone::Battlefield, VICTIM_CARD);
        let mut entry = stack_entry(ALICE, source, StackKind::TriggeredAbility,
            vec![Target::Object { object: bob_target }, Target::Object { object: charlie_target }]);
        entry.object.program.ability = Some(ability);
        entry.triggered_target_groups = vec![DeclaredTargetGroup {
            group: TargetGroupId(0), count: 2, controllers: vec![BOB, charlie],
        }];
        let mut invalid = entry.clone();
        invalid.triggered_target_groups[0].controllers = vec![BOB, BOB];
        assert!(linked_exile_setup_proposals(&state, &catalog, &invalid, lifetime, &subject).is_err());
        state.object_mut(bob_target).unwrap().controller = charlie;
        assert!(matches!(start_linked_exile_setup(
            &mut state, &catalog, &entry, lifetime, &subject, &InstructionPath::flat(0).unwrap(),
        ).unwrap(), EffectProgress::Complete(InstructionOutcome::Applied)));
        assert_eq!(state.object(bob_target).unwrap().zone, Zone::Battlefield);
        assert_eq!(state.all_exile_links().len(), 1);
        assert_eq!(state.all_exile_links()[0].subject.id, charlie_target.id);
        state.move_object(source, Zone::Graveyard, None).unwrap();
        let LinkedReturnOutcome::Returned(arrivals) = reconcile_linked_exile_departures(&catalog, &mut state, None).unwrap()
        else { panic!("source departure must release the one actual exile") };
        assert_eq!(arrivals.len(), 1);
        assert_eq!(state.object(arrivals[0].object).unwrap().controller, charlie);
    }

    #[test]
    fn battlefield_set_links_survive_restore_and_ignore_new_source_incarnation() {
        let (catalog, mut state, _) = build_v6_fixture(
            vec![
                fixture_card(SOURCE_CARD, ALICE, Zone::Battlefield),
                fixture_card(VICTIM_CARD, ALICE, Zone::Battlefield),
                fixture_card(VICTIM_CARD, BOB, Zone::Battlefield),
            ],
            false,
        );
        use crate::game::scheduler::SchedulerEvent;
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = ALICE;
        state.scheduler.turn.step = Step::Opening;
        events::emit(&mut state, events::EventKind::Scheduler(SchedulerEvent::TurnBegan {
            active: ALICE, number: 1,
        })).unwrap();
        state.scheduler.turn.step = Step::PrecombatMain;
        state.scheduler.step_occurrence = 1;
        events::publish_step(&mut state, &catalog, 1, ALICE, Step::PrecombatMain).unwrap();
        let source = find_ref(&state, ALICE, Zone::Battlefield, SOURCE_CARD);
        let own = find_ref(&state, ALICE, Zone::Battlefield, VICTIM_CARD);
        let opposing = find_ref(&state, BOB, Zone::Battlefield, VICTIM_CARD);
        let entry = stack_entry(ALICE, source, StackKind::TriggeredAbility, vec![]);
        let subject = LinkedExileSubject::BattlefieldSet {
            selection: LinkedBattlefieldSet::OtherControlledPermanents,
        };
        let lifetime = ExileLinkLifetime::LinkedSourceEffect;
        let path = InstructionPath::flat(0).unwrap();
        assert!(linked_exile_setup_proposals(
            &state, &catalog, &entry, ExileLinkLifetime::ReturnOnSourceDeparture, &subject,
        ).is_err());
        let mut malformed = entry.clone();
        malformed.object.targets.push(Target::Object { object: opposing });
        assert!(linked_exile_setup_proposals(&state, &catalog, &malformed, lifetime, &subject).is_err());

        assert!(matches!(
            start_linked_exile_setup(&mut state, &catalog, &entry, lifetime, &subject, &path).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.object(source).unwrap().zone, Zone::Battlefield);
        assert_eq!(state.object(opposing).unwrap().zone, Zone::Battlefield);
        assert!(state.object(own).is_err());
        let exile = state.all_exile_links()[0].subject;
        assert_eq!(state.all_exile_links().len(), 1);
        let snapshot = state.snapshot(catalog.fingerprint());
        let encoded = serde_json::to_vec(&snapshot).unwrap();
        let decoded: crate::game::state::Snapshot = serde_json::from_slice(&encoded).unwrap();
        let mut state = decoded.restore(&catalog).unwrap();
        let _ = state.move_object(source, Zone::Graveyard, None).unwrap();
        let departed = find_ref(&state, ALICE, Zone::Graveyard, SOURCE_CARD);
        let _ = state.move_object(departed, Zone::Battlefield, Some(ALICE)).unwrap();
        let next = find_ref(&state, ALICE, Zone::Battlefield, SOURCE_CARD);
        assert_ne!(source, next);
        assert!(state.linked_exile_return_targets_checked(next, lifetime).unwrap().is_empty());

        let return_op = Operation::ReturnLinkedExiled {
            lifetime, destination: LinkedReturnDestination::BattlefieldOwner,
            tapped: false, delayed_next_end_step: false, entry_counters: Vec::new(), transformed: false,
        };
        let proposals = super::super::movement_proposals(&state, &catalog, &entry, &return_op, None).unwrap();
        assert_eq!(proposals.len(), 1);
        assert_eq!(proposals[0].object, exile);
        let options = super::super::ordinary_zone_options(&state, &catalog, &entry, &return_op, &proposals).unwrap();
        let ZoneProgress::Complete(draft) =
            events::prepare_zone_with_options(&state, &catalog, proposals, options).unwrap()
        else {
            panic!("expected ordinary return");
        };
        let arrivals = events::commit_zone_change_with_demands(
            &mut state, &catalog, draft, BTreeMap::new(),
        ).unwrap();
        assert_eq!(arrivals.len(), 1);
        assert_eq!(state.object(arrivals[0].object).unwrap().controller, ALICE);
        assert!(state.linked_exile_return_targets_checked(source, lifetime).unwrap().is_empty());
        assert!(state.all_exile_links().is_empty());
    }

    #[test]
    fn cr610_3_source_left_before_resolution_skips_exile_and_binds_nothing() {
        let (catalog, mut state, _) = build_v6_fixture(
            vec![
                fixture_card(SOURCE_CARD, ALICE, Zone::Battlefield),
                fixture_card(VICTIM_CARD, BOB, Zone::Battlefield),
            ],
            false,
        );
        let source = find_ref(&state, ALICE, Zone::Battlefield, SOURCE_CARD);
        let victim = find_ref(&state, BOB, Zone::Battlefield, VICTIM_CARD);
        let entry = stack_entry(
            ALICE,
            source,
            StackKind::TriggeredAbility,
            vec![Target::Object { object: victim }],
        );

        // Destroy source before the ETB trigger resolves.
        let _departed = state.move_object(source, Zone::Graveyard, None).unwrap();
        let path = InstructionPath::flat(0).unwrap();
        let progress = start_linked_exile_setup(
            &mut state,
            &catalog,
            &entry,
            ExileLinkLifetime::ReturnOnSourceDeparture,
            &LinkedExileSubject::Targets { slots: vec![0] },
            &path,
        )
        .unwrap();

        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(state.object(victim).unwrap().zone, Zone::Battlefield);
        assert!(state.all_exile_links().is_empty());
    }

    #[test]
    fn cr610_3_departure_returns_immediately_without_stack_and_preserves_phased_out() {
        let (catalog, mut state, _) = build_v6_fixture(
            vec![
                fixture_card(SOURCE_CARD, ALICE, Zone::Battlefield),
                fixture_card(VICTIM_CARD, BOB, Zone::Battlefield),
            ],
            false,
        );
        let source = find_ref(&state, ALICE, Zone::Battlefield, SOURCE_CARD);
        let victim = find_ref(&state, BOB, Zone::Battlefield, VICTIM_CARD);
        let entry = stack_entry(
            ALICE,
            source,
            StackKind::TriggeredAbility,
            vec![Target::Object { object: victim }],
        );
        let path = InstructionPath::flat(0).unwrap();

        let progress = start_linked_exile_setup(
            &mut state,
            &catalog,
            &entry,
            ExileLinkLifetime::ReturnOnSourceDeparture,
            &LinkedExileSubject::Targets { slots: vec![0] },
            &path,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.all_exile_links().len(), 1);
        let exiled = state.all_exile_links()[0].subject;
        assert_eq!(state.object(exiled).unwrap().zone, Zone::Exile);

        // CR 702.26d: phasing out keeps the permanent on the battlefield.
        state.object_mut(source).unwrap().phased_out = true;
        assert!(matches!(
            reconcile_linked_exile_departures(&catalog, &mut state, None).unwrap(),
            LinkedReturnOutcome::None
        ));
        assert_eq!(state.all_exile_links().len(), 1);
        assert_eq!(state.object(exiled).unwrap().zone, Zone::Exile);

        // Unphase and remove source: exiled card returns immediately without stack activity.
        state.object_mut(source).unwrap().phased_out = false;
        let _graveyard_source = state.move_object(source, Zone::Graveyard, None).unwrap();
        let stack_len_before = state.scheduler.stack.len();
        let events_before = events::journal(&state).len();
        let outcome = reconcile_linked_exile_departures(&catalog, &mut state, None).unwrap();
        let LinkedReturnOutcome::Returned(arrivals) = outcome else {
            panic!("expected immediate return arrival");
        };
        assert_eq!(arrivals.len(), 1);
        let returned = arrivals[0].object;
        assert_eq!(state.object(returned).unwrap().zone, Zone::Battlefield);
        assert_eq!(state.object(returned).unwrap().controller, BOB);
        assert_eq!(state.object(returned).unwrap().owner, BOB);
        assert!(state.all_exile_links().is_empty());
        assert_eq!(state.scheduler.stack.len(), stack_len_before);
        assert!(
            events::journal(&state)[events_before..].iter().all(|event| !matches!(
                event.kind,
                EventKind::Scheduler(SchedulerEvent::StackResolved { .. })
            ))
        );
    }

    #[test]
    fn cr610_3_blinking_source_returns_old_exiled_card() {
        let (catalog, mut state, _) = build_v6_fixture(
            vec![
                fixture_card(SOURCE_CARD, ALICE, Zone::Battlefield),
                fixture_card(VICTIM_CARD, BOB, Zone::Battlefield),
            ],
            false,
        );
        let source_v1 = find_ref(&state, ALICE, Zone::Battlefield, SOURCE_CARD);
        let victim = find_ref(&state, BOB, Zone::Battlefield, VICTIM_CARD);
        let entry = stack_entry(
            ALICE,
            source_v1,
            StackKind::TriggeredAbility,
            vec![Target::Object { object: victim }],
        );
        let path = InstructionPath::flat(0).unwrap();
        start_linked_exile_setup(
            &mut state,
            &catalog,
            &entry,
            ExileLinkLifetime::ReturnOnSourceDeparture,
            &LinkedExileSubject::Targets { slots: vec![0] },
            &path,
        )
        .unwrap();
        assert_eq!(state.all_exile_links().len(), 1);

        // Blink source: same ObjectId returns to battlefield with a higher incarnation (CR 400.7).
        let source_v2 = state.move_object(source_v1, Zone::Exile, None).unwrap();
        let source_v3 = state
            .move_object(source_v2, Zone::Battlefield, Some(ALICE))
            .unwrap();
        assert_eq!(source_v3.id, source_v1.id);
        assert!(source_v3.incarnation > source_v1.incarnation);
        assert_eq!(state.object(source_v3).unwrap().zone, Zone::Battlefield);

        let LinkedReturnOutcome::Returned(arrivals) =
            reconcile_linked_exile_departures(&catalog, &mut state, None).unwrap()
        else {
            panic!("expected blinked source departure to return linked exile");
        };
        assert_eq!(arrivals.len(), 1);
        assert_eq!(state.object(arrivals[0].object).unwrap().zone, Zone::Battlefield);
        assert!(state.all_exile_links().is_empty());
    }

    #[test]
    fn linked_bonus_uses_only_face_up_cards_on_the_exact_source_occurrence() {
        use crate::game::layers::{LinkedExileModifierScope, resolve_linked_exile_stats};
        let (catalog, mut state, _) = build_v6_fixture(vec![
            fixture_card(SOURCE_CARD, ALICE, Zone::Battlefield),
            fixture_card(VICTIM_CARD, BOB, Zone::Battlefield),
        ], false);
        let source = find_ref(&state, ALICE, Zone::Battlefield, SOURCE_CARD);
        let victim = find_ref(&state, BOB, Zone::Battlefield, VICTIM_CARD);
        let entry = stack_entry(ALICE, source, StackKind::TriggeredAbility, vec![Target::Object { object: victim }]);
        start_linked_exile_setup(&mut state,&catalog,&entry,ExileLinkLifetime::LinkedSourceEffect,
            &LinkedExileSubject::Targets { slots: vec![0] }, &InstructionPath::flat(0).unwrap()).unwrap();
        assert_eq!(resolve_linked_exile_stats(&state,&catalog,source,LinkedExileModifierScope::SelfCreatureStats).unwrap(),(2,2));
        assert_eq!(resolve_linked_exile_stats(&state,&catalog,source,LinkedExileModifierScope::EquippedPower).unwrap(),(2,0));
        let departed = state.move_object(source,Zone::Graveyard,None).unwrap();
        let fresh = state.move_object(departed,Zone::Battlefield,Some(ALICE)).unwrap();
        assert!(resolve_linked_exile_stats(&state,&catalog,fresh,LinkedExileModifierScope::SelfCreatureStats).is_err());
    }

    #[test]
    fn cr607_2a_source_left_before_etb_still_exiles_and_binds_departed_source() {
        let (catalog, mut state, _) = build_v6_fixture(
            vec![
                fixture_card(SOURCE_CARD, ALICE, Zone::Battlefield),
                fixture_card(VICTIM_CARD, BOB, Zone::Battlefield),
            ],
            false,
        );
        let source = find_ref(&state, ALICE, Zone::Battlefield, SOURCE_CARD);
        let victim = find_ref(&state, BOB, Zone::Battlefield, VICTIM_CARD);
        let entry = stack_entry(
            ALICE,
            source,
            StackKind::TriggeredAbility,
            vec![Target::Object { object: victim }],
        );

        // Source leaves before ETB resolves (e.g. LTB already resolved as a no-op).
        let _departed = state.move_object(source, Zone::Graveyard, None).unwrap();
        assert!(
            state
                .linked_exile_return_targets_checked(source, ExileLinkLifetime::LinkedSourceEffect)
                .unwrap()
                .is_empty()
        );

        // CR 607.2a: ETB still exiles permanently and binds to the departed source occurrence.
        let path = InstructionPath::flat(0).unwrap();
        let progress = start_linked_exile_setup(
            &mut state,
            &catalog,
            &entry,
            ExileLinkLifetime::LinkedSourceEffect,
            &LinkedExileSubject::Targets { slots: vec![0] },
            &path,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.all_exile_links().len(), 1);
        let link = state.all_exile_links()[0];
        assert_eq!(link.source, source);
        assert_eq!(link.lifetime, ExileLinkLifetime::LinkedSourceEffect);
        assert_eq!(state.object(link.subject).unwrap().zone, Zone::Exile);

        // Immediate CR 610.3 reconciliation must NOT return a LinkedSourceEffect card.
        assert!(matches!(
            reconcile_linked_exile_departures(&catalog, &mut state, None).unwrap(),
            LinkedReturnOutcome::None
        ));
        assert_eq!(state.all_exile_links().len(), 1);
    }

    #[test]
    fn token_and_copy_exile_skips_link_binding_per_cr111_7_111_8() {
        let (catalog, mut state, token_id) = build_v6_fixture(
            vec![
                fixture_card(SOURCE_CARD, ALICE, Zone::Battlefield),
                fixture_card(VICTIM_CARD, BOB, Zone::Battlefield),
            ],
            true,
        );
        let source = find_ref(&state, ALICE, Zone::Battlefield, SOURCE_CARD);
        let token = state
            .insert_card(fixture_card(&token_id, BOB, Zone::Battlefield), ObjectKind::Token)
            .unwrap();
        let copy = state
            .insert_card(
                fixture_card(VICTIM_CARD, BOB, Zone::Battlefield),
                ObjectKind::Copy,
            )
            .unwrap();
        let entry = stack_entry(
            ALICE,
            source,
            StackKind::TriggeredAbility,
            vec![
                Target::Object { object: token },
                Target::Object { object: copy },
            ],
        );
        let path = InstructionPath::flat(0).unwrap();
        let progress = start_linked_exile_setup(
            &mut state,
            &catalog,
            &entry,
            ExileLinkLifetime::ReturnOnSourceDeparture,
            &LinkedExileSubject::Targets { slots: vec![0, 1] },
            &path,
        )
        .unwrap();

        // Both synthetic permanents were exiled, but neither was bound into exile_links.
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(state.all_exile_links().is_empty());
        assert_eq!(state.objects_in(BOB, Zone::Battlefield).len(), 1);
        assert_eq!(state.objects_in(BOB, Zone::Exile).len(), 2);
    }

    #[test]
    fn source_object_blink_links_new_incarnation_and_rejects_return_on_departure() {
        let (catalog, mut state, _) =
            build_v6_fixture(vec![fixture_card(SOURCE_CARD, ALICE, Zone::Battlefield)], false);
        let source = find_ref(&state, ALICE, Zone::Battlefield, SOURCE_CARD);
        let entry = stack_entry(ALICE, source, StackKind::TriggeredAbility, vec![]);
        let path = InstructionPath::flat(0).unwrap();

        // ReturnOnSourceDeparture + SourceObject is rejected under CR 610.3.
        assert!(
            start_linked_exile_setup(
                &mut state,
                &catalog,
                &entry,
                ExileLinkLifetime::ReturnOnSourceDeparture,
                &LinkedExileSubject::SourceObject,
                &path,
            )
            .is_err()
        );
        assert_eq!(state.object(source).unwrap().zone, Zone::Battlefield);

        // LinkedSourceEffect + SourceObject exiles self and binds the new exiled incarnation.
        let progress = start_linked_exile_setup(
            &mut state,
            &catalog,
            &entry,
            ExileLinkLifetime::LinkedSourceEffect,
            &LinkedExileSubject::SourceObject,
            &path,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.all_exile_links().len(), 1);
        let link = state.all_exile_links()[0];
        assert_eq!(link.source, source);
        assert_eq!(link.subject.id, source.id);
        assert!(link.subject.incarnation > source.incarnation);
        assert_eq!(state.object(link.subject).unwrap().zone, Zone::Exile);

        // Delayed return brings the self-blinked permanent back tapped and drains the link.
        let step_event = events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::StepBegan {
                active: ALICE,
                step: Step::End,
            }),
        )
        .unwrap();
        let LinkedReturnOutcome::Returned(arrivals) = execute_due_linked_returns(
            &catalog,
            &mut state,
            &[LinkedReturnRequest {
                source,
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                destination: LinkedReturnDestination::BattlefieldOwner,
                tapped: true,
                controller: ALICE,
                entry_counters: Vec::new(),
            }],
            step_event,
        )
        .unwrap() else {
            panic!("expected delayed self-blink return");
        };
        assert_eq!(arrivals.len(), 1);
        let returned = state.object(arrivals[0].object).unwrap();
        assert_eq!(returned.zone, Zone::Battlefield);
        assert_eq!(returned.owner, ALICE);
        assert_eq!(returned.controller, ALICE);
        assert!(returned.tapped);
        assert!(state.all_exile_links().is_empty());
    }

    #[test]
    fn next_end_step_due_turn_rolls_over_and_rejects_tapped_hand() {
        let (catalog, mut state, _) = build_v6_fixture(
            vec![
                fixture_card(SOURCE_CARD, ALICE, Zone::Battlefield),
                fixture_card(VICTIM_CARD, BOB, Zone::Battlefield),
            ],
            false,
        );
        state.scheduler.turn.number = 3;
        state.scheduler.turn.step = Step::PrecombatMain;
        assert_eq!(next_end_step_due_turn(&state).unwrap(), 3);
        state.scheduler.turn.step = Step::End;
        assert_eq!(next_end_step_due_turn(&state).unwrap(), 4);
        state.scheduler.turn.number = 0;
        assert!(next_end_step_due_turn(&state).is_err());

        let source = find_ref(&state, ALICE, Zone::Battlefield, SOURCE_CARD);
        let step_event = events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::StepBegan {
                active: ALICE,
                step: Step::End,
            }),
        )
        .unwrap();
        assert!(
            execute_due_linked_returns(
                &catalog,
                &mut state,
                &[LinkedReturnRequest {
                    source,
                    lifetime: ExileLinkLifetime::LinkedSourceEffect,
                    destination: LinkedReturnDestination::Hand,
                    tapped: true,
                    controller: ALICE,
                    entry_counters: Vec::new(),
                }],
                step_event,
            )
            .is_err()
        );
    }

    #[test]
    fn schema_v5_or_older_rejects_linked_exile_setup() {
        let defs = vec![
            card_def(SOURCE_CARD, "Banisher", vec![CardType::Enchantment], vec![]),
            card_def(VICTIM_CARD, "Bear", vec![CardType::Creature], vec![]),
        ];
        let catalog = fixture_catalog_with_tokens(defs, vec![]).unwrap();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "linked-exile-v3".into(),
                seed: 1,
                first_player: ALICE,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Alice".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Bob".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    fixture_card(SOURCE_CARD, ALICE, Zone::Battlefield),
                    fixture_card(VICTIM_CARD, BOB, Zone::Battlefield),
                ],
            },
        )
        .unwrap();
        let source = find_ref(&state, ALICE, Zone::Battlefield, SOURCE_CARD);
        let victim = find_ref(&state, BOB, Zone::Battlefield, VICTIM_CARD);
        let entry = stack_entry(
            ALICE,
            source,
            StackKind::TriggeredAbility,
            vec![Target::Object { object: victim }],
        );
        assert!(
            linked_exile_setup_proposals(
                &state,
                &catalog,
                &entry,
                ExileLinkLifetime::ReturnOnSourceDeparture,
                &LinkedExileSubject::Targets { slots: vec![0] },
            )
            .is_err()
        );
    }

    #[test]
    fn delayed_return_places_entry_counters_on_battlefield_arrival() {
        use crate::game::artifacts::instruction::{CounterKeyword, CounterKind};
        let (catalog, mut state, _) = build_v6_fixture(
            vec![
                fixture_card(SOURCE_CARD, ALICE, Zone::Battlefield),
                fixture_card(VICTIM_CARD, BOB, Zone::Battlefield),
            ],
            false,
        );
        let source = find_ref(&state, ALICE, Zone::Battlefield, SOURCE_CARD);
        let victim = find_ref(&state, BOB, Zone::Battlefield, VICTIM_CARD);
        let entry = stack_entry(
            ALICE,
            source,
            StackKind::TriggeredAbility,
            vec![Target::Object { object: victim }],
        );
        let path = InstructionPath::flat(0).unwrap();
        let progress = start_linked_exile_setup(
            &mut state,
            &catalog,
            &entry,
            ExileLinkLifetime::LinkedSourceEffect,
            &LinkedExileSubject::Targets { slots: vec![0] },
            &path,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let step_event = events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::StepBegan {
                active: ALICE,
                step: Step::End,
            }),
        )
        .unwrap();
        let LinkedReturnOutcome::Returned(arrivals) = execute_due_linked_returns(
            &catalog,
            &mut state,
            &[LinkedReturnRequest {
                source,
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                destination: LinkedReturnDestination::BattlefieldOwner,
                tapped: false,
                controller: ALICE,
                entry_counters: vec![
                    LinkedEntryCounter {
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    },
                    LinkedEntryCounter {
                        kind: CounterKind::Keyword(CounterKeyword::Flying),
                        count: 1,
                    },
                ],
            }],
            step_event,
        )
        .unwrap() else {
            panic!("expected delayed return with entry counters");
        };
        assert_eq!(arrivals.len(), 1);
        let returned = arrivals[0].object;
        assert_eq!(state.object(returned).unwrap().zone, Zone::Battlefield);
        assert_eq!(
            state.counter_count(
                returned,
                events::counter_name(CounterKind::PlusOnePlusOne)
            ),
            Ok(1)
        );
        assert_eq!(
            state.counter_count(
                returned,
                events::counter_name(CounterKind::Keyword(CounterKeyword::Flying))
            ),
            Ok(1)
        );
        assert!(state.all_exile_links().is_empty());
    }

    #[test]
    fn cr712_14a_saga_returns_transformed_without_lore_under_actor_control() {
        use crate::game::artifacts::entry::IntrinsicCounterType;
        use crate::game::artifacts::instruction::CounterKind;
        use crate::game::artifacts::{CardFaceDefinition, CardLayout, EntryRule, fixture_catalog_v6};
        use crate::game::state::FaceState;

        let pin = "1".repeat(64);
        let saga_id = "70000000-0000-0000-0000-000000000010";
        let saga_def = CardDefinition {
            layout: CardLayout::Transform,
            secondary_face: Some(CardFaceDefinition {
                face_id: "back".into(),
                name: "Likeness of the Seeker".into(),
                card_types: vec![CardType::Enchantment, CardType::Creature],
                legendary: false,
                basic: false,
                snow: false,
                world: false,
                subtypes: vec!["human".into(), "monk".into()],
                power: Some(3),
                toughness: Some(3),
                loyalty: None,
                defense: None,
                keywords: vec![],
                colors: vec![ManaColor::Green],
                mana_cost: None,
                aura_enchant: None,
                saga_final_chapter: None,
                abilities: vec![],
            }),
            snow: false,
            world: false,
            id: saga_id.into(),
            name: "Azusa's Many Journeys".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec!["saga".into()],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: format!("{saga_id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: vec![],
                    instructions: vec![],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                },
                AbilityDefinition {
                    id: format!("{saga_id}:entry:lore"),
                    kind: AbilityKind::Entry {
                        rule: EntryRule::IntrinsicCounter {
                            counter: CounterKind::Lore,
                            amount: 1,
                            required_type: Some(IntrinsicCounterType::Saga),
                        },
                    },
                    targets: vec![],
                    instructions: vec![],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                },
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: Some(3),
        };
        let catalog = fixture_catalog_v6(vec![saga_def]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "linked-exile-transformed-saga".into(),
                seed: 21,
                first_player: ALICE,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Alice".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Bob".into(),
                        life: 40,
                    },
                ],
                cards: vec![fixture_card(saga_id, ALICE, Zone::Battlefield)],
            },
        )
        .unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.step = Step::PrecombatMain;
        let source = find_ref(&state, ALICE, Zone::Battlefield, saga_id);
        // Bob controls the resolving chapter III ability (spec.controller = "actor").
        let mut entry = stack_entry(BOB, source, StackKind::TriggeredAbility, vec![]);
        entry.object.program = ProgramRef {
            card: saga_id.into(),
            ability: Some(format!("{saga_id}:entry:lore")),
        };
        let path = InstructionPath::flat(0).unwrap();
        let setup = start_linked_exile_setup(
            &mut state,
            &catalog,
            &entry,
            ExileLinkLifetime::LinkedSourceEffect,
            &LinkedExileSubject::SourceObject,
            &path,
        )
        .unwrap();
        assert!(matches!(
            setup,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let ret_op = Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::BattlefieldController,
            tapped: false,
            delayed_next_end_step: false,
            entry_counters: Vec::new(),
            transformed: true,
        };
        let proposals =
            super::super::movement_proposals(&state, &catalog, &entry, &ret_op, None).unwrap();
        assert_eq!(proposals.len(), 1);
        let options =
            super::super::ordinary_zone_options(&state, &catalog, &entry, &ret_op, &proposals)
                .unwrap();
        assert_eq!(options.enters_transformed, vec![proposals[0].object]);
        let ZoneProgress::Complete(draft) =
            events::prepare_zone_with_options(&state, &catalog, proposals, options).unwrap()
        else {
            panic!("expected complete transformed Saga return");
        };
        let arrivals =
            events::commit_zone_change_with_demands(&mut state, &catalog, draft, BTreeMap::new())
                .unwrap();
        let _ = state.drain_exile_links_for_source(source, ExileLinkLifetime::LinkedSourceEffect);
        assert_eq!(arrivals.len(), 1);
        let returned = arrivals[0].object;
        assert_eq!(state.object(returned).unwrap().zone, Zone::Battlefield);
        assert_eq!(state.object(returned).unwrap().controller, BOB);
        assert_eq!(state.object(returned).unwrap().owner, ALICE);
        assert_eq!(state.face_state(returned), Some(FaceState::Back));
        assert!(state.is_transformed(returned));
        assert!(state.transformed_timestamp(returned).is_some());
        // CR 712.14a: front-face Saga lore entry rule must not apply to back face.
        assert_eq!(
            state.counter_count(returned, events::counter_name(CounterKind::Lore)),
            Ok(0)
        );
        assert!(state.all_exile_links().is_empty());
    }

    #[test]
    fn cr712_14a_creature_returns_transformed_as_planeswalker_with_back_face_loyalty() {
        use crate::game::artifacts::entry::IntrinsicCounterType;
        use crate::game::artifacts::instruction::CounterKind;
        use crate::game::artifacts::{CardFaceDefinition, CardLayout, EntryRule, fixture_catalog_v6};
        use crate::game::state::FaceState;

        let pin = "2".repeat(64);
        let flip_id = "70000000-0000-0000-0000-000000000011";
        let flip_def = CardDefinition {
            layout: CardLayout::Transform,
            secondary_face: Some(CardFaceDefinition {
                face_id: "back".into(),
                name: "Ajani, Nacatl Avenger".into(),
                card_types: vec![CardType::Planeswalker],
                legendary: true,
                basic: false,
                snow: false,
                world: false,
                subtypes: vec!["ajani".into()],
                power: None,
                toughness: None,
                loyalty: Some(3),
                defense: None,
                keywords: vec![],
                colors: vec![ManaColor::Red, ManaColor::White],
                mana_cost: None,
                aura_enchant: None,
                saga_final_chapter: None,
                abilities: vec![AbilityDefinition {
                    id: format!("{flip_id}:back:entry:loyalty"),
                    kind: AbilityKind::Entry {
                        rule: EntryRule::IntrinsicCounter {
                            counter: CounterKind::Loyalty,
                            amount: 3,
                            required_type: Some(IntrinsicCounterType::Planeswalker),
                        },
                    },
                    targets: vec![],
                    instructions: vec![],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                }],
            }),
            snow: false,
            world: false,
            id: flip_id.into(),
            name: "Ajani, Nacatl Pariah".into(),
            card_types: vec![CardType::Creature],
            legendary: true,
            basic: false,
            token: false,
            subtypes: vec!["cat".into(), "warrior".into()],
            power: Some(1),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::Red, ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{flip_id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let plain_def = card_def(VICTIM_CARD, "Bear", vec![CardType::Creature], vec![]);
        let catalog = fixture_catalog_v6(vec![flip_def, plain_def]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "linked-exile-transformed-pw".into(),
                seed: 22,
                first_player: ALICE,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Alice".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Bob".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    fixture_card(flip_id, ALICE, Zone::Battlefield),
                    fixture_card(VICTIM_CARD, BOB, Zone::Exile),
                ],
            },
        )
        .unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.step = Step::PrecombatMain;
        // Non-transforming card must fail ZoneOptions::validate.
        let bear = find_ref(&state, BOB, Zone::Exile, VICTIM_CARD);
        let bear_prop = ZoneProposal::for_object(&state, bear, Zone::Battlefield, Some(BOB)).unwrap();
        assert!(
            events::prepare_zone_with_options(
                &state,
                &catalog,
                vec![bear_prop],
                ZoneOptions {
                    enters_transformed: vec![bear],
                    ..ZoneOptions::default()
                },
            )
            .is_err()
        );
        let source = find_ref(&state, ALICE, Zone::Battlefield, flip_id);
        let entry = stack_entry(BOB, source, StackKind::TriggeredAbility, vec![]);
        let path = InstructionPath::flat(0).unwrap();
        start_linked_exile_setup(
            &mut state,
            &catalog,
            &entry,
            ExileLinkLifetime::LinkedSourceEffect,
            &LinkedExileSubject::SourceObject,
            &path,
        )
        .unwrap();
        let ret_op = Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::BattlefieldOwner,
            tapped: false,
            delayed_next_end_step: false,
            entry_counters: Vec::new(),
            transformed: true,
        };
        let proposals =
            super::super::movement_proposals(&state, &catalog, &entry, &ret_op, None).unwrap();
        let options =
            super::super::ordinary_zone_options(&state, &catalog, &entry, &ret_op, &proposals)
                .unwrap();
        let ZoneProgress::Complete(draft) =
            events::prepare_zone_with_options(&state, &catalog, proposals, options).unwrap()
        else {
            panic!("expected complete transformed Planeswalker return");
        };
        let arrivals =
            events::commit_zone_change_with_demands(&mut state, &catalog, draft, BTreeMap::new())
                .unwrap();
        let _ = state.drain_exile_links_for_source(source, ExileLinkLifetime::LinkedSourceEffect);
        let returned = arrivals[0].object;
        assert_eq!(state.object(returned).unwrap().controller, ALICE);
        assert_eq!(state.face_state(returned), Some(FaceState::Back));
        assert!(state.is_transformed(returned));
        assert_eq!(
            state.counter_count(returned, events::counter_name(CounterKind::Loyalty)),
            Ok(3)
        );
        assert!(state.all_exile_links().is_empty());
    }
}
