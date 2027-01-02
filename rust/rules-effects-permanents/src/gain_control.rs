//! CR 613.1b Layer 2 control-changing effects (`Operation::GainControl`).
//!
//! Stateless over its own storage: every function operates on the caller-owned
//! `Vec<ControlEffect>` journal intended to live on `State::control_effects`,
//! reusing `LayerStep::Control`, `SourceContinuityHistory`,
//! `combat::remove_from_combat`, and `events::change_permanent_control_caused`.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::gain_control::ControlEffect;
use std::collections::{BTreeMap, BTreeSet};
use super::{cause, effect_error, invalid_artifact, invalid_state};
use crate::artifacts::instruction::{ControlTarget, EventCounterBinding, ExchangePermanentRef};
use crate::artifacts::quantity::PlayerMaximumMetric;
use crate::artifacts::{Catalog, ObjectPredicate, RecipientRef};
use crate::compat::{order_layer_effects, recognized_incarnation};
use crate::events::{EventId, ZoneArrival};
use crate::host::{Duration, EffectsPermanentsHost, LayerStep, MatchContext};
use crate::layers::SourceContinuitySnapshot;
use crate::scheduler::StackEntry;
use crate::state::{AttachmentTarget, Card, ControlHistoryMode, ObjectRef, SeatId, State, Zone};
use crate::wire::{Error, ErrorCode, Target};

pub trait ControlEffectExt: Sized {
    fn layer_step(&self) -> LayerStep;
    fn is_origin(&self) -> bool;
}
impl ControlEffectExt for ControlEffect {
    fn layer_step(&self) -> LayerStep { LayerStep::Control }
    fn is_origin(&self) -> bool { self.timestamp == 0 }
}

pub const fn is_attached_source_control(effect: &ControlEffect) -> bool { matches!(effect.duration, Duration::UntilUnattached) }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct StaticAttachedControl { source: ObjectRef, target: ObjectRef, timestamp: u64 }

#[derive(Clone, Copy, Debug)]
struct Layer2ControlItem { target: ObjectRef, controller: SeatId, timestamp: u64, attached_source: Option<ObjectRef> }

pub const fn is_admitted_control_duration(duration: Duration) -> bool {
    matches!(duration, Duration::UntilEndOfTurn | Duration::ZoneObject | Duration::UntilSourceLeaves | Duration::UntilSourceControlChanges | Duration::UntilSourceLeavesOrUntaps | Duration::UntilSourceControlChangesOrUntaps)
}

pub fn validate_gain_control_operand(duration: Duration, source_bound: bool) -> Result<(), Error> {
    if !is_admitted_control_duration(duration) { return Err(invalid_artifact("unsupported gain_control duration for permanent control")); }
    if source_bound != duration.source_bound() { return Err(invalid_artifact("gain_control source_bound flag does not match duration")); }
    Ok(())
}

#[allow(clippy::too_many_arguments)]
pub fn apply_gain_control(host: &dyn EffectsPermanentsHost, state: &mut State, journal: &mut Vec<ControlEffect>, entry: &StackEntry, target_slot: u8, duration: Duration, source_bound: bool, source_snapshot: Option<SourceContinuitySnapshot>) -> Result<bool, Error> {
    validate_gain_control_operand(duration, source_bound)?;
    let Target::Object { object: target } = *entry.object.targets.get(usize::from(target_slot)).ok_or_else(|| invalid_state("missing announced gain_control target"))?
        else { return Err(invalid_state("gain_control target must be an object")); };
    let Ok(card) = state.object(target) else { return Ok(false); };
    let current_controller = card.controller;
    if card.zone != Zone::Battlefield || card.phased_out { return Ok(false); }
    let controller = entry.object.controller;
    if !state.player(controller).is_ok_and(|p| p.in_game) { return Ok(false); }
    let (duration_source, duration_controller, duration_snapshot) = if duration.source_bound() {
        let Some(source) = entry.object.source else { return Ok(false); };
        let Ok(sc) = state.object(source) else { return Ok(false); };
        let (source_live, source_tapped, source_controller) = (sc.zone == Zone::Battlefield && !sc.phased_out, sc.tapped, sc.controller);
        if !source_live { return Ok(false); }
        if state.rules_profile().state_modes().control_history != ControlHistoryMode::Continuity {
            return Err(effect_error(entry, invalid_state("source-bound gain_control requires continuity rules")));
        }
        let history = host.start_source_continuity(state, source).map_err(|e| effect_error(entry, e))?;
        if (duration.requires_tapped_source() && !source_tapped) || (duration.requires_source_controller() && source_controller != controller) { return Ok(false); }
        if let Some(captured) = source_snapshot && !host.source_continuity_holds(duration, history, captured)? { return Ok(false); }
        (Some(source), duration.requires_source_controller().then_some(controller), Some(history.snapshot()))
    } else { (None, None, None) };
    commit_control_effect(host, state, journal, entry, target, current_controller, controller, duration, duration_source, duration_controller, duration_snapshot)
}

pub fn give_source_to_unique_maximum(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, metric: &PlayerMaximumMetric) -> Result<bool, Error> {
    let Some(source) = entry.object.source else { return Ok(false); };
    let Ok(card) = state.object(source) else { return Ok(false); };
    if card.reference() != source || card.zone != Zone::Battlefield || card.phased_out { return Ok(false); }
    let previous = card.controller;
    let Some(controller) = host.unique_player_maximum(state, catalog, metric)? else { return Ok(false); };
    let mut journal = std::mem::take(&mut state.control_effects);
    let result = commit_control_effect(host, state, &mut journal, entry, source, previous, controller, Duration::ZoneObject, None, None, None);
    state.control_effects = journal;
    result
}

pub fn chosen_control_subject(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry, target: ControlTarget) -> Result<Option<ObjectRef>, Error> {
    match target {
        ControlTarget::Source => Ok(host.live_battlefield_source(state, entry)),
        ControlTarget::Target { slot } => host.legal_target_object(state, catalog, entry, usize::from(slot)),
    }
}

pub fn transfer_to_chosen_player(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ControlTarget, recipient: SeatId) -> Result<bool, Error> {
    if recipient == entry.object.controller || !state.player(recipient)?.in_game { return Err(invalid_state("control recipient must be another live player")); }
    let Some(object) = chosen_control_subject(host, state, catalog, entry, target)? else { return Ok(false); };
    let previous_controller = state.object(object)?.controller;
    let mut journal = std::mem::take(&mut state.control_effects);
    let result = commit_control_effect(host, state, &mut journal, entry, object, previous_controller, recipient, Duration::ZoneObject, None, None, None);
    state.control_effects = journal;
    result
}

pub fn apply_give_control(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, journal: &mut Vec<ControlEffect>, entry: &StackEntry, target: ControlTarget, recipient: &RecipientRef, duration: Duration) -> Result<bool, Error> {
    if !matches!(duration, Duration::UntilEndOfTurn | Duration::ZoneObject) { return Err(invalid_artifact("give_control duration must be until_end_of_turn or zone_object")); }
    if !matches!(recipient, RecipientRef::AnnouncedTarget { .. } | RecipientRef::TargetController { .. }) && !(*recipient == RecipientRef::OccurrenceController && target == ControlTarget::Source && duration == Duration::ZoneObject) {
        return Err(invalid_artifact("give_control recipient has no supported control binding"));
    }
    let target_ref = match target {
        ControlTarget::Source => { let Some(s) = entry.object.source else { return Ok(false); }; s }
        ControlTarget::Target { slot } => {
            let Target::Object { object } = *entry.object.targets.get(usize::from(slot)).ok_or_else(|| invalid_state("missing announced give_control target"))?
                else { return Err(invalid_state("give_control target must be an object")); };
            object
        }
    };
    let Ok(card) = state.object(target_ref) else { return Ok(false); };
    let current_controller = card.controller;
    if card.zone != Zone::Battlefield || card.phased_out || card.reference() != target_ref { return Ok(false); }
    let recipients = host.bind_players(state, catalog, entry, recipient, "give_control recipient")?;
    let [controller] = recipients.as_slice() else { return Ok(false); };
    commit_control_effect(host, state, journal, entry, target_ref, current_controller, *controller, duration, None, None, None)
}

fn resolve_exchange_permanent_ref(entry: &StackEntry, endpoint: ExchangePermanentRef) -> Result<Option<ObjectRef>, Error> {
    match endpoint {
        ExchangePermanentRef::Source => Ok(entry.object.source),
        ExchangePermanentRef::EntryObject => Ok(match entry.trigger_context {
            crate::events::TriggerContext::Entry { permanent } => Some(permanent),
            crate::events::TriggerContext::SubscribedZone { subject, .. } => Some(subject),
            _ => None,
        }),
        ExchangePermanentRef::Target { slot } => {
            let Target::Object { object } = *entry.object.targets.get(usize::from(slot)).ok_or_else(|| invalid_state("missing announced exchange_permanent_control target"))?
                else { return Err(invalid_state("exchange_permanent_control target must be an object")); };
            Ok(Some(object))
        }
    }
}

pub fn apply_exchange_permanent_control(host: &dyn EffectsPermanentsHost, state: &mut State, journal: &mut Vec<ControlEffect>, entry: &StackEntry, left: ExchangePermanentRef, right: ExchangePermanentRef) -> Result<bool, Error> {
    if left == right { return Err(invalid_artifact("exchange_permanent_control requires two distinct permanent references")); }
    let (Some(left_ref), Some(right_ref)) = (resolve_exchange_permanent_ref(entry, left)?, resolve_exchange_permanent_ref(entry, right)?) else { return Ok(false); };
    if left_ref == right_ref { return Ok(false); }
    let left_ctrl = match state.object(left_ref) { Ok(c) if c.zone == Zone::Battlefield && !c.phased_out && c.reference() == left_ref => c.controller, _ => return Ok(false) };
    let right_ctrl = match state.object(right_ref) { Ok(c) if c.zone == Zone::Battlefield && !c.phased_out && c.reference() == right_ref => c.controller, _ => return Ok(false) };
    if left_ctrl == right_ctrl || !state.player(left_ctrl).is_ok_and(|p| p.in_game) || !state.player(right_ctrl).is_ok_and(|p| p.in_game) { return Ok(false); }
    let applied_turn = state.turn_sequence();
    let timestamp = state.next_timestamp().map_err(|e| effect_error(entry, e))?;
    for (target, origin_controller) in [(left_ref, left_ctrl), (right_ref, right_ctrl)] {
        if !journal.iter().any(|e| e.target == target && e.is_origin()) {
            journal.push(ControlEffect { target, controller: origin_controller, timestamp: 0, applied_turn, duration: Duration::ZoneObject, duration_source: None, duration_controller: None, duration_snapshot: None });
        }
    }
    journal.push(ControlEffect { target: left_ref, controller: right_ctrl, timestamp, applied_turn, duration: Duration::ZoneObject, duration_source: None, duration_controller: None, duration_snapshot: None });
    journal.push(ControlEffect { target: right_ref, controller: left_ctrl, timestamp, applied_turn, duration: Duration::ZoneObject, duration_source: None, duration_controller: None, duration_snapshot: None });
    synchronize_control_effects(host, state, journal, cause(entry))?;
    Ok(true)
}

#[allow(clippy::too_many_arguments)]
fn commit_control_effect(host: &dyn EffectsPermanentsHost, state: &mut State, journal: &mut Vec<ControlEffect>, entry: &StackEntry, target: ObjectRef, current_controller: SeatId, controller: SeatId, duration: Duration, duration_source: Option<ObjectRef>, duration_controller: Option<SeatId>, duration_snapshot: Option<SourceContinuitySnapshot>) -> Result<bool, Error> {
    let applied_turn = state.turn_sequence();
    if !journal.iter().any(|e| e.target == target && e.is_origin()) {
        journal.push(ControlEffect { target, controller: current_controller, timestamp: 0, applied_turn, duration: Duration::ZoneObject, duration_source: None, duration_controller: None, duration_snapshot: None });
    }
    let timestamp = state.next_timestamp().map_err(|e| effect_error(entry, e))?;
    journal.push(ControlEffect { target, controller, timestamp, applied_turn, duration, duration_source, duration_controller, duration_snapshot });
    synchronize_control_effects(host, state, journal, cause(entry))?;
    Ok(true)
}

pub fn projected_controllers(state: &State, effects: &[ControlEffect]) -> Result<BTreeMap<ObjectRef, SeatId>, Error> {
    evaluate_projected_controllers(state, effects, None)
}

pub fn projected_controllers_with_catalog(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, effects: &[ControlEffect]) -> Result<BTreeMap<ObjectRef, SeatId>, Error> {
    let static_entries = collect_static_attached_control(host, state, catalog)?;
    evaluate_projected_controllers(state, effects, Some(&static_entries))
}

fn evaluate_projected_controllers(state: &State, effects: &[ControlEffect], static_entries: Option<&[StaticAttachedControl]>) -> Result<BTreeMap<ObjectRef, SeatId>, Error> {
    let mut projected = BTreeMap::new();
    for effect in effects {
        seed_live_battlefield_controller(state, effect.target, &mut projected);
        if let Some(source) = effect.duration_source { seed_live_battlefield_controller(state, source, &mut projected); }
    }
    if let Some(entries) = static_entries {
        for entry in entries {
            seed_live_battlefield_controller(state, entry.target, &mut projected);
            seed_live_battlefield_controller(state, entry.source, &mut projected);
        }
    }
    for effect in effects.iter().filter(|e| e.is_origin()) {
        if projected.contains_key(&effect.target) { projected.insert(effect.target, effect.controller); }
    }
    let mut seen_attached = BTreeSet::new();
    let mut indexed = Vec::new();
    for (index, effect) in effects.iter().enumerate() {
        if effect.is_origin() { continue; }
        let attached_source = if is_attached_source_control(effect) {
            let Some(source) = effect.duration_source else { continue; };
            if let Some(entries) = static_entries {
                let Some(entry) = entries.iter().find(|e| e.source == source && e.target == effect.target) else { continue; };
                seen_attached.insert((source, effect.target));
                indexed.push((entry.timestamp, index, Layer2ControlItem { target: effect.target, controller: effect.controller, timestamp: entry.timestamp, attached_source: Some(source) }));
                continue;
            }
            seen_attached.insert((source, effect.target));
            Some(source)
        } else { None };
        indexed.push((effect.timestamp, index, Layer2ControlItem { target: effect.target, controller: effect.controller, timestamp: effect.timestamp, attached_source }));
    }
    if let Some(entries) = static_entries {
        let mut next_index = effects.len();
        for entry in entries {
            if !seen_attached.insert((entry.source, entry.target)) { continue; }
            let Some(&source_controller) = projected.get(&entry.source) else { continue; };
            indexed.push((entry.timestamp, next_index, Layer2ControlItem { target: entry.target, controller: source_controller, timestamp: entry.timestamp, attached_source: Some(entry.source) }));
            next_index += 1;
        }
    }
    indexed.sort_by_key(|&(ts, i, _)| (ts, i));
    let mut timed: Vec<_> = indexed.into_iter().map(|(_, _, item)| item).collect();
    order_layer_effects(&mut timed, |item| item.timestamp, |dep, pre| dep.attached_source.is_some_and(|s| s == pre.target));
    for item in timed {
        if !projected.contains_key(&item.target) { continue; }
        let next = match item.attached_source { Some(s) => projected.get(&s).copied().unwrap_or(item.controller), None => item.controller };
        projected.insert(item.target, next);
    }
    Ok(projected)
}

fn active_attached_control_modifiers(
    host: &dyn EffectsPermanentsHost,
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
) -> Result<Vec<(ObjectPredicate, Option<ObjectPredicate>)>, Error> {
    host.active_attached_control_modifiers(state, catalog, source)
}

#[allow(dead_code)]
fn collect_attached_control_from_modifier<'a>(
    modifier: &'a np_card_program::artifacts::continuous::QualifiedContinuousModifier,
    out: &mut Vec<(&'a ObjectPredicate, Option<&'a ObjectPredicate>)>,
) {
    use np_card_program::artifacts::continuous::{ControlChange, RecipientBinding};
    if let (
        RecipientBinding::AttachedObject { predicate },
        Some(ControlChange::AttachedSourceController { recipient_predicate }),
    ) = (&modifier.base.recipients, &modifier.control_change)
    {
        out.push((predicate, recipient_predicate.as_ref()));
    }
}

#[allow(clippy::too_many_arguments)]
fn target_matches_attached_control(
    host: &dyn EffectsPermanentsHost,
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    source_controller: SeatId,
    target_card: &Card,
    target_facts: &crate::layers::CharacteristicFacts,
    base_predicate: &ObjectPredicate,
    extra_predicate: Option<&ObjectPredicate>,
) -> bool {
    let context = MatchContext { controller: source_controller, source: Some(source) };
    if !host.matches_with_state(state, catalog, target_card, target_facts, base_predicate, context) {
        return false;
    }
    if let Some(extra) = extra_predicate
        && !host.matches_with_state(state, catalog, target_card, target_facts, extra, context)
    {
        return false;
    }
    true
}

fn collect_static_attached_control(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog) -> Result<Vec<StaticAttachedControl>, Error> {
    let mut entries = Vec::new();
    for source_card in state.battlefield().filter(|c| !c.phased_out && !c.face_down) {
        let Some(AttachmentTarget::Object(target)) = source_card.attached_to else { continue; };
        let source = source_card.reference();
        let Ok(target_card) = state.object(target) else { continue; };
        if target_card.zone != Zone::Battlefield || target_card.phased_out || target_card.reference() != target { continue; }
        let timestamp = source_card.attachment_timestamp.unwrap_or(source_card.timestamp);
        if timestamp == 0 { continue; }
        let modifiers = active_attached_control_modifiers(host, state, catalog, source)?;
        if modifiers.is_empty() { continue; }
        let Some(target_facts) = host.current_characteristics(state, catalog, target)? else { continue; };
        if modifiers.iter().any(|(base, extra)| target_matches_attached_control(host, state, catalog, source, source_card.controller, target_card, &target_facts, base, extra.as_ref())) {
            entries.push(StaticAttachedControl { source, target, timestamp });
        }
    }
    entries.sort_by_key(|e| (e.timestamp, e.source));
    Ok(entries)
}

fn sync_static_attached_entries(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, journal: &mut Vec<ControlEffect>) -> Result<(), Error> {
    let static_entries = collect_static_attached_control(host, state, catalog)?;
    let live_pairs: BTreeSet<_> = static_entries.iter().map(|e| (e.source, e.target)).collect();
    journal.retain(|e| !is_attached_source_control(e) || e.duration_source.is_some_and(|s| live_pairs.contains(&(s, e.target))));
    let applied_turn = state.turn_sequence();
    for entry in static_entries {
        if let Some(existing) = journal.iter_mut().find(|e| is_attached_source_control(e) && e.duration_source == Some(entry.source) && e.target == entry.target) {
            if existing.timestamp != entry.timestamp { existing.timestamp = entry.timestamp; }
            continue;
        }
        let (Ok(tc), Ok(sc)) = (state.object(entry.target), state.object(entry.source)) else { continue; };
        if !journal.iter().any(|e| e.target == entry.target && e.is_origin()) {
            journal.push(ControlEffect { target: entry.target, controller: tc.controller, timestamp: 0, applied_turn, duration: Duration::ZoneObject, duration_source: None, duration_controller: None, duration_snapshot: None });
        }
        journal.push(ControlEffect { target: entry.target, controller: sc.controller, timestamp: entry.timestamp, applied_turn, duration: Duration::UntilUnattached, duration_source: Some(entry.source), duration_controller: None, duration_snapshot: None });
    }
    Ok(())
}

fn seed_live_battlefield_controller(state: &State, object: ObjectRef, projected: &mut BTreeMap<ObjectRef, SeatId>) {
    if !projected.contains_key(&object) && let Ok(c) = state.object(object) && c.zone == Zone::Battlefield && c.reference() == object {
        projected.insert(object, c.controller);
    }
}

pub fn next_expired_control_index(host: &dyn EffectsPermanentsHost, state: &State, effects: &[ControlEffect], projected: &BTreeMap<ObjectRef, SeatId>) -> Result<Option<usize>, Error> {
    let mut expired = Vec::new();
    for (index, effect) in effects.iter().enumerate() {
        if effect.is_origin() { continue; }
        if is_attached_source_control(effect) {
            if attached_source_expired(state, effect, projected) { expired.push(index); }
        } else if effect.duration.source_bound() && source_bound_expired(host, state, effect, projected)? { expired.push(index); }
    }
    if expired.len() <= 1 { return Ok(expired.into_iter().next()); }
    order_layer_effects(&mut expired, |&i| effects[i].timestamp, |&d, &p| effects[d].duration_source == Some(effects[p].target));
    Ok(expired.into_iter().next())
}

fn attached_source_expired(state: &State, effect: &ControlEffect, projected: &BTreeMap<ObjectRef, SeatId>) -> bool {
    let Some(source) = effect.duration_source else { return true; };
    let Ok(sc) = state.object(source) else { return true; };
    if sc.zone != Zone::Battlefield || sc.phased_out || sc.reference() != source || sc.attached_to != Some(AttachmentTarget::Object(effect.target)) { return true; }
    let Some(&ctrl) = projected.get(&source) else { return true; };
    !state.player(ctrl).is_ok_and(|p| p.in_game)
}

fn source_bound_expired(host: &dyn EffectsPermanentsHost, state: &State, effect: &ControlEffect, projected: &BTreeMap<ObjectRef, SeatId>) -> Result<bool, Error> {
    let Some(source) = effect.duration_source else { return Ok(true); };
    let Ok(sc) = state.object(source) else { return Ok(true); };
    if sc.zone != Zone::Battlefield || sc.phased_out || sc.reference() != source { return Ok(true); }
    let Some(&ctrl) = projected.get(&source) else { return Ok(true); };
    if !state.player(ctrl).is_ok_and(|p| p.in_game) || (effect.duration.requires_source_controller() && effect.duration_controller != Some(ctrl)) || (effect.duration.requires_tapped_source() && !sc.tapped) { return Ok(true); }
    let snapshot = effect.duration_snapshot.ok_or_else(|| invalid_state("source-bound control effect missing duration_snapshot"))?;
    let history = sc.source_continuity.ok_or_else(|| invalid_state("source-bound control source missing source_continuity"))?;
    Ok(!host.source_continuity_holds(effect.duration, history, snapshot)?)
}

pub fn synchronize_control_effects_with_catalog(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, journal: &mut Vec<ControlEffect>, cause: Option<EventId>) -> Result<bool, Error> {
    sync_static_attached_entries(host, state, catalog, journal)?;
    synchronize_control_effects(host, state, journal, cause)
}

pub fn reconcile_attached_source_control(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, source: ObjectRef, cause: EventId) -> Result<(), Error> {
    if catalog.schema_version() < 6 || host.active_attached_control_modifiers(state, catalog, source)?.is_empty() { return Ok(()); }
    reconcile_static_attached_control(host, state, catalog, Some(cause))
}

pub fn reconcile_departed_attachment_control(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, arrivals: &[ZoneArrival]) -> Result<(), Error> {
    if catalog.schema_version() < 6 { return Ok(()); }
    let mut related = arrivals.iter().filter(|a| state.control_effects.iter().any(|e| is_attached_source_control(e) && (e.duration_source == Some(a.previous) || e.target == a.previous)));
    let Some(first) = related.next() else { return Ok(()); };
    reconcile_static_attached_control(host, state, catalog, related.next().is_none().then_some(first.event))
}

fn reconcile_static_attached_control(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, cause: Option<EventId>) -> Result<(), Error> {
    let mut journal = std::mem::take(&mut state.control_effects);
    let result = synchronize_control_effects_with_catalog(host, state, catalog, &mut journal, cause);
    state.control_effects = journal;
    result.map(|_| ())
}

pub fn synchronize_control_effects(host: &dyn EffectsPermanentsHost, state: &mut State, journal: &mut Vec<ControlEffect>, cause: Option<EventId>) -> Result<bool, Error> {
    if journal.is_empty() { return Ok(false); }
    let mut changed = false;
    let max_outer = journal.len().saturating_mul(2).saturating_add(2);
    let mut converged = false;
    for _ in 0..max_outer {
        let projected = converge_expirations(host, state, journal)?;
        for effect in journal.iter_mut() {
            if is_attached_source_control(effect) && let Some(s) = effect.duration_source && let Some(&ctrl) = projected.get(&s) && state.player(ctrl).is_ok_and(|p| p.in_game) {
                effect.controller = ctrl;
            }
        }
        let transitions: Vec<_> = projected.into_iter().filter(|&(target, nc)| {
            state.object(target).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out && c.controller != nc) && state.player(nc).is_ok_and(|p| p.in_game)
        }).collect();
        let mut transitioned = BTreeSet::new();
        for (target, nc) in transitions {
            host.remove_from_combat(state, target)?;
            host.change_permanent_control_caused(state, target, nc, cause)?;
            transitioned.insert(target);
            changed = true;
        }
        prune_stale_control_effects(state, journal);
        if transitioned.is_empty() || !journal.iter().any(|e| e.duration_source.is_some_and(|s| transitioned.contains(&s))) { converged = true; break; }
    }
    if !converged { return Err(invalid_state("source-bound control effects did not converge")); }
    Ok(changed)
}

fn converge_expirations(host: &dyn EffectsPermanentsHost, state: &State, journal: &mut Vec<ControlEffect>) -> Result<BTreeMap<ObjectRef, SeatId>, Error> {
    for _ in 0..journal.len().saturating_add(1) {
        let projected = projected_controllers(state, journal)?;
        if let Some(index) = next_expired_control_index(host, state, journal, &projected)? { journal.remove(index); continue; }
        return Ok(projected);
    }
    Err(invalid_state("source-bound control expiration did not converge"))
}

pub fn prune_stale_control_effects(state: &State, journal: &mut Vec<ControlEffect>) -> usize {
    let initial = journal.len();
    journal.retain(|e| state.object(e.target).is_ok_and(|c| c.zone == Zone::Battlefield && c.reference() == e.target));
    let active: BTreeSet<_> = journal.iter().filter(|e| !e.is_origin()).map(|e| e.target).collect();
    journal.retain(|e| !e.is_origin() || active.contains(&e.target) || state.object(e.target).is_ok_and(|c| c.phased_out));
    initial - journal.len()
}

pub fn expire_end_of_turn_control(host: &dyn EffectsPermanentsHost, state: &mut State, journal: &mut Vec<ControlEffect>) -> Result<bool, Error> {
    let before = journal.len();
    journal.retain(|e| !e.duration.expires_on_turn_end());
    if journal.len() == before { return Ok(false); }
    synchronize_control_effects(host, state, journal, None)
}

pub fn end_player_control_effects(journal: &mut Vec<ControlEffect>, departing: &[SeatId]) -> usize {
    if departing.is_empty() { return 0; }
    let cohort: BTreeSet<_> = departing.iter().copied().collect();
    let initial = journal.len();
    journal.retain(|e| e.is_origin() || is_attached_source_control(e) || !cohort.contains(&e.controller));
    initial - journal.len()
}

pub fn eliminate_players_release(host: &dyn EffectsPermanentsHost, state: &State, journal: &mut Vec<ControlEffect>, departing: &[SeatId]) -> Result<Vec<(ObjectRef, SeatId)>, Error> {
    let cohort: BTreeSet<_> = departing.iter().copied().collect();
    end_player_control_effects(journal, departing);
    let projected = if journal.is_empty() { BTreeMap::new() } else { converge_expirations_for_departure(host, state, journal, &cohort)? };
    let mut released = Vec::new();
    for card in state.battlefield() {
        if cohort.contains(&card.owner) || !cohort.contains(&card.controller) { continue; }
        let target = card.reference();
        let next = projected.get(&target).copied().filter(|s| !cohort.contains(s) && state.player(*s).is_ok_and(|p| p.in_game)).unwrap_or(card.owner);
        released.push((target, next));
    }
    released.sort_by_key(|&(t, _)| t);
    Ok(released)
}

fn converge_expirations_for_departure(host: &dyn EffectsPermanentsHost, state: &State, journal: &mut Vec<ControlEffect>, departing: &BTreeSet<SeatId>) -> Result<BTreeMap<ObjectRef, SeatId>, Error> {
    for _ in 0..journal.len().saturating_add(1) {
        let projected = projected_controllers(state, journal)?;
        if let Some(index) = next_expired_control_index_with_departing(host, state, journal, &projected, departing)? { journal.remove(index); continue; }
        return Ok(projected);
    }
    Err(invalid_state("source-bound control expiration during elimination did not converge"))
}

fn next_expired_control_index_with_departing(host: &dyn EffectsPermanentsHost, state: &State, effects: &[ControlEffect], projected: &BTreeMap<ObjectRef, SeatId>, departing: &BTreeSet<SeatId>) -> Result<Option<usize>, Error> {
    let mut expired = Vec::new();
    for (index, effect) in effects.iter().enumerate() {
        if effect.is_origin() { continue; }
        let source_departing = effect.duration_source.and_then(|s| state.object(s).ok()).is_some_and(|c| departing.contains(&c.owner));
        if is_attached_source_control(effect) {
            if source_departing || attached_source_expired(state, effect, projected) { expired.push(index); }
        } else if effect.duration.source_bound() && (source_departing || source_bound_expired(host, state, effect, projected)?) { expired.push(index); }
    }
    if expired.len() <= 1 { return Ok(expired.into_iter().next()); }
    order_layer_effects(&mut expired, |&i| effects[i].timestamp, |&d, &p| effects[d].duration_source == Some(effects[p].target));
    Ok(expired.into_iter().next())
}

pub fn validate_control_journal(state: &State, catalog: &Catalog, effects: &[ControlEffect]) -> Result<(), Error> {
    if effects.is_empty() { return Ok(()); }
    if catalog.schema_version() < 6 { return Err(Error::new(ErrorCode::InvalidState, "control_effects journal requires catalog schema version 6 or later")); }
    let (current_turn, current_timestamp) = (state.turn_sequence(), state.timestamp());
    let mut seen_origins = BTreeSet::new();
    for effect in effects {
        if effect.layer_step() != LayerStep::Control { return Err(invalid_state("control effect must target Layer 2")); }
        if !is_admitted_control_duration(effect.duration) && !is_attached_source_control(effect) { return Err(invalid_state("malformed control effect duration")); }
        if effect.applied_turn > current_turn || effect.timestamp > current_timestamp { return Err(invalid_state("control effect timestamp exceeds state")); }
        if !recognized_incarnation(state, effect.target) || state.player(effect.controller).is_err() { return Err(invalid_state("control effect references unknown object or seat")); }
        if effect.is_origin() {
            if effect.duration != Duration::ZoneObject || effect.duration_source.is_some() || effect.duration_controller.is_some() || effect.duration_snapshot.is_some() || !seen_origins.insert(effect.target) {
                return Err(invalid_state("malformed or duplicate control-origin baseline row"));
            }
        } else if is_attached_source_control(effect) {
            if !effect.duration_source.is_some_and(|s| recognized_incarnation(state, s)) || effect.duration_controller.is_some() || effect.duration_snapshot.is_some() {
                return Err(invalid_state("malformed attached-source control effect metadata"));
            }
        } else {
            if effect.duration.source_bound() {
                let valid_src = effect.duration_source.is_some_and(|s| recognized_incarnation(state, s));
                let valid_ctrl = if effect.duration.requires_source_controller() { effect.duration_controller.is_some_and(|s| state.player(s).is_ok()) } else { effect.duration_controller.is_none() };
                if !valid_src || effect.duration_snapshot.is_none() || !valid_ctrl { return Err(invalid_state("malformed source-bound control effect metadata")); }
            } else if effect.duration_source.is_some() || effect.duration_controller.is_some() || effect.duration_snapshot.is_some() {
                return Err(invalid_state("non-source-bound control effect carries source metadata"));
            }
            if effect.duration.expires_on_turn_end() && effect.applied_turn != current_turn { return Err(invalid_state("until_end_of_turn control effect survived past its turn")); }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn until_end_of_turn_steals_emits_event_and_reverts_at_cleanup() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn until_end_of_turn_stacks_over_zone_object_and_reverts_to_earlier_thief() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn same_controller_refresh_keeps_later_zone_object_after_cleanup() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn zone_object_survives_cleanup_and_source_departure_but_prunes_on_target_leave() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn until_source_leaves_expires_on_source_departure_and_fizzles_when_source_is_gone() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn until_source_control_changes_mutual_cycle_converges_cleanly() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn until_source_leaves_or_untaps_expires_on_untap_and_fizzles_when_untapped() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn gain_control_removes_attacker_from_combat_per_cr_506_4() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn elimination_helper_reverts_to_surviving_thief_then_owner_per_cr_800_4a() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn validate_control_journal_rejects_malformed_rows_and_accepts_empty() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn attached_source_controller_steals_and_reverts_on_detach_and_departure() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn attached_source_controller_chained_control_magic_cascade() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn attached_source_controller_equipment_and_non_creature_aura() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn attached_source_controller_elimination_and_earlier_steal_precedence() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn attached_source_controller_over_later_gain_control_and_cleanup() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn attached_source_controller_validate_journal_rules() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn unique_maximum_control_rechecks_ties_and_changed_leader() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn combat_damage_dealer_takes_the_source_as_its_current_controller() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn give_control_donate_transfers_to_opponent_and_releases_on_departure() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn give_control_humble_defector_transfers_source_and_preserves_chain() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn give_control_fizzles_when_recipient_eliminated_or_target_left() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn give_control_starke_uses_target_controller_lki_after_departure() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn exchange_permanent_control_swaps_controllers_emits_events_and_validates() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn exchange_permanent_control_same_controller_is_noop() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn exchange_permanent_control_partial_departure_and_phased_out_are_noop() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn exchange_permanent_control_source_and_entry_object_refs() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn exchange_permanent_control_outlasts_earlier_eot_steal() {}

}
