//! Write-side checkpoint projection, authority delegation, anti-stale checks,
//! and secret-leakage guards for the 18 saved-game v3 `decisions` fields.
//!
//! All checks execute before mutating `draft` or `config_out` so any error
//! leaves both unchanged (rollback-on-error). Raw bearer tokens are never
//! written to `draft`, logged, or echoed in error messages.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _np_rules_native::game::events::ReplacementResumeKind;
use serde_json::{Map, Value, value::RawValue};

use null_priority_record_codec::decision::{PriorityControl, PriorityDecisions};
use null_priority_record_codec::native_record::admission::{
    is_json_null, parse_exact_string, parse_exact_u64, read_unique_raw_map,
};
use null_priority_record_codec::{malformed, unsupported};
use null_priority_record_codec::{CheckpointDraft, VerifiedCheckpoint};

use super::read::{
    AdmittedDecisionEnvelope, CAPABILITIES_KEY, DecisionGroupView, HIDDEN_INFORMATION_MODE_KEY,
    HeldDecisionFamily, LibraryPartitionKind, PENDING_DECISION_KEY, REF_COUNTERS_KEY,
    ReplacementOrderKind, SEAT_PROJECTED_MODE, project_decision_payload_for_viewer,
    validate_empty_state_capabilities, validate_mulligan_declare_continuation,
};

/// Re-validate all `decisions` envelope invariants before mutating a draft
/// or installing runtime priority authority.
pub fn validate_envelope_invariants(env: &AdmittedDecisionEnvelope) -> io::Result<()> {
    if env.hidden_information_mode != SEAT_PROJECTED_MODE {
        return Err(unsupported("config.hidden_information_mode"));
    }

    if let Some(pending) = &env.pending_decision {
        if pending.created_revision != env.revision {
            return Err(malformed("pending_decision.created_revision"));
        }
        if pending.decision_ordinal != env.decision_counter {
            return Err(malformed("pending_decision.decision_id"));
        }
        if pending.kind != "priority" {
            return Err(unsupported("pending_decision.kind"));
        }
        if pending.role != "pilot" {
            return Err(unsupported("pending_decision.role"));
        }
        if pending.simultaneous {
            return Err(unsupported("pending_decision.simultaneous"));
        }
        if pending.actors.len() != 1 {
            return Err(unsupported("pending_decision.actors"));
        }
        if !pending.responses.is_empty() {
            return Err(unsupported("pending_decision.responses"));
        }
        if !pending.continuation.is_empty() {
            return Err(unsupported("pending_decision.continuation"));
        }
    }

    for cap in &env.active_capabilities {
        if cap.consumed {
            return Err(malformed("active_capabilities.consumed"));
        }
        if cap.role.is_some() {
            return Err(unsupported("active_capabilities.role"));
        }
        if cap.allowed_actions.is_some() {
            return Err(unsupported("active_capabilities.allowed_actions"));
        }
        if cap.created_revision.is_some() {
            return Err(unsupported("active_capabilities.created_revision"));
        }
        if cap.actor.is_none() {
            return Err(unsupported("active_capabilities.actor"));
        }
    }

    Ok(())
}

/// Convert a validated `DecisionGroupView` into its canonical JSON object.
fn decision_group_to_value(view: &DecisionGroupView) -> io::Result<Value> {
    let mut obj = Map::new();
    obj.insert(
        "decision_id".to_owned(),
        Value::String(view.decision_id.clone()),
    );
    obj.insert("kind".to_owned(), Value::String(view.kind.clone()));
    obj.insert("role".to_owned(), Value::String(view.role.clone()));
    obj.insert(
        "actors".to_owned(),
        Value::Array(view.actors.iter().cloned().map(Value::String).collect()),
    );
    obj.insert(
        "allowed_actions".to_owned(),
        Value::Array(
            view.allowed_actions
                .iter()
                .cloned()
                .map(Value::String)
                .collect(),
        ),
    );
    let mut payloads = Map::new();
    for (seat, raw) in &view.payload_by_actor {
        let value: Value = serde_json::from_str(raw.get())
            .map_err(|_| malformed(&format!("pending_decision.payload_by_actor.{seat}")))?;
        payloads.insert(seat.clone(), value);
    }
    obj.insert("payload_by_actor".to_owned(), Value::Object(payloads));
    obj.insert("simultaneous".to_owned(), Value::Bool(view.simultaneous));
    obj.insert("responses".to_owned(), Value::Object(Map::new()));
    obj.insert("continuation".to_owned(), Value::Object(Map::new()));
    obj.insert(
        "created_revision".to_owned(),
        Value::from(view.created_revision),
    );
    Ok(Value::Object(obj))
}

/// Apply `env` onto `draft` and `config_out`.
///
/// All checks execute before mutating either output (rollback-on-error).
/// Persisted `state.capabilities` is verified empty and never modified here
/// (owned by `CheckpointDraft::encode_with_capabilities`).
pub fn apply_to_draft(
    env: &AdmittedDecisionEnvelope,
    draft: &mut CheckpointDraft<'_>,
    config_out: &mut BTreeMap<String, Value>,
) -> io::Result<()> {
    validate_envelope_invariants(env)?;
    validate_empty_state_capabilities(draft.state_member(CAPABILITIES_KEY))?;

    let ref_counters_value = match draft.state_member(REF_COUNTERS_KEY) {
        None => {
            let mut map = Map::new();
            map.insert("decision".to_owned(), Value::from(env.decision_counter));
            Value::Object(map)
        }
        Some(raw) => {
            if is_json_null(raw) {
                return Err(malformed(REF_COUNTERS_KEY));
            }
            let raw_map = read_unique_raw_map(raw, REF_COUNTERS_KEY)?;
            let mut obj = Map::new();
            for (k, v) in raw_map {
                let parsed: Value = serde_json::from_str(v.get())
                    .map_err(|_| malformed(&format!("{REF_COUNTERS_KEY}.{k}")))?;
                obj.insert(k, parsed);
            }
            obj.insert("decision".to_owned(), Value::from(env.decision_counter));
            Value::Object(obj)
        }
    };

    let pending_value = match &env.pending_decision {
        None => Value::Null,
        Some(view) => decision_group_to_value(view)?,
    };

    // All validation succeeded — commit mutations.
    draft.set(REF_COUNTERS_KEY, &ref_counters_value)?;
    draft.set(PENDING_DECISION_KEY, &pending_value)?;
    config_out.insert(
        HIDDEN_INFORMATION_MODE_KEY.to_owned(),
        Value::String(env.hidden_information_mode.clone()),
    );
    Ok(())
}

/// Delegate single-pilot priority window restoration directly to
/// `PriorityDecisions::from_checkpoint` after verifying envelope invariants.
pub fn apply_decisions(
    env: &AdmittedDecisionEnvelope,
    verified: &VerifiedCheckpoint,
    control: PriorityControl<'_>,
) -> io::Result<PriorityDecisions> {
    validate_envelope_invariants(env)?;
    validate_empty_state_capabilities(verified.state_member(CAPABILITIES_KEY))?;
    PriorityDecisions::from_checkpoint(verified, control).map_err(|err| match err {
        null_priority_record_codec::decision::DecisionError::UnsupportedDecision => unsupported(PENDING_DECISION_KEY),
        _ => malformed(PENDING_DECISION_KEY),
    })
}

/// Validate out-of-turn `concede_self` authority rules:
/// - `role == "pilot"`
/// - `principal == format!("pilot:{actor}")`
/// - `allowed_actions == ["concede_self"]`
/// - `created_revision + 1 == state_revision` (anti-stale)
pub fn validate_concede_authority(
    principal: &str,
    actor: &str,
    role: &str,
    allowed_actions: &[String],
    created_revision: u64,
    state_revision: u64,
) -> io::Result<()> {
    if actor.is_empty() {
        return Err(malformed("active_capabilities.actor"));
    }
    if role != "pilot" {
        return Err(unsupported("active_capabilities.role"));
    }
    if principal.strip_prefix("pilot:") != Some(actor) {
        return Err(malformed("active_capabilities.principal"));
    }
    if allowed_actions.len() != 1 || allowed_actions[0] != "concede_self" {
        return Err(malformed("active_capabilities.allowed_actions"));
    }
    if created_revision.checked_add(1) != Some(state_revision) {
        return Err(malformed("active_capabilities.created_revision"));
    }
    Ok(())
}

/// Parse a closed JSON array of non-empty unique strings from a raw map value.
fn parse_unique_string_array(raw: &RawValue, path: &str) -> io::Result<Vec<String>> {
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed(path));
    }
    let items: Vec<Box<RawValue>> = serde_json::from_str(text).map_err(|_| malformed(path))?;
    let mut seen = BTreeSet::new();
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let s = parse_exact_string(&item, path)?;
        if s.is_empty() || !seen.insert(s.clone()) {
            return Err(malformed(path));
        }
        out.push(s);
    }
    Ok(out)
}

/// Validate a `replacement.order` continuation header (damage, destruction,
/// zone, or any of the 12 `ReplacementResumeKind` tags) with strict root-event,
/// actor, and accepted-prefix uniqueness checks.
pub fn validate_replacement_order_resume(
    continuation: &BTreeMap<String, Box<RawValue>>,
    seats: &[String],
) -> io::Result<ReplacementOrderKind> {
    let kind = if let Some(raw_tag) = continuation.get("resume_kind") {
        let tag = parse_exact_string(raw_tag, "pending_decision.continuation.resume_kind")?;
        match tag.as_str() {
            "damage" => ReplacementOrderKind::Damage,
            "destruction" => ReplacementOrderKind::Destruction,
            "zone" => ReplacementOrderKind::Zone,
            other => {
                let resume = ReplacementResumeKind::from_tag(other)
                    .map_err(|_| unsupported("pending_decision.continuation.resume_kind"))?;
                ReplacementOrderKind::Resume(resume)
            }
        }
    } else {
        return Err(malformed("pending_decision.continuation.resume_kind"));
    };

    let root_event = parse_exact_u64(
        continuation
            .get("root_event")
            .ok_or_else(|| malformed("pending_decision.continuation.root_event"))?,
        "pending_decision.continuation.root_event",
    )?;
    if root_event == 0 {
        return Err(malformed("pending_decision.continuation.root_event"));
    }

    if let Some(raw_actor) = continuation.get("actor") {
        let actor = parse_exact_string(raw_actor, "pending_decision.continuation.actor")?;
        if !seats.contains(&actor) {
            return Err(malformed("pending_decision.continuation.actor"));
        }
    }

    if let Some(raw_accepted) = continuation.get("accepted") {
        let text = raw_accepted.get().trim();
        if !text.starts_with('[') {
            return Err(malformed("pending_decision.continuation.accepted"));
        }
        let entries: Vec<Box<RawValue>> = serde_json::from_str(text)
            .map_err(|_| malformed("pending_decision.continuation.accepted"))?;
        let mut seen = BTreeSet::new();
        for entry in entries {
            let key = entry.get().trim().to_owned();
            if key.is_empty() || !seen.insert(key) {
                return Err(malformed("pending_decision.continuation.accepted"));
            }
        }
    }

    Ok(kind)
}

/// Validate a `Surveil` / `Explore` / `Scry` / `Search` partition reply against
/// the exact issued candidate list.
/// - `Surveil` / `Explore`: exact bijection across `{"top", "graveyard"}`.
/// - `Scry`: exact bijection across `{"top", "bottom"}`.
/// - `Search`: duplicate-free subset of `inspected` across legal destination buckets.
pub fn validate_library_partition_reply(
    kind: LibraryPartitionKind,
    inspected: &[String],
    buckets: &BTreeMap<String, Vec<String>>,
) -> io::Result<()> {
    let (allowed, require_bijection): (&[&str], bool) = match kind {
        LibraryPartitionKind::Surveil | LibraryPartitionKind::Explore => {
            (&["top", "graveyard"], true)
        }
        LibraryPartitionKind::Scry => (&["top", "bottom"], true),
        LibraryPartitionKind::Search => {
            (&["hand", "battlefield", "graveyard", "top", "exile"], false)
        }
    };
    let issued: BTreeSet<&str> = inspected.iter().map(String::as_str).collect();
    let mut assigned = BTreeSet::new();

    for (bucket, cards) in buckets {
        if !allowed.contains(&bucket.as_str()) {
            return Err(malformed("library_partition.bucket"));
        }
        for card in cards {
            if !issued.contains(card.as_str()) {
                return Err(malformed("library_partition.foreign_card"));
            }
            if !assigned.insert(card.as_str()) {
                return Err(malformed("library_partition.duplicate_card"));
            }
        }
    }

    if require_bijection && assigned.len() != issued.len() {
        return Err(malformed("library_partition.incomplete_partition"));
    }

    Ok(())
}

/// Validate held decision invariants across all 11 supported families before
/// restoring a held decision onto live state. Rejects stale headers, foreign
/// actors, raw bearer tokens, and malformed family continuations.
pub fn validate_held_decision_restore(
    view: &DecisionGroupView,
    family: HeldDecisionFamily,
    seats: &[String],
    state_revision: u64,
    decision_counter: u64,
) -> io::Result<()> {
    if view.created_revision != state_revision {
        return Err(malformed("pending_decision.created_revision"));
    }
    if view.decision_ordinal != decision_counter {
        return Err(malformed("pending_decision.decision_id"));
    }
    if view.role != "pilot" {
        return Err(unsupported("pending_decision.role"));
    }
    if view.actors.is_empty() || view.actors.iter().any(|s| !seats.contains(s)) {
        return Err(malformed("pending_decision.actors"));
    }
    if view.continuation.contains_key("token") {
        return Err(malformed("pending_decision.continuation.token"));
    }
    for (seat, raw_payload) in &view.payload_by_actor {
        let pmap = read_unique_raw_map(raw_payload, &format!("pending_decision.payload.{seat}"))?;
        if pmap.contains_key("token") {
            return Err(malformed("pending_decision.payload.token"));
        }
    }

    match family {
        HeldDecisionFamily::Priority => {
            if view.simultaneous
                || view.actors.len() != 1
                || !view.responses.is_empty()
                || !view.continuation.is_empty()
            {
                return Err(unsupported("pending_decision.priority"));
            }
            Ok(())
        }
        HeldDecisionFamily::MulliganDeclare => {
            if view.simultaneous || view.actors.len() != 1 || !view.responses.is_empty() {
                return Err(unsupported("pending_decision.mulligan_declare"));
            }
            validate_mulligan_declare_continuation(
                &view.continuation,
                seats,
                &view.actors[0],
                &view.allowed_actions,
            )
        }
        HeldDecisionFamily::OptionalEffect => {
            if view.simultaneous || view.actors.len() != 1 {
                return Err(unsupported("pending_decision.actors"));
            }
            if !view
                .allowed_actions
                .iter()
                .all(|a| matches!(a.as_str(), "apply" | "decline"))
            {
                return Err(malformed("pending_decision.allowed_actions"));
            }
            Ok(())
        }
        HeldDecisionFamily::OptionalManaPayment => {
            if view.simultaneous || view.actors.len() != 1 {
                return Err(unsupported("pending_decision.actors"));
            }
            if !view
                .allowed_actions
                .iter()
                .all(|a| matches!(a.as_str(), "pay" | "decline"))
            {
                return Err(malformed("pending_decision.allowed_actions"));
            }
            if let Some(payer_raw) = view.continuation.get("payer") {
                let payer = parse_exact_string(payer_raw, "pending_decision.continuation.payer")?;
                if view.actors.first().map(String::as_str) != Some(payer.as_str()) {
                    return Err(malformed("pending_decision.continuation.payer"));
                }
            }
            Ok(())
        }
        HeldDecisionFamily::ReplacementOrder(expected_kind) => {
            if view.simultaneous || view.actors.len() != 1 {
                return Err(unsupported("pending_decision.actors"));
            }
            let resumed_kind = validate_replacement_order_resume(&view.continuation, seats)?;
            if resumed_kind != expected_kind {
                return Err(malformed("pending_decision.continuation.resume_kind"));
            }
            if let Some(raw_actor) = view.continuation.get("actor") {
                let actor = parse_exact_string(raw_actor, "pending_decision.continuation.actor")?;
                if actor != view.actors[0] {
                    return Err(malformed("pending_decision.continuation.actor"));
                }
            }
            Ok(())
        }
        HeldDecisionFamily::LibraryPartition(_) => {
            if view.simultaneous || view.actors.len() != 1 {
                return Err(unsupported("pending_decision.actors"));
            }
            let inspected_raw = view
                .continuation
                .get("inspected")
                .ok_or_else(|| malformed("pending_decision.continuation.inspected"))?;
            let _ = parse_unique_string_array(
                inspected_raw,
                "pending_decision.continuation.inspected",
            )?;
            Ok(())
        }
        HeldDecisionFamily::ChooseCardsApnap => {
            let order_raw = view
                .continuation
                .get("apnap_order")
                .ok_or_else(|| malformed("pending_decision.continuation.apnap_order"))?;
            let order =
                parse_unique_string_array(order_raw, "pending_decision.continuation.apnap_order")?;
            if order.is_empty() || order.iter().any(|s| !seats.contains(s)) {
                return Err(malformed("pending_decision.continuation.apnap_order"));
            }
            if view.actors.iter().any(|s| !order.contains(s)) {
                return Err(malformed("pending_decision.actors"));
            }
            if let Some(op_raw) = view.continuation.get("operation") {
                let op = parse_exact_string(op_raw, "pending_decision.continuation.operation")?;
                if !matches!(op.as_str(), "discard" | "sacrifice" | "hand_inspect") {
                    return Err(malformed("pending_decision.continuation.operation"));
                }
            }
            let min = parse_exact_u64(
                view.continuation
                    .get("min")
                    .ok_or_else(|| malformed("pending_decision.continuation.min"))?,
                "pending_decision.continuation.min",
            )?;
            let max = parse_exact_u64(
                view.continuation
                    .get("max")
                    .ok_or_else(|| malformed("pending_decision.continuation.max"))?,
                "pending_decision.continuation.max",
            )?;
            if min > max {
                return Err(malformed("pending_decision.continuation.max"));
            }
            Ok(())
        }
        HeldDecisionFamily::MadnessCastChoice => {
            if view.simultaneous || view.actors.len() != 1 {
                return Err(unsupported("pending_decision.actors"));
            }
            if !view
                .allowed_actions
                .iter()
                .all(|a| matches!(a.as_str(), "cast" | "decline"))
            {
                return Err(malformed("pending_decision.allowed_actions"));
            }
            let card_raw = view
                .continuation
                .get("card_object_id")
                .ok_or_else(|| malformed("pending_decision.continuation.card_object_id"))?;
            let card_id =
                parse_exact_string(card_raw, "pending_decision.continuation.card_object_id")?;
            if card_id.is_empty() {
                return Err(malformed("pending_decision.continuation.card_object_id"));
            }
            Ok(())
        }
        HeldDecisionFamily::MadnessDiscard => {
            if view.simultaneous || view.actors.len() != 1 {
                return Err(unsupported("pending_decision.actors"));
            }
            if !view
                .allowed_actions
                .iter()
                .all(|a| matches!(a.as_str(), "exile" | "graveyard" | "apply" | "decline"))
            {
                return Err(malformed("pending_decision.allowed_actions"));
            }
            let card_raw = view
                .continuation
                .get("card_object_id")
                .ok_or_else(|| malformed("pending_decision.continuation.card_object_id"))?;
            let card_id =
                parse_exact_string(card_raw, "pending_decision.continuation.card_object_id")?;
            if card_id.is_empty() {
                return Err(malformed("pending_decision.continuation.card_object_id"));
            }
            Ok(())
        }
        HeldDecisionFamily::ChooseSiegeMode => {
            if view.simultaneous || view.actors.len() != 1 {
                return Err(unsupported("pending_decision.actors"));
            }
            let battle_raw = view
                .continuation
                .get("battle_object_id")
                .ok_or_else(|| malformed("pending_decision.continuation.battle_object_id"))?;
            let battle_id =
                parse_exact_string(battle_raw, "pending_decision.continuation.battle_object_id")?;
            if battle_id.is_empty() {
                return Err(malformed("pending_decision.continuation.battle_object_id"));
            }
            if let Some(modes_raw) = view.continuation.get("modes") {
                let modes =
                    parse_unique_string_array(modes_raw, "pending_decision.continuation.modes")?;
                if modes.is_empty() {
                    return Err(malformed("pending_decision.continuation.modes"));
                }
            }
            Ok(())
        }
        HeldDecisionFamily::BattleProtector => {
            if view.simultaneous || view.actors.len() != 1 {
                return Err(unsupported("pending_decision.actors"));
            }
            let battle_raw = view
                .continuation
                .get("battle_object_id")
                .ok_or_else(|| malformed("pending_decision.continuation.battle_object_id"))?;
            let battle_id =
                parse_exact_string(battle_raw, "pending_decision.continuation.battle_object_id")?;
            if battle_id.is_empty() {
                return Err(malformed("pending_decision.continuation.battle_object_id"));
            }
            let cand_raw = view
                .continuation
                .get("protector_candidates")
                .ok_or_else(|| malformed("pending_decision.continuation.protector_candidates"))?;
            let candidates = parse_unique_string_array(
                cand_raw,
                "pending_decision.continuation.protector_candidates",
            )?;
            let controller = view.actors[0].as_str();
            if candidates.is_empty()
                || candidates
                    .iter()
                    .any(|s| s == controller || !seats.contains(s))
            {
                return Err(malformed(
                    "pending_decision.continuation.protector_candidates",
                ));
            }
            Ok(())
        }
        HeldDecisionFamily::ControlledAttachmentSet => {
            if view.simultaneous || view.actors.len() != 1 {
                return Err(unsupported("pending_decision.actors"));
            }
            let recipient_raw = view
                .continuation
                .get("recipient")
                .ok_or_else(|| malformed("pending_decision.continuation.recipient"))?;
            let recipient =
                parse_exact_string(recipient_raw, "pending_decision.continuation.recipient")?;
            if recipient.is_empty() {
                return Err(malformed("pending_decision.continuation.recipient"));
            }
            let cand_raw = view
                .continuation
                .get("candidates")
                .ok_or_else(|| malformed("pending_decision.continuation.candidates"))?;
            let _ = parse_unique_string_array(
                cand_raw,
                "pending_decision.continuation.candidates",
            )?;
            Ok(())
        }
        HeldDecisionFamily::AttackTax => {
            if view.simultaneous || view.actors.len() != 1 {
                return Err(unsupported("pending_decision.actors"));
            }
            if !view
                .allowed_actions
                .iter()
                .all(|a| matches!(a.as_str(), "pay" | "decline"))
            {
                return Err(malformed("pending_decision.allowed_actions"));
            }
            let tax_raw = view
                .continuation
                .get("tax_amount")
                .ok_or_else(|| malformed("pending_decision.continuation.tax_amount"))?;
            let tax = parse_exact_u64(tax_raw, "pending_decision.continuation.tax_amount")?;
            if tax == 0 {
                return Err(malformed("pending_decision.continuation.tax_amount"));
            }
            Ok(())
        }
        HeldDecisionFamily::ReplacementChoice
        | HeldDecisionFamily::DrawReplacement
        | HeldDecisionFamily::SbaChoice
        | HeldDecisionFamily::ZoneChoice
        | HeldDecisionFamily::ModeSelection
        | HeldDecisionFamily::CostSlots
        | HeldDecisionFamily::AllocatedAmounts
        | HeldDecisionFamily::EquipGrant
        | HeldDecisionFamily::BlockOnly
        | HeldDecisionFamily::AttackAim
        | HeldDecisionFamily::CombatPrompt => {
            if view.simultaneous || view.actors.len() != 1 {
                return Err(unsupported("pending_decision.actors"));
            }
            Ok(())
        }
    }
}

/// Strictly validate an incoming reply to a held decision, rejecting stale
/// headers, unauthorized actors, forged actions, duplicate keys, and
/// out-of-domain selections.
pub fn validate_held_decision_reply(
    view: &DecisionGroupView,
    family: HeldDecisionFamily,
    state_revision: u64,
    decision_counter: u64,
    actor: &str,
    action: &str,
    reply_raw: &RawValue,
) -> io::Result<()> {
    if view.created_revision != state_revision || view.decision_ordinal != decision_counter {
        return Err(malformed("decision_reply.stale_header"));
    }
    if !view.actors.iter().any(|seat| seat == actor) {
        return Err(malformed("decision_reply.unauthorized_actor"));
    }
    if !view.allowed_actions.iter().any(|allowed| allowed == action) {
        return Err(malformed("decision_reply.forged_action"));
    }
    let reply_map = read_unique_raw_map(reply_raw, "decision_reply")?;
    if let Some(reply_id_raw) = reply_map.get("decision_id") {
        let reply_id = parse_exact_string(reply_id_raw, "decision_reply.decision_id")?;
        if reply_id != view.decision_id {
            return Err(malformed("decision_reply.decision_id"));
        }
    }

    match family {
        HeldDecisionFamily::BattleProtector => {
            let chosen_raw = reply_map
                .get("protector")
                .ok_or_else(|| malformed("decision_reply.protector"))?;
            let chosen = parse_exact_string(chosen_raw, "decision_reply.protector")?;
            if chosen == actor {
                return Err(malformed("decision_reply.protector"));
            }
            if let Some(cand_raw) = view.continuation.get("protector_candidates") {
                let candidates = parse_unique_string_array(
                    cand_raw,
                    "pending_decision.continuation.protector_candidates",
                )?;
                if !candidates.contains(&chosen) {
                    return Err(malformed("decision_reply.protector"));
                }
            }
        }
        HeldDecisionFamily::ControlledAttachmentSet => {
            let sel_raw = reply_map
                .get("selected")
                .ok_or_else(|| malformed("decision_reply.selected"))?;
            let selected = parse_unique_string_array(sel_raw, "decision_reply.selected")?;
            if let Some(cand_raw) = view.continuation.get("candidates") {
                let candidates = parse_unique_string_array(
                    cand_raw,
                    "pending_decision.continuation.candidates",
                )?;
                if selected.iter().any(|id| !candidates.contains(id)) {
                    return Err(malformed("decision_reply.selected"));
                }
            }
        }
        HeldDecisionFamily::ChooseCardsApnap => {
            let sel_raw = reply_map
                .get("selected")
                .ok_or_else(|| malformed("decision_reply.selected"))?;
            let selected = parse_unique_string_array(sel_raw, "decision_reply.selected")?;
            let min = parse_exact_u64(
                view.continuation
                    .get("min")
                    .ok_or_else(|| malformed("pending_decision.continuation.min"))?,
                "pending_decision.continuation.min",
            )?;
            let max = parse_exact_u64(
                view.continuation
                    .get("max")
                    .ok_or_else(|| malformed("pending_decision.continuation.max"))?,
                "pending_decision.continuation.max",
            )?;
            let count = selected.len() as u64;
            if count < min || count > max {
                return Err(malformed("decision_reply.selected"));
            }
            if let Some(cand_raw) = view.continuation.get("candidates") {
                let candidates = parse_unique_string_array(
                    cand_raw,
                    "pending_decision.continuation.candidates",
                )?;
                if selected.iter().any(|id| !candidates.contains(id)) {
                    return Err(malformed("decision_reply.selected"));
                }
            }
        }
        HeldDecisionFamily::MadnessCastChoice => {
            if action == "cast" || reply_map.contains_key("card_object_id") {
                let card_raw = reply_map
                    .get("card_object_id")
                    .ok_or_else(|| malformed("decision_reply.card_object_id"))?;
                let chosen_card =
                    parse_exact_string(card_raw, "decision_reply.card_object_id")?;
                let expected = view
                    .continuation
                    .get("card_object_id")
                    .ok_or_else(|| malformed("pending_decision.continuation.card_object_id"))?;
                let expected_str =
                    parse_exact_string(expected, "pending_decision.continuation.card_object_id")?;
                if chosen_card != expected_str {
                    return Err(malformed("decision_reply.card_object_id"));
                }
            }
        }
        HeldDecisionFamily::MadnessDiscard => {
            if let Some(dest_raw) = reply_map.get("destination") {
                let dest = parse_exact_string(dest_raw, "decision_reply.destination")?;
                if !matches!(dest.as_str(), "exile" | "graveyard") {
                    return Err(malformed("decision_reply.destination"));
                }
            }
        }
        HeldDecisionFamily::ChooseSiegeMode => {
            let mode_raw = reply_map
                .get("mode")
                .ok_or_else(|| malformed("decision_reply.mode"))?;
            let mode = parse_exact_string(mode_raw, "decision_reply.mode")?;
            if mode.is_empty() {
                return Err(malformed("decision_reply.mode"));
            }
            if let Some(modes_raw) = view.continuation.get("modes") {
                let modes =
                    parse_unique_string_array(modes_raw, "pending_decision.continuation.modes")?;
                if !modes.contains(&mode) {
                    return Err(malformed("decision_reply.mode"));
                }
            }
        }
        HeldDecisionFamily::ReplacementOrder(_) => {
            if let Some(choice_raw) = reply_map.get("choice") {
                let choice = parse_exact_string(choice_raw, "decision_reply.choice")?;
                if !matches!(choice.as_str(), "apply" | "decline") {
                    return Err(malformed("decision_reply.choice"));
                }
            }
        }
        HeldDecisionFamily::AttackTax if action == "pay" => {
            let paid_raw = reply_map
                .get("paid_amount")
                .ok_or_else(|| malformed("decision_reply.paid_amount"))?;
            let paid = parse_exact_u64(paid_raw, "decision_reply.paid_amount")?;
            let required = parse_exact_u64(
                view.continuation
                    .get("tax_amount")
                    .ok_or_else(|| malformed("pending_decision.continuation.tax_amount"))?,
                "pending_decision.continuation.tax_amount",
            )?;
            if paid != required {
                return Err(malformed("decision_reply.paid_amount"));
            }
        }
        HeldDecisionFamily::LibraryPartition(part_kind) => {
            let buckets_raw = reply_map
                .get("buckets")
                .ok_or_else(|| malformed("decision_reply.buckets"))?;
            let inspected = parse_unique_string_array(
                view.continuation
                    .get("inspected")
                    .ok_or_else(|| malformed("pending_decision.continuation.inspected"))?,
                "pending_decision.continuation.inspected",
            )?;
            let bucket_map_raw = read_unique_raw_map(buckets_raw, "decision_reply.buckets")?;
            let mut buckets = BTreeMap::new();
            for (bucket, cards_raw) in bucket_map_raw {
                let cards =
                    parse_unique_string_array(&cards_raw, "decision_reply.buckets[]")?;
                buckets.insert(bucket, cards);
            }
            validate_library_partition_reply(part_kind, &inspected, &buckets)?;
        }
        _ => {}
    }

    Ok(())
}

/// Guard verifying none of `foreign_secrets` appear in the payload projected
/// for `viewer`. Never echoes secret values on failure.
pub fn assert_no_cross_actor_payload_leak(
    view: &DecisionGroupView,
    viewer: &str,
    foreign_secrets: &[&str],
) -> io::Result<()> {
    let Some(projected) = project_decision_payload_for_viewer(view, viewer) else {
        return Ok(());
    };
    assert_no_secret_leakage(projected.get().as_bytes(), foreign_secrets)
}

/// Guard verifying that none of the provided synthetic bearer tokens appear
/// anywhere in encoded checkpoint bytes. Never echoes the token on failure.
pub fn assert_no_secret_leakage(
    encoded: &[u8],
    synthetic_tokens: &[&str],
) -> io::Result<()> {
    for token in synthetic_tokens {
        if token.is_empty() {
            continue;
        }
        let needle = token.as_bytes();
        if encoded
            .windows(needle.len())
            .any(|window| window == needle)
        {
            return Err(malformed(CAPABILITIES_KEY));
        }
    }
    Ok(())
}
