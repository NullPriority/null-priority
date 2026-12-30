//! Strict fail-closed decoder for the 18 `decisions` continuation fields:
//! - state: `pending_decision`, `capabilities`
//! - config: `hidden_information_mode`
//! - `DecisionGroup`: `kind`, `role`, `allowed_actions`, `payload_by_actor`,
//!   `simultaneous`, `responses`, `continuation` (plus `decision_id`, `actors`,
//!   `created_revision`)
//! - `Capability` metadata (no bearer secrets): `decision_id`, `principal`,
//!   `role`, `actor`, `allowed_actions`, `created_revision`, `consumed`
//!   (`token` is strictly forbidden on persisted state/metadata wire).
//!
//! All objects reject duplicate keys and all integer/boolean/string fields are
//! parsed strictly under `serde_json`'s `arbitrary_precision` feature.
//! Unsupported shapes (simultaneous, multi-actor, partial responses, non-empty
//! continuation, non-priority kind, non-pilot role, non-`"seat-projected"`
//! `hidden_information_mode`, and extra capability metadata unsupported by
//! `CheckpointCapability`) return `io::ErrorKind::Unsupported` explicitly.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _quorune_rules_native::game::events::ReplacementResumeKind;
use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{
    is_json_null, parse_exact_bool, parse_exact_string, parse_exact_u64, read_unique_raw_map,
};
use crate::native_record_state::{malformed, unsupported};

pub(crate) const PENDING_DECISION_KEY: &str = "pending_decision";
pub(crate) const CAPABILITIES_KEY: &str = "capabilities";
pub(crate) const ACTIVE_CAPABILITIES_KEY: &str = "active_capabilities";
pub(crate) const HIDDEN_INFORMATION_MODE_KEY: &str = "hidden_information_mode";
pub(crate) const SEAT_PROJECTED_MODE: &str = "seat-projected";
pub(crate) const REF_COUNTERS_KEY: &str = "ref_counters";
pub(crate) const REVISION_KEY: &str = "revision";

const DECISION_GROUP_KEYS: &[&str] = &[
    "decision_id",
    "kind",
    "role",
    "actors",
    "allowed_actions",
    "payload_by_actor",
    "simultaneous",
    "responses",
    "continuation",
    "created_revision",
];

const CAPABILITY_META_KEYS: &[&str] = &[
    "id",
    "token",
    "decision_id",
    "principal",
    "role",
    "actor",
    "allowed_actions",
    "created_revision",
    "consumed",
];

/// Closed taxonomy for `replacement.order` continuations: damage, destruction,
/// zone, and all 12 `rules-runtime` `ReplacementResumeKind` tags.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum ReplacementOrderKind {
    Damage,
    Destruction,
    Zone,
    Resume(ReplacementResumeKind),
}

/// Closed library partition prompt families with strict bucket invariants.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum LibraryPartitionKind {
    Surveil,
    Explore,
    Scry,
    Search,
}

/// Typed classification of every admitted held decision family.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum HeldDecisionFamily {
    Priority,
    MulliganDeclare,
    OptionalEffect,
    OptionalManaPayment,
    ReplacementOrder(ReplacementOrderKind),
    ReplacementChoice,
    LibraryPartition(LibraryPartitionKind),
    ChooseCardsApnap,
    MadnessCastChoice,
    MadnessDiscard,
    ChooseSiegeMode,
    BattleProtector,
    ControlledAttachmentSet,
    AttackTax,
    DrawReplacement,
    SbaChoice,
    ZoneChoice,
    ModeSelection,
    CostSlots,
    AllocatedAmounts,
    EquipGrant,
    BlockOnly,
    AttackAim,
    CombatPrompt,
}

/// Map a wire `DecisionGroup.kind` string strictly onto [`HeldDecisionFamily`].
/// Reuses `ReplacementResumeKind::from_tag` for all 12 resume tags and aligns
/// with `rules-runtime` `EntryRule`, `Operation`, `DrawReplacementKind`,
/// `SbaChoice`, `ZoneChoiceKind`, and `CombatPrompt` families.
pub(crate) fn classify_held_decision_kind(kind: &str) -> io::Result<HeldDecisionFamily> {
    match kind {
        "priority" => Ok(HeldDecisionFamily::Priority),
        "mulligan.declare" => Ok(HeldDecisionFamily::MulliganDeclare),
        "optional_effect" => Ok(HeldDecisionFamily::OptionalEffect),
        "optional_mana" | "optional_mana_payment" | "echo" | "conditional_counter" => {
            Ok(HeldDecisionFamily::OptionalManaPayment)
        }
        "replacement.damage" | "damage_replacement" => Ok(HeldDecisionFamily::ReplacementOrder(
            ReplacementOrderKind::Damage,
        )),
        "replacement.destruction" | "destruction_replacement" => Ok(
            HeldDecisionFamily::ReplacementOrder(ReplacementOrderKind::Destruction),
        ),
        "replacement.zone" | "zone_replacement" => Ok(HeldDecisionFamily::ReplacementOrder(
            ReplacementOrderKind::Zone,
        )),
        "replacement.choice" | "replacement_choice" => Ok(HeldDecisionFamily::ReplacementChoice),
        "library.surveil" | "surveil" => {
            Ok(HeldDecisionFamily::LibraryPartition(LibraryPartitionKind::Surveil))
        }
        "library.explore" | "explore" => {
            Ok(HeldDecisionFamily::LibraryPartition(LibraryPartitionKind::Explore))
        }
        "library.scry" | "scry" => {
            Ok(HeldDecisionFamily::LibraryPartition(LibraryPartitionKind::Scry))
        }
        "library.search" | "search" => {
            Ok(HeldDecisionFamily::LibraryPartition(LibraryPartitionKind::Search))
        }
        "choose_cards_apnap" => Ok(HeldDecisionFamily::ChooseCardsApnap),
        "madness_cast_choice" => Ok(HeldDecisionFamily::MadnessCastChoice),
        "madness_discard" | "replacement.madness_discard" => {
            Ok(HeldDecisionFamily::MadnessDiscard)
        }
        "choose_siege_mode" | "siege.mode" => Ok(HeldDecisionFamily::ChooseSiegeMode),
        "battle_protector" => Ok(HeldDecisionFamily::BattleProtector),
        "controlled_attachment_set" => Ok(HeldDecisionFamily::ControlledAttachmentSet),
        "attack_tax" => Ok(HeldDecisionFamily::AttackTax),
        "draw.discard"
        | "draw.replacement"
        | "draw.library_bottom"
        | "draw.library_kind"
        | "draw.miracle_reveal"
        | "draw.reveal" => Ok(HeldDecisionFamily::DrawReplacement),
        "sba.legend"
        | "sba.commander_zone"
        | "sba.battle_protector"
        | "legend_rule"
        | "commander_zone" => Ok(HeldDecisionFamily::SbaChoice),
        "zone.commander_destination"
        | "zone.entry_pay_life"
        | "zone.entry_color"
        | "entry_pay_life"
        | "entry_color" => Ok(HeldDecisionFamily::ZoneChoice),
        "mode_selection" | "modal_choice" => Ok(HeldDecisionFamily::ModeSelection),
        "cost_slots" => Ok(HeldDecisionFamily::CostSlots),
        "allocated_amounts" | "damage_allocation" => Ok(HeldDecisionFamily::AllocatedAmounts),
        "equip_grant" => Ok(HeldDecisionFamily::EquipGrant),
        "block_only" => Ok(HeldDecisionFamily::BlockOnly),
        "attack_aim" => Ok(HeldDecisionFamily::AttackAim),
        "combat.attackers"
        | "combat.blockers"
        | "combat.damage"
        | "declare_attackers"
        | "declare_blockers" => Ok(HeldDecisionFamily::CombatPrompt),
        other => {
            if let Some(tag) = other.strip_prefix("replacement.order.") {
                let resume = ReplacementResumeKind::from_tag(tag)
                    .map_err(|_| unsupported("pending_decision.kind"))?;
                Ok(HeldDecisionFamily::ReplacementOrder(
                    ReplacementOrderKind::Resume(resume),
                ))
            } else {
                Err(unsupported("pending_decision.kind"))
            }
        }
    }
}

/// Strict hidden-information privacy projection: returns `viewer`'s payload
/// ONLY when `viewer` is an authorized actor on `view`. Never exposes another
/// seat's private payload or spectator-restricted state.
pub(crate) fn project_decision_payload_for_viewer<'a>(
    view: &'a DecisionGroupView,
    viewer: &str,
) -> Option<&'a RawValue> {
    if !view.actors.iter().any(|seat| seat == viewer) {
        return None;
    }
    view.payload_by_actor.get(viewer).map(Box::as_ref)
}

/// Parse a held decision across all supported prompt families and replacement
/// resumptions (separate from the priority-only `read_decisions` gate).
/// Enforces duplicate-key rejection, anti-stale revision/ordinal parity,
/// valid actor seats, and cross-actor payload isolation.
pub(crate) fn read_held_decision(
    raw: &RawValue,
    seats: &[String],
    state_revision: u64,
    decision_counter: u64,
) -> io::Result<(HeldDecisionFamily, DecisionGroupView)> {
    let map = read_unique_raw_map(raw, PENDING_DECISION_KEY)?;
    for key in map.keys() {
        if !DECISION_GROUP_KEYS.contains(&key.as_str()) {
            return Err(malformed(&format!("{PENDING_DECISION_KEY}.{key}")));
        }
    }

    let decision_id = parse_exact_string(
        map.get("decision_id")
            .ok_or_else(|| malformed("pending_decision.decision_id"))?,
        "pending_decision.decision_id",
    )?;
    let decision_ordinal = parse_decision_id(&decision_id, "pending_decision.decision_id")?;

    let kind = parse_exact_string(
        map.get("kind")
            .ok_or_else(|| malformed("pending_decision.kind"))?,
        "pending_decision.kind",
    )?;
    if kind.is_empty() {
        return Err(malformed("pending_decision.kind"));
    }
    let family = classify_held_decision_kind(&kind)?;

    let role = parse_exact_string(
        map.get("role")
            .ok_or_else(|| malformed("pending_decision.role"))?,
        "pending_decision.role",
    )?;
    if role != "pilot" {
        return Err(unsupported("pending_decision.role"));
    }

    let actors = parse_string_vec(
        map.get("actors")
            .ok_or_else(|| malformed("pending_decision.actors"))?,
        "pending_decision.actors",
    )?;
    if actors.is_empty() {
        return Err(malformed("pending_decision.actors"));
    }
    let mut seen_actors = BTreeSet::new();
    for actor in &actors {
        if !seats.contains(actor) || !seen_actors.insert(actor.as_str()) {
            return Err(malformed("pending_decision.actors"));
        }
    }

    let allowed_actions = parse_string_vec(
        map.get("allowed_actions")
            .ok_or_else(|| malformed("pending_decision.allowed_actions"))?,
        "pending_decision.allowed_actions",
    )?;
    if allowed_actions.is_empty() {
        return Err(malformed("pending_decision.allowed_actions"));
    }
    let mut seen_actions = BTreeSet::new();
    for action in &allowed_actions {
        if !seen_actions.insert(action.as_str()) {
            return Err(malformed("pending_decision.allowed_actions"));
        }
    }

    let payload_by_actor = match map.get("payload_by_actor") {
        None => BTreeMap::new(),
        Some(raw_payloads) => {
            if is_json_null(raw_payloads) {
                return Err(malformed("pending_decision.payload_by_actor"));
            }
            let entries =
                read_unique_raw_map(raw_payloads, "pending_decision.payload_by_actor")?;
            for (seat, value) in &entries {
                if !seats.contains(seat) || !seen_actors.contains(seat.as_str()) {
                    return Err(malformed(&format!(
                        "pending_decision.payload_by_actor.{seat}"
                    )));
                }
                let pmap = read_unique_raw_map(
                    value,
                    &format!("pending_decision.payload_by_actor.{seat}"),
                )?;
                if pmap.contains_key("token") {
                    return Err(malformed(&format!(
                        "pending_decision.payload_by_actor.{seat}.token"
                    )));
                }
            }
            entries
        }
    };

    let simultaneous = match map.get("simultaneous") {
        None => false,
        Some(raw_sim) => parse_exact_bool(raw_sim, "pending_decision.simultaneous")?,
    };
    if simultaneous && family != HeldDecisionFamily::ChooseCardsApnap {
        return Err(unsupported("pending_decision.simultaneous"));
    }
    if actors.len() > 1 && family != HeldDecisionFamily::ChooseCardsApnap {
        return Err(unsupported("pending_decision.actors"));
    }

    let responses = match map.get("responses") {
        None => BTreeMap::new(),
        Some(raw_resp) => {
            if is_json_null(raw_resp) {
                return Err(malformed("pending_decision.responses"));
            }
            let entries = read_unique_raw_map(raw_resp, "pending_decision.responses")?;
            for (seat, value) in &entries {
                if !seen_actors.contains(seat.as_str()) {
                    return Err(malformed(&format!("pending_decision.responses.{seat}")));
                }
                let _ = read_unique_raw_map(
                    value,
                    &format!("pending_decision.responses.{seat}"),
                )?;
            }
            entries
        }
    };
    if !simultaneous && !responses.is_empty() {
        return Err(unsupported("pending_decision.responses"));
    }

    let continuation = match map.get("continuation") {
        None => BTreeMap::new(),
        Some(raw_cont) => {
            if is_json_null(raw_cont) {
                return Err(malformed("pending_decision.continuation"));
            }
            let entries = read_unique_raw_map(raw_cont, "pending_decision.continuation")?;
            if entries.contains_key("token") {
                return Err(malformed("pending_decision.continuation.token"));
            }
            entries
        }
    };

    let created_revision = parse_exact_u64(
        map.get("created_revision")
            .ok_or_else(|| malformed("pending_decision.created_revision"))?,
        "pending_decision.created_revision",
    )?;
    if created_revision != state_revision {
        return Err(malformed("pending_decision.created_revision"));
    }
    if decision_ordinal != decision_counter {
        return Err(malformed("pending_decision.decision_id"));
    }

    if family == HeldDecisionFamily::Priority && !continuation.is_empty() {
        return Err(unsupported("pending_decision.continuation"));
    }
    if family == HeldDecisionFamily::MulliganDeclare {
        validate_mulligan_declare_continuation(&continuation, seats, &actors[0], &allowed_actions)?;
    }

    Ok((
        family,
        DecisionGroupView {
            decision_id,
            decision_ordinal,
            kind,
            role,
            actors,
            allowed_actions,
            payload_by_actor,
            simultaneous,
            responses,
            continuation,
            created_revision,
        },
    ))
}

/// Validated view of a legacy `DecisionGroup`.
#[derive(Clone, Debug)]
pub(crate) struct DecisionGroupView {
    pub(crate) decision_id: String,
    pub(crate) decision_ordinal: u64,
    pub(crate) kind: String,
    pub(crate) role: String,
    pub(crate) actors: Vec<String>,
    pub(crate) allowed_actions: Vec<String>,
    pub(crate) payload_by_actor: BTreeMap<String, Box<RawValue>>,
    pub(crate) simultaneous: bool,
    pub(crate) responses: BTreeMap<String, Box<RawValue>>,
    pub(crate) continuation: BTreeMap<String, Box<RawValue>>,
    pub(crate) created_revision: u64,
}

/// Metadata-only representation of an active capability.
/// Raw bearer tokens are never stored in this struct.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct CapabilityMeta {
    pub(crate) id: Option<String>,
    pub(crate) decision_id: String,
    pub(crate) principal: String,
    pub(crate) role: Option<String>,
    pub(crate) actor: Option<String>,
    pub(crate) allowed_actions: Option<Vec<String>>,
    pub(crate) created_revision: Option<u64>,
    pub(crate) consumed: bool,
}

/// Admitted decision envelope for a verified checkpoint.
#[derive(Clone, Debug)]
pub(crate) struct AdmittedDecisionEnvelope {
    pub(crate) hidden_information_mode: String,
    pub(crate) decision_counter: u64,
    pub(crate) revision: u64,
    pub(crate) pending_decision: Option<DecisionGroupView>,
    pub(crate) active_capabilities: Vec<CapabilityMeta>,
}

/// Parse a `D{n}` decision identifier and return its positive ordinal `n`.
pub(crate) fn parse_decision_id(value: &str, path: &str) -> io::Result<u64> {
    let digits = value.strip_prefix('D').ok_or_else(|| malformed(path))?;
    if digits.is_empty() || !digits.bytes().all(|b| b.is_ascii_digit()) {
        return Err(malformed(path));
    }
    if digits.starts_with('0') {
        return Err(malformed(path));
    }
    digits.parse::<u64>().map_err(|_| malformed(path))
}

/// Parse a strict JSON array of non-empty strings.
fn parse_string_vec(raw: &RawValue, path: &str) -> io::Result<Vec<String>> {
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed(path));
    }
    let items: Vec<Box<RawValue>> = serde_json::from_str(text).map_err(|_| malformed(path))?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let s = parse_exact_string(item, &format!("{path}[{idx}]"))?;
        if s.is_empty() {
            return Err(malformed(&format!("{path}[{idx}]")));
        }
        out.push(s);
    }
    Ok(out)
}

/// Validate `config.hidden_information_mode`.
/// Absent defaults to `"seat-projected"`; explicit `null` is malformed; any
/// mode other than `"seat-projected"` is explicitly `Unsupported`.
pub(crate) fn read_hidden_information_mode(
    config_map: &BTreeMap<String, Box<RawValue>>,
) -> io::Result<String> {
    let path = "config.hidden_information_mode";
    let Some(raw) = config_map.get(HIDDEN_INFORMATION_MODE_KEY) else {
        return Ok(SEAT_PROJECTED_MODE.to_owned());
    };
    if is_json_null(raw) {
        return Err(malformed(path));
    }
    let mode = parse_exact_string(raw, path)?;
    if mode.is_empty() {
        return Err(malformed(path));
    }
    if mode != SEAT_PROJECTED_MODE {
        return Err(unsupported(path));
    }
    Ok(mode)
}

/// Verify that persisted `state.capabilities` is absent or an empty object `{}`.
/// Any non-empty entry (including raw bearer tokens) is rejected strictly
/// without echoing keys or token values.
pub(crate) fn validate_empty_state_capabilities(raw: Option<&RawValue>) -> io::Result<()> {
    let Some(raw) = raw else {
        return Ok(());
    };
    if is_json_null(raw) {
        return Err(malformed(CAPABILITIES_KEY));
    }
    let map = read_unique_raw_map(raw, CAPABILITIES_KEY)?;
    if !map.is_empty() {
        return Err(malformed(CAPABILITIES_KEY));
    }
    Ok(())
}

/// Read `ref_counters.decision` (defaults to `0` if `ref_counters` or `decision` is omitted).
fn read_decision_counter(verified: &VerifiedCheckpoint) -> io::Result<u64> {
    let Some(raw) = verified.state_member(REF_COUNTERS_KEY) else {
        return Ok(0);
    };
    if is_json_null(raw) {
        return Err(malformed(REF_COUNTERS_KEY));
    }
    let map = read_unique_raw_map(raw, REF_COUNTERS_KEY)?;
    let Some(decision_raw) = map.get("decision") else {
        return Ok(0);
    };
    if is_json_null(decision_raw) {
        return Err(malformed("ref_counters.decision"));
    }
    parse_exact_u64(decision_raw, "ref_counters.decision")
}

/// Read the checkpoint `revision`.
fn read_revision(verified: &VerifiedCheckpoint) -> io::Result<u64> {
    let raw = verified
        .state_member(REVISION_KEY)
        .ok_or_else(|| malformed(REVISION_KEY))?;
    parse_exact_u64(raw, REVISION_KEY)
}

const MULLIGAN_DECLARE_CONTINUATION_KEYS: &[&str] = &["actors", "index", "mulliganers", "round"];

pub(crate) fn validate_mulligan_declare_continuation(
    continuation: &BTreeMap<String, Box<RawValue>>,
    seats: &[String],
    only_actor: &str,
    allowed_actions: &[String],
) -> io::Result<()> {
    if !allowed_actions
        .iter()
        .all(|action| matches!(action.as_str(), "keep" | "mulligan"))
    {
        return Err(malformed("pending_decision.allowed_actions"));
    }
    if continuation.len() != MULLIGAN_DECLARE_CONTINUATION_KEYS.len() {
        return Err(malformed("pending_decision.continuation"));
    }
    for key in continuation.keys() {
        if !MULLIGAN_DECLARE_CONTINUATION_KEYS.contains(&key.as_str()) {
            return Err(malformed(&format!("pending_decision.continuation.{key}")));
        }
    }
    let cont_actors = parse_string_vec(
        &continuation["actors"],
        "pending_decision.continuation.actors",
    )?;
    if cont_actors.is_empty() {
        return Err(malformed("pending_decision.continuation.actors"));
    }
    let mut seen_cont_actors = BTreeSet::new();
    for actor in &cont_actors {
        if !seats.contains(actor) || !seen_cont_actors.insert(actor.as_str()) {
            return Err(malformed("pending_decision.continuation.actors"));
        }
    }
    let index = parse_exact_u64(
        &continuation["index"],
        "pending_decision.continuation.index",
    )?;
    let index_usize = usize::try_from(index)
        .map_err(|_| malformed("pending_decision.continuation.index"))?;
    if cont_actors.get(index_usize).map(String::as_str) != Some(only_actor) {
        return Err(malformed("pending_decision.continuation.index"));
    }
    let mulliganers = parse_string_vec(
        &continuation["mulliganers"],
        "pending_decision.continuation.mulliganers",
    )?;
    let mut seen_mulliganers = BTreeSet::new();
    for seat in &mulliganers {
        if !seen_cont_actors.contains(seat.as_str()) || !seen_mulliganers.insert(seat.as_str()) {
            return Err(malformed("pending_decision.continuation.mulliganers"));
        }
    }
    let round = parse_exact_u64(
        &continuation["round"],
        "pending_decision.continuation.round",
    )?;
    if round == 0 {
        return Err(malformed("pending_decision.continuation.round"));
    }
    Ok(())
}

/// Strictly decode `pending_decision` and reject malformed shapes (`InvalidData`)
/// and unsupported continuation variants (`Unsupported`).
pub(crate) fn read_pending_decision(
    raw: &RawValue,
    seats: &[String],
    state_revision: u64,
    decision_counter: u64,
) -> io::Result<DecisionGroupView> {
    let map = read_unique_raw_map(raw, PENDING_DECISION_KEY)?;
    for key in map.keys() {
        if !DECISION_GROUP_KEYS.contains(&key.as_str()) {
            return Err(malformed(&format!("{PENDING_DECISION_KEY}.{key}")));
        }
    }

    let decision_id_raw = map
        .get("decision_id")
        .ok_or_else(|| malformed("pending_decision.decision_id"))?;
    let decision_id = parse_exact_string(decision_id_raw, "pending_decision.decision_id")?;
    let decision_ordinal = parse_decision_id(&decision_id, "pending_decision.decision_id")?;

    let kind_raw = map
        .get("kind")
        .ok_or_else(|| malformed("pending_decision.kind"))?;
    let kind = parse_exact_string(kind_raw, "pending_decision.kind")?;
    if kind.is_empty() {
        return Err(malformed("pending_decision.kind"));
    }

    let role_raw = map
        .get("role")
        .ok_or_else(|| malformed("pending_decision.role"))?;
    let role = parse_exact_string(role_raw, "pending_decision.role")?;
    if role.is_empty() {
        return Err(malformed("pending_decision.role"));
    }

    let actors_raw = map
        .get("actors")
        .ok_or_else(|| malformed("pending_decision.actors"))?;
    let actors = parse_string_vec(actors_raw, "pending_decision.actors")?;
    if actors.is_empty() {
        return Err(malformed("pending_decision.actors"));
    }
    let mut seen_actors = BTreeSet::new();
    for actor in &actors {
        if !seats.contains(actor) || !seen_actors.insert(actor.as_str()) {
            return Err(malformed("pending_decision.actors"));
        }
    }

    let actions_raw = map
        .get("allowed_actions")
        .ok_or_else(|| malformed("pending_decision.allowed_actions"))?;
    let allowed_actions = parse_string_vec(actions_raw, "pending_decision.allowed_actions")?;
    if allowed_actions.is_empty() {
        return Err(malformed("pending_decision.allowed_actions"));
    }
    let mut seen_actions = BTreeSet::new();
    for action in &allowed_actions {
        if !seen_actions.insert(action.as_str()) {
            return Err(malformed("pending_decision.allowed_actions"));
        }
    }

    let payload_by_actor = match map.get("payload_by_actor") {
        None => BTreeMap::new(),
        Some(raw_payloads) => {
            if is_json_null(raw_payloads) {
                return Err(malformed("pending_decision.payload_by_actor"));
            }
            let entries =
                read_unique_raw_map(raw_payloads, "pending_decision.payload_by_actor")?;
            for (seat, value) in &entries {
                if !seats.contains(seat) {
                    return Err(malformed(&format!(
                        "pending_decision.payload_by_actor.{seat}"
                    )));
                }
                if !value.get().trim().starts_with('{') {
                    return Err(malformed(&format!(
                        "pending_decision.payload_by_actor.{seat}"
                    )));
                }
            }
            entries
        }
    };

    let simultaneous = match map.get("simultaneous") {
        None => false,
        Some(raw_sim) => parse_exact_bool(raw_sim, "pending_decision.simultaneous")?,
    };

    let responses = match map.get("responses") {
        None => BTreeMap::new(),
        Some(raw_resp) => {
            if is_json_null(raw_resp) {
                return Err(malformed("pending_decision.responses"));
            }
            let entries = read_unique_raw_map(raw_resp, "pending_decision.responses")?;
            for (seat, value) in &entries {
                if !seats.contains(seat) {
                    return Err(malformed(&format!("pending_decision.responses.{seat}")));
                }
                if !value.get().trim().starts_with('{') {
                    return Err(malformed(&format!("pending_decision.responses.{seat}")));
                }
            }
            entries
        }
    };

    let continuation = match map.get("continuation") {
        None => BTreeMap::new(),
        Some(raw_cont) => {
            if is_json_null(raw_cont) {
                return Err(malformed("pending_decision.continuation"));
            }
            read_unique_raw_map(raw_cont, "pending_decision.continuation")?
        }
    };

    let created_rev_raw = map
        .get("created_revision")
        .ok_or_else(|| malformed("pending_decision.created_revision"))?;
    let created_revision =
        parse_exact_u64(created_rev_raw, "pending_decision.created_revision")?;

    // Anti-stale and ref-counter parity checks.
    if created_revision != state_revision {
        return Err(malformed("pending_decision.created_revision"));
    }
    if decision_ordinal != decision_counter {
        return Err(malformed("pending_decision.decision_id"));
    }

    // Explicit Unsupported rejections for continuation variants without native core support.
    if kind != "priority" && kind != "mulligan.declare" {
        return Err(unsupported("pending_decision.kind"));
    }
    if role != "pilot" {
        return Err(unsupported("pending_decision.role"));
    }
    if simultaneous {
        return Err(unsupported("pending_decision.simultaneous"));
    }
    if actors.len() != 1 {
        return Err(unsupported("pending_decision.actors"));
    }
    if !responses.is_empty() {
        return Err(unsupported("pending_decision.responses"));
    }
    let only_actor = &actors[0];
    if kind == "priority" {
        if !continuation.is_empty() {
            return Err(unsupported("pending_decision.continuation"));
        }
    } else {
        validate_mulligan_declare_continuation(&continuation, seats, only_actor, &allowed_actions)?;
    }
    if payload_by_actor.keys().any(|seat| seat != only_actor) {
        return Err(unsupported("pending_decision.payload_by_actor"));
    }

    Ok(DecisionGroupView {
        decision_id,
        decision_ordinal,
        kind,
        role,
        actors,
        allowed_actions,
        payload_by_actor,
        simultaneous,
        responses,
        continuation,
        created_revision,
    })
}

/// Strictly decode a single metadata-only capability entry (e.g. from an
/// envelope `active_capabilities` array). Rejects raw bearer `token` fields,
/// stale revisions, `consumed: true`, and extra metadata unsupported by
/// `CheckpointCapability` (`role`, `allowed_actions`, `created_revision`,
/// `consumed`, `Option<actor>` = `null`).
pub(crate) fn read_capability_meta(
    raw: &RawValue,
    path: &str,
    seats: &[String],
    pending: Option<&DecisionGroupView>,
    state_revision: u64,
) -> io::Result<CapabilityMeta> {
    let map = read_unique_raw_map(raw, path)?;
    for key in map.keys() {
        if !CAPABILITY_META_KEYS.contains(&key.as_str()) {
            return Err(malformed(&format!("{path}.{key}")));
        }
    }

    // Raw bearer tokens are strictly forbidden in metadata. Never echo the value.
    if let Some(raw_token) = map.get("token") {
        let token_path = format!("{path}.token");
        if !is_json_null(raw_token) {
            let token = parse_exact_string(raw_token, &token_path)?;
            if !token.is_empty() {
                return Err(malformed(&token_path));
            }
        }
        return Err(malformed(&token_path));
    }

    let id = match map.get("id") {
        None => None,
        Some(raw_id) => {
            let id_path = format!("{path}.id");
            let value = parse_exact_string(raw_id, &id_path)?;
            if value.is_empty() {
                return Err(malformed(&id_path));
            }
            Some(value)
        }
    };

    let decision_id_path = format!("{path}.decision_id");
    let decision_id_raw = map
        .get("decision_id")
        .ok_or_else(|| malformed(&decision_id_path))?;
    let decision_id = parse_exact_string(decision_id_raw, &decision_id_path)?;
    parse_decision_id(&decision_id, &decision_id_path)?;

    let principal_path = format!("{path}.principal");
    let principal_raw = map
        .get("principal")
        .ok_or_else(|| malformed(&principal_path))?;
    let principal = parse_exact_string(principal_raw, &principal_path)?;
    if principal.is_empty() {
        return Err(malformed(&principal_path));
    }

    // `actor`: CheckpointCapability requires non-optional seat string.
    let actor_path = format!("{path}.actor");
    let actor_raw = map.get("actor").ok_or_else(|| malformed(&actor_path))?;
    if is_json_null(actor_raw) {
        return Err(unsupported(&actor_path));
    }
    let actor = parse_exact_string(actor_raw, &actor_path)?;
    if actor.is_empty() || !seats.contains(&actor) {
        return Err(malformed(&actor_path));
    }

    if let Some(decision) = pending {
        if decision_id != decision.decision_id {
            return Err(malformed(&decision_id_path));
        }
        if decision.actors.first().map(String::as_str) != Some(actor.as_str()) {
            return Err(malformed(&actor_path));
        }
    }

    // Extra capability metadata: validate syntax & anti-stale / consumed rules
    // first, then reject explicitly as `Unsupported` because `CheckpointCapability`
    // only persists `id`, `decision_id`, `principal`, and non-optional `actor`.
    let role = match map.get("role") {
        None => None,
        Some(raw_role) => {
            let role_path = format!("{path}.role");
            let value = parse_exact_string(raw_role, &role_path)?;
            if value.is_empty() {
                return Err(malformed(&role_path));
            }
            return Err(unsupported(&role_path));
        }
    };

    let allowed_actions = match map.get("allowed_actions") {
        None => None,
        Some(raw_actions) => {
            let actions_path = format!("{path}.allowed_actions");
            let _actions = parse_string_vec(raw_actions, &actions_path)?;
            return Err(unsupported(&actions_path));
        }
    };

    let created_revision = match map.get("created_revision") {
        None => None,
        Some(raw_rev) => {
            let rev_path = format!("{path}.created_revision");
            let rev = parse_exact_u64(raw_rev, &rev_path)?;
            if rev != state_revision {
                return Err(malformed(&rev_path));
            }
            return Err(unsupported(&rev_path));
        }
    };

    let consumed = match map.get("consumed") {
        None => false,
        Some(raw_consumed) => {
            let consumed_path = format!("{path}.consumed");
            let is_consumed = parse_exact_bool(raw_consumed, &consumed_path)?;
            if is_consumed {
                return Err(malformed(&consumed_path));
            }
            return Err(unsupported(&consumed_path));
        }
    };

    Ok(CapabilityMeta {
        id,
        decision_id,
        principal,
        role,
        actor: Some(actor),
        allowed_actions,
        created_revision,
        consumed,
    })
}

/// Strictly admit the `decisions` continuation fields from a `VerifiedCheckpoint`.
pub(crate) fn read_decisions(
    verified: &VerifiedCheckpoint,
    seats: &[String],
) -> io::Result<AdmittedDecisionEnvelope> {
    if seats.is_empty() {
        return Err(malformed("players"));
    }

    let hidden_information_mode = match verified.state_member("config") {
        None => SEAT_PROJECTED_MODE.to_owned(),
        Some(raw_config) => {
            if is_json_null(raw_config) {
                return Err(malformed("config"));
            }
            let config_map = read_unique_raw_map(raw_config, "config")?;
            read_hidden_information_mode(&config_map)?
        }
    };

    validate_empty_state_capabilities(verified.state_member(CAPABILITIES_KEY))?;

    let revision = read_revision(verified)?;
    let decision_counter = read_decision_counter(verified)?;

    let pending_decision = match verified.state_member(PENDING_DECISION_KEY) {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => Some(read_pending_decision(raw, seats, revision, decision_counter)?),
    };

    Ok(AdmittedDecisionEnvelope {
        hidden_information_mode,
        decision_counter,
        revision,
        pending_decision,
        active_capabilities: Vec::new(),
    })
}
