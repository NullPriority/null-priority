//! One-use Game Record v3 admission and canonical priority handoff.
//!
//! A verified ordinary priority window may accept a non-closing pass, an
//! admitted basic mana activation, or a paid player-targeted spell. The
//! restored Game authorizes and applies each move before v3 projection.

#[allow(unused_imports)] use _np_rules_native::game::state::{CardExt, CardLegacyExt, StateExt, StateManaExt, GameConfigExt, StateGoadExt, StateLinksExt, StatePureExt, StateGoadPureExt, StateLinksPureExt, StateManaPureExt };
mod activate;
pub mod admission;
mod cast;
pub(crate) use null_priority_record_codec::native_record::dialect;
mod fork;
pub use fork::{LegacyScryForkRequest, NativeScryFork, NativeScryForkReceipt, fork_verified_scry};
pub mod opening;
mod provenance;
mod resolve;
pub(crate) mod stack;
mod terminal;

use std::collections::BTreeMap;
use std::fmt::Write as _;
use std::io::{self, BufRead};
use std::sync::Arc;

use _np_rules_native::{
    game::{
        Game,
        artifacts::{
            AbilityKind, ActivationResult, CardType, Catalog, ManaColor, ManaCost, ManaOutput,
            TargetRequirement,
        },
        rules_profile::{MarkerPresence, RulesProfile, StateMarker, VerifiedStockRuleModes},
        state::{
            ControlHistoryMode, CounterTimestampSemantics, LibraryKnowledgeMode, ObjectKind,
            ObjectRef, PermanentEntryIdentityMode, SeatId, Snapshot, State, StateRuleModes,
            StockImportOrigin, Zone, legacy::LegacyPriorityCandidate,
        },
        wire::{
            Action, ChoiceInput, ChoiceValue, Command, Decision, DecisionId, DecisionKind, Offer,
            Selection, Target, Transition, Viewer,
        },
    },
    priority::yield_policy::WindowTime,
};
use serde::Serialize;
use serde_json::{
    Value, json,
    value::{RawValue, to_raw_value},
};

use crate::{
    EncodedCheckpoint, GameRecordDirectory, JournalUpdate, PriorityControl, PriorityDecisions,
    PriorityFrame, RecordUpdate, VerifiedCheckpoint, WindowOutcome,
    checkpoint_io::sha256_hex,
    fingerprint::write_value,
    native_record_state::{decode, malformed, optional_member, raw_member, unsupported},
    plan_priority_window,
};

#[derive(Debug, Serialize)]
pub struct NativeRecordHandoff {
    pub revision: u64,
    pub next_priority: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub winner: Option<String>,
    pub before_hash: String,
    pub after_hash: String,
}

/// Advance a private ordinary Game Record by one v3-compatible priority
/// handoff. The caller supplies its trusted seat identity and exact observed
/// revision. A failed command, unsupported scope or changed durable base
/// returns before the record can be committed.
pub fn submit_priority_pass(
    directory: &mut GameRecordDirectory,
    catalog: Arc<Catalog>,
    actor: &str,
    expected_revision: u64,
) -> io::Result<NativeRecordHandoff> {
    submit_ordinary(
        directory,
        catalog,
        actor,
        expected_revision,
        NativeRecordAction::Pass,
    )
}

#[derive(Clone, Copy, Debug)]
pub enum NativeRecordAction<'a> {
    Pass,
    CastPlayer { source: &'a str, target: &'a str },
    ActivateMana { source: &'a str },
    Concede,
}

/// Authorize through the restored Game. The verified v3 record is only an
/// ingest and canonical wire carrier for the completed native transition.
pub fn submit_ordinary(
    directory: &mut GameRecordDirectory,
    catalog: Arc<Catalog>,
    actor: &str,
    expected_revision: u64,
    action: NativeRecordAction<'_>,
) -> io::Result<NativeRecordHandoff> {
    let _writer = directory.acquire_native_writer()?;
    let (record, game) = admit_record(directory, &catalog, actor, expected_revision)?;
    let issued =
        bind_ordinary_command(&game, &catalog, record.priority, expected_revision, action)?;
    let committed = apply_ordinary(game, &catalog, issued)?;
    write_ordinary(directory, &catalog, actor, record, committed)
}

struct VerifiedOrdinaryRecord {
    verified: VerifiedCheckpoint,
    manifest: Value,
    dialect: dialect::LegacyDialect,
    config: Value,
    priority: SeatId,
}

fn admit_record(
    directory: &GameRecordDirectory,
    catalog: &Arc<Catalog>,
    actor: &str,
    expected_revision: u64,
) -> io::Result<(VerifiedOrdinaryRecord, Game)> {
    let (record, candidate) =
        bind_verified_priority_record(directory, catalog, actor, expected_revision, false)?;
    let snapshot = _np_rules_native::game::state::legacy::LegacyPriorityCandidateExt::into_native_snapshot(candidate, catalog)
        .map_err(io::Error::other)?;
    let game = Game::restore(Arc::clone(catalog), snapshot).map_err(io::Error::other)?;
    Ok((record, game))
}

/// Open an actual verified historical ordinary priority record with its checked
/// stock State modes. The actor must already be the authenticated pilot.
pub fn open_verified_stock_priority(
    directory: &GameRecordDirectory,
    catalog: Arc<Catalog>,
    actor: &str,
    expected_revision: u64,
) -> io::Result<Game> {
    let (record, candidate) =
        bind_verified_priority_record(directory, &catalog, actor, expected_revision, true)?;
    let modes = ordinary_stock_modes(&record, &catalog)?;
    let origin = StockImportOrigin::new(
        record.verified.state_hash().to_owned(),
        record.verified.revision(),
    )
    .map_err(io::Error::other)?;
    Game::from_verified_stock_priority(catalog, candidate, origin, modes).map_err(io::Error::other)
}

/// Restore a native snapshot from the same verified historical origin.
/// The trusted caller rebinds the original Stock record before restoring.
pub fn restore_verified_stock_priority_snapshot(
    directory: &GameRecordDirectory,
    catalog: Arc<Catalog>,
    actor: &str,
    origin_revision: u64,
    snapshot: Snapshot,
) -> io::Result<Game> {
    let anchor =
        open_verified_stock_priority(directory, Arc::clone(&catalog), actor, origin_revision)?;
    Game::restore_with_verified_stock_anchor(catalog, snapshot, &anchor).map_err(io::Error::other)
}

/// Summary metadata returned by [`admit_verified_full_record`].
#[derive(Debug, Clone, Eq, PartialEq, Serialize)]
pub struct FullRecordAdmissionSummary {
    pub revision: u64,
    pub state_hash: String,
    pub turn_order: Vec<String>,
    pub player_count: usize,
    pub attachment_link_count: usize,
    pub active_continuous_effect_count: usize,
    pub yield_policy_count: usize,
}

/// Read a verified Game Record directory, check manifest/checkpoint hash and
/// expected revision, and run the full 23-module Cohort 1 + Cohort 2 admission
/// pipeline (`admission::admit_full_record_snapshot`).
///
/// Kept as an explicit validated entry helper alongside [`submit_ordinary`],
/// [`submit_priority_pass`], and [`open_verified_stock_priority`] so callers
/// can opt into full fail-closed admission with zero changes to existing
/// ordinary-priority or stock-priority paths.
pub fn admit_verified_full_record(
    directory: &GameRecordDirectory,
    expected_revision: u64,
) -> io::Result<FullRecordAdmissionSummary> {
    let (verified, _manifest, admitted) =
        admit_full_record_from_directory(directory, expected_revision)?;
    Ok(FullRecordAdmissionSummary {
        revision: verified.revision(),
        state_hash: verified.state_hash().to_owned(),
        turn_order: admitted.turns.turn_order,
        player_count: admitted.players.players.len(),
        attachment_link_count: admitted.battlefield.attachment_links.len(),
        active_continuous_effect_count: admitted.battlefield.active_continuous_effect_count,
        yield_policy_count: admitted.yield_policies.len(),
    })
}

/// Run `admission::admit_full_record_snapshot` over a verified checkpoint and
/// its optional `manifest.format` provenance object.
pub(crate) fn admit_full_record(
    verified: &VerifiedCheckpoint,
    manifest: &Value,
) -> io::Result<admission::FullRecordAdmission> {
    let manifest_format = manifest_format_map(manifest)?;
    admission::admit_full_record_snapshot(verified, manifest_format.as_ref())
}

/// Read a verified Game Record directory, verify manifest/checkpoint binding
/// and expected revision, and return the full admitted Cohort 1 + Cohort 2
/// snapshot.
pub(crate) fn admit_full_record_from_directory(
    directory: &GameRecordDirectory,
    expected_revision: u64,
) -> io::Result<(VerifiedCheckpoint, Value, admission::FullRecordAdmission)> {
    let verified = directory.read_verified_checkpoint()?;
    let manifest = directory.read_manifest()?;
    verify_manifest_and_revision(&verified, &manifest, expected_revision)?;
    let admitted = admit_full_record(&verified, &manifest)?;
    Ok((verified, manifest, admitted))
}

fn manifest_format_map(
    manifest: &Value,
) -> io::Result<Option<BTreeMap<String, Box<RawValue>>>> {
    let Some(format) = manifest.get("format") else {
        return Ok(None);
    };
    let raw = to_raw_value(format).map_err(io::Error::other)?;
    Ok(Some(admission::read_unique_raw_map(
        &raw,
        "manifest.format",
    )?))
}

pub(super) fn verify_manifest_and_revision(
    verified: &VerifiedCheckpoint,
    manifest: &Value,
    expected_revision: u64,
) -> io::Result<()> {
    if manifest.get("final_state_hash").and_then(Value::as_str) != Some(verified.state_hash()) {
        return Err(malformed("manifest/checkpoint binding"));
    }
    if verified.revision() != expected_revision {
        return Err(malformed("stale checkpoint revision"));
    }
    Ok(())
}

pub(super) fn verify_manifest_hash_and_game_id(
    manifest: &Value,
    expected_game_id: &str,
    expected_final_hash: &str,
    context: &str,
) -> io::Result<()> {
    if manifest.get("game_id").and_then(Value::as_str) != Some(expected_game_id)
        || manifest.get("final_state_hash").and_then(Value::as_str) != Some(expected_final_hash)
    {
        return Err(malformed(context));
    }
    Ok(())
}

pub(super) fn require_live_seat_label<'a>(
    state: &'a State,
    seat: SeatId,
    context: &str,
) -> io::Result<&'a str> {
    let player = state.player(seat).map_err(io::Error::other)?;
    if !player.in_game {
        return Err(malformed(context));
    }
    Ok(player.label.as_str())
}

pub(super) fn require_not_eliminated_label(
    verified: &VerifiedCheckpoint,
    seat_label: &str,
    context: &str,
) -> io::Result<()> {
    if optional_member::<Vec<String>>(verified, "eliminated_players")?
        .is_some_and(|players| players.iter().any(|seat| seat == seat_label))
    {
        return Err(malformed(context));
    }
    Ok(())
}

pub(super) fn verify_card_custody(
    state: &State,
    object: ObjectRef,
    expected_owner: Option<SeatId>,
    expected_controller: Option<SeatId>,
    expected_zone: Option<Zone>,
    context: &str,
) -> io::Result<()> {
    let card = state.object(object).map_err(io::Error::other)?;
    if expected_owner.is_some_and(|owner| card.owner != owner)
        || expected_controller.is_some_and(|controller| card.controller != controller)
        || expected_zone.is_some_and(|zone| card.zone != zone)
    {
        return Err(malformed(context));
    }
    Ok(())
}

pub(super) fn verify_face_down_boundary(
    state: &State,
    object: ObjectRef,
    context: &str,
) -> io::Result<()> {
    let card = state.object(object).map_err(io::Error::other)?;
    if card.face_down {
        let form = state.face_down_form(object);
        let has_turn_face_up_cost = state.turn_face_up_cost(object).is_some();
        return Err(unsupported(&format!(
            "{context} (face-down {form:?}, turn_face_up_cost={has_turn_face_up_cost})"
        )));
    }
    Ok(())
}

/// Fail-closed check ensuring an object carries no non-ordinary state
/// (non-card `ObjectKind`, face-down status/metadata, phasing, continuity,
/// `battle_protector`, `world_supertype_timestamp`, goad designations,
/// permanent statuses, entry designations including
/// `chosen_creature_type`/`chosen_player`/`chosen_opponent`, or Saga `lore`
/// counters) before the ordinary v3 codec reads or writes it.
pub(super) fn verify_ordinary_card_invariants(
    state: &State,
    object: ObjectRef,
    context: &str,
) -> io::Result<()> {
    let card = state.object(object).map_err(io::Error::other)?;
    if card.kind != ObjectKind::Card {
        return Err(unsupported(&format!(
            "{context} (object_kind={:?})",
            card.kind
        )));
    }
    verify_face_down_boundary(state, object, context)?;
    if card.phased_out || card.phasing_record.is_some() {
        return Err(unsupported(&format!("{context} (phasing state)")));
    }
    if card.source_continuity.is_some() {
        return Err(unsupported(&format!("{context} (source_continuity)")));
    }
    if card.battle_protector.is_some() {
        return Err(unsupported(&format!("{context} (battle_protector)")));
    }
    if card.world_supertype_timestamp().is_some() {
        return Err(unsupported(&format!(
            "{context} (world_supertype_timestamp)"
        )));
    }
    if !card.goad_designations().is_empty() {
        return Err(unsupported(&format!("{context} (goad_designations)")));
    }
    if !card.permanent_statuses().is_empty() {
        return Err(unsupported(&format!("{context} (permanent_statuses)")));
    }
    if state.chosen_color(object).is_some() {
        return Err(unsupported(&format!("{context} (chosen_color)")));
    }
    if state.chosen_creature_type(object).is_some() {
        return Err(unsupported(&format!("{context} (chosen_creature_type)")));
    }
    if state.chosen_player(object).is_some() {
        return Err(unsupported(&format!("{context} (chosen_player)")));
    }
    if state.chosen_opponent(object).is_some() {
        return Err(unsupported(&format!("{context} (chosen_opponent)")));
    }
    if state.chosen_siege_mode(object).is_some() {
        return Err(unsupported(&format!("{context} (chosen_siege_mode)")));
    }
    if card.counters.get("lore").copied().unwrap_or(0) > 0 {
        return Err(unsupported(&format!("{context} (Saga lore counters)")));
    }
    Ok(())
}

pub(super) fn verify_card_row_occurrence(
    row: &Value,
    expected_zone: &str,
    expected_incarnation: u32,
    expected_ref: Option<&str>,
    context: &str,
) -> io::Result<()> {
    if row["zone"].as_str() != Some(expected_zone)
        || row["zone_change_counter"].as_u64() != Some(u64::from(expected_incarnation))
        || expected_ref.is_some_and(|public_ref| row["ref"].as_str() != Some(public_ref))
    {
        return Err(malformed(context));
    }
    Ok(())
}

pub(super) fn verify_no_hidden_card_leakage(
    row: &Value,
    owner_label: &str,
    context: &str,
) -> io::Result<()> {
    for field in ["known_to", "revealed_to"] {
        let Some(value) = row.get(field) else {
            continue;
        };
        let Some(viewers) = value.as_array() else {
            return Err(malformed(context));
        };
        if viewers.iter().any(|viewer| viewer.as_str() != Some(owner_label)) {
            return Err(malformed(&format!("{context}.{field} leaked hidden object")));
        }
    }
    Ok(())
}

pub(super) fn read_player_row<'a>(
    players: &'a serde_json::Map<String, Value>,
    label: &str,
    context: &str,
) -> io::Result<&'a Value> {
    players.get(label).ok_or_else(|| malformed(context))
}

pub(super) fn read_player_row_mut<'a>(
    players: &'a mut serde_json::Map<String, Value>,
    label: &str,
    context: &str,
) -> io::Result<&'a mut Value> {
    players.get_mut(label).ok_or_else(|| malformed(context))
}

pub(super) fn bump_stat_counter(
    container: &mut serde_json::Map<String, Value>,
    key: &str,
    delta: u64,
    overflow_msg: &str,
) -> io::Result<u64> {
    let before = match container.get(key) {
        None | Some(Value::Null) => 0,
        Some(value) => value.as_u64().ok_or_else(|| malformed(key))?,
    };
    let next = crate::native_record_state::bump_u64(before, delta, overflow_msg)?;
    container.insert(key.to_owned(), json!(next));
    Ok(next)
}

fn bind_verified_priority_record(
    directory: &GameRecordDirectory,
    catalog: &Catalog,
    actor: &str,
    expected_revision: u64,
    verified_control_history: bool,
) -> io::Result<(VerifiedOrdinaryRecord, LegacyPriorityCandidate)> {
    let verified = directory.read_verified_checkpoint()?;
    let manifest = directory.read_manifest()?;
    verify_manifest_and_revision(&verified, &manifest, expected_revision)?;
    let (candidate, dialect, config) = if verified_control_history {
        crate::native_record_state::decode_verified_control_history(&verified, catalog)?
    } else {
        decode(&verified, catalog)?
    };
    let priority = candidate.authority.actor;
    let Some(pilot) = candidate.players.get(usize::from(priority.0)) else {
        return Err(io::Error::new(
            io::ErrorKind::PermissionDenied,
            "priority belongs to another authenticated pilot",
        ));
    };
    if pilot.label != actor {
        return Err(io::Error::new(
            io::ErrorKind::PermissionDenied,
            "priority belongs to another authenticated pilot",
        ));
    }
    if !pilot.in_game {
        return Err(io::Error::new(
            io::ErrorKind::PermissionDenied,
            "priority belongs to an eliminated pilot",
        ));
    }
    if config.get("trace_level").and_then(Value::as_str) != Some("standard") {
        return Err(unsupported("trace_level"));
    }
    Ok((
        VerifiedOrdinaryRecord {
            verified,
            manifest,
            dialect,
            config,
            priority,
        },
        candidate,
    ))
}

fn ordinary_stock_modes(
    record: &VerifiedOrdinaryRecord,
    catalog: &Catalog,
) -> io::Result<VerifiedStockRuleModes> {
    let format = record
        .manifest
        .get("format")
        .and_then(Value::as_object)
        .ok_or_else(|| malformed("manifest.format"))?;
    record.dialect.verify_manifest_format_markers(
        format,
        &[
            StateMarker::ControlHistoryVersion,
            StateMarker::LibrarySelectionKnowledgeVersion,
            StateMarker::PermanentEntryIdentityVersion,
            StateMarker::KeywordCounterTimestampVersion,
            StateMarker::RegisteredIdentityVersion,
        ],
        &[StateMarker::RegisteredIdentityVersion],
    )?;
    let control_history = match record
        .dialect
        .state_marker(StateMarker::ControlHistoryVersion)
    {
        MarkerPresence::Absent | MarkerPresence::Null => ControlHistoryMode::LegacyUnstamped,
        MarkerPresence::Version(1) => ControlHistoryMode::AcquisitionTimestamps,
        MarkerPresence::Version(2) => ControlHistoryMode::Continuity,
        _ => return Err(unsupported("state.control_history_version")),
    };
    let library_knowledge = match record
        .dialect
        .state_marker(StateMarker::LibrarySelectionKnowledgeVersion)
    {
        MarkerPresence::Absent | MarkerPresence::Null => LibraryKnowledgeMode::Legacy,
        MarkerPresence::Version(1) => LibraryKnowledgeMode::ScopedRemainder,
        _ => return Err(unsupported("state.library_selection_knowledge_version")),
    };
    let permanent_entry_identity = match record
        .dialect
        .state_marker(StateMarker::PermanentEntryIdentityVersion)
    {
        MarkerPresence::Version(1) => PermanentEntryIdentityMode::ExactArrival,
        _ => {
            return Err(unsupported(
                "state.permanent_entry_identity_version ordinary priority profile",
            ));
        }
    };
    let counter_timestamps = match record
        .dialect
        .state_marker(StateMarker::KeywordCounterTimestampVersion)
    {
        MarkerPresence::Absent | MarkerPresence::Null => CounterTimestampSemantics::Unstamped,
        MarkerPresence::Version(1) => CounterTimestampSemantics::KeywordOnly,
        MarkerPresence::Version(2) => CounterTimestampSemantics::AllCounters,
        _ => return Err(unsupported("state.keyword_counter_timestamp_version")),
    };
    // The other established domains retain the behavior of this already
    // checked ordinary-priority envelope. This gate grants no other old
    // continuation family and keeps the catalog's reviewed programs.
    let ordinary = RulesProfile::for_catalog_schema(catalog.schema_version());
    Ok(VerifiedStockRuleModes {
        state_modes: StateRuleModes {
            control_history,
            library_knowledge,
            permanent_entry_identity,
            counter_timestamps,
        },
        combat_modes: *ordinary.combat_modes(),
        scheduler_modes: *ordinary.scheduler_modes(),
        action_modes: *ordinary.action_modes(),
        layers_modes: *ordinary.layers_modes(),
        token_modes: *ordinary.token_modes(),
    })
}

struct IssuedOrdinaryCommand {
    command: Command,
    offer: Offer,
    offered_wire: Value,
}

fn bind_ordinary_command(
    game: &Game,
    catalog: &Catalog,
    priority: SeatId,
    expected_revision: u64,
    action: NativeRecordAction<'_>,
) -> io::Result<IssuedOrdinaryCommand> {
    let predecessor = game.trusted_state();
    let decision = game
        .observe(Viewer::Seat(priority))
        .map_err(io::Error::other)?
        .decision
        .ok_or_else(|| malformed("missing native priority decision"))?;
    if let Some(lot) = predecessor
        .mana_source_lots(priority)
        .map_err(io::Error::other)?
        .last()
        .filter(|lot| lot.reversible.is_some())
    {
        if !decision.offers.iter().any(
            |offer| matches!(offer.action, Action::UndoMana { source } if source == lot.source),
        ) {
            return Err(unsupported(
                "verified historical reversible mana did not restore native undo authority",
            ));
        }
    }
    let mut selection = Selection::default();
    let offer = match action {
        NativeRecordAction::Pass => decision
            .offers
            .iter()
            .find(|offer| matches!(offer.action, Action::Pass)),
        NativeRecordAction::Concede => {
            let recognized = decision
                .offers
                .iter()
                .find(|offer| offer.action == Action::Concede);
            if let Some(offer) = recognized {
                let [slot] = offer.choices.as_slice() else {
                    return Err(unsupported(
                        "native concession has an unconverted confirmation form",
                    ));
                };
                let value = ChoiceValue::Option {
                    id: "confirm".into(),
                };
                if slot.id != "concede" || !slot.accepts(&value) {
                    return Err(unsupported(
                        "native concession has no current confirmation option",
                    ));
                }
                selection.choices.push(ChoiceInput {
                    slot: slot.id.clone(),
                    values: vec![value],
                });
            }
            recognized
        }

        NativeRecordAction::CastPlayer { source, target } => {
            let target = predecessor
                .players()
                .iter()
                .find(|player| player.label == target)
                .ok_or_else(|| malformed("legacy cast target is outside the active roster"))?;
            if !target.in_game {
                return Err(malformed("legacy cast target has been eliminated"));
            }
            let offer = decision.offers.iter().find(|offer| match offer.action {
                Action::Cast { source: object, .. } => {
                    legacy_ref(predecessor, object).ok() == Some(source)
                }
                _ => false,
            });
            if let Some(offer) = offer {
                if let Action::Cast { source: object, .. } = offer.action {
                    verify_ordinary_card_invariants(predecessor, object, "ordinary cast source")?;
                }
                let slot = offer
                    .choices
                    .iter()
                    .find(|choice| choice.id == "target_0")
                    .ok_or_else(|| {
                        unsupported("legacy cast shape requires one native target slot")
                    })?;
                selection.choices.push(ChoiceInput {
                    slot: slot.id.clone(),
                    values: vec![cast::chosen_target(slot, target.id)?],
                });
            }
            offer
        }
        NativeRecordAction::ActivateMana { source } => {
            let offer = decision.offers.iter().find(|offer| match offer.action {
                Action::Activate { source: object, .. } => {
                    legacy_ref(predecessor, object).ok() == Some(source) && offer.choices.is_empty()
                }
                _ => false,
            });
            if let Some(offer) = offer
                && let Action::Activate { source: object, .. } = offer.action
            {
                verify_ordinary_card_invariants(predecessor, object, "ordinary mana source")?;
            }
            offer
        }
    }
    .ok_or_else(|| malformed("historical request is not a current native offer"))?;
    let (old_offers, _) =
        project_offers(&decision, std::slice::from_ref(offer), predecessor, catalog)?;
    let offered_wire = old_offers["actions"]
        .as_array()
        .and_then(|offers| offers.first())
        .ok_or_else(|| unsupported("the native offer has no canonical v3 projection"))?
        .clone();
    Ok(IssuedOrdinaryCommand {
        command: Command {
            pilot: priority,
            expected_revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection,
        },
        offer: offer.clone(),
        offered_wire,
    })
}

struct CommittedOrdinaryWindow {
    previous_decision: DecisionId,
    offer: Offer,
    offered_wire: Value,
    transition: Transition,
    pass: Option<resolve::PassOutcome>,
    next_decision: Option<Decision>,
    clock: WindowTime,
    after: Snapshot,
}

fn apply_ordinary(
    mut game: Game,
    catalog: &Catalog,
    issued: IssuedOrdinaryCommand,
) -> io::Result<CommittedOrdinaryWindow> {
    let IssuedOrdinaryCommand {
        command,
        offer,
        offered_wire,
    } = issued;
    let pass_anchor = if matches!(offer.action, Action::Pass) {
        Some(resolve::PassAnchor::capture(game.trusted_state(), catalog)?)
    } else {
        None
    };
    let transition = game.submit(&command).map_err(io::Error::other)?;
    let pass = pass_anchor
        .map(|anchor| anchor.classify(command.pilot, game.trusted_state(), &transition))
        .transpose()?;
    let next_decision = if let Some(next) = game.decision_owner() {
        let decision = game
            .observe(Viewer::Seat(next))
            .map_err(io::Error::other)?
            .decision
            .ok_or_else(|| malformed("missing successor decision"))?;
        if decision.kind != DecisionKind::Priority
            || decision.actor != next
            || decision.revision != transition.revision
        {
            return Err(unsupported(
                "native successor awaits an unconverted decision kind",
            ));
        }
        Some(decision)
    } else if game.is_over() {
        None
    } else {
        return Err(malformed(
            "native transition lost its authorized decision or result",
        ));
    };
    let clock = game.priority_clock();
    let after = game.into_snapshot();

    Ok(CommittedOrdinaryWindow {
        previous_decision: command.decision_id,
        offer,
        offered_wire,
        transition,
        pass,
        next_decision,
        clock,
        after,
    })
}

enum CommittedWireAction {
    Pass,
    Resolved(resolve::ResolutionProjection),
    EnteredCombat(resolve::CombatProjection),
    Cast(cast::CommittedCast),
    Mana(activate::CommittedMana),
}

fn write_ordinary(
    directory: &mut GameRecordDirectory,
    catalog: &Catalog,
    actor: &str,
    record: VerifiedOrdinaryRecord,
    committed: CommittedOrdinaryWindow,
) -> io::Result<NativeRecordHandoff> {
    let VerifiedOrdinaryRecord {
        ref verified,
        manifest,
        ref dialect,
        ref config,
        priority,
    } = record;
    let CommittedOrdinaryWindow {
        previous_decision,
        offer,
        offered_wire,
        transition,
        pass,
        next_decision,
        clock,
        after,
    } = committed;
    let state = after.state();
    let Some(next_decision) = next_decision else {
        if offer.action != Action::Concede {
            return Err(unsupported(
                "legacy renderer does not yet support this terminal cause",
            ));
        }
        let projection =
            terminal::encode_concession(verified, state, priority, &transition, offered_wire)?;
        let (before_hash, after_hash) = publish_record(
            directory,
            verified,
            manifest,
            projection.checkpoint,
            WireCommand {
                action: "concede",
                template: "concede".into(),
                actor: actor.into(),
                payload: projection.payload,
                selected: Vec::new(),
                targets: Vec::new(),
                revision: transition.revision,
                decision: previous_decision,
                shuffle_counts: projection.shuffle_counts,
                program_use: None,
            },
            projection.trace,
            None,
        )?;
        return Ok(NativeRecordHandoff {
            revision: transition.revision,
            next_priority: String::new(),
            winner: Some(projection.winner),
            before_hash,
            after_hash,
        });
    };
    let next = next_decision.actor;
    let next_player = state.player(next).map_err(io::Error::other)?;
    let states: Value = raw_member(verified, "players")?;
    let mut states = states
        .as_object()
        .cloned()
        .ok_or_else(|| malformed("players"))?;
    let previous_opportunities =
        optional_member::<u64>(verified, "opportunity_sequence")?.unwrap_or_default();
    let event_width = match &pass {
        Some(resolve::PassOutcome::Resolved(_)) => 4,
        Some(resolve::PassOutcome::EnteredCombat) => 3,
        _ => 2,
    };
    let event_sequence = raw_member::<u64>(verified, "event_sequence")?
        .checked_add(event_width)
        .ok_or_else(|| malformed("legacy event id exhausted"))?;
    let old_stack: Vec<Value> = raw_member(verified, "stack")?;
    let effect = match &offer.action {
        Action::Pass => {
            match pass.ok_or_else(|| malformed("committed pass has no typed outcome"))? {
                resolve::PassOutcome::Handoff => CommittedWireAction::Pass,
                resolve::PassOutcome::Resolved(actual) => {
                    CommittedWireAction::Resolved(resolve::encode_resolution(
                        verified,
                        state,
                        catalog,
                        &actual,
                        &old_stack,
                        &mut states,
                        transition.revision,
                        event_sequence,
                    )?)
                }
                resolve::PassOutcome::EnteredCombat => CommittedWireAction::EnteredCombat(
                    resolve::encode_combat_entry(verified, state)?,
                ),
            }
        }
        Action::Cast { .. } => CommittedWireAction::Cast(
            cast::CastBoundary {
                verified,
                catalog,
                state,
                transition: &transition,
                acting_seat: priority,
                offer: &offer,
                offered_wire: &offered_wire,
                dialect,
                event_sequence,
                prior_stack: &old_stack,
            }
            .encode(&mut states)?,
        ),
        Action::Activate { source, .. } => {
            if !next_decision.offers.iter().any(
                |offer| matches!(offer.action, Action::UndoMana { source: issued } if issued == *source),
            ) {
                return Err(unsupported(
                    "legacy mana activation requires an actually issued native UndoMana option",
                ));
            }
            CommittedWireAction::Mana(
                activate::ManaBoundary {
                    verified,
                    catalog,
                    state,
                    transition: &transition,
                    acting_seat: priority,
                    offer: &offer,
                    offered_wire: &offered_wire,
                    event_sequence,
                }
                .encode(&mut states)?,
            )
        }
        _ => return Err(unsupported("no v3 codec for the committed native action")),
    };
    let projected_stack = match &effect {
        CommittedWireAction::Cast(cast) => cast.stack.as_slice(),
        CommittedWireAction::Resolved(resolve) => resolve.stack.as_slice(),
        _ => old_stack.as_slice(),
    };
    let next_state = states
        .get_mut(&next_player.label)
        .ok_or_else(|| malformed("next player state"))?;
    let config = config.as_object().ok_or_else(|| malformed("config"))?;
    let mut refs: serde_json::Map<String, Value> = raw_member(verified, "ref_counters")?;
    let revision = transition.revision;
    let next_name = &next_player.label;
    let actor_name = state
        .player(priority)
        .map_err(io::Error::other)?
        .label
        .clone();
    if let CommittedWireAction::Cast(change) = &effect {
        refs.insert("S".into(), json!(change.new_stack_counter));
    }
    if matches!(
        effect,
        CommittedWireAction::Cast(_) | CommittedWireAction::Resolved(_)
    ) {
        let count = refs
            .get("yield_change:stack")
            .and_then(Value::as_u64)
            .unwrap_or_default();
        refs.insert(
            "yield_change:stack".into(),
            json!(
                count
                    .checked_add(1)
                    .ok_or_else(|| malformed("legacy stack epoch exhausted"))?
            ),
        );
    }
    let (phase, step) = if let CommittedWireAction::EnteredCombat(combat) = &effect {
        refs.insert("CD".into(), json!(combat.sequence));
        ("combat".to_owned(), "beginning_combat".to_owned())
    } else {
        (
            raw_member::<String>(verified, "phase")?,
            raw_member::<String>(verified, "step")?,
        )
    };
    let epoch = |key: &str| refs.get(key).and_then(Value::as_u64).unwrap_or_default();
    let mut frame: PriorityFrame = serde_json::from_value(json!({
        "seat": next_name, "revision": revision, "event_sequence": event_sequence,
        "opportunity_sequence": previous_opportunities, "turn_sequence": state.turn_sequence(),
        "step_occurrence": clock.turn.step_occurrence,
        "priority_epoch": clock.priority_epoch,
        "active_player": raw_member::<String>(verified,"active_player")?,
        "phase": phase,
        "step": step,
        "held": false, "auto_pass_empty": false,
        "manual_main": config.get("manual_active_main_phase").and_then(Value::as_bool).unwrap_or_default(),
        "special_actions": config.get("priority_special_actions_version").and_then(Value::as_u64)==Some(1),
        "shared_rooms": optional_member::<u64>(verified,"split_permanent_face_values_version")?==Some(2),
        "land_plays_remaining": next_player.land_plays_remaining,
        "epochs": {"stack": epoch("yield_change:stack"), "draw": epoch(&format!("yield_change:draw:{next_name}")),
            "action": epoch(&format!("yield_change:action:{next_name}")), "public":epoch("yield_change:public")},
        "stack": projected_stack,
        "yield_policy": next_state["yield_policy"],
        "optimization": next_state["stats"].get("decision_optimization").cloned().unwrap_or_else(|| json!({})),
    })).map_err(io::Error::other)?;
    let (mut offers, target_candidates) =
        project_offers(&next_decision, &next_decision.offers, state, catalog)?;
    if matches!(effect, CommittedWireAction::Mana(_)) {
        preserve_unchanged_activation_diagnostics(verified, actor, &mut offers)?;
    }
    if matches!(effect, CommittedWireAction::Resolved(_)) && projected_stack.is_empty() {
        preserve_reopened_command_diagnostic(verified, state, &next_decision, &mut offers)?;
    }
    let generated = frame
        .optimization
        .entry("target_candidates_generated".into())
        .or_default();
    *generated = generated
        .checked_add(target_candidates)
        .ok_or_else(|| malformed("legacy target counter exhausted"))?;
    let legal = to_raw_value(&offers).map_err(io::Error::other)?;
    let rendered = plan_priority_window(
        &frame,
        &legal,
        PriorityControl {
            actor_in_game: true,
            controller: None,
        },
        &PriorityDecisions::new(previous_decision.0),
    )
    .map_err(|failure| io::Error::other(format!("legacy priority projection: {failure:?}")))?;
    let pending = rendered
        .decisions
        .pending()
        .ok_or_else(|| malformed("rendered successor"))?;
    if rendered.outcome != WindowOutcome::PilotTaskIssued
        || pending.id() != format!("D{}", next_decision.id.0)
    {
        return Err(malformed(
            "legacy projection differs from authoritative native decision",
        ));
    }
    next_state["stats"]["decision_optimization"] = json!(rendered.optimization);
    refs.insert("decision".into(), json!(next_decision.id.0));
    let pass_names = if matches!(effect, CommittedWireAction::Pass) {
        let mut passes = raw_member::<Vec<String>>(verified, "priority_passes")?;
        passes.push(actor_name.clone());
        passes
    } else {
        Vec::new()
    };
    let mut draft = verified.draft();
    draft.set("players", &states)?;
    match &effect {
        CommittedWireAction::Cast(change) => change.apply(&mut draft)?,
        CommittedWireAction::Mana(change) => change.apply(&mut draft)?,
        CommittedWireAction::Resolved(change) => change.apply(&mut draft)?,
        CommittedWireAction::EnteredCombat(change) => {
            change.apply(&mut draft)?;
            draft.set("phase", &phase)?;
            draft.set("step", &step)?;
            draft.set("phase_index", &clock.turn.step_occurrence)?;
        }
        CommittedWireAction::Pass => {}
    }
    draft.set("revision", &revision)?;
    draft.set("priority_epoch", &clock.priority_epoch)?;
    draft.set("event_sequence", &event_sequence)?;
    draft.set("priority_player", next_name)?;
    draft.set("priority_passes", &pass_names)?;
    let pending_wire = legacy_decision_wire(verified, pending, frame.shared_rooms)?;
    draft.set("pending_decision", &pending_wire)?;
    draft.set("opportunity_sequence", &rendered.opportunity["sequence"])?;
    draft.set("ref_counters", &refs)?;
    draft.append_opportunity(&rendered.opportunity)?;
    let encoded = draft.encode_with_capabilities(&rendered.decisions.checkpoint_capabilities())?;
    let shuffle_counts = shuffle_counts(&states);
    let (action_name, action_template, payload, selected, targets) = match &effect {
        CommittedWireAction::Cast(change) => {
            let mut selected = vec![change.previous_source.clone()];
            selected.extend(change.targets.iter().cloned());
            (
                "cast",
                format!("cast:{}", change.previous_source),
                change.payload.clone(),
                selected,
                change.targets.clone(),
            )
        }
        CommittedWireAction::Mana(change) => {
            let template = offered_wire["id"]
                .as_str()
                .ok_or_else(|| malformed("legacy activation offer id"))?;
            (
                "activate",
                template.into(),
                change.payload.clone(),
                vec![change.source_ref.clone()],
                Vec::new(),
            )
        }
        CommittedWireAction::Pass
        | CommittedWireAction::Resolved(_)
        | CommittedWireAction::EnteredCombat(_) => (
            "pass",
            "pass".into(),
            json!({"label":"Pass priority"}),
            Vec::new(),
            Vec::new(),
        ),
    };
    let trace = match &effect {
        CommittedWireAction::Cast(cast) => vec![cast.trace_event()],
        CommittedWireAction::Mana(mana) => vec![mana.event_row.clone()],
        CommittedWireAction::Resolved(change) => change.events.to_vec(),
        CommittedWireAction::Pass | CommittedWireAction::EnteredCombat(_) => Vec::new(),
    };
    let program_use = match &effect {
        CommittedWireAction::Resolved(change) => Some(provenance::resolved_fixed_damage(
            directory,
            &manifest,
            catalog,
            &change.program,
        )?),
        _ => None,
    };
    let (before_hash, after_hash) = publish_record(
        directory,
        verified,
        manifest,
        encoded,
        WireCommand {
            action: action_name,
            template: action_template,
            actor: actor_name,
            payload,
            selected,
            targets,
            revision,
            decision: previous_decision,
            shuffle_counts,
            program_use,
        },
        trace,
        Some(rendered.opportunity),
    )?;
    Ok(NativeRecordHandoff {
        revision,
        next_priority: next_name.clone(),
        winner: None,
        before_hash,
        after_hash,
    })
}

struct WireCommand {
    action: &'static str,
    template: String,
    actor: String,
    payload: Value,
    selected: Vec<String>,
    targets: Vec<String>,
    revision: u64,
    decision: DecisionId,
    shuffle_counts: serde_json::Map<String, Value>,
    program_use: Option<provenance::ProgramUse>,
}

pub(super) fn shuffle_counts(
    states: &serde_json::Map<String, Value>,
) -> serde_json::Map<String, Value> {
    states
        .iter()
        .map(|(seat, entry)| {
            (
                seat.clone(),
                entry["stats"]
                    .get("shuffle_count")
                    .cloned()
                    .unwrap_or_else(|| json!(0)),
            )
        })
        .collect()
}

fn publish_record(
    directory: &mut GameRecordDirectory,
    verified: &VerifiedCheckpoint,
    mut manifest: Value,
    encoded: EncodedCheckpoint,
    command: WireCommand,
    trace: Vec<Value>,
    opportunity: Option<Value>,
) -> io::Result<(String, String)> {
    let WireCommand {
        action: action_name,
        template: action_template,
        actor: actor_name,
        payload,
        selected,
        targets,
        revision,
        decision,
        shuffle_counts,
        program_use,
    } = command;
    let before_hash = verified.state_hash().to_owned();
    let after_hash = encoded.state_hash;
    manifest["final_state_hash"] = json!(after_hash);
    let registry = manifest["semantics_fingerprint"]
        .as_str()
        .ok_or_else(|| malformed("semantics_fingerprint"))?;
    let (command_bytes, command_count) = journal_position(directory, "commands.jsonl")?;
    let (decision_bytes, _) = journal_position(directory, "decisions.jsonl")?;
    let sequence = command_count
        .checked_add(1)
        .ok_or_else(|| malformed("legacy command id exhausted"))?;
    let decision_id = format!("D{}", decision.0);
    let old_revision = verified.revision();
    let mut semantics = json!({"card_program_schema_version":2,"card_programs_used":{},"programs_used":[],
        "registry_hash":registry,"registry_schema_version":1});
    if let Some(used) = program_use {
        semantics["card_programs_used"] = json!({(used.card):used.card_fingerprint});
        semantics["programs_used"] = json!([used.execution]);
    }
    let command = as_jsonl(&json!({
        "action":action_name,"action_template_id":action_template,"actor":actor_name,"after_state_hash":after_hash,
        "before_state_hash":before_hash,"client_command_id":null,"command_id":format!("C{sequence}"),
        "continuation":null,"decision_id":decision_id,"execution":"external_decision","modes":[],
        "normalized_payload":payload,"payload":payload,"principal":format!("pilot:{actor_name}"),
        "rng":{"consumed":false,"results":{},"shuffle_counts_after":shuffle_counts,"shuffle_counts_before":shuffle_counts},
        "selected_costs":{},"selected_object_refs":selected,
        "semantics":semantics,
        "semantics_fingerprint":registry,"sequence":sequence,"targets":targets,"x":null,
    }))?;
    let audit = as_jsonl(&json!({
        "accepted":true,"action":action_name,"action_id":action_template,"actor":actor_name,
        "before_state_hash":before_hash,"after_state_hash":after_hash,"automatic":false,
        "decision_id":decision_id,"principal":format!("pilot:{actor_name}"),"sequence":sequence,
        "revision_before":old_revision,"revision_after":revision,"execution":"external_decision",
    }))?;
    let events = trace
        .iter()
        .try_fold(Vec::new(), |mut bytes, row| -> io::Result<Vec<u8>> {
            bytes.extend(as_jsonl(row)?);
            Ok(bytes)
        })?;
    let opportunity = opportunity.as_ref().map(as_jsonl).transpose()?;
    let event_update = if events.is_empty() {
        JournalUpdate::Unchanged
    } else {
        JournalUpdate::Append {
            previous_bytes: journal_position(directory, "events.jsonl")?.0,
            suffix: &events,
        }
    };
    let opportunity_update = match &opportunity {
        Some(suffix) => JournalUpdate::Append {
            previous_bytes: journal_position(directory, "opportunities.jsonl")?.0,
            suffix,
        },
        None => JournalUpdate::Unchanged,
    };
    directory.commit(RecordUpdate {
        previous_state_hash: &before_hash,
        manifest: &serde_json::to_vec(&manifest).map_err(io::Error::other)?,
        checkpoint: &encoded.bytes,
        journals: [
            JournalUpdate::Append {
                previous_bytes: command_bytes,
                suffix: &command,
            },
            event_update,
            JournalUpdate::Append {
                previous_bytes: decision_bytes,
                suffix: &audit,
            },
            opportunity_update,
        ],
    })?;
    Ok((before_hash, after_hash))
}

fn journal_position(directory: &GameRecordDirectory, name: &str) -> io::Result<(u64, u64)> {
    let Some(reader) = directory.open_journal(name)? else {
        return Ok((0, 0));
    };
    let bytes = reader.get_ref().metadata()?.len();
    let count = if name == "commands.jsonl" {
        let mut count = 0;
        for line in reader.lines() {
            if !line?.trim().is_empty() {
                count += 1;
            }
        }
        count
    } else {
        0
    };
    Ok((bytes, count))
}

fn as_jsonl(value: &Value) -> io::Result<Vec<u8>> {
    let mut result = serde_json::to_vec(value).map_err(io::Error::other)?;
    result.push(b'\n');
    Ok(result)
}

fn legacy_ref(state: &State, object: ObjectRef) -> io::Result<&str> {
    state
        .object(object)
        .map_err(io::Error::other)?
        .legacy_identity()
        .map(|historic| historic.public_ref.as_str())
        .ok_or_else(|| malformed("missing legacy reference"))
}

fn legacy_decision_wire(
    verified: &crate::VerifiedCheckpoint,
    decision: &crate::PriorityDecision,
    shared_rooms: bool,
) -> io::Result<Value> {
    use crate::priority_submission_contract as contract;

    // The prior envelope identifies its compatible protocol variant. These
    // names are v3 response metadata; the Game issues every actual offer.
    let previous: Value = raw_member(verified, "pending_decision")?;
    let actions: Vec<String> = serde_json::from_value(previous["allowed_actions"].clone())
        .map_err(|_| malformed("pending_decision.allowed_actions"))?;
    let base = if shared_rooms {
        contract::PRIORITY_ACTIONS_WITH_ROOMS
    } else {
        contract::PRIORITY_ACTIONS
    };
    let mut with_companion = base.to_vec();
    let slot = with_companion
        .iter()
        .position(|name| *name == "stage_cast_lifecycle")
        .expect("legacy priority contract registers cast lifecycle");
    with_companion.insert(slot + 1, "companion_to_hand");
    if !actions.iter().map(String::as_str).eq(base.iter().copied())
        && !actions
            .iter()
            .map(String::as_str)
            .eq(with_companion.iter().copied())
    {
        return Err(unsupported("legacy priority action envelope"));
    }
    let mut result = serde_json::to_value(decision).map_err(io::Error::other)?;
    result["allowed_actions"] = json!(actions);
    Ok(result)
}

fn signed_offer(mut value: Value) -> io::Result<Value> {
    let raw = to_raw_value(&value).map_err(io::Error::other)?;
    let mut bytes = String::new();
    write_value(&mut bytes, &raw).map_err(|_| malformed("proposal fingerprint"))?;
    // ActionOffer's historical signature uses ensure_ascii=True, unlike
    // authoritative checkpoint hashes. The common writer already sorted and
    // escaped the JSON; this step changes only its non-ASCII wire encoding.
    if bytes.bytes().any(|byte| byte >= 0x7f) {
        let mut ascii = String::with_capacity(bytes.len());
        for unit in bytes.encode_utf16() {
            if unit < 0x7f {
                ascii.push(char::from(unit as u8));
            } else {
                write!(&mut ascii, r"\u{unit:04x}").expect("writing to String cannot fail");
            }
        }
        bytes = ascii;
    }
    value["proposal_fingerprint"] = json!(sha256_hex(bytes.as_bytes()));
    Ok(value)
}

fn mana_symbol(color: ManaColor) -> &'static str {
    ["W", "U", "B", "R", "G", "C"][color.index()]
}

fn money_map(pool: [u32; 6], include_zero: bool) -> std::collections::BTreeMap<&'static str, u32> {
    ManaColor::ALL
        .into_iter()
        .filter_map(|color| {
            let count = pool[color.index()];
            (include_zero || count != 0).then_some((mana_symbol(color), count))
        })
        .collect()
}

fn cost_label(cost: ManaCost) -> String {
    let mut result = String::new();
    if cost.generic > 0 {
        result.push_str(&format!("{{{}}}", cost.generic));
    }
    for color in ManaColor::ALL {
        for _ in 0..cost.colored[color.index()] {
            result.push('{');
            result.push_str(mana_symbol(color));
            result.push('}');
        }
    }
    result
}

fn project_offers(
    decision: &Decision,
    offered: &[Offer],
    state: &State,
    catalog: &Catalog,
) -> io::Result<(Value, u64)> {
    let seat = &state
        .player(decision.actor)
        .map_err(io::Error::other)?
        .label;
    if state.battlefield().any(|card| {
        catalog.card(&card.definition).is_some_and(|definition| {
            definition
                .abilities
                .iter()
                .any(|ability| matches!(ability.kind, AbilityKind::CastCost { .. }))
        })
    }) {
        return Err(unsupported(
            "legacy offer projection with active cost modifiers",
        ));
    }
    let mut actions = Vec::new();
    let mut casts = Vec::new();
    let mut mana = Vec::new();
    let mut target_candidates = 0u64;
    for offer in offered {
        let revision = decision.revision;
        match &offer.action {
            Action::Pass => actions.push(json!({"action":"pass","id":"pass","label":"Pass priority"})),
            Action::Concede => actions.push(signed_offer(json!({
                "schema_version":1,"action":"concede","id":"concede","label":"Concede game",
                "kind":"concede","expiry_revision":revision,"seat":seat,
                "choice_schema":{"confirm_concede":{"default":true,"label":"Concede and leave the remaining players in the game",
                    "legal_values":[true],"required":true,"type":"boolean"}},
            }))?),
            Action::Cast { source, ability } => {
                let card = state.object(*source).map_err(io::Error::other)?;
                let definition = catalog.card(&card.definition).ok_or_else(|| malformed("cast definition"))?;
                let program = catalog.ability(ability).ok_or_else(|| malformed("cast ability"))?;
                if card.kind != ObjectKind::Card {
                    return Err(unsupported("legacy projection for non-card cast object"));
                }
                if definition.has_type(CardType::Kindred) {
                    return Err(unsupported("legacy projection for CardType::Kindred cast offer"));
                }
                if definition.world {
                    return Err(unsupported("legacy projection for World supertype cast offer"));
                }
                if definition.subtypes.iter().any(|subtype| subtype == "Saga") {
                    return Err(unsupported("legacy projection for Saga cast offer"));
                }
                if card.zone != Zone::Hand {
                    return Err(unsupported(&format!(
                        "legacy projection for non-hand cast offer from {:?}",
                        card.zone
                    )));
                }
                if program.targets.as_slice() != [TargetRequirement::AnyTarget] {
                    return Err(unsupported("legacy projection for this cast offer"));
                }
                let cost = definition.mana_cost.ok_or_else(|| malformed("cast cost"))?;
                let requirements = json!({"GENERIC":cost.generic,"W":cost.colored[0],"U":cost.colored[1],
                    "B":cost.colored[2],"R":cost.colored[3],"G":cost.colored[4],"C":cost.colored[5]});
                let slots = offer.choices.iter().filter(|choice| choice.id.starts_with("target_")).collect::<Vec<_>>();
                let [slot] = slots.as_slice() else { return Err(unsupported("legacy target slots")); };
                let targets = slot.options.iter().map(|choice| match choice {
                    ChoiceValue::Target { target: Target::Player { seat } } => {
                        Ok(state.player(*seat).map_err(io::Error::other)?.label.as_str())
                    }
                    ChoiceValue::Target { target: Target::Object { object } } => legacy_ref(state, *object),
                    _ => Err(unsupported("legacy target kind")),
                }).collect::<io::Result<Vec<_>>>()?;
                target_candidates = target_candidates.checked_add(targets.len() as u64)
                    .ok_or_else(|| malformed("legacy target counter exhausted"))?;
                let schema = json!({
                    "categories":["player","permanent"],"count":1,"predicate":"damageable","legal_refs":targets,
                    "zones":["player","battlefield"],"groups":[{"id":"target_0","min":1,"max":1,"distinct":true,
                        "allow_reuse":false,"different_from_groups":[],"legal_refs":targets,"categories":["player","permanent"],
                        "zones":["player","battlefield"]}],
                });
                let reference = legacy_ref(state,*source)?;
                let cost = cost_label(cost);
                casts.push(reference);
                actions.push(signed_offer(json!({
                    "schema_version":1,"id":format!("cast:{reference}"),"action":"cast","kind":"cast","seat":seat,
                    "label":format!("Cast {} — {cost}",definition.name),"expiry_revision":revision,
                    "card":reference,"from":"hand","auto_pay":true,"cost":cost,"target_schema":schema,
                    "cost_options":[{"id":"normal","kind":"mana","requirements":requirements,"target_schema":schema}],
                }))?);
            }
            Action::Activate { source, ability } => {
                let card = state.object(*source).map_err(io::Error::other)?;
                let definition = catalog.card(&card.definition).ok_or_else(|| malformed("mana definition"))?;
                let program = catalog.ability(ability).ok_or_else(|| malformed("activation definition"))?;
                let (intrinsic, color) = fixed_basic_source(definition, program)
                    .ok_or_else(|| unsupported("legacy non-intrinsic mana activation"))?;
                let reference = legacy_ref(state,*source)?;
                let symbol = mana_symbol(color);
                mana.push(json!({"a":intrinsic,"i":20000,"mana_ability":1,"s":reference,"tap":1,"z":"battlefield"}));
                actions.push(signed_offer(json!({
                    "schema_version":1,"id":format!("activate:{reference}:{intrinsic}"),"action":"activate","kind":"activate",
                    "seat":seat,"label":format!("{} — Add {{{symbol}}}.",definition.name),"expiry_revision":revision,
                    "ability":intrinsic,"source":reference,"from":"battlefield","mana_ability":true,"cost_summary":{"tap":1},
                    "mana_tag":{"cr_rule":"605.3a","fixed_output":true,"has_side_effect":false,"kind":"pure_tap",
                        "reversible_if_unspent":true,"self_funding":true,"spends_mana":false},
                }))?);
            }
            Action::UndoMana { source } => {
                let reference = legacy_ref(state, *source)?;
                actions.push(json!({"action":"undo_mana","id":format!("undo-mana:{reference}"),
                    "kind":"undo_mana","label":format!("Undo mana from {reference}"),"source":reference}));
            }
            _ => return Err(unsupported("legacy projection for a successor offer")),
        }
    }
    // Trace-only analogue of the stock failed intrinsic tap hint. It never
    // supplies a playable action; the exact native offers above are the
    // canonical authority for this entire projection.
    let mut unpayable = Vec::new();
    for card in state
        .battlefield()
        .filter(|card| card.controller == decision.actor && card.tapped)
    {
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| malformed("mana diagnostic definition"))?;
        for ability in &definition.abilities {
            if let Some((intrinsic, _)) = fixed_basic_source(definition, ability) {
                let reference = legacy_ref(state, card.reference())?;
                unpayable.push(json!({
                    "a":intrinsic,"i":20000,"id":format!("activate:{reference}:{intrinsic}"),"mana_ability":1,
                    "reason":"source_tapped","s":reference,"status":"unpayable","tap":1,"z":"battlefield",
                }));
            }
        }
    }
    actions.sort_by_key(|row| match row["action"].as_str() {
        Some("pass") => 0,
        Some("undo_mana") => 1,
        Some("cast") => 2,
        Some("activate") => 3,
        _ => 4,
    });
    Ok((
        json!({
            "actions":actions,"cast":casts,"lands":[],"abilities":[],"mana_abilities":mana,"special_actions":[],
            "diagnostic":{"unpayable":unpayable,"unresolved_cost_semantics":[]},
        }),
        target_candidates,
    ))
}

pub(crate) fn fixed_basic_source(
    definition: &_np_rules_native::game::artifacts::CardDefinition,
    program: &_np_rules_native::game::artifacts::AbilityDefinition,
) -> Option<(String, ManaColor)> {
    let AbilityKind::Activated { activation } = &program.kind else {
        return None;
    };
    let ActivationResult::Mana(ManaOutput::FixedBundle(bundle)) = &activation.result else {
        return None;
    };
    let [subtype] = definition.subtypes.as_slice() else {
        return None;
    };
    if !definition.basic
        || !activation.cost.tap_source
        || activation.cost.sacrifice_source
        || activation.cost.costs_mana()
        || bundle.iter().map(|amount| u64::from(*amount)).sum::<u64>() != 1
    {
        return None;
    }
    let color = ManaColor::ALL
        .into_iter()
        .find(|color| bundle[color.index()] == 1)?;
    Some((format!("intrinsic_{}", subtype.to_ascii_lowercase()), color))
}

// The compatibility writer retains an already verified synchronous
// diagnostic when the same window produced ordinary mana but the native
// successor still has no corresponding offer. This field cannot grant play.
fn preserve_unchanged_activation_diagnostics(
    verified: &crate::VerifiedCheckpoint,
    actor: &str,
    offers: &mut Value,
) -> io::Result<()> {
    let pending: Value = raw_member(verified, "pending_decision")?;
    let Some(previous) =
        pending["payload_by_actor"][actor]["legal"]["diagnostic"]["unpayable"].as_array()
    else {
        return Ok(());
    };
    let current = offers["actions"]
        .as_array()
        .ok_or_else(|| malformed("legacy diagnostic projection"))?;
    let mut denied: Vec<_> = previous
        .iter()
        .filter(|hint| {
            hint["kind"] == "cast"
                && hint["reason"] == "mandatory_cost_unpayable"
                && !current.iter().any(|offer| offer["id"] == hint["id"])
        })
        .cloned()
        .collect();
    denied.extend(
        offers["diagnostic"]["unpayable"]
            .as_array()
            .ok_or_else(|| malformed("legacy tapped-source diagnostics"))?
            .iter()
            .cloned(),
    );
    offers["diagnostic"]["unpayable"] = json!(denied);
    Ok(())
}

/// Reuse the same earlier observed stock diagnostic after a confirmed return
/// to the initial command occurrence in active main. This is wire metadata;
/// the current native decision is consulted before any denial is reproduced.
fn preserve_reopened_command_diagnostic(
    verified: &VerifiedCheckpoint,
    state: &State,
    decision: &Decision,
    offers: &mut Value,
) -> io::Result<()> {
    use _np_rules_native::game::scheduler::{Step, turn};
    let player = state.player(decision.actor).map_err(io::Error::other)?;
    let phase = match turn(state).step {
        Step::PrecombatMain => "precombat_main",
        Step::PostcombatMain => "postcombat_main",
        _ => return Ok(()),
    };
    if state.active_player() != decision.actor
        || player.mana != [0; 6]
        || decision
            .offers
            .iter()
            .any(|offer| matches!(offer.action, Action::Cast { .. } | Action::Activate { .. }))
    {
        return Ok(());
    }
    let [id] = state.objects_in(decision.actor, Zone::Command) else {
        return Ok(());
    };
    let commander = state
        .card(*id)
        .ok_or_else(|| malformed("reopened command occurrence"))?;
    if commander.commander.is_none()
        || commander.incarnation != 0
        || commander.owner != decision.actor
    {
        return Ok(());
    }
    let reference = legacy_ref(state, commander.reference())?;
    let exact = json!({"card":reference,"from":"command","id":format!("cast:{reference}"),
        "kind":"cast","reason":"mandatory_cost_unpayable","status":"unpayable"});
    let prior: Vec<Value> = raw_member(verified, "action_opportunities")?;
    if let Some(confirmed) = prior
        .iter()
        .rev()
        .filter(|row| {
            row["seat"] == player.label
                && row["phase"] == phase
                && row["turn_sequence"].as_u64() == Some(state.turn_sequence())
        })
        .filter_map(|row| row["diagnostic"]["unpayable"].as_array())
        .flatten()
        .find(|hint| **hint == exact)
    {
        offers["diagnostic"]["unpayable"]
            .as_array_mut()
            .ok_or_else(|| malformed("reopened command diagnostic wire shape"))?
            .insert(0, confirmed.clone());
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn manifest_hash_and_game_id_helper_rejects_mismatches() {
        let manifest = json!({
            "game_id": "g-1",
            "final_state_hash": "abc123",
        });
        assert!(verify_manifest_hash_and_game_id(&manifest, "g-1", "abc123", "ctx").is_ok());
        assert_eq!(
            verify_manifest_hash_and_game_id(&manifest, "g-2", "abc123", "ctx")
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
        assert_eq!(
            verify_manifest_hash_and_game_id(&manifest, "g-1", "zzz", "ctx")
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
        assert_eq!(
            verify_manifest_hash_and_game_id(&json!({}), "g-1", "abc123", "ctx")
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
    }

    #[test]
    fn card_row_occurrence_and_hidden_leakage_guards_are_strict() {
        let ok_row = json!({
            "zone": "hand",
            "zone_change_counter": 2,
            "ref": "C7",
            "known_to": ["p1"],
            "revealed_to": [],
        });
        assert!(verify_card_row_occurrence(&ok_row, "hand", 2, Some("C7"), "card").is_ok());
        assert!(verify_card_row_occurrence(&ok_row, "stack", 2, Some("C7"), "card").is_err());
        assert!(verify_card_row_occurrence(&ok_row, "hand", 1, Some("C7"), "card").is_err());
        assert!(verify_card_row_occurrence(&ok_row, "hand", 2, Some("C8"), "card").is_err());
        assert!(verify_no_hidden_card_leakage(&ok_row, "p1", "card").is_ok());

        let leaked_known = json!({"known_to": ["p1", "p2"], "revealed_to": []});
        assert_eq!(
            verify_no_hidden_card_leakage(&leaked_known, "p1", "card")
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
        let leaked_revealed = json!({"known_to": ["p1"], "revealed_to": ["spectator"]});
        assert_eq!(
            verify_no_hidden_card_leakage(&leaked_revealed, "p1", "card")
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
        let bad_type = json!({"known_to": "p1"});
        assert_eq!(
            verify_no_hidden_card_leakage(&bad_type, "p1", "card")
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
    }

    #[test]
    fn stat_counter_and_player_row_helpers_reject_bad_inputs() {
        let mut stats = serde_json::Map::new();
        assert_eq!(bump_stat_counter(&mut stats, "casts", 2, "overflow").unwrap(), 2);
        assert_eq!(bump_stat_counter(&mut stats, "casts", 3, "overflow").unwrap(), 5);
        assert_eq!(
            bump_stat_counter(&mut stats, "casts", u64::MAX, "overflow")
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
        stats.insert("bad".into(), json!("not-a-number"));
        assert_eq!(
            bump_stat_counter(&mut stats, "bad", 1, "overflow")
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );

        let mut players = serde_json::Map::new();
        players.insert("p1".into(), json!({"life": 40}));
        assert_eq!(read_player_row(&players, "p1", "p").unwrap()["life"], 40);
        assert_eq!(
            read_player_row(&players, "p2", "p").unwrap_err().kind(),
            io::ErrorKind::InvalidData
        );
        read_player_row_mut(&mut players, "p1", "p").unwrap()["life"] = json!(37);
        assert_eq!(players["p1"]["life"], 37);
    }

    #[test]
    fn eliminated_label_guard_blocks_departed_seats() {
        let verified = admission::test_verified_from_json(
            r#"{"game_id":"g-elim","revision":1,"events":[],"capabilities":{},"eliminated_players":["p2"]}"#,
        );
        assert!(require_not_eliminated_label(&verified, "p1", "seat").is_ok());
        assert_eq!(
            require_not_eliminated_label(&verified, "p2", "seat")
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
    }
}
