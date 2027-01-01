//! CR 613.1b Layer 2 control-changing effects (`Operation::GainControl`).
//!
//! Stateless over its own storage: every function operates on the caller-owned
//! `Vec<ControlEffect>` journal intended to live on `State::control_effects`,
//! reusing `LayerStep::Control`, `SourceContinuityHistory`,
//! `combat::remove_from_combat`, and `events::change_permanent_control_caused`.

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use super::{cause, effect_error, invalid_artifact, invalid_state};
use crate::game::artifacts::continuous::{
    ControlChange, QualifiedContinuousModifier, RecipientBinding,
};
use crate::game::artifacts::instruction::{ControlTarget, EventCounterBinding, ExchangePermanentRef};
use crate::game::artifacts::{AbilityKind, CardLayout, Catalog, ObjectPredicate, RecipientRef};
use crate::game::combat;
use crate::game::events::{self, EventId};
use crate::game::layers::{
    self, Duration, LayerStep, SourceContinuitySnapshot, order_layer_effects,
    source_continuity_holds,
};
use crate::game::scheduler::StackEntry;
use crate::game::state::{
    AttachmentTarget, Card, ControlHistoryMode, FaceState, ObjectRef, SeatId, State, Zone,
};
use crate::game::wire::{Error, ErrorCode, Target};

/// One Layer 2 control-effect entry persisted in `State::control_effects`.
///
/// - `timestamp == 0`: immutable initial-custody origin baseline (CR 800.4a).
/// - `timestamp > 0`: CR 613.7 acquisition timestamp from `State::next_timestamp()`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ControlEffect {
    pub target: ObjectRef,
    pub controller: SeatId,
    pub timestamp: u64,
    pub applied_turn: u64,
    pub duration: Duration,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub duration_source: Option<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub duration_controller: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub duration_snapshot: Option<SourceContinuitySnapshot>,
}

impl ControlEffect {
    /// CR 613.1b: Permanent control-changing effects apply in Layer 2.
    pub(crate) const fn layer_step(&self) -> LayerStep {
        LayerStep::Control
    }

    pub(crate) const fn is_origin(&self) -> bool {
        self.timestamp == 0
    }
}

/// True for a static attachment-bound Layer 2 control entry
/// (`ControlChange::AttachedSourceController` / `Duration::UntilUnattached`).
pub(crate) const fn is_attached_source_control(effect: &ControlEffect) -> bool {
    matches!(effect.duration, Duration::UntilUnattached)
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct StaticAttachedControl {
    source: ObjectRef,
    target: ObjectRef,
    timestamp: u64,
}

#[derive(Clone, Copy, Debug)]
struct Layer2ControlItem {
    target: ObjectRef,
    controller: SeatId,
    timestamp: u64,
    /// When `Some(source)`, the effect assigns `target` the projected
    /// controller of `source` (CR 613.1b / CR 613.8a).
    attached_source: Option<ObjectRef>,
}

/// The closed set of permanent-control durations admitted for `Operation::GainControl`.
pub(crate) const fn is_admitted_control_duration(duration: Duration) -> bool {
    matches!(
        duration,
        Duration::UntilEndOfTurn
            | Duration::ZoneObject
            | Duration::UntilSourceLeaves
            | Duration::UntilSourceControlChanges
            | Duration::UntilSourceLeavesOrUntaps
            | Duration::UntilSourceControlChangesOrUntaps
    )
}

/// Fail-closed validation for an `Operation::GainControl` operand pair.
pub(crate) fn validate_gain_control_operand(duration: Duration, source_bound: bool) -> Result<(), Error> {
    if !is_admitted_control_duration(duration) {
        return Err(invalid_artifact(
            "unsupported gain_control duration for permanent control",
        ));
    }
    if source_bound != duration.source_bound() {
        return Err(invalid_artifact(
            "gain_control source_bound flag does not match duration",
        ));
    }
    Ok(())
}

/// Resolve and commit one `Operation::GainControl` instruction.
///
/// `source_snapshot` is the `SourceContinuitySnapshot` captured when the
/// resolving ability was placed on the stack (Phase 4b CR 611.2b check).
/// Returns `Ok(true)` when a control effect was appended and synchronized,
/// or `Ok(false)` when the target, controller, or source-bound precondition
/// no longer held at resolution time.
#[allow(clippy::too_many_arguments)]
pub(crate) fn apply_gain_control(
    state: &mut State,
    journal: &mut Vec<ControlEffect>,
    entry: &StackEntry,
    target_slot: u8,
    duration: Duration,
    source_bound: bool,
    source_snapshot: Option<SourceContinuitySnapshot>,
) -> Result<bool, Error> {
    validate_gain_control_operand(duration, source_bound)?;

    let raw_target = *entry
        .object
        .targets
        .get(usize::from(target_slot))
        .ok_or_else(|| invalid_state("missing announced gain_control target"))?;
    let Target::Object { object: target } = raw_target else {
        return Err(invalid_state("gain_control target must be an object"));
    };

    let (current_controller, live_target) = match state.object(target) {
        Ok(card) => (
            card.controller,
            card.zone == Zone::Battlefield && !card.phased_out,
        ),
        Err(_) => return Ok(false),
    };
    if !live_target {
        return Ok(false);
    }

    let controller = entry.object.controller;
    // CR 800.4b: an effect cannot give control to a player who has left the game.
    if !state.player(controller).is_ok_and(|player| player.in_game) {
        return Ok(false);
    }

    let (duration_source, duration_controller, duration_snapshot) = if duration.source_bound() {
        let Some(source) = entry.object.source else {
            return Ok(false);
        };
        let (source_live, source_tapped, source_controller) = match state.object(source) {
            Ok(card) => (
                card.zone == Zone::Battlefield && !card.phased_out,
                card.tapped,
                card.controller,
            ),
            Err(_) => return Ok(false),
        };
        if !source_live {
            return Ok(false);
        }
        if state.rules_profile().state_modes().control_history != ControlHistoryMode::Continuity {
            return Err(effect_error(
                entry,
                invalid_state("source-bound gain_control requires continuity rules"),
            ));
        }
        let history = state
            .start_source_continuity(source)
            .map_err(|error| effect_error(entry, error))?;
        if duration.requires_tapped_source() && !source_tapped {
            return Ok(false);
        }
        if duration.requires_source_controller() && source_controller != controller {
            return Ok(false);
        }
        // CR 611.2b: verify stack-push continuity before committing the effect.
        if let Some(captured) = source_snapshot
            && !source_continuity_holds(duration, history, captured)?
        {
            return Ok(false);
        }
        let duration_controller = duration.requires_source_controller().then_some(controller);
        (Some(source), duration_controller, Some(history.snapshot()))
    } else {
        (None, None, None)
    };

    commit_control_effect(
        state,
        journal,
        entry,
        target,
        current_controller,
        controller,
        duration,
        duration_source,
        duration_controller,
        duration_snapshot,
    )
}

/// Determine the winner again at resolution, before detaching the control
/// journal. The trigger's original leader may have changed or tied.
pub(super) fn give_source_to_unique_maximum(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    metric: &crate::game::artifacts::quantity::PlayerMaximumMetric,
) -> Result<bool, Error> {
    let Some(source) = entry.object.source else { return Ok(false) };
    let Ok(card) = state.object(source) else { return Ok(false) };
    if card.reference() != source || card.zone != Zone::Battlefield || card.phased_out {
        return Ok(false);
    }
    let previous = card.controller;
    let Some(controller) = layers::unique_player_maximum(state, catalog, metric)? else {
        return Ok(false);
    };
    let mut journal = std::mem::take(&mut state.control_effects);
    let result = commit_control_effect(
        state, &mut journal, entry, source, previous, controller,
        Duration::ZoneObject, None, None, None,
    );
    state.control_effects = journal;
    result
}

/// Resolve the original permanent named by the live recipient prompt.
pub(super) fn chosen_control_subject(
    state: &State, catalog: &Catalog, entry: &StackEntry, target: ControlTarget,
) -> Result<Option<ObjectRef>, Error> {
    match target {
        ControlTarget::Source => Ok(super::bindings::live_battlefield_source(state, entry)),
        ControlTarget::Target { slot } =>
            super::bindings::legal_target_object(state, catalog, entry, usize::from(slot)),
    }
}

pub(super) fn transfer_to_chosen_player(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ControlTarget, recipient: SeatId,
) -> Result<bool, Error> {
    if recipient == entry.object.controller || !state.player(recipient)?.in_game {
        return Err(invalid_state("control recipient must be another live player"));
    }
    let Some(object) = chosen_control_subject(state, catalog, entry, target)? else {
        return Ok(false);
    };
    let previous_controller = state.object(object)?.controller;
    let mut journal = std::mem::take(&mut state.control_effects);
    let result = commit_control_effect(
        state, &mut journal, entry, object, previous_controller, recipient,
        Duration::ZoneObject, None, None, None,
    );
    state.control_effects = journal;
    result
}

/// Resolve and commit one `Operation::GiveControl` instruction.
///
/// Reuses the shared Layer 2 `ControlEffect` journal (CR 613.1b, CR 613.7),
/// combat removal (CR 506.4), `EventKind::ControlChanged`, expiration, and
/// CR 800.4a departure release.
///
/// Returns `Ok(true)` when a control effect was appended and synchronized,
/// or `Ok(false)` when the target permanent left the battlefield / phased out,
/// or the recipient player could not be resolved or has left the game (CR 800.4b).
pub(crate) fn apply_give_control(
    state: &mut State,
    journal: &mut Vec<ControlEffect>,
    entry: &StackEntry,
    target: ControlTarget,
    recipient: &RecipientRef,
    duration: Duration,
) -> Result<bool, Error> {
    if !matches!(duration, Duration::UntilEndOfTurn | Duration::ZoneObject) {
        return Err(invalid_artifact(
            "give_control duration must be until_end_of_turn or zone_object",
        ));
    }
    if !matches!(
        recipient,
        RecipientRef::AnnouncedTarget { .. } | RecipientRef::TargetController { .. }
    ) && !(*recipient == RecipientRef::OccurrenceController
        && target == ControlTarget::Source && duration == Duration::ZoneObject)
    {
        return Err(invalid_artifact("give_control recipient has no supported control binding"));
    }

    let target_ref = match target {
        ControlTarget::Source => {
            let Some(source) = entry.object.source else {
                return Ok(false);
            };
            source
        }
        ControlTarget::Target { slot } => {
            let raw_target = *entry
                .object
                .targets
                .get(usize::from(slot))
                .ok_or_else(|| invalid_state("missing announced give_control target"))?;
            let Target::Object { object } = raw_target else {
                return Err(invalid_state("give_control target must be an object"));
            };
            object
        }
    };

    let (current_controller, live_target) = match state.object(target_ref) {
        Ok(card) => (
            card.controller,
            card.zone == Zone::Battlefield
                && !card.phased_out
                && card.reference() == target_ref,
        ),
        Err(_) => return Ok(false),
    };
    if !live_target {
        return Ok(false);
    }

    let recipients = super::bindings::bound_player_set(state, entry, recipient)?;
    let [controller] = recipients.as_slice() else {
        // CR 800.4b: fizzle cleanly if the recipient player left the game or
        // the target's controller information is no longer live.
        return Ok(false);
    };

    commit_control_effect(
        state,
        journal,
        entry,
        target_ref,
        current_controller,
        *controller,
        duration,
        None,
        None,
        None,
    )
}

fn resolve_exchange_permanent_ref(
    state: &State,
    entry: &StackEntry,
    endpoint: ExchangePermanentRef,
) -> Result<Option<ObjectRef>, Error> {
    match endpoint {
        ExchangePermanentRef::Source => Ok(entry.object.source),
        ExchangePermanentRef::EntryObject => Ok(super::bindings::event_counter_object(
            state,
            entry,
            EventCounterBinding::EntryObject,
        )),
        ExchangePermanentRef::Target { slot } => {
            let raw_target = *entry
                .object
                .targets
                .get(usize::from(slot))
                .ok_or_else(|| {
                    invalid_state("missing announced exchange_permanent_control target")
                })?;
            let Target::Object { object } = raw_target else {
                return Err(invalid_state(
                    "exchange_permanent_control target must be an object",
                ));
            };
            Ok(Some(object))
        }
    }
}

/// Resolve and commit one `Operation::ExchangePermanentControl` instruction
/// (CR 701.10a/b).
///
/// Reuses the shared Layer 2 `ControlEffect` journal (CR 613.1b, CR 613.7),
/// combat removal (CR 506.4), `EventKind::ControlChanged`, expiration, and
/// CR 800.4a departure release.
///
/// Returns `Ok(true)` when both permanents were live, unphased, distinct,
/// controlled by different in-game players, and their controllers were
/// swapped atomically. Returns `Ok(false)` (no-op) if either permanent left
/// the battlefield, phased out, resolved to the same incarnation, shared the
/// same controller (CR 701.10b), or either controller left the game
/// (CR 800.4b).
pub(crate) fn apply_exchange_permanent_control(
    state: &mut State,
    journal: &mut Vec<ControlEffect>,
    entry: &StackEntry,
    left: ExchangePermanentRef,
    right: ExchangePermanentRef,
) -> Result<bool, Error> {
    if left == right {
        return Err(invalid_artifact(
            "exchange_permanent_control requires two distinct permanent references",
        ));
    }
    let Some(left_ref) = resolve_exchange_permanent_ref(state, entry, left)? else {
        return Ok(false);
    };
    let Some(right_ref) = resolve_exchange_permanent_ref(state, entry, right)? else {
        return Ok(false);
    };
    if left_ref == right_ref {
        return Ok(false);
    }

    // CR 701.10a: if either permanent left the battlefield or phased out,
    // no part of the exchange occurs.
    let left_ctrl = match state.object(left_ref) {
        Ok(card)
            if card.zone == Zone::Battlefield
                && !card.phased_out
                && card.reference() == left_ref =>
        {
            card.controller
        }
        _ => return Ok(false),
    };
    let right_ctrl = match state.object(right_ref) {
        Ok(card)
            if card.zone == Zone::Battlefield
                && !card.phased_out
                && card.reference() == right_ref =>
        {
            card.controller
        }
        _ => return Ok(false),
    };

    // CR 701.10b: if both permanents have the same controller, do nothing.
    if left_ctrl == right_ctrl {
        return Ok(false);
    }
    // CR 800.4b: neither player may have left the game.
    if !state.player(left_ctrl).is_ok_and(|player| player.in_game)
        || !state.player(right_ctrl).is_ok_and(|player| player.in_game)
    {
        return Ok(false);
    }

    let applied_turn = state.turn_sequence();
    // CR 613.7: allocate one shared timestamp for the simultaneous exchange.
    let timestamp = state
        .next_timestamp()
        .map_err(|error| effect_error(entry, error))?;

    // Record immutable origin baselines (timestamp == 0) before the first
    // control effect touches either incarnation.
    for (target, origin_controller) in [(left_ref, left_ctrl), (right_ref, right_ctrl)] {
        if !journal
            .iter()
            .any(|effect| effect.target == target && effect.is_origin())
        {
            journal.push(ControlEffect {
                target,
                controller: origin_controller,
                timestamp: 0,
                applied_turn,
                duration: Duration::ZoneObject,
                duration_source: None,
                duration_controller: None,
                duration_snapshot: None,
            });
        }
    }

    // Commit both swapped Layer 2 control rows together before synchronizing
    // so `projected_controllers` and `synchronize_control_effects` perform
    // the exchange atomically (including any attached-source cascades).
    journal.push(ControlEffect {
        target: left_ref,
        controller: right_ctrl,
        timestamp,
        applied_turn,
        duration: Duration::ZoneObject,
        duration_source: None,
        duration_controller: None,
        duration_snapshot: None,
    });
    journal.push(ControlEffect {
        target: right_ref,
        controller: left_ctrl,
        timestamp,
        applied_turn,
        duration: Duration::ZoneObject,
        duration_source: None,
        duration_controller: None,
        duration_snapshot: None,
    });

    synchronize_control_effects(state, journal, cause(entry))?;
    Ok(true)
}

#[allow(clippy::too_many_arguments)]
fn commit_control_effect(
    state: &mut State,
    journal: &mut Vec<ControlEffect>,
    entry: &StackEntry,
    target: ObjectRef,
    current_controller: SeatId,
    controller: SeatId,
    duration: Duration,
    duration_source: Option<ObjectRef>,
    duration_controller: Option<SeatId>,
    duration_snapshot: Option<SourceContinuitySnapshot>,
) -> Result<bool, Error> {
    let applied_turn = state.turn_sequence();
    // Record an immutable origin baseline before the first control effect touches
    // this incarnation so expiration and CR 800.4a elimination preserve prior custody.
    if !journal
        .iter()
        .any(|effect| effect.target == target && effect.is_origin())
    {
        journal.push(ControlEffect {
            target,
            controller: current_controller,
            timestamp: 0,
            applied_turn,
            duration: Duration::ZoneObject,
            duration_source: None,
            duration_controller: None,
            duration_snapshot: None,
        });
    }

    // CR 613.7: always allocate a new timestamp, even when controller is unchanged,
    // so a newer control-changing effect outlasts an earlier steal's expiration.
    let timestamp = state
        .next_timestamp()
        .map_err(|error| effect_error(entry, error))?;
    journal.push(ControlEffect {
        target,
        controller,
        timestamp,
        applied_turn,
        duration,
        duration_source,
        duration_controller,
        duration_snapshot,
    });

    synchronize_control_effects(state, journal, cause(entry))?;
    Ok(true)
}

/// Evaluate Layer 2 projected controllers purely from live battlefield custody
/// and `effects` (CR 613.1b, CR 613.7, CR 613.8a).
///
/// Seeds every referenced live battlefield incarnation (`target` or
/// `duration_source`) with its current `card.controller`, applies `timestamp == 0`
/// origin rows first, then applies timed rows in CR 613.8a dependency order
/// (breaking ties and cycles by `(timestamp, index)`). For
/// `Duration::UntilUnattached` rows, the assigned controller is the projected
/// controller of `duration_source`, supporting chained Control Magic cascades.
pub(crate) fn projected_controllers(
    state: &State,
    effects: &[ControlEffect],
) -> Result<BTreeMap<ObjectRef, SeatId>, Error> {
    evaluate_projected_controllers(state, effects, None)
}

/// Evaluate Layer 2 projected controllers from `effects` merged with all live
/// static battlefield `ControlChange::AttachedSourceController` auras and
/// equipment found in `catalog` (CR 613.1b, CR 613.7, CR 613.8a).
#[allow(dead_code)]
pub(crate) fn projected_controllers_with_catalog(
    state: &State,
    catalog: &Catalog,
    effects: &[ControlEffect],
) -> Result<BTreeMap<ObjectRef, SeatId>, Error> {
    let static_entries = collect_static_attached_control(state, catalog)?;
    evaluate_projected_controllers(state, effects, Some(&static_entries))
}

fn evaluate_projected_controllers(
    state: &State,
    effects: &[ControlEffect],
    static_entries: Option<&[StaticAttachedControl]>,
) -> Result<BTreeMap<ObjectRef, SeatId>, Error> {
    let mut projected = BTreeMap::new();
    for effect in effects {
        seed_live_battlefield_controller(state, effect.target, &mut projected);
        if let Some(source) = effect.duration_source {
            seed_live_battlefield_controller(state, source, &mut projected);
        }
    }
    if let Some(entries) = static_entries {
        for entry in entries {
            seed_live_battlefield_controller(state, entry.target, &mut projected);
            seed_live_battlefield_controller(state, entry.source, &mut projected);
        }
    }

    for effect in effects.iter().filter(|effect| effect.is_origin()) {
        if projected.contains_key(&effect.target) {
            projected.insert(effect.target, effect.controller);
        }
    }

    let mut timed: Vec<Layer2ControlItem> = Vec::new();
    let mut seen_attached: BTreeSet<(ObjectRef, ObjectRef)> = BTreeSet::new();
    let mut indexed: Vec<(u64, usize, Layer2ControlItem)> = Vec::new();

    for (index, effect) in effects.iter().enumerate() {
        if effect.is_origin() {
            continue;
        }
        let attached_source = if is_attached_source_control(effect) {
            let Some(source) = effect.duration_source else {
                continue;
            };
            if let Some(entries) = static_entries {
                let matching = entries
                    .iter()
                    .find(|entry| entry.source == source && entry.target == effect.target);
                let Some(entry) = matching else {
                    continue;
                };
                seen_attached.insert((source, effect.target));
                indexed.push((
                    entry.timestamp,
                    index,
                    Layer2ControlItem {
                        target: effect.target,
                        controller: effect.controller,
                        timestamp: entry.timestamp,
                        attached_source: Some(source),
                    },
                ));
                continue;
            }
            seen_attached.insert((source, effect.target));
            Some(source)
        } else {
            None
        };
        indexed.push((
            effect.timestamp,
            index,
            Layer2ControlItem {
                target: effect.target,
                controller: effect.controller,
                timestamp: effect.timestamp,
                attached_source,
            },
        ));
    }

    if let Some(entries) = static_entries {
        let mut next_index = effects.len();
        for entry in entries {
            if !seen_attached.insert((entry.source, entry.target)) {
                continue;
            }
            let Some(&source_controller) = projected.get(&entry.source) else {
                continue;
            };
            indexed.push((
                entry.timestamp,
                next_index,
                Layer2ControlItem {
                    target: entry.target,
                    controller: source_controller,
                    timestamp: entry.timestamp,
                    attached_source: Some(entry.source),
                },
            ));
            next_index += 1;
        }
    }

    indexed.sort_by_key(|&(timestamp, index, _)| (timestamp, index));
    timed.extend(indexed.into_iter().map(|(_, _, item)| item));

    // CR 613.8a: an AttachedSourceController effect depends on any control
    // effect whose target is its source, because changing the source's
    // controller changes which player receives control of the attached object.
    order_layer_effects(
        &mut timed,
        |item| item.timestamp,
        |dependent, prerequisite| {
            dependent
                .attached_source
                .is_some_and(|source| source == prerequisite.target)
        },
    );

    for item in timed {
        if !projected.contains_key(&item.target) {
            continue;
        }
        let next_controller = match item.attached_source {
            Some(source) => projected.get(&source).copied().unwrap_or(item.controller),
            None => item.controller,
        };
        projected.insert(item.target, next_controller);
    }
    Ok(projected)
}

fn collect_static_attached_control(
    state: &State,
    catalog: &Catalog,
) -> Result<Vec<StaticAttachedControl>, Error> {
    let read = layers::CharacteristicRead::new(state, catalog);
    let mut entries = Vec::new();
    for source_card in state.battlefield() {
        if source_card.phased_out || source_card.face_down {
            continue;
        }
        let Some(AttachmentTarget::Object(target)) = source_card.attached_to else {
            continue;
        };
        let source = source_card.reference();
        let Ok(target_card) = state.object(target) else {
            continue;
        };
        if target_card.zone != Zone::Battlefield
            || target_card.phased_out
            || target_card.reference() != target
        {
            continue;
        }
        let timestamp = source_card
            .attachment_timestamp
            .unwrap_or(source_card.timestamp);
        if timestamp == 0 {
            continue;
        }
        let modifiers = active_attached_control_modifiers(&read, source, source_card)?;
        if modifiers.is_empty() {
            continue;
        }
        let Some(target_facts) = layers::current_characteristics(state, catalog, target)? else {
            continue;
        };
        let matches = modifiers.iter().any(|&(base_predicate, extra_predicate)| {
            target_matches_attached_control(
                state,
                catalog,
                source,
                source_card.controller,
                target_card,
                &target_facts,
                base_predicate,
                extra_predicate,
            )
        });
        if matches {
            entries.push(StaticAttachedControl {
                source,
                target,
                timestamp,
            });
        }
    }
    entries.sort_by_key(|entry| (entry.timestamp, entry.source));
    Ok(entries)
}

fn active_attached_control_modifiers<'a>(
    read: &layers::CharacteristicRead<'a>,
    source: ObjectRef,
    card: &Card,
) -> Result<Vec<(&'a ObjectPredicate, Option<&'a ObjectPredicate>)>, Error> {
    let Some(active) = layers::active_source_abilities(read, source)? else {
        return Ok(Vec::new());
    };
    let owner = active.registry_owner;
    let abilities = match owner.layout {
        CardLayout::Transform | CardLayout::ModalDfc | CardLayout::Flip
            if card.face_state() == FaceState::Back =>
        {
            match owner.secondary_face.as_ref() {
                Some(secondary) => crate::game::artifacts::LiveAbilityPrograms::single(&secondary.abilities),
                None => return Ok(Vec::new()),
            }
        }
        _ => active.programs,
    };
    let mut matches = Vec::new();
    for ability in abilities {
        match &ability.kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                collect_attached_control_from_modifier(modifier, &mut matches);
            }
            AbilityKind::QualifiedContinuousGroup { modifiers } => {
                for modifier in modifiers {
                    collect_attached_control_from_modifier(modifier, &mut matches);
                }
            }
            _ => {}
        }
    }
    Ok(matches)
}

fn collect_attached_control_from_modifier<'a>(
    modifier: &'a QualifiedContinuousModifier,
    out: &mut Vec<(&'a ObjectPredicate, Option<&'a ObjectPredicate>)>,
) {
    if let (
        RecipientBinding::AttachedObject { predicate },
        Some(ControlChange::AttachedSourceController {
            recipient_predicate,
        }),
    ) = (&modifier.base.recipients, &modifier.control_change)
    {
        out.push((predicate, recipient_predicate.as_ref()));
    }
}

#[allow(clippy::too_many_arguments)]
fn target_matches_attached_control(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    source_controller: SeatId,
    target_card: &Card,
    target_facts: &layers::CharacteristicFacts,
    base_predicate: &ObjectPredicate,
    extra_predicate: Option<&ObjectPredicate>,
) -> bool {
    let context = layers::MatchContext {
        controller: source_controller,
        source: Some(source),
    };
    if !layers::predicates::matches_with_state(
        state,
        catalog,
        target_card,
        target_facts,
        base_predicate,
        context,
    ) {
        return false;
    }
    if let Some(extra) = extra_predicate
        && !layers::predicates::matches_with_state(
            state,
            catalog,
            target_card,
            target_facts,
            extra,
            context,
        )
    {
        return false;
    }
    true
}

fn sync_static_attached_entries(
    state: &State,
    catalog: &Catalog,
    journal: &mut Vec<ControlEffect>,
) -> Result<(), Error> {
    let static_entries = collect_static_attached_control(state, catalog)?;
    let live_pairs: BTreeSet<(ObjectRef, ObjectRef)> = static_entries
        .iter()
        .map(|entry| (entry.source, entry.target))
        .collect();

    // Drop stale attached-source rows whose source no longer carries the live
    // static control effect (while keeping origin rows until transitions commit).
    journal.retain(|effect| {
        if !is_attached_source_control(effect) {
            return true;
        }
        effect
            .duration_source
            .is_some_and(|source| live_pairs.contains(&(source, effect.target)))
    });

    let applied_turn = state.turn_sequence();
    for entry in static_entries {
        if let Some(existing) = journal.iter_mut().find(|effect| {
            is_attached_source_control(effect)
                && effect.duration_source == Some(entry.source)
                && effect.target == entry.target
        }) {
            if existing.timestamp != entry.timestamp {
                existing.timestamp = entry.timestamp;
            }
            continue;
        }
        let Ok(target_card) = state.object(entry.target) else {
            continue;
        };
        let Ok(source_card) = state.object(entry.source) else {
            continue;
        };
        if !journal
            .iter()
            .any(|effect| effect.target == entry.target && effect.is_origin())
        {
            journal.push(ControlEffect {
                target: entry.target,
                controller: target_card.controller,
                timestamp: 0,
                applied_turn,
                duration: Duration::ZoneObject,
                duration_source: None,
                duration_controller: None,
                duration_snapshot: None,
            });
        }
        journal.push(ControlEffect {
            target: entry.target,
            controller: source_card.controller,
            timestamp: entry.timestamp,
            applied_turn,
            duration: Duration::UntilUnattached,
            duration_source: Some(entry.source),
            duration_controller: None,
            duration_snapshot: None,
        });
    }
    Ok(())
}

fn seed_live_battlefield_controller(
    state: &State,
    object: ObjectRef,
    projected: &mut BTreeMap<ObjectRef, SeatId>,
) {
    if !projected.contains_key(&object)
        && let Ok(card) = state.object(object)
        && card.zone == Zone::Battlefield
        && card.reference() == object
    {
        projected.insert(object, card.controller);
    }
}

/// Select the next expired source-bound effect index in CR 613.8b/c dependency
/// order (prerequisites before dependents, breaking cycles by `(timestamp, index)`).
pub(crate) fn next_expired_control_index(
    state: &State,
    effects: &[ControlEffect],
    projected: &BTreeMap<ObjectRef, SeatId>,
) -> Result<Option<usize>, Error> {
    let mut expired = Vec::new();
    for (index, effect) in effects.iter().enumerate() {
        if effect.is_origin() {
            continue;
        }
        if is_attached_source_control(effect) {
            if attached_source_expired(state, effect, projected) {
                expired.push(index);
            }
            continue;
        }
        if !effect.duration.source_bound() {
            continue;
        }
        if source_bound_expired(state, effect, projected)? {
            expired.push(index);
        }
    }
    if expired.len() <= 1 {
        return Ok(expired.into_iter().next());
    }
    order_layer_effects(
        &mut expired,
        |&index| effects[index].timestamp,
        |&dependent, &prerequisite| {
            effects[dependent].duration_source == Some(effects[prerequisite].target)
        },
    );
    Ok(expired.into_iter().next())
}

fn attached_source_expired(
    state: &State,
    effect: &ControlEffect,
    projected: &BTreeMap<ObjectRef, SeatId>,
) -> bool {
    let Some(source) = effect.duration_source else {
        return true;
    };
    let Ok(source_card) = state.object(source) else {
        return true;
    };
    if source_card.zone != Zone::Battlefield
        || source_card.phased_out
        || source_card.reference() != source
    {
        return true;
    }
    if source_card.attached_to != Some(AttachmentTarget::Object(effect.target)) {
        return true;
    }
    let Some(&source_controller) = projected.get(&source) else {
        return true;
    };
    !state
        .player(source_controller)
        .is_ok_and(|player| player.in_game)
}

fn source_bound_expired(
    state: &State,
    effect: &ControlEffect,
    projected: &BTreeMap<ObjectRef, SeatId>,
) -> Result<bool, Error> {
    let Some(source) = effect.duration_source else {
        return Ok(true);
    };
    let Ok(source_card) = state.object(source) else {
        return Ok(true);
    };
    if source_card.zone != Zone::Battlefield
        || source_card.phased_out
        || source_card.reference() != source
    {
        return Ok(true);
    }
    let Some(&source_controller) = projected.get(&source) else {
        return Ok(true);
    };
    if !state
        .player(source_controller)
        .is_ok_and(|player| player.in_game)
    {
        return Ok(true);
    }
    if effect.duration.requires_source_controller()
        && effect.duration_controller != Some(source_controller)
    {
        return Ok(true);
    }
    if effect.duration.requires_tapped_source() && !source_card.tapped {
        return Ok(true);
    }
    let snapshot = effect.duration_snapshot.ok_or_else(|| {
        invalid_state("source-bound control effect missing duration_snapshot")
    })?;
    let history = source_card.source_continuity.ok_or_else(|| {
        invalid_state("source-bound control source missing source_continuity")
    })?;
    Ok(!source_continuity_holds(effect.duration, history, snapshot)?)
}

/// Converge expired source-bound effects, apply Layer 2 controller transitions
/// (removing transitioned permanents from combat per CR 506.4 and emitting
/// `EventKind::ControlChanged`), and then prune stale / orphan rows.
///
/// Important: orphan `timestamp == 0` origin rows are pruned ONLY AFTER
/// controller transitions commit, so expiring the last active steal reverts
/// the permanent to its origin controller first.
/// Synchronize static battlefield `ControlChange::AttachedSourceController`
/// auras/equipment from `catalog` into `journal`, then converge all Layer 2
/// control transitions and expirations (including chained Control Magic cascades).
#[allow(dead_code)]
pub(crate) fn synchronize_control_effects_with_catalog(
    state: &mut State,
    catalog: &Catalog,
    journal: &mut Vec<ControlEffect>,
    cause: Option<EventId>,
) -> Result<bool, Error> {
    sync_static_attached_entries(state, catalog, journal)?;
    synchronize_control_effects(state, journal, cause)
}

/// An attachment's static Layer 2 effect starts when its reciprocal link commits.
pub(crate) fn reconcile_attached_source_control(
    state: &mut State,
    catalog: &Catalog,
    source: ObjectRef,
    cause: EventId,
) -> Result<(), Error> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let read = layers::CharacteristicRead::new(state, catalog);
    if active_attached_control_modifiers(&read, source, state.object(source)?)?.is_empty() {
        return Ok(());
    }
    reconcile_static_attached_control(state, catalog, Some(cause))
}

/// Expire the exact source or host incarnation after its committed zone movement.
pub(crate) fn reconcile_departed_attachment_control(
    state: &mut State,
    catalog: &Catalog,
    arrivals: &[events::ZoneArrival],
) -> Result<(), Error> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let mut related = arrivals.iter().filter(|arrival| {
        state.control_effects.iter().any(|effect| is_attached_source_control(effect)
            && (effect.duration_source == Some(arrival.previous) || effect.target == arrival.previous))
    });
    let Some(first) = related.next() else { return Ok(()); };
    let cause = related.next().is_none().then_some(first.event);
    reconcile_static_attached_control(state, catalog, cause)
}

fn reconcile_static_attached_control(
    state: &mut State,
    catalog: &Catalog,
    cause: Option<EventId>,
) -> Result<(), Error> {
    let mut journal = std::mem::take(&mut state.control_effects);
    let result = synchronize_control_effects_with_catalog(state, catalog, &mut journal, cause);
    state.control_effects = journal;
    result.map(|_| ())
}

pub(crate) fn synchronize_control_effects(
    state: &mut State,
    journal: &mut Vec<ControlEffect>,
    cause: Option<EventId>,
) -> Result<bool, Error> {
    if journal.is_empty() {
        return Ok(false);
    }

    let mut changed = false;
    let max_outer = journal.len().saturating_mul(2).saturating_add(2);
    let mut converged = false;

    for _ in 0..max_outer {
        let projected = converge_expirations(state, journal)?;
        // Keep persisted attached-source control rows aligned with the current
        // projected controller of their source permanent.
        for effect in journal.iter_mut() {
            if is_attached_source_control(effect)
                && let Some(source) = effect.duration_source
                && let Some(&source_controller) = projected.get(&source)
                && state
                    .player(source_controller)
                    .is_ok_and(|player| player.in_game)
            {
                effect.controller = source_controller;
            }
        }
        let transitions: Vec<(ObjectRef, SeatId)> = projected
            .into_iter()
            .filter(|&(target, new_controller)| {
                state.object(target).is_ok_and(|card| {
                    card.zone == Zone::Battlefield
                        && !card.phased_out
                        && card.controller != new_controller
                }) && state
                    .player(new_controller)
                    .is_ok_and(|player| player.in_game)
            })
            .collect();

        let mut transitioned = BTreeSet::new();
        for (target, new_controller) in transitions {
            // CR 506.4: a permanent whose controller changes is removed from combat.
            combat::remove_from_combat(state, target)?;
            events::change_permanent_control_caused(state, target, new_controller, cause)?;
            transitioned.insert(target);
            changed = true;
        }

        // Now that all transitions from removed effects have committed, drop
        // dead targets and orphan `timestamp == 0` origin rows.
        prune_stale_control_effects(state, journal);

        let needs_cascade = !transitioned.is_empty()
            && journal.iter().any(|effect| {
                effect
                    .duration_source
                    .is_some_and(|source| transitioned.contains(&source))
            });
        if !needs_cascade {
            converged = true;
            break;
        }
    }

    if !converged {
        return Err(invalid_state(
            "source-bound control effects did not converge",
        ));
    }
    Ok(changed)
}

fn converge_expirations(
    state: &State,
    journal: &mut Vec<ControlEffect>,
) -> Result<BTreeMap<ObjectRef, SeatId>, Error> {
    let max_steps = journal.len().saturating_add(1);
    for _ in 0..max_steps {
        let projected = projected_controllers(state, journal)?;
        if let Some(index) = next_expired_control_index(state, journal, &projected)? {
            journal.remove(index);
            continue;
        }
        return Ok(projected);
    }
    Err(invalid_state(
        "source-bound control expiration did not converge",
    ))
}

/// Remove entries whose `target` left the battlefield (CR 400.7) and any orphan
/// `timestamp == 0` origin row whose `target` has no remaining active effect.
pub(crate) fn prune_stale_control_effects(state: &State, journal: &mut Vec<ControlEffect>) -> usize {
    let initial = journal.len();
    journal.retain(|effect| {
        state.object(effect.target).is_ok_and(|card| {
            card.zone == Zone::Battlefield && card.reference() == effect.target
        })
    });
    let active_targets: BTreeSet<ObjectRef> = journal
        .iter()
        .filter(|effect| !effect.is_origin())
        .map(|effect| effect.target)
        .collect();
    journal.retain(|effect| {
        !effect.is_origin()
            || active_targets.contains(&effect.target)
            || state
                .object(effect.target)
                .is_ok_and(|card| card.phased_out)
    });
    initial - journal.len()
}

/// CR 514.2 cleanup boundary: drop `UntilEndOfTurn` control effects and
/// immediately synchronize so affected permanents revert before pruning origins.
pub(crate) fn expire_end_of_turn_control(
    state: &mut State,
    journal: &mut Vec<ControlEffect>,
) -> Result<bool, Error> {
    let before = journal.len();
    journal.retain(|effect| !effect.duration.expires_on_turn_end());
    if journal.len() == before {
        return Ok(false);
    }
    synchronize_control_effects(state, journal, None)
}

/// CR 800.4a: drop only non-origin control effects granting control to any
/// departing seat, preserving `timestamp == 0` origins and surviving foreign steals.
pub(crate) fn end_player_control_effects(
    journal: &mut Vec<ControlEffect>,
    departing: &[SeatId],
) -> usize {
    if departing.is_empty() {
        return 0;
    }
    let cohort: BTreeSet<SeatId> = departing.iter().copied().collect();
    let initial = journal.len();
    // Preserve attached-source rows here so an aura owned by a surviving seat
    // reverts to its owner instead of dropping when its controller departs;
    // `next_expired_control_index_with_departing` expires rows whose source
    // permanent leaves with a departing owner.
    journal.retain(|effect| {
        effect.is_origin()
            || is_attached_source_control(effect)
            || !cohort.contains(&effect.controller)
    });
    initial - journal.len()
}

/// CR 800.4a helper for `State::eliminate_many`: remove departing seats'
/// control effects, converge any source-bound expirations triggered by their
/// departure, and compute `(permanent, surviving_controller)` assignments for
/// every live battlefield permanent currently controlled by a departing seat
/// whose owner remains in the game.
///
/// Falls back to `card.owner` when no surviving foreign `ControlEffect` holds
/// the permanent; preserves surviving intermediate thieves (A owns X, B stole X
/// permanently, C stole X until EOT, C leaves -> returns to B, not A).
pub(crate) fn eliminate_players_release(
    state: &State,
    journal: &mut Vec<ControlEffect>,
    departing: &[SeatId],
) -> Result<Vec<(ObjectRef, SeatId)>, Error> {
    let cohort: BTreeSet<SeatId> = departing.iter().copied().collect();
    end_player_control_effects(journal, departing);

    let projected = if journal.is_empty() {
        BTreeMap::new()
    } else {
        converge_expirations_for_departure(state, journal, &cohort)?
    };

    let mut released = Vec::new();
    for card in state.battlefield() {
        if cohort.contains(&card.owner) || !cohort.contains(&card.controller) {
            continue;
        }
        let target = card.reference();
        let next = projected
            .get(&target)
            .copied()
            .filter(|seat| {
                !cohort.contains(seat) && state.player(*seat).is_ok_and(|player| player.in_game)
            })
            .unwrap_or(card.owner);
        released.push((target, next));
    }
    released.sort_by_key(|&(target, _)| target);
    Ok(released)
}

fn converge_expirations_for_departure(
    state: &State,
    journal: &mut Vec<ControlEffect>,
    departing: &BTreeSet<SeatId>,
) -> Result<BTreeMap<ObjectRef, SeatId>, Error> {
    let max_steps = journal.len().saturating_add(1);
    for _ in 0..max_steps {
        let projected = projected_controllers(state, journal)?;
        let expired = next_expired_control_index_with_departing(state, journal, &projected, departing)?;
        if let Some(index) = expired {
            journal.remove(index);
            continue;
        }
        return Ok(projected);
    }
    Err(invalid_state(
        "source-bound control expiration during elimination did not converge",
    ))
}

fn next_expired_control_index_with_departing(
    state: &State,
    effects: &[ControlEffect],
    projected: &BTreeMap<ObjectRef, SeatId>,
    departing: &BTreeSet<SeatId>,
) -> Result<Option<usize>, Error> {
    let mut expired = Vec::new();
    for (index, effect) in effects.iter().enumerate() {
        if effect.is_origin() {
            continue;
        }
        if is_attached_source_control(effect) {
            let source_departing = effect
                .duration_source
                .and_then(|source| state.object(source).ok())
                .is_some_and(|card| departing.contains(&card.owner));
            if source_departing || attached_source_expired(state, effect, projected) {
                expired.push(index);
            }
            continue;
        }
        if !effect.duration.source_bound() {
            continue;
        }
        let source_departing = effect
            .duration_source
            .and_then(|source| state.object(source).ok())
            .is_some_and(|card| departing.contains(&card.owner));
        if source_departing || source_bound_expired(state, effect, projected)? {
            expired.push(index);
        }
    }
    if expired.len() <= 1 {
        return Ok(expired.into_iter().next());
    }
    order_layer_effects(
        &mut expired,
        |&index| effects[index].timestamp,
        |&dependent, &prerequisite| {
            effects[dependent].duration_source == Some(effects[prerequisite].target)
        },
    );
    Ok(expired.into_iter().next())
}

/// Fail-closed snapshot validator matching `layers::validate_journal`.
pub(crate) fn validate_control_journal(
    state: &State,
    catalog: &Catalog,
    effects: &[ControlEffect],
) -> Result<(), Error> {
    if effects.is_empty() {
        return Ok(());
    }
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "control_effects journal requires catalog schema version 6 or later",
        ));
    }
    let current_turn = state.turn_sequence();
    let current_timestamp = state.timestamp();
    let mut seen_origins = BTreeSet::new();

    for effect in effects {
        if effect.layer_step() != LayerStep::Control {
            return Err(invalid_state("control effect must target Layer 2"));
        }
        if !is_admitted_control_duration(effect.duration) && !is_attached_source_control(effect) {
            return Err(invalid_state("malformed control effect duration"));
        }
        if effect.applied_turn > current_turn {
            return Err(invalid_state(
                "control effect applied_turn exceeds current turn sequence",
            ));
        }
        if effect.timestamp > current_timestamp {
            return Err(invalid_state(
                "control effect timestamp exceeds state timestamp",
            ));
        }
        if !state.recognized_incarnation(effect.target) {
            return Err(invalid_state(
                "control effect references unknown object incarnation",
            ));
        }
        if state.player(effect.controller).is_err() {
            return Err(invalid_state("control effect references unknown seat"));
        }

        if effect.is_origin() {
            if effect.duration != Duration::ZoneObject
                || effect.duration_source.is_some()
                || effect.duration_controller.is_some()
                || effect.duration_snapshot.is_some()
            {
                return Err(invalid_state("malformed control-origin baseline row"));
            }
            if !seen_origins.insert(effect.target) {
                return Err(invalid_state("duplicate control-origin baseline row"));
            }
        } else if is_attached_source_control(effect) {
            let valid_source = effect
                .duration_source
                .is_some_and(|source| state.recognized_incarnation(source));
            if !valid_source
                || effect.duration_controller.is_some()
                || effect.duration_snapshot.is_some()
            {
                return Err(invalid_state(
                    "malformed attached-source control effect metadata",
                ));
            }
        } else {
            if effect.duration.source_bound() {
                let valid_source = effect
                    .duration_source
                    .is_some_and(|source| state.recognized_incarnation(source));
                let valid_controller = if effect.duration.requires_source_controller() {
                    effect
                        .duration_controller
                        .is_some_and(|seat| state.player(seat).is_ok())
                } else {
                    effect.duration_controller.is_none()
                };
                if !valid_source || effect.duration_snapshot.is_none() || !valid_controller {
                    return Err(invalid_state(
                        "malformed source-bound control effect metadata",
                    ));
                }
            } else if effect.duration_source.is_some()
                || effect.duration_controller.is_some()
                || effect.duration_snapshot.is_some()
            {
                return Err(invalid_state(
                    "non-source-bound control effect carries source metadata",
                ));
            }
            if effect.duration.expires_on_turn_end() && effect.applied_turn != current_turn {
                return Err(invalid_state(
                    "until_end_of_turn control effect survived past its turn",
                ));
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, Keyword,
        ManaColor, ManaCost, Operation, TargetRequirement, fixture_catalog_v6,
    };
    use crate::game::combat::{self, AttackAssignment};
    use crate::game::events::EventKind;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, StackId,
    };

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const C: SeatId = SeatId(2);
    const CREATURE: &str = "20000000-0000-0000-0000-000000000001";
    const SOURCE: &str = "20000000-0000-0000-0000-000000000002";
    const SPELL: &str = "20000000-0000-0000-0000-000000000003";

    fn card_def(id: &str, name: &str, card_type: CardType, keywords: Vec<Keyword>) -> CardDefinition {
        let is_creature = card_type == CardType::Creature;
        let pin = "2".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords,
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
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

    fn v6_catalog(keywords: Vec<Keyword>) -> Catalog {
        let spell = CardDefinition {
            abilities: vec![AbilityDefinition {
                id: format!("{SPELL}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![TargetRequirement::Creature],
                instructions: vec![Operation::GainControl {
                    target: 0,
                    duration: Duration::UntilEndOfTurn,
                    source_bound: false,
                }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            ..card_def(SPELL, "Act of Borrowing", CardType::Instant, vec![])
        };
        fixture_catalog_v6(vec![
            card_def(CREATURE, "Subject", CardType::Creature, keywords),
            card_def(SOURCE, "Silumgar Fixture", CardType::Creature, vec![]),
            spell,
        ])
        .unwrap()
    }

    fn fixture_card(definition: &str, owner: SeatId, controller: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller,
            zone,
            tapped: false,
            commander: false,
        }
    }

    fn state_with(catalog: &Catalog, first_player: SeatId, players: usize, cards: Vec<FixtureCard>) -> State {
        let labels = ["A", "B", "C"];
        let fixture = Fixture {
            game_id: "fixture-gain-control".into(),
            seed: 42,
            first_player,
            config: GameConfig::default(),
            players: labels[..players]
                .iter()
                .map(|label| FixturePlayer {
                    label: (*label).into(),
                    life: 40,
                })
                .collect(),
            cards,
        };
        State::from_fixture(catalog, fixture).unwrap()
    }

    fn stack_entry(
        id: u64,
        controller: SeatId,
        kind: StackKind,
        source: Option<ObjectRef>,
        target: ObjectRef,
    ) -> StackEntry {
        StackEntry {
            id: StackId(id),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller,
                kind,
                source,
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}:spell")),
                },
                targets: vec![Target::Object { object: target }],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn card_ref(state: &State, owner: SeatId, zone: Zone, definition: &str) -> ObjectRef {
        state
            .objects_in(owner, zone)
            .iter()
            .copied()
            .map(|id| state.card(id).unwrap())
            .find(|card| card.definition == definition)
            .unwrap()
            .reference()
    }

    #[test]
    fn until_end_of_turn_steals_emits_event_and_reverts_at_cleanup() {
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            B,
            2,
            vec![fixture_card(CREATURE, A, A, Zone::Battlefield)],
        );
        let target = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let mut journal = Vec::new();
        let entry = stack_entry(1, B, StackKind::Spell, None, target);

        assert!(
            apply_gain_control(
                &mut state,
                &mut journal,
                &entry,
                0,
                Duration::UntilEndOfTurn,
                false,
                None,
            )
            .unwrap()
        );
        assert_eq!(state.object(target).unwrap().controller, B);
        assert_eq!(journal.len(), 2); // origin baseline + active EOT row
        assert!(events::journal(&state).iter().any(|event| matches!(
            event.kind,
            EventKind::ControlChanged { permanent, previous, controller, .. }
                if permanent == target && previous == A && controller == B
        )));
        validate_control_journal(&state, &catalog, &journal).unwrap();

        assert!(expire_end_of_turn_control(&mut state, &mut journal).unwrap());
        assert_eq!(state.object(target).unwrap().controller, A);
        assert!(journal.is_empty()); // orphan origin baseline pruned after reversion
        assert!(events::journal(&state).iter().any(|event| matches!(
            event.kind,
            EventKind::ControlChanged { permanent, previous, controller, .. }
                if permanent == target && previous == B && controller == A
        )));
    }

    #[test]
    fn until_end_of_turn_stacks_over_zone_object_and_reverts_to_earlier_thief() {
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            A,
            3,
            vec![fixture_card(CREATURE, A, A, Zone::Battlefield)],
        );
        let target = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let mut journal = Vec::new();

        // B steals permanently (t1), then C steals until end of turn (t2).
        let b_entry = stack_entry(1, B, StackKind::Spell, None, target);
        let c_entry = stack_entry(2, C, StackKind::Spell, None, target);
        assert!(
            apply_gain_control(
                &mut state,
                &mut journal,
                &b_entry,
                0,
                Duration::ZoneObject,
                false,
                None,
            )
            .unwrap()
        );
        assert!(
            apply_gain_control(
                &mut state,
                &mut journal,
                &c_entry,
                0,
                Duration::UntilEndOfTurn,
                false,
                None,
            )
            .unwrap()
        );
        assert_eq!(state.object(target).unwrap().controller, C);

        // CR 613.7 + CR 514.2: expiring C reverts to B, not owner A.
        assert!(expire_end_of_turn_control(&mut state, &mut journal).unwrap());
        assert_eq!(state.object(target).unwrap().controller, B);
        assert_eq!(journal.len(), 2); // origin(A) + ZoneObject(B)
    }

    #[test]
    fn same_controller_refresh_keeps_later_zone_object_after_cleanup() {
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            B,
            2,
            vec![fixture_card(CREATURE, A, A, Zone::Battlefield)],
        );
        let target = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let mut journal = Vec::new();

        let eot = stack_entry(1, B, StackKind::Spell, None, target);
        let perm = stack_entry(2, B, StackKind::Spell, None, target);
        assert!(
            apply_gain_control(
                &mut state,
                &mut journal,
                &eot,
                0,
                Duration::UntilEndOfTurn,
                false,
                None,
            )
            .unwrap()
        );
        assert!(
            apply_gain_control(
                &mut state,
                &mut journal,
                &perm,
                0,
                Duration::ZoneObject,
                false,
                None,
            )
            .unwrap()
        );
        let _ = expire_end_of_turn_control(&mut state, &mut journal).unwrap();
        assert_eq!(state.object(target).unwrap().controller, B);
        assert_eq!(journal.len(), 2);
    }

    #[test]
    fn zone_object_survives_cleanup_and_source_departure_but_prunes_on_target_leave() {
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            B,
            2,
            vec![
                fixture_card(CREATURE, A, A, Zone::Battlefield),
                fixture_card(SOURCE, B, B, Zone::Battlefield),
            ],
        );
        let target = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let source = card_ref(&state, B, Zone::Battlefield, SOURCE);
        let mut journal = Vec::new();
        let entry = stack_entry(1, B, StackKind::TriggeredAbility, Some(source), target);

        assert!(
            apply_gain_control(
                &mut state,
                &mut journal,
                &entry,
                0,
                Duration::ZoneObject,
                false,
                None,
            )
            .unwrap()
        );
        assert_eq!(state.object(target).unwrap().controller, B);

        // Source leaves battlefield and cleanup runs: ZoneObject persists.
        state.move_object(source, Zone::Graveyard, None).unwrap();
        assert!(!expire_end_of_turn_control(&mut state, &mut journal).unwrap());
        assert!(!synchronize_control_effects(&mut state, &mut journal, None).unwrap());
        assert_eq!(state.object(target).unwrap().controller, B);

        // CR 400.7: target leaves battlefield -> both active and origin rows pruned.
        state.move_object(target, Zone::Hand, None).unwrap();
        assert_eq!(prune_stale_control_effects(&state, &mut journal), 2);
        assert!(journal.is_empty());
    }

    #[test]
    fn until_source_leaves_expires_on_source_departure_and_fizzles_when_source_is_gone() {
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            B,
            2,
            vec![
                fixture_card(CREATURE, A, A, Zone::Battlefield),
                fixture_card(SOURCE, B, B, Zone::Battlefield),
            ],
        );
        let target = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let source = card_ref(&state, B, Zone::Battlefield, SOURCE);
        let mut journal = Vec::new();

        let snap = state.start_source_continuity(source).unwrap().snapshot();
        let entry = stack_entry(1, B, StackKind::TriggeredAbility, Some(source), target);
        assert!(
            apply_gain_control(
                &mut state,
                &mut journal,
                &entry,
                0,
                Duration::UntilSourceLeaves,
                true,
                Some(snap),
            )
            .unwrap()
        );
        assert_eq!(state.object(target).unwrap().controller, B);
        validate_control_journal(&state, &catalog, &journal).unwrap();

        // Source leaves battlefield -> stolen creature returns to A and journal clears.
        state.move_object(source, Zone::Graveyard, None).unwrap();
        assert!(synchronize_control_effects(&mut state, &mut journal, None).unwrap());
        assert_eq!(state.object(target).unwrap().controller, A);
        assert!(journal.is_empty());

        // Trigger resolving after source already departed does not steal.
        assert!(
            !apply_gain_control(
                &mut state,
                &mut journal,
                &entry,
                0,
                Duration::UntilSourceLeaves,
                true,
                Some(snap),
            )
            .unwrap()
        );
        assert_eq!(state.object(target).unwrap().controller, A);
        assert!(journal.is_empty());
    }

    #[test]
    fn until_source_control_changes_mutual_cycle_converges_cleanly() {
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            A,
            3,
            vec![
                fixture_card(SOURCE, A, A, Zone::Battlefield),
                fixture_card(SOURCE, B, B, Zone::Battlefield),
                fixture_card(CREATURE, A, A, Zone::Battlefield),
            ],
        );
        let sil_a = card_ref(&state, A, Zone::Battlefield, SOURCE);
        let sil_b = card_ref(&state, B, Zone::Battlefield, SOURCE);
        let subject = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let mut journal = Vec::new();

        // A's Silumgar steals B's Silumgar; B's Silumgar steals A's subject.
        let snap_a = state.start_source_continuity(sil_a).unwrap().snapshot();
        let entry_a = stack_entry(1, A, StackKind::TriggeredAbility, Some(sil_a), sil_b);
        assert!(
            apply_gain_control(
                &mut state,
                &mut journal,
                &entry_a,
                0,
                Duration::UntilSourceControlChanges,
                true,
                Some(snap_a),
            )
            .unwrap()
        );
        assert_eq!(state.object(sil_b).unwrap().controller, A);

        // C steals A's Silumgar -> cascades expiration so B's Silumgar returns to B.
        let entry_c = stack_entry(2, C, StackKind::Spell, None, sil_a);
        assert!(
            apply_gain_control(
                &mut state,
                &mut journal,
                &entry_c,
                0,
                Duration::ZoneObject,
                false,
                None,
            )
            .unwrap()
        );
        assert_eq!(state.object(sil_a).unwrap().controller, C);
        assert_eq!(state.object(sil_b).unwrap().controller, B);
        assert_eq!(state.object(subject).unwrap().controller, A);
    }

    #[test]
    fn until_source_leaves_or_untaps_expires_on_untap_and_fizzles_when_untapped() {
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            B,
            2,
            vec![
                fixture_card(CREATURE, A, A, Zone::Battlefield),
                fixture_card(SOURCE, B, B, Zone::Battlefield),
            ],
        );
        let target = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let source = card_ref(&state, B, Zone::Battlefield, SOURCE);
        let mut journal = Vec::new();
        let entry = stack_entry(1, B, StackKind::ActivatedAbility, Some(source), target);

        // Source already untapped at resolution -> fizzles.
        assert!(
            !apply_gain_control(
                &mut state,
                &mut journal,
                &entry,
                0,
                Duration::UntilSourceLeavesOrUntaps,
                true,
                None,
            )
            .unwrap()
        );
        assert_eq!(state.object(target).unwrap().controller, A);

        // Tap source, capture continuity, resolve steal, then untap source.
        state.set_tapped(source, true).unwrap();
        let snap = state.start_source_continuity(source).unwrap().snapshot();
        assert!(
            apply_gain_control(
                &mut state,
                &mut journal,
                &entry,
                0,
                Duration::UntilSourceControlChangesOrUntaps,
                true,
                Some(snap),
            )
            .unwrap()
        );
        assert_eq!(state.object(target).unwrap().controller, B);

        state.set_tapped(source, false).unwrap();
        assert!(synchronize_control_effects(&mut state, &mut journal, None).unwrap());
        assert_eq!(state.object(target).unwrap().controller, A);
        assert!(journal.is_empty());
    }

    #[test]
    fn gain_control_removes_attacker_from_combat_per_cr_506_4() {
        let catalog = v6_catalog(vec![Keyword::Haste]);
        let mut state = state_with(
            &catalog,
            A,
            2,
            vec![fixture_card(CREATURE, A, A, Zone::Battlefield)],
        );
        let attacker = card_ref(&state, A, Zone::Battlefield, CREATURE);
        combat::begin_combat(&mut state);
        combat::declare_attackers(
            &catalog,
            &mut state,
            A,
            &[AttackAssignment {
                attacker,
                defender: B,
                permanent: None,
            }],
        )
        .unwrap();
        assert_eq!(state.combat().attacks().count(), 1);

        let mut journal = Vec::new();
        let entry = stack_entry(1, B, StackKind::Spell, None, attacker);
        assert!(
            apply_gain_control(
                &mut state,
                &mut journal,
                &entry,
                0,
                Duration::UntilEndOfTurn,
                false,
                None,
            )
            .unwrap()
        );
        assert_eq!(state.object(attacker).unwrap().controller, B);
        assert_eq!(state.combat().attacks().count(), 0);
    }

    #[test]
    fn elimination_helper_reverts_to_surviving_thief_then_owner_per_cr_800_4a() {
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            A,
            3,
            vec![fixture_card(CREATURE, A, A, Zone::Battlefield)],
        );
        let target = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let mut journal = Vec::new();

        let b_entry = stack_entry(1, B, StackKind::Spell, None, target);
        let c_entry = stack_entry(2, C, StackKind::Spell, None, target);
        assert!(
            apply_gain_control(
                &mut state,
                &mut journal,
                &b_entry,
                0,
                Duration::ZoneObject,
                false,
                None,
            )
            .unwrap()
        );
        assert!(
            apply_gain_control(
                &mut state,
                &mut journal,
                &c_entry,
                0,
                Duration::UntilEndOfTurn,
                false,
                None,
            )
            .unwrap()
        );

        // C leaves: X returns to surviving thief B, not owner A.
        let release_c = eliminate_players_release(&state, &mut journal, &[C]).unwrap();
        assert_eq!(release_c, vec![(target, B)]);
        state.change_control(target, B).unwrap();

        // B leaves next: X returns to owner A and orphan origin is pruned.
        let release_b = eliminate_players_release(&state, &mut journal, &[B]).unwrap();
        assert_eq!(release_b, vec![(target, A)]);
        state.change_control(target, A).unwrap();
        assert_eq!(prune_stale_control_effects(&state, &mut journal), 1);
        assert!(journal.is_empty());
    }

    #[test]
    fn validate_control_journal_rejects_malformed_rows_and_accepts_empty() {
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            A,
            2,
            vec![fixture_card(CREATURE, A, A, Zone::Battlefield)],
        );
        let target = card_ref(&state, A, Zone::Battlefield, CREATURE);
        assert!(validate_control_journal(&state, &catalog, &[]).is_ok());

        let bad_origin = ControlEffect {
            target,
            controller: A,
            timestamp: 0,
            applied_turn: state.turn_sequence(),
            duration: Duration::UntilEndOfTurn,
            duration_source: None,
            duration_controller: None,
            duration_snapshot: None,
        };
        assert!(validate_control_journal(&state, &catalog, &[bad_origin]).is_err());

        let bad_source_flag = validate_gain_control_operand(Duration::UntilSourceLeaves, false);
        assert_eq!(bad_source_flag.unwrap_err().code, ErrorCode::InvalidArtifact);

        let missing_snapshot = ControlEffect {
            target,
            controller: B,
            timestamp: state.next_timestamp().unwrap(),
            applied_turn: state.turn_sequence(),
            duration: Duration::UntilSourceLeaves,
            duration_source: Some(target),
            duration_controller: None,
            duration_snapshot: None,
        };
        assert!(validate_control_journal(&state, &catalog, &[missing_snapshot]).is_err());

        let unknown_duration_controller = ControlEffect {
            target,
            controller: B,
            timestamp: state.next_timestamp().unwrap(),
            applied_turn: state.turn_sequence(),
            duration: Duration::UntilSourceControlChanges,
            duration_source: Some(target),
            duration_controller: Some(SeatId(99)),
            duration_snapshot: Some(SourceContinuitySnapshot::default()),
        };
        assert!(validate_control_journal(&state, &catalog, &[unknown_duration_controller]).is_err());
    }

    fn control_aura_def(
        id: &str,
        name: &str,
        enchant_predicate: ObjectPredicate,
        recipient_predicate: Option<ObjectPredicate>,
    ) -> CardDefinition {
        use crate::game::artifacts::continuous::{
            ContinuousModifier, ControlChange, QualifiedContinuousModifier, RecipientBinding,
        };
        use crate::game::artifacts::AuraEnchant;
        use crate::game::layers::Modifier;

        let enchant = AuraEnchant {
            ability: format!("{id}:static:front:n1"),
            predicate: Some(enchant_predicate.clone()),
            player: None,
        };
        let enchant_target = enchant.target_requirement();
        let attached_predicate = ObjectPredicate {
            exclude_source: false,
            ..enchant_predicate
        };
        let pin = "3".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec!["aura".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0, 2, 0, 0, 0, 0],
            }),
            aura_enchant: Some(enchant),
            abilities: vec![
                AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: vec![enchant_target],
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: format!("{id}:static:front:n2"),
                    kind: AbilityKind::QualifiedContinuous {
                        modifier: QualifiedContinuousModifier {
                            base: ContinuousModifier {
                                recipients: RecipientBinding::AttachedObject {
                                    predicate: attached_predicate,
                                },
                                modifier: Modifier {
                                    granted_abilities: Vec::new(),
                                    power: 0,
                                    toughness: 0,
                                    keywords: Vec::new(),
                                    remove_keywords: Vec::new(),
                                    protection: Vec::new(),
                                },
                            },
                            condition: None,
                            quantity: None,
                            exclude_recipient_from_quantity: false,
                            recipient_quantity: None,
                            protection: Vec::new(),
                            declaration_rules: Vec::new(),
                            form: None,
                            form_changes: Vec::new(),
                            hexproof_from: Vec::new(),
                            hexproof_from_qualities: Vec::new(),
                            granted_abilities: Vec::new(),
                            all_creature_types: false,
                            leveler_bands: None,
                            control_change: Some(ControlChange::AttachedSourceController {
                                recipient_predicate,
                            }),
                            station_symbols: None,
                        },
                    },
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn control_equipment_def(id: &str, name: &str) -> CardDefinition {
        use crate::game::artifacts::continuous::{
            ContinuousModifier, ControlChange, QualifiedContinuousModifier, RecipientBinding,
        };
        use crate::game::artifacts::{
            ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
            ControllerRelation,
        };
        use crate::game::layers::Modifier;

        let creature = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let pin = "4".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Artifact],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec!["equipment".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(ManaCost {
                generic: 3,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    id: format!("{id}:equip"),
                    kind: AbilityKind::Activated {
                        activation: ActivationSpec {
                            access: ActivationAccess::BattlefieldController,
                            timing: ActivationTiming::Sorcery,
                            cost: ActivationCost {
                                mana: ManaCost {
                                    generic: 1,
                                    colored: [0; 6],
                                },
                                tap_source: false,
                                untap_source: false,
                                sacrifice_source: false,
                                exile_source: false,
                                discard_source: false,
                                life_payment: 0,
                                loyalty_delta: None,
                                crew_power: None,
                                energy_payment: 0,
                                selected_cost: None,
                                station: None,
                            },
                            result: ActivationResult::Stack,
                            spend_restriction: None,
                            requirements: Default::default(),
                        },
                    },
                    targets: vec![TargetRequirement::Object {
                        predicate: ObjectPredicate {
                            controller: ControllerRelation::ContextController,
                            ..creature.clone()
                        },
                    }],
                    instructions: vec![Operation::AttachSource { target: 0 }],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: format!("{id}:static:front:n1"),
                    kind: AbilityKind::QualifiedContinuous {
                        modifier: QualifiedContinuousModifier {
                            base: ContinuousModifier {
                                recipients: RecipientBinding::AttachedObject {
                                    predicate: creature,
                                },
                                modifier: Modifier {
                                    granted_abilities: Vec::new(),
                                    power: 0,
                                    toughness: 0,
                                    keywords: Vec::new(),
                                    remove_keywords: Vec::new(),
                                    protection: Vec::new(),
                                },
                            },
                            condition: None,
                            quantity: None,
                            exclude_recipient_from_quantity: false,
                            recipient_quantity: None,
                            protection: Vec::new(),
                            declaration_rules: Vec::new(),
                            form: None,
                            form_changes: Vec::new(),
                            hexproof_from: Vec::new(),
                            hexproof_from_qualities: Vec::new(),
                            granted_abilities: Vec::new(),
                            all_creature_types: false,
                            leveler_bands: None,
                            control_change: Some(ControlChange::AttachedSourceController {
                                recipient_predicate: None,
                            }),
                            station_symbols: None,
                        },
                    },
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    const CONTROL_MAGIC: &str = "20000000-0000-0000-0000-000000000010";
    const STEAL_ENCHANTMENT: &str = "20000000-0000-0000-0000-000000000011";
    const STEAL_ARTIFACT: &str = "20000000-0000-0000-0000-000000000012";
    const CONTROL_EQUIP: &str = "20000000-0000-0000-0000-000000000013";
    const ARTIFACT_TARGET: &str = "20000000-0000-0000-0000-000000000014";
    const D: SeatId = SeatId(3);

    fn state_with_four(catalog: &Catalog, first_player: SeatId, cards: Vec<FixtureCard>) -> State {
        let fixture = Fixture {
            game_id: "fixture-attached-control".into(),
            seed: 99,
            first_player,
            config: GameConfig::default(),
            players: ["A", "B", "C", "D"]
                .iter()
                .map(|label| FixturePlayer {
                    label: (*label).into(),
                    life: 40,
                })
                .collect(),
            cards,
        };
        State::from_fixture(catalog, fixture).unwrap()
    }

    fn attached_control_catalog(keywords: Vec<Keyword>) -> Catalog {
        let creature_enchant = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            exclude_source: true,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let enchantment_enchant = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            exclude_source: true,
            types_all: vec![CardType::Enchantment],
            ..ObjectPredicate::default()
        };
        let artifact_enchant = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            exclude_source: true,
            types_all: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        };
        fixture_catalog_v6(vec![
            card_def(CREATURE, "Subject", CardType::Creature, keywords),
            card_def(ARTIFACT_TARGET, "Relic", CardType::Artifact, vec![]),
            control_aura_def(CONTROL_MAGIC, "Control Magic", creature_enchant, None),
            control_aura_def(
                STEAL_ENCHANTMENT,
                "Steal Enchantment",
                enchantment_enchant,
                None,
            ),
            control_aura_def(
                STEAL_ARTIFACT,
                "Steal Artifact",
                artifact_enchant,
                Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                }),
            ),
            control_equipment_def(CONTROL_EQUIP, "Control Harness"),
        ])
        .unwrap()
    }

    #[test]
    fn attached_source_controller_steals_and_reverts_on_detach_and_departure() {
        let catalog = attached_control_catalog(vec![Keyword::Haste]);
        let mut state = state_with(
            &catalog,
            A,
            2,
            vec![
                fixture_card(CREATURE, A, A, Zone::Battlefield),
                fixture_card(CONTROL_MAGIC, B, B, Zone::Battlefield),
            ],
        );
        let creature = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let aura = card_ref(&state, B, Zone::Battlefield, CONTROL_MAGIC);

        state.attach_to_object(aura, creature).unwrap();

        // Pure projection works even with an empty persisted journal.
        let projected = projected_controllers_with_catalog(&state, &catalog, &[]).unwrap();
        assert_eq!(projected.get(&creature), Some(&B));
        assert_eq!(state.object(creature).unwrap().controller, A);

        // Creature attacking before Control Magic syncs is removed from combat (CR 506.4).
        combat::begin_combat(&mut state);
        combat::declare_attackers(
            &catalog,
            &mut state,
            A,
            &[AttackAssignment {
                attacker: creature,
                defender: B,
                permanent: None,
            }],
        )
        .unwrap();
        assert_eq!(state.combat().attacks().count(), 1);

        let mut journal = std::mem::take(&mut state.control_effects);
        assert!(synchronize_control_effects_with_catalog(&mut state, &catalog, &mut journal, None).unwrap());
        state.control_effects = journal;

        assert_eq!(state.object(creature).unwrap().controller, B);
        assert_eq!(state.combat().attacks().count(), 0);
        assert_eq!(state.control_effects.len(), 2); // origin(A) + UntilUnattached(B)
        validate_control_journal(&state, &catalog, &state.control_effects).unwrap();

        // Re-synchronizing is idempotent.
        let mut journal = std::mem::take(&mut state.control_effects);
        assert!(!synchronize_control_effects_with_catalog(&mut state, &catalog, &mut journal, None).unwrap());
        state.control_effects = journal;
        assert_eq!(state.control_effects.len(), 2);

        // Detaching via state::links automatically triggers reversion to A.
        state.detach(aura).unwrap();
        assert_eq!(state.object(creature).unwrap().controller, A);
        assert!(state.control_effects.is_empty());

        // Reattach and then send the Aura to graveyard: sync reverts creature to A.
        state.attach_to_object(aura, creature).unwrap();
        let mut journal = std::mem::take(&mut state.control_effects);
        assert!(synchronize_control_effects_with_catalog(&mut state, &catalog, &mut journal, None).unwrap());
        state.control_effects = journal;
        assert_eq!(state.object(creature).unwrap().controller, B);

        state.move_object(aura, Zone::Graveyard, None).unwrap();
        let mut journal = std::mem::take(&mut state.control_effects);
        assert!(synchronize_control_effects_with_catalog(&mut state, &catalog, &mut journal, None).unwrap());
        state.control_effects = journal;
        assert_eq!(state.object(creature).unwrap().controller, A);
        assert!(state.control_effects.is_empty());
    }

    #[test]
    fn attached_source_controller_chained_control_magic_cascade() {
        let catalog = attached_control_catalog(vec![]);
        let mut state = state_with_four(
            &catalog,
            A,
            vec![
                fixture_card(CREATURE, A, A, Zone::Battlefield),
                fixture_card(CONTROL_MAGIC, B, B, Zone::Battlefield),
                fixture_card(STEAL_ENCHANTMENT, C, C, Zone::Battlefield),
                fixture_card(STEAL_ENCHANTMENT, D, D, Zone::Battlefield),
            ],
        );
        let creature = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let aura1 = card_ref(&state, B, Zone::Battlefield, CONTROL_MAGIC);
        let aura2 = card_ref(&state, C, Zone::Battlefield, STEAL_ENCHANTMENT);
        let aura3 = card_ref(&state, D, Zone::Battlefield, STEAL_ENCHANTMENT);

        // Attach out of dependency order: aura2 on aura1, aura3 on aura2, then
        // aura1 on creature last (giving aura1 the newest attachment timestamp).
        // CR 613.8a dependency must still evaluate aura3 -> aura2 -> aura1 -> creature.
        state.attach_to_object(aura2, aura1).unwrap();
        state.attach_to_object(aura3, aura2).unwrap();
        state.attach_to_object(aura1, creature).unwrap();

        let projected = projected_controllers_with_catalog(&state, &catalog, &[]).unwrap();
        assert_eq!(projected.get(&aura2), Some(&D));
        assert_eq!(projected.get(&aura1), Some(&D));
        assert_eq!(projected.get(&creature), Some(&D));

        let mut journal = std::mem::take(&mut state.control_effects);
        assert!(synchronize_control_effects_with_catalog(&mut state, &catalog, &mut journal, None).unwrap());
        state.control_effects = journal;
        assert_eq!(state.object(aura2).unwrap().controller, D);
        assert_eq!(state.object(aura1).unwrap().controller, D);
        assert_eq!(state.object(creature).unwrap().controller, D);
        validate_control_journal(&state, &catalog, &state.control_effects).unwrap();

        // Detach aura3 -> aura2, aura1, and creature all cascade back to C.
        state.detach(aura3).unwrap();
        assert_eq!(state.object(aura2).unwrap().controller, C);
        assert_eq!(state.object(aura1).unwrap().controller, C);
        assert_eq!(state.object(creature).unwrap().controller, C);

        // Detach aura2 -> aura1 and creature cascade back to B.
        state.detach(aura2).unwrap();
        assert_eq!(state.object(aura1).unwrap().controller, B);
        assert_eq!(state.object(creature).unwrap().controller, B);

        // Detach aura1 -> creature reverts to A and journal clears completely.
        state.detach(aura1).unwrap();
        assert_eq!(state.object(creature).unwrap().controller, A);
        assert!(state.control_effects.is_empty());
    }

    #[test]
    fn attached_source_controller_equipment_and_non_creature_aura() {
        let catalog = attached_control_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            A,
            2,
            vec![
                fixture_card(CREATURE, A, A, Zone::Battlefield),
                fixture_card(CONTROL_EQUIP, B, B, Zone::Battlefield),
                fixture_card(ARTIFACT_TARGET, A, A, Zone::Battlefield),
                fixture_card(STEAL_ARTIFACT, B, B, Zone::Battlefield),
            ],
        );
        let creature = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let equip = card_ref(&state, B, Zone::Battlefield, CONTROL_EQUIP);
        let artifact = card_ref(&state, A, Zone::Battlefield, ARTIFACT_TARGET);
        let steal_artifact = card_ref(&state, B, Zone::Battlefield, STEAL_ARTIFACT);

        // Equipment grants controller of equipped creature.
        state.attach_to_object(equip, creature).unwrap();
        // Steal Artifact attached to matching artifact steals it.
        state.attach_to_object(steal_artifact, artifact).unwrap();

        let mut journal = std::mem::take(&mut state.control_effects);
        assert!(synchronize_control_effects_with_catalog(&mut state, &catalog, &mut journal, None).unwrap());
        state.control_effects = journal;
        assert_eq!(state.object(creature).unwrap().controller, B);
        assert_eq!(state.object(artifact).unwrap().controller, B);

        // Detaching Equipment reverts creature while artifact stays controlled by B.
        state.detach(equip).unwrap();
        assert_eq!(state.object(creature).unwrap().controller, A);
        assert_eq!(state.object(artifact).unwrap().controller, B);

        // Moving Steal Artifact onto a non-matching creature reverts artifact to A
        // and does not steal the creature.
        state.attach_to_object(steal_artifact, creature).unwrap();
        assert_eq!(state.object(artifact).unwrap().controller, A);
        let mut journal = std::mem::take(&mut state.control_effects);
        assert!(!synchronize_control_effects_with_catalog(&mut state, &catalog, &mut journal, None).unwrap());
        state.control_effects = journal;
        assert_eq!(state.object(creature).unwrap().controller, A);
    }

    #[test]
    fn attached_source_controller_elimination_and_earlier_steal_precedence() {
        let catalog = attached_control_catalog(vec![]);
        let mut state = state_with_four(
            &catalog,
            A,
            vec![
                fixture_card(CREATURE, A, A, Zone::Battlefield),
                fixture_card(CONTROL_MAGIC, C, C, Zone::Battlefield),
                fixture_card(STEAL_ENCHANTMENT, D, D, Zone::Battlefield),
            ],
        );
        let creature = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let aura1 = card_ref(&state, C, Zone::Battlefield, CONTROL_MAGIC);
        let aura2 = card_ref(&state, D, Zone::Battlefield, STEAL_ENCHANTMENT);

        // B steals creature permanently via ZoneObject first.
        let b_entry = stack_entry(1, B, StackKind::Spell, None, creature);
        let mut journal = std::mem::take(&mut state.control_effects);
        assert!(
            apply_gain_control(
                &mut state,
                &mut journal,
                &b_entry,
                0,
                Duration::ZoneObject,
                false,
                None,
            )
            .unwrap()
        );
        state.control_effects = journal;
        assert_eq!(state.object(creature).unwrap().controller, B);

        // C attaches Control Magic to creature, then D attaches Steal Enchantment to aura1.
        state.attach_to_object(aura1, creature).unwrap();
        state.attach_to_object(aura2, aura1).unwrap();
        let mut journal = std::mem::take(&mut state.control_effects);
        assert!(synchronize_control_effects_with_catalog(&mut state, &catalog, &mut journal, None).unwrap());
        state.control_effects = journal;
        assert_eq!(state.object(aura1).unwrap().controller, D);
        assert_eq!(state.object(creature).unwrap().controller, D);

        // D leaves: aura1 (owned by C) survives and reverts to C, so creature returns to C.
        let mut journal = std::mem::take(&mut state.control_effects);
        let release_d = eliminate_players_release(&state, &mut journal, &[D]).unwrap();
        assert_eq!(release_d, vec![(creature, C), (aura1, C)]);
        state.change_control(aura1, C).unwrap();
        state.change_control(creature, C).unwrap();
        state.control_effects = journal;

        // C leaves next: aura1 leaves with C, so creature returns to surviving thief B (not A).
        let mut journal = std::mem::take(&mut state.control_effects);
        let release_c = eliminate_players_release(&state, &mut journal, &[C]).unwrap();
        assert_eq!(release_c, vec![(creature, B)]);
        state.change_control(creature, B).unwrap();
        state.control_effects = journal;

        // B leaves last: creature returns to owner A.
        let mut journal = std::mem::take(&mut state.control_effects);
        let release_b = eliminate_players_release(&state, &mut journal, &[B]).unwrap();
        assert_eq!(release_b, vec![(creature, A)]);
    }

    #[test]
    fn attached_source_controller_over_later_gain_control_and_cleanup() {
        let catalog = attached_control_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            A,
            3,
            vec![
                fixture_card(CREATURE, A, A, Zone::Battlefield),
                fixture_card(CONTROL_MAGIC, B, B, Zone::Battlefield),
            ],
        );
        let creature = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let aura = card_ref(&state, B, Zone::Battlefield, CONTROL_MAGIC);

        state.attach_to_object(aura, creature).unwrap();
        let mut journal = std::mem::take(&mut state.control_effects);
        assert!(synchronize_control_effects_with_catalog(&mut state, &catalog, &mut journal, None).unwrap());
        assert_eq!(state.object(creature).unwrap().controller, B);

        // C steals creature until end of turn with a newer timestamp -> C wins.
        let c_entry = stack_entry(1, C, StackKind::Spell, None, creature);
        assert!(
            apply_gain_control(
                &mut state,
                &mut journal,
                &c_entry,
                0,
                Duration::UntilEndOfTurn,
                false,
                None,
            )
            .unwrap()
        );
        assert_eq!(state.object(creature).unwrap().controller, C);

        // Cleanup expires EOT -> creature reverts to Control Magic's controller B (not A).
        assert!(expire_end_of_turn_control(&mut state, &mut journal).unwrap());
        assert_eq!(state.object(creature).unwrap().controller, B);
        validate_control_journal(&state, &catalog, &journal).unwrap();
    }

    #[test]
    fn attached_source_controller_validate_journal_rules() {
        let catalog = attached_control_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            A,
            2,
            vec![
                fixture_card(CREATURE, A, A, Zone::Battlefield),
                fixture_card(CONTROL_MAGIC, B, B, Zone::Battlefield),
            ],
        );
        let creature = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let aura = card_ref(&state, B, Zone::Battlefield, CONTROL_MAGIC);
        state.attach_to_object(aura, creature).unwrap();
        let ts = state.object(aura).unwrap().attachment_timestamp.unwrap();

        // Operation::GainControl still rejects Duration::UntilUnattached.
        assert_eq!(
            validate_gain_control_operand(Duration::UntilUnattached, false)
                .unwrap_err()
                .code,
            ErrorCode::InvalidArtifact
        );

        let valid = ControlEffect {
            target: creature,
            controller: B,
            timestamp: ts,
            applied_turn: state.turn_sequence(),
            duration: Duration::UntilUnattached,
            duration_source: Some(aura),
            duration_controller: None,
            duration_snapshot: None,
        };
        assert!(validate_control_journal(&state, &catalog, &[valid.clone()]).is_ok());

        let missing_source = ControlEffect {
            duration_source: None,
            ..valid.clone()
        };
        assert!(validate_control_journal(&state, &catalog, &[missing_source]).is_err());

        let with_duration_controller = ControlEffect {
            duration_controller: Some(B),
            ..valid.clone()
        };
        assert!(validate_control_journal(&state, &catalog, &[with_duration_controller]).is_err());

        let with_snapshot = ControlEffect {
            duration_snapshot: Some(SourceContinuitySnapshot::default()),
            ..valid
        };
        assert!(validate_control_journal(&state, &catalog, &[with_snapshot]).is_err());
    }

    fn give_control_entry(
        id: u64,
        controller: SeatId,
        kind: StackKind,
        source: Option<ObjectRef>,
        targets: Vec<Target>,
    ) -> StackEntry {
        StackEntry {
            id: StackId(id),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller,
                kind,
                source,
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    #[test]
    fn unique_maximum_control_rechecks_ties_and_changed_leader() {
        use crate::game::artifacts::quantity::PlayerMaximumMetric;
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(&catalog, A, 3,
            vec![fixture_card(SOURCE, A, A, Zone::Battlefield)]);
        let source = card_ref(&state, A, Zone::Battlefield, SOURCE);
        let entry = give_control_entry(1, A, StackKind::TriggeredAbility, Some(source), vec![]);
        let metric = PlayerMaximumMetric::Life;
        state.player_mut(A).unwrap().life = 10;
        state.player_mut(B).unwrap().life = 15;
        state.player_mut(C).unwrap().life = 12;
        assert_eq!(layers::unique_player_maximum(&state, &catalog, &metric).unwrap(), Some(B));
        state.player_mut(C).unwrap().life = 15;
        assert!(!give_source_to_unique_maximum(&mut state, &catalog, &entry, &metric).unwrap());
        assert_eq!(state.object(source).unwrap().controller, A);
        state.player_mut(C).unwrap().life = 16;
        assert!(give_source_to_unique_maximum(&mut state, &catalog, &entry, &metric).unwrap());
        assert_eq!(state.object(source).unwrap().controller, C);
        validate_control_journal(&state, &catalog, &state.control_effects).unwrap();
    }

    #[test]
    fn combat_damage_dealer_takes_the_source_as_its_current_controller() {
        use crate::game::events::{CombatDamageSourceFacts, DamageTarget, TriggerContext, TriggerId, TriggerReceiptId};
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(&catalog, A, 3, vec![
            fixture_card(SOURCE, A, A, Zone::Battlefield),
            fixture_card(CREATURE, B, B, Zone::Battlefield),
        ]);
        let subject = card_ref(&state, A, Zone::Battlefield, SOURCE);
        let dealer = card_ref(&state, B, Zone::Battlefield, CREATURE);
        let source = events::damage_source_for_object(&state, &catalog, dealer).unwrap().unwrap();
        let event = events::emit(&mut state, events::EventKind::Damage {
            source, target: DamageTarget::Player(A), attempted: 2, dealt: 2, combat: true,
            assigned_target: None, affected: Some(A), equipment: vec![],
            combat_source: Some(CombatDamageSourceFacts {
                creature: true, goaded: false, trample: false, subtypes: vec![], all_creature_types: false,
            }),
        }).unwrap();
        let mut entry = give_control_entry(1, A, StackKind::TriggeredAbility, Some(subject), vec![]);
        entry.trigger_context = TriggerContext::Damage { event };
        let mut journal = Vec::new();
        let give = |state: &mut State, journal: &mut Vec<ControlEffect>, entry: &StackEntry| {
            apply_give_control(state, journal, entry, ControlTarget::Source,
                &RecipientRef::OccurrenceController, Duration::ZoneObject)
        };
        assert!(give(&mut state, &mut journal, &entry).is_err());
        entry.trigger_occurrence = Some(TriggerReceiptId { id: TriggerId(1), cause: event, discovery: None });
        state.change_control(dealer, C).unwrap();
        assert!(give(&mut state, &mut journal, &entry).unwrap());
        assert_eq!(state.object(subject).unwrap().controller, C);
        validate_control_journal(&state, &catalog, &journal).unwrap();
    }

    #[test]
    fn give_control_donate_transfers_to_opponent_and_releases_on_departure() {
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            A,
            2,
            vec![fixture_card(CREATURE, A, A, Zone::Battlefield)],
        );
        let permanent = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let mut journal = Vec::new();
        let entry = give_control_entry(
            1,
            A,
            StackKind::Spell,
            None,
            vec![Target::Player { seat: B }, Target::Object { object: permanent }],
        );

        assert!(
            apply_give_control(
                &mut state,
                &mut journal,
                &entry,
                ControlTarget::Target { slot: 1 },
                &RecipientRef::AnnouncedTarget { slot: 0 },
                Duration::ZoneObject,
            )
            .unwrap()
        );
        assert_eq!(state.object(permanent).unwrap().controller, B);
        assert_eq!(journal.len(), 2); // origin baseline + active ZoneObject row
        assert!(events::journal(&state).iter().any(|event| matches!(
            event.kind,
            EventKind::ControlChanged { permanent: p, previous, controller, .. }
                if p == permanent && previous == A && controller == B
        )));
        validate_control_journal(&state, &catalog, &journal).unwrap();

        // CR 800.4a: when recipient B departs, permanent returns to owner A.
        let released = eliminate_players_release(&state, &mut journal, &[B]).unwrap();
        assert_eq!(released, vec![(permanent, A)]);
        state.change_control(permanent, A).unwrap();
        assert_eq!(prune_stale_control_effects(&state, &mut journal), 1);
        assert!(journal.is_empty());
    }

    #[test]
    fn give_control_humble_defector_transfers_source_and_preserves_chain() {
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            A,
            3,
            vec![fixture_card(SOURCE, A, A, Zone::Battlefield)],
        );
        let defector = card_ref(&state, A, Zone::Battlefield, SOURCE);
        let mut journal = Vec::new();

        // A activates Humble Defector -> transfers to B.
        let first = give_control_entry(
            1,
            A,
            StackKind::ActivatedAbility,
            Some(defector),
            vec![Target::Player { seat: B }],
        );
        assert!(
            apply_give_control(
                &mut state,
                &mut journal,
                &first,
                ControlTarget::Source,
                &RecipientRef::AnnouncedTarget { slot: 0 },
                Duration::ZoneObject,
            )
            .unwrap()
        );
        assert_eq!(state.object(defector).unwrap().controller, B);

        // B activates Humble Defector -> transfers to C.
        let second = give_control_entry(
            2,
            B,
            StackKind::ActivatedAbility,
            Some(defector),
            vec![Target::Player { seat: C }],
        );
        assert!(
            apply_give_control(
                &mut state,
                &mut journal,
                &second,
                ControlTarget::Source,
                &RecipientRef::AnnouncedTarget { slot: 0 },
                Duration::ZoneObject,
            )
            .unwrap()
        );
        assert_eq!(state.object(defector).unwrap().controller, C);

        // C departs -> returns to surviving intermediate controller B, not owner A.
        let released = eliminate_players_release(&state, &mut journal, &[C]).unwrap();
        assert_eq!(released, vec![(defector, B)]);
        state.change_control(defector, B).unwrap();
        validate_control_journal(&state, &catalog, &journal).unwrap();
    }

    #[test]
    fn give_control_fizzles_when_recipient_eliminated_or_target_left() {
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            A,
            2,
            vec![
                fixture_card(CREATURE, A, A, Zone::Battlefield),
                fixture_card(SOURCE, A, A, Zone::Battlefield),
            ],
        );
        let permanent = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let source = card_ref(&state, A, Zone::Battlefield, SOURCE);
        let mut journal = Vec::new();

        // Recipient B has already left the game (CR 800.4b).
        state.player_mut(B).unwrap().in_game = false;
        let dead_recipient = give_control_entry(
            1,
            A,
            StackKind::Spell,
            None,
            vec![Target::Player { seat: B }, Target::Object { object: permanent }],
        );
        assert!(
            !apply_give_control(
                &mut state,
                &mut journal,
                &dead_recipient,
                ControlTarget::Target { slot: 1 },
                &RecipientRef::AnnouncedTarget { slot: 0 },
                Duration::ZoneObject,
            )
            .unwrap()
        );
        assert_eq!(state.object(permanent).unwrap().controller, A);
        assert!(journal.is_empty());

        // Restore B, move target permanent to graveyard before resolution.
        state.player_mut(B).unwrap().in_game = true;
        state.move_object(permanent, Zone::Graveyard, None).unwrap();
        assert!(
            !apply_give_control(
                &mut state,
                &mut journal,
                &dead_recipient,
                ControlTarget::Target { slot: 1 },
                &RecipientRef::AnnouncedTarget { slot: 0 },
                Duration::ZoneObject,
            )
            .unwrap()
        );
        assert!(journal.is_empty());

        // Source left battlefield before Humble Defector transfer.
        state.move_object(source, Zone::Graveyard, None).unwrap();
        let dead_source = give_control_entry(
            2,
            A,
            StackKind::ActivatedAbility,
            Some(source),
            vec![Target::Player { seat: B }],
        );
        assert!(
            !apply_give_control(
                &mut state,
                &mut journal,
                &dead_source,
                ControlTarget::Source,
                &RecipientRef::AnnouncedTarget { slot: 0 },
                Duration::ZoneObject,
            )
            .unwrap()
        );
        assert!(journal.is_empty());
    }

    #[test]
    fn give_control_starke_uses_target_controller_lki_after_departure() {
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            A,
            2,
            vec![
                fixture_card(SOURCE, A, A, Zone::Battlefield),
                fixture_card(CREATURE, B, B, Zone::Battlefield),
            ],
        );
        let starke = card_ref(&state, A, Zone::Battlefield, SOURCE);
        let victim = card_ref(&state, B, Zone::Battlefield, CREATURE);
        let leave =
            events::ZoneProposal::for_object(&state, victim, Zone::Graveyard, None).unwrap();
        let events::ZoneProgress::Complete(draft) =
            events::prepare_zone_change(&state, &catalog, vec![leave]).unwrap()
        else {
            panic!("unexpected replacement prompt");
        };
        events::commit_zone_change_with_demands(
            &mut state,
            &catalog,
            draft,
            BTreeMap::from([(victim, events::DepartureDemand::default())]),
        )
        .unwrap();

        let mut journal = Vec::new();
        let entry = give_control_entry(
            1,
            A,
            StackKind::ActivatedAbility,
            Some(starke),
            vec![Target::Object { object: victim }],
        );
        assert!(
            apply_give_control(
                &mut state,
                &mut journal,
                &entry,
                ControlTarget::Source,
                &RecipientRef::TargetController { slot: 0 },
                Duration::ZoneObject,
            )
            .unwrap()
        );
        assert_eq!(state.object(starke).unwrap().controller, B);
        validate_control_journal(&state, &catalog, &journal).unwrap();
    }

    fn exchange_entry(
        id: u64,
        controller: SeatId,
        kind: StackKind,
        source: Option<ObjectRef>,
        targets: Vec<Target>,
    ) -> StackEntry {
        StackEntry {
            id: StackId(id),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller,
                kind,
                source,
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    #[test]
    fn exchange_permanent_control_swaps_controllers_emits_events_and_validates() {
        let catalog = v6_catalog(vec![Keyword::Haste]);
        let mut state = state_with(
            &catalog,
            A,
            2,
            vec![
                fixture_card(CREATURE, A, A, Zone::Battlefield),
                fixture_card(SOURCE, B, B, Zone::Battlefield),
            ],
        );
        let left = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let right = card_ref(&state, B, Zone::Battlefield, SOURCE);
        combat::begin_combat(&mut state);
        combat::declare_attackers(
            &catalog,
            &mut state,
            A,
            &[AttackAssignment {
                attacker: left,
                defender: B,
                permanent: None,
            }],
        )
        .unwrap();
        assert_eq!(state.combat().attacks().count(), 1);

        let mut journal = Vec::new();
        let entry = exchange_entry(
            1,
            A,
            StackKind::Spell,
            None,
            vec![
                Target::Object { object: left },
                Target::Object { object: right },
            ],
        );
        assert!(
            apply_exchange_permanent_control(
                &mut state,
                &mut journal,
                &entry,
                ExchangePermanentRef::Target { slot: 0 },
                ExchangePermanentRef::Target { slot: 1 },
            )
            .unwrap()
        );
        assert_eq!(state.object(left).unwrap().controller, B);
        assert_eq!(state.object(right).unwrap().controller, A);
        assert_eq!(state.combat().attacks().count(), 0);
        assert_eq!(journal.len(), 4);
        let active_ts: Vec<u64> = journal
            .iter()
            .filter(|e| !e.is_origin())
            .map(|e| e.timestamp)
            .collect();
        assert_eq!(active_ts.len(), 2);
        assert_eq!(active_ts[0], active_ts[1]);
        assert!(events::journal(&state).iter().any(|event| matches!(
            event.kind,
            EventKind::ControlChanged { permanent, previous, controller, .. }
                if permanent == left && previous == A && controller == B
        )));
        assert!(events::journal(&state).iter().any(|event| matches!(
            event.kind,
            EventKind::ControlChanged { permanent, previous, controller, .. }
                if permanent == right && previous == B && controller == A
        )));
        validate_control_journal(&state, &catalog, &journal).unwrap();

        let released = eliminate_players_release(&state, &mut journal, &[B]).unwrap();
        assert_eq!(released, vec![(left, A)]);
    }

    #[test]
    fn exchange_permanent_control_same_controller_is_noop() {
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            A,
            2,
            vec![
                fixture_card(CREATURE, A, A, Zone::Battlefield),
                fixture_card(SOURCE, A, A, Zone::Battlefield),
            ],
        );
        let left = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let right = card_ref(&state, A, Zone::Battlefield, SOURCE);
        let mut journal = Vec::new();
        let ts_before = state.timestamp();
        let entry = exchange_entry(
            1,
            A,
            StackKind::Spell,
            None,
            vec![
                Target::Object { object: left },
                Target::Object { object: right },
            ],
        );

        assert!(
            !apply_exchange_permanent_control(
                &mut state,
                &mut journal,
                &entry,
                ExchangePermanentRef::Target { slot: 0 },
                ExchangePermanentRef::Target { slot: 1 },
            )
            .unwrap()
        );
        assert_eq!(state.object(left).unwrap().controller, A);
        assert_eq!(state.object(right).unwrap().controller, A);
        assert!(journal.is_empty());
        assert_eq!(state.timestamp(), ts_before);
        assert!(events::journal(&state).is_empty());
    }

    #[test]
    fn exchange_permanent_control_partial_departure_and_phased_out_are_noop() {
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            A,
            2,
            vec![
                fixture_card(CREATURE, A, A, Zone::Battlefield),
                fixture_card(SOURCE, B, B, Zone::Battlefield),
            ],
        );
        let left = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let right = card_ref(&state, B, Zone::Battlefield, SOURCE);
        let mut journal = Vec::new();
        let ts_before = state.timestamp();

        // Same incarnation in both slots is a no-op.
        let same_ref = exchange_entry(
            1,
            A,
            StackKind::Spell,
            None,
            vec![
                Target::Object { object: left },
                Target::Object { object: left },
            ],
        );
        assert!(
            !apply_exchange_permanent_control(
                &mut state,
                &mut journal,
                &same_ref,
                ExchangePermanentRef::Target { slot: 0 },
                ExchangePermanentRef::Target { slot: 1 },
            )
            .unwrap()
        );

        // Phased-out permanent cancels the entire exchange (CR 701.10a).
        state.object_mut(left).unwrap().phased_out = true;
        let entry = exchange_entry(
            2,
            A,
            StackKind::Spell,
            None,
            vec![
                Target::Object { object: left },
                Target::Object { object: right },
            ],
        );
        assert!(
            !apply_exchange_permanent_control(
                &mut state,
                &mut journal,
                &entry,
                ExchangePermanentRef::Target { slot: 0 },
                ExchangePermanentRef::Target { slot: 1 },
            )
            .unwrap()
        );
        state.object_mut(left).unwrap().phased_out = false;

        // Right departing the battlefield cancels the entire exchange (CR 701.10a).
        assert_eq!(state.timestamp(), ts_before);
        state.move_object(right, Zone::Graveyard, None).unwrap();
        let ts_before_depart = state.timestamp();
        assert!(
            !apply_exchange_permanent_control(
                &mut state,
                &mut journal,
                &entry,
                ExchangePermanentRef::Target { slot: 0 },
                ExchangePermanentRef::Target { slot: 1 },
            )
            .unwrap()
        );
        assert_eq!(state.object(left).unwrap().controller, A);
        assert!(journal.is_empty());
        assert_eq!(state.timestamp(), ts_before_depart);
        assert!(events::journal(&state).is_empty());
    }

    #[test]
    fn exchange_permanent_control_source_and_entry_object_refs() {
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            A,
            2,
            vec![
                fixture_card(SOURCE, A, A, Zone::Battlefield),
                fixture_card(CREATURE, B, B, Zone::Battlefield),
            ],
        );
        let source = card_ref(&state, A, Zone::Battlefield, SOURCE);
        let other = card_ref(&state, B, Zone::Battlefield, CREATURE);
        let mut journal = Vec::new();

        // Avarice Totem / Eyes Everywhere / Phyrexian Infiltrator shape.
        let source_entry = exchange_entry(
            1,
            A,
            StackKind::ActivatedAbility,
            Some(source),
            vec![Target::Object { object: other }],
        );
        assert!(
            apply_exchange_permanent_control(
                &mut state,
                &mut journal,
                &source_entry,
                ExchangePermanentRef::Source,
                ExchangePermanentRef::Target { slot: 0 },
            )
            .unwrap()
        );
        assert_eq!(state.object(source).unwrap().controller, B);
        assert_eq!(state.object(other).unwrap().controller, A);

        // Confusion in the Ranks shape: `$event.entry_object` swaps back with `$target.0`.
        let mut trigger_entry = exchange_entry(
            2,
            A,
            StackKind::TriggeredAbility,
            Some(source),
            vec![Target::Object { object: other }],
        );
        trigger_entry.trigger_context =
            crate::game::events::occurrences::TriggerContext::Entry { permanent: source };
        assert!(
            apply_exchange_permanent_control(
                &mut state,
                &mut journal,
                &trigger_entry,
                ExchangePermanentRef::EntryObject,
                ExchangePermanentRef::Target { slot: 0 },
            )
            .unwrap()
        );
        assert_eq!(state.object(source).unwrap().controller, A);
        assert_eq!(state.object(other).unwrap().controller, B);
        validate_control_journal(&state, &catalog, &journal).unwrap();
    }

    #[test]
    fn exchange_permanent_control_outlasts_earlier_eot_steal() {
        let catalog = v6_catalog(vec![]);
        let mut state = state_with(
            &catalog,
            A,
            2,
            vec![
                fixture_card(CREATURE, A, A, Zone::Battlefield),
                fixture_card(SOURCE, B, B, Zone::Battlefield),
            ],
        );
        let left = card_ref(&state, A, Zone::Battlefield, CREATURE);
        let right = card_ref(&state, B, Zone::Battlefield, SOURCE);
        let mut journal = Vec::new();

        // B steals left until EOT.
        let steal = stack_entry(1, B, StackKind::Spell, None, left);
        assert!(
            apply_gain_control(
                &mut state,
                &mut journal,
                &steal,
                0,
                Duration::UntilEndOfTurn,
                false,
                None,
            )
            .unwrap()
        );
        assert_eq!(state.object(left).unwrap().controller, B);

        // Give A control of right first so left (B) and right (A) have different controllers.
        let steal_right = stack_entry(2, A, StackKind::Spell, None, right);
        assert!(
            apply_gain_control(
                &mut state,
                &mut journal,
                &steal_right,
                0,
                Duration::ZoneObject,
                false,
                None,
            )
            .unwrap()
        );
        let swap = exchange_entry(
            3,
            A,
            StackKind::Spell,
            None,
            vec![
                Target::Object { object: left },
                Target::Object { object: right },
            ],
        );
        assert!(
            apply_exchange_permanent_control(
                &mut state,
                &mut journal,
                &swap,
                ExchangePermanentRef::Target { slot: 0 },
                ExchangePermanentRef::Target { slot: 1 },
            )
            .unwrap()
        );
        assert_eq!(state.object(left).unwrap().controller, A);
        assert_eq!(state.object(right).unwrap().controller, B);

        // Expiring B's earlier EOT steal on left leaves the newer exchange intact (CR 613.7).
        assert!(!expire_end_of_turn_control(&mut state, &mut journal).unwrap());
        assert_eq!(state.object(left).unwrap().controller, A);
        assert_eq!(state.object(right).unwrap().controller, B);
        validate_control_journal(&state, &catalog, &journal).unwrap();
    }
}
