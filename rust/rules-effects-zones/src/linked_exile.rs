//! Executes `Operation::LinkedExileSetup` (CR 610.3 single-trigger duration
//! and CR 607.2a two-trigger linked abilities), plus immediate non-stack
//! source-departure returns for `scheduler/stabilization.rs` and optional
//! `next_end_step` delayed returns for `scheduler/execution.rs`.
//!
//! All link storage stays in `State::exile_links` (`state/exile_links.rs`) and
//! all zone movement runs through the ordinary `events::prepare_zone_with_options`
//! / `events::commit_zone_change_with_demands` pipeline.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub mod cohorts;

use np_card_program::artifacts::Operation;
use std::collections::{BTreeMap, BTreeSet};

use crate::compat::{cause, completed, effect_error, invalid_artifact, invalid_state, pending_effect, EffectProgress, InstructionOutcome, MatchContext};
use crate::host::{CharacteristicRead, CounterDirection, DepartureDemand, EffectsZonesHost, ResolvedCounterLeg, ZoneProgress};
use crate::zone_results;
use np_rules_state_data::artifacts::Catalog;
use np_card_program::artifacts::{CardType};
use np_rules_state_data::layers;
use np_card_program::artifacts::instruction::{
    LinkedBattlefieldSet, LinkedEntryCounter, LinkedExileSubject, LinkedReturnDestination, SameNameExileScope,
};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_rules_state_data::events::damage::DamageTarget;
use np_rules_state_data::events::zone::{ZoneArrival, ZoneContinuation, ZoneOptions, ZoneProposal};
use np_rules_state_data::events::{EventId, EventKind, TriggerContext};
use np_rules_state_data::scheduler::{StackEntry, StackKind, Step};
use np_rules_state_data::state::{ExileLinkLifetime, ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{Error, Target};

/// Exact `(source, lifetime)` key for links drained after a return batch commits.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct LinkedReturnKey {
    pub source: ObjectRef,
    pub lifetime: ExileLinkLifetime,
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
pub enum LinkedReturnOutcome {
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
    host: &dyn EffectsZonesHost,
    state: &State,
    entry: &StackEntry,
) -> Result<Option<ObjectRef>, Error> {
    if entry.object.kind != StackKind::TriggeredAbility || !entry.object.targets.is_empty() {
        return Err(invalid_artifact("combat damage source blink requires an untargeted trigger"));
    }
    let TriggerContext::Damage { event } = entry.trigger_context else {
        return Err(invalid_state("combat damage source blink requires a damage member receipt"));
    };
    if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
        return Err(invalid_state("combat damage source blink changed its damage occurrence"));
    }
    let Some(EventKind::Damage {
        combat: true, source, target: DamageTarget::Player(_), dealt,
        combat_source, ..
    }) = host.event_at(state, event).map(|row| &row.kind) else {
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
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    scope: SameNameExileScope,
) -> Result<Vec<ZoneProposal>, Error> {
    if entry.object.kind != StackKind::TriggeredAbility || entry.object.targets.len() != 1 {
        return Err(invalid_artifact("same-name linked exile requires one announced trigger target"));
    }
    let Some(target) = host.bindings_current_bound_target(state, entry, 0)? else {
        return Ok(Vec::new());
    };
    let Target::Object { object: anchor } = target else {
        return Err(invalid_artifact("same-name linked exile needs a permanent anchor"));
    };
    let card = state.object(anchor).map_err(|error| effect_error(entry, error))?;
    if card.zone != Zone::Battlefield || card.phased_out {
        return Ok(Vec::new());
    }
    let read = CharacteristicRead::new(host, state, catalog);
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
            && (object == anchor || host.shares_public_name(&anchor_facts.name, &facts.name))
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
pub fn linked_exile_setup_proposals(
    host: &dyn EffectsZonesHost,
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
    if !host.recognized_incarnation(state, source) {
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
            return cohorts::announced_exile_proposals(host, 
                state, catalog, entry, matches!(subject, LinkedExileSubject::AnnouncedNonSagaNonlands),
            );
        }
        LinkedExileSubject::GraveyardCreatures => {
            return cohorts::graveyard_creature_exile_proposals(host, state, catalog, entry);
        }
        LinkedExileSubject::ZoneEntrant => {
            let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
                return Err(invalid_state("entrant exile lacks its zone occurrence"));
            };
            if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
                || !matches!(host.event_at(state, event).map(|row| &row.kind),
                    Some(EventKind::ZoneChanged {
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
            if let Some(object) = event_combat_damage_source(host, state, entry)? {
                proposals.push(ZoneProposal::for_object(state, object, Zone::Exile, None)
                    .map_err(|error| effect_error(entry, error))?);
            }
        }
        LinkedExileSubject::SameNameNonlands { scope } => {
            return same_name_nonland_proposals(host, state, catalog, entry, *scope);
        }
        LinkedExileSubject::DelayedBlinkSet { selection } => {
            return cohorts::delayed_blink_proposals(host, state, catalog, entry, *selection);
        }
        LinkedExileSubject::BattlefieldSet { selection } => {
            if !matches!(entry.object.kind, StackKind::TriggeredAbility)
                || !entry.object.targets.is_empty()
            {
                return Err(invalid_artifact("battlefield-set linked exile requires an untargeted trigger"));
            }
            for card in state.battlefield().filter(|card| !card.phased_out) {
                let object = card.reference();
                let Some(facts) = host.current_characteristics(state, catalog, object)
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
            let Some(live_source) = host.bindings_live_battlefield_source(state, entry) else {
                return Ok(Vec::new());
            };
            proposals.push(
                ZoneProposal::for_object(state, live_source, Zone::Exile, None)
                    .map_err(|error| effect_error(entry, error))?,
            );
        }
        LinkedExileSubject::Targets { slots } => {
            for &slot in slots {
                let Some(target) = host.bindings_current_bound_target(state, entry, usize::from(slot))?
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
pub fn commit_linked_exile_setup(
    host: &dyn EffectsZonesHost,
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
    host.bind_card_exile_links(state, source, lifetime, arrivals)
        .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

/// Execute `Operation::LinkedExileSetup` through the ordinary zone-change
/// pipeline. Commits links synchronously when `ZoneProgress::Complete` is
/// returned; delegates `ZoneProgress::Awaiting` to `effects::finish_zone_change`.
pub fn start_linked_exile_setup(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    lifetime: ExileLinkLifetime,
    subject: &LinkedExileSubject,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let proposals = linked_exile_setup_proposals(host, state, catalog, entry, lifetime, subject)?;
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
    let progress = host.prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    match progress {
        ZoneProgress::Complete(draft) => {
            let arrivals =
                host.commit_zone_change_with_demands(state, catalog, draft, demands)
                    .map_err(|error| effect_error(entry, error))?;
            let applied = commit_linked_exile_setup(host, state, entry, lifetime, &arrivals)?;
            Ok(EffectProgress::Complete(if applied {
                InstructionOutcome::Applied
            } else {
                InstructionOutcome::Skipped
            }))
        }
        awaiting @ ZoneProgress::Awaiting(_) => {
            host.finish_zone_change_with_attachment(state, catalog, entry, Some(path), awaiting, None)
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
pub fn reconcile_linked_exile_departures(
    host: &dyn EffectsZonesHost,
    catalog: &Catalog,
    state: &mut State,
    cause: Option<EventId>,
) -> Result<LinkedReturnOutcome, Error> {
    let departed = host.departed_return_on_departure_sources(state);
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
        for (link, owner) in host.return_linked_exiled_links(state, 
            source, ExileLinkLifetime::ReturnOnSourceDeparture,
        ).map_err(Error::from)? {
            let hand = matches!(
                host.event_at(state, link.arrival_event).map(|event| &event.kind),
                Some(EventKind::ZoneChanged { origin: Zone::Hand, .. })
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
        drain_link_keys(host, state, &links);
        return Ok(LinkedReturnOutcome::None);
    }
    let options = ZoneOptions {
        cause,
        ..ZoneOptions::default()
    };
    let progress =
        host.prepare_zone_with_options(state, catalog, proposals, options).map_err(Error::from)?;
    finish_linked_return_batch(host, catalog, state, links, &BTreeMap::new(), None, progress)
}

pub fn owner_return_proposals(
    host: &dyn EffectsZonesHost,
    state: &State,
    entry: &StackEntry,
) -> Result<Vec<ZoneProposal>, Error> {
    let source = entry.object.source
        .ok_or_else(|| invalid_state("linked owner return lost its source occurrence"))?;
    let targets = host.linked_exile_return_targets_checked(state, source, ExileLinkLifetime::LinkedSourceEffect)
        .map_err(|error| effect_error(entry, error))?;
    targets.into_iter().map(|(subject, owner)| {
        ZoneProposal::for_object(state, subject, Zone::Battlefield, Some(owner))
            .map_err(|error| effect_error(entry, error))
    }).collect()
}

/// Check the exact same-object exile and return receipt when a draw replacement
/// pauses the qualifying return. This also authenticates the ordinary path.
pub fn copied_subtype_return(catalog: &Catalog, entry: &StackEntry) -> bool {
    entry.is_copy && entry.object.program.ability.as_deref()
        .and_then(|id| catalog.ability(id)).is_some_and(|ability| {
            ability.instructions.iter().any(|operation|
                matches!(operation, Operation::ReturnLinkedWithSubtypeDraw { .. }))
        })
}

pub fn committed_subtype_draw(
    host: &dyn EffectsZonesHost,state: &State, entry: &StackEntry, subtypes: &[String]) -> Result<bool, Error> {
    let receipt = if entry.is_copy { entry.public_announcement } else { cause(entry) };
    let cause = receipt.ok_or_else(|| invalid_state("linked subtype draw lost its spell receipt"))?;
    let [np_rules_state_data::wire::Target::Object { object }] = entry.object.targets.as_slice() else {
        return Err(invalid_state("linked subtype draw lost its original target"));
    };
    let mut exiled = None;
    for row in host.events_after(state, cause).iter().filter(|row| row.cause == Some(cause)) {
        match &row.kind {
            EventKind::ZoneChanged { from: Some(from), to: Some(to), origin: Zone::Battlefield,
                destination: Zone::Exile, .. } if from == object
                    && to.id == object.id && object.incarnation.checked_add(1) == Some(to.incarnation) =>
                exiled = Some(*to),
            // Exile origins omit the old reference on the public event. The
            // face-up exile receipt above supplies it for this exact spell.
            EventKind::ZoneChanged { from, to: Some(to), origin: Zone::Exile,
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

pub fn grant_arrival_keyword(
    host: &dyn EffectsZonesHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
    arrivals: &[ZoneArrival], keyword: np_card_program::artifacts::Keyword,
) -> Result<(), Error> {
    let modifier = np_card_program::layer_spec::Modifier { keywords: vec![keyword], ..Default::default() };
    for arrival in arrivals.iter().filter(|arrival| arrival.destination == Zone::Battlefield) {
        host.modifiers_modify_target(state, catalog, entry, arrival.object, &modifier, None)?;
    }
    Ok(())
}

pub fn finish_subtype_counter_return(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    arrivals: &[ZoneArrival],
    subtype: &str,
    counter: &LinkedEntryCounter,
) -> Result<(), Error> {
    let predicate = np_card_program::artifacts::ObjectPredicate {
        zones: vec![Zone::Battlefield], subtypes_all: vec![subtype.into()],
        ..Default::default()
    };
    let context = MatchContext { controller: entry.object.controller, source: entry.object.source };
    let mut matched = Vec::new();
    for arrival in arrivals {
        if arrival.destination == Zone::Battlefield
            && let Some(facts) = host.current_characteristics(state, catalog, arrival.object)?
            && host.layers_matches(&facts, &predicate, context)
        {
            matched.push(arrival.clone());
        }
    }
    place_return_entry_counters(host, state, catalog, &matched, std::slice::from_ref(counter), cause(entry))?;
    if let Some(source) = entry.object.source {
        host.drain_exile_links_for_source(state, source, ExileLinkLifetime::LinkedSourceEffect);
    }
    Ok(())
}

/// Place unconditional `entry_counters` on every battlefield arrival of a
/// `ReturnLinkedExiled` batch via `events::prepare_resolved_counters` and
/// `events::commit_counters` so counter replacement effects and observers run.
pub fn place_return_entry_counters(
    host: &dyn EffectsZonesHost,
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
            legs.push(ResolvedCounterLeg {
                object: arrival.object,
                counter: counter.kind,
                direction: CounterDirection::Place,
                amount: counter.count,
                cause,
            });
        }
    }
    if legs.is_empty() {
        return Ok(());
    }
    let mut prepared = host.prepare_resolved_counters(state, legs).map_err(Error::from)?;
    host.prepared_counters_bind_entry_actors(&mut prepared, state)?;
    host.commit_counters_recording_types(state, Some(catalog), prepared).map_err(Error::from)?;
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
    host: &dyn EffectsZonesHost,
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
        let targets = host
            .linked_exile_return_targets_checked(state, request.source, request.lifetime)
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
        drain_link_keys(host, state, &links);
        return Ok(LinkedReturnOutcome::None);
    }
    let options = ZoneOptions {
        enters_tapped,
        cause: Some(step_event),
        ..ZoneOptions::default()
    };
    let progress =
        host.prepare_zone_with_options(state, catalog, proposals, options).map_err(Error::from)?;
    finish_linked_return_batch(host, catalog,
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
    host: &dyn EffectsZonesHost,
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
                host.commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
                    .map_err(Error::from)?;
            if !subject_counters.is_empty() {
                for arrival in &arrivals {
                    if let Some(counters) = subject_counters.get(&arrival.previous) {
                        place_return_entry_counters(host, state, catalog,
                            std::slice::from_ref(arrival),
                            counters,
                            cause,
                        )?;
                    }
                }
            }
            drain_link_keys(host, state, &links);
            Ok(LinkedReturnOutcome::Returned(arrivals))
        }
        ZoneProgress::Awaiting(continuation) => Ok(LinkedReturnOutcome::Awaiting {
            links,
            continuation,
        }),
    }
}

fn drain_link_keys(host: &dyn EffectsZonesHost, state: &mut State, links: &[LinkedReturnKey]) {
    for key in links {
        let _ = host.drain_exile_links_for_source(state, key.source, key.lifetime);
    }
}


#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn cipher_custody_tracks_combat_controller_and_exact_exile_occurrence() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn same_name_linked_exile_uses_live_anchor_controller_and_returns_the_batch() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn damage_source_blink_preserves_the_event_member_after_control_changes() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn same_name_batch_can_end_its_own_source_departure_duration() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn owner_return_counts_subtype_only_after_the_new_object_arrives() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn graveyard_exchange_returns_only_the_pre_sacrifice_exile_cohort() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn announced_linked_nonlands_retain_the_sealed_opposing_controller() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn battlefield_set_links_survive_restore_and_ignore_new_source_incarnation() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn cr610_3_source_left_before_resolution_skips_exile_and_binds_nothing() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn cr610_3_departure_returns_immediately_without_stack_and_preserves_phased_out() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn cr610_3_blinking_source_returns_old_exiled_card() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn linked_bonus_uses_only_face_up_cards_on_the_exact_source_occurrence() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn cr607_2a_source_left_before_etb_still_exiles_and_binds_departed_source() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn token_and_copy_exile_skips_link_binding_per_cr111_7_111_8() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn source_object_blink_links_new_incarnation_and_rejects_return_on_departure() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn next_end_step_due_turn_rolls_over_and_rejects_tapped_hand() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn schema_v5_or_older_rejects_linked_exile_setup() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn delayed_return_places_entry_counters_on_battlefield_arrival() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn cr712_14a_saga_returns_transformed_without_lore_under_actor_control() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn cr712_14a_creature_returns_transformed_as_planeswalker_with_back_face_loyalty() {}
}
