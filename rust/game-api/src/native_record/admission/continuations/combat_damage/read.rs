//! Strict fail-closed reader for the 12 `combat_damage` continuation fields on
//! `state.combat`:
//! 1. `damage_assignments`
//! 2. `damage_sequence_id`
//! 3. `damage_step_index`
//! 4. `damage_step_initialized`
//! 5. `first_strike_step`
//! 6. `ordinary_second_damage_combatants`
//! 7. `no_combat_damage_attackers`
//! 8. `blocking_requirements`
//! 9. `attack_bands`
//! 10. `attack_requirements`
//! 11. `required_attackers`
//! 12. `required_attacker_identities`
//!
//! Reuses `crate::native_record::admission` strict JSON codecs and
//! `crate::native_record::admission::combat::read::{ParticipantIncarnation, VerifiedBand}`.
//! Zero `serde_json::Value` catch-alls; no parallel game state model.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::combat::read::{ParticipantIncarnation, VerifiedBand};
use crate::native_record::admission::{
    is_json_null, parse_exact_bool, parse_exact_string, parse_exact_u64, read_unique_raw_map,
};
use crate::native_record_state::malformed;

/// Closed wire representation of `ContinuousObjectIdentity`
/// (`quorune/continuous_effect_values.py`).
#[derive(Clone, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub(crate) struct ContinuousObjectIdentityWire {
    pub(crate) object_id: String,
    pub(crate) logical_object_id: String,
}

/// Closed wire representation of `ResolvedBlockingRequirement` v1 / v2
/// (`quorune/blocking_requirement_model.py`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct VerifiedBlockingRequirement {
    pub(crate) schema_version: u64,
    pub(crate) requirement_id: String,
    pub(crate) attacker: ContinuousObjectIdentityWire,
    pub(crate) blocker: Option<ContinuousObjectIdentityWire>,
}

/// Lossless raw JSON object row for one legacy `CombatState.damage_assignments`
/// entry (avoids `serde_json::Value` while preserving exact field JSON).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct RawDamageAssignmentRow {
    pub(crate) entries: BTreeMap<String, String>,
}

/// Validated wire snapshot for the 12 `combat_damage` continuation fields.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct CombatDamageContinuationInput {
    pub(crate) damage_sequence_id: Option<String>,
    pub(crate) damage_step_index: u64,
    pub(crate) damage_step_initialized: bool,
    pub(crate) first_strike_step: bool,
    pub(crate) ordinary_second_damage_combatants: Vec<String>,
    pub(crate) damage_assignments: Vec<RawDamageAssignmentRow>,
    pub(crate) no_combat_damage_attackers: Vec<String>,
    pub(crate) blocking_requirements: Vec<VerifiedBlockingRequirement>,
    pub(crate) attack_bands: Vec<VerifiedBand>,
    pub(crate) attack_requirements: Vec<ContinuousObjectIdentityWire>,
    pub(crate) required_attackers: Vec<String>,
    pub(crate) required_attacker_identities: Vec<String>,
}

/// Read and strictly validate all 12 `combat_damage` continuation fields from
/// `verified.state_member("combat")`.
pub(crate) fn read_combat_damage_continuation(
    verified: &VerifiedCheckpoint,
) -> io::Result<CombatDamageContinuationInput> {
    let Some(combat_raw) = verified.state_member("combat") else {
        return Ok(CombatDamageContinuationInput::default());
    };
    if is_json_null(combat_raw) {
        return Ok(CombatDamageContinuationInput::default());
    }
    let map = read_unique_raw_map(combat_raw, "state.combat")?;

    let damage_sequence_id = match map.get("damage_sequence_id").map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => Some(parse_nonempty_string(
            raw,
            "state.combat.damage_sequence_id",
        )?),
    };

    let damage_step_index = match map.get("damage_step_index").map(Box::as_ref) {
        None => 0,
        Some(raw) => parse_exact_u64(raw, "state.combat.damage_step_index")?,
    };

    let damage_step_initialized = match map.get("damage_step_initialized").map(Box::as_ref) {
        None => false,
        Some(raw) => parse_exact_bool(raw, "state.combat.damage_step_initialized")?,
    };

    let first_strike_step = match map.get("first_strike_step").map(Box::as_ref) {
        None => false,
        Some(raw) => parse_exact_bool(raw, "state.combat.first_strike_step")?,
    };

    let ordinary_second_damage_combatants = match map
        .get("ordinary_second_damage_combatants")
        .map(Box::as_ref)
    {
        None => Vec::new(),
        Some(raw) => parse_nonempty_string_array(
            raw,
            "state.combat.ordinary_second_damage_combatants",
        )?,
    };

    let damage_assignments = match map.get("damage_assignments").map(Box::as_ref) {
        None => Vec::new(),
        Some(raw) => parse_damage_assignments(raw, "state.combat.damage_assignments")?,
    };

    let no_combat_damage_attackers = match map.get("no_combat_damage_attackers").map(Box::as_ref) {
        None => Vec::new(),
        Some(raw) => parse_sorted_unique_nonempty_strings(
            raw,
            "state.combat.no_combat_damage_attackers",
        )?,
    };

    let blocking_requirements = match map.get("blocking_requirements").map(Box::as_ref) {
        None => Vec::new(),
        Some(raw) => parse_blocking_requirements(raw, "state.combat.blocking_requirements")?,
    };

    let attack_bands = match map.get("attack_bands").map(Box::as_ref) {
        None => Vec::new(),
        Some(raw) => parse_attack_bands(raw, "state.combat.attack_bands")?,
    };

    let attack_requirements = match map.get("attack_requirements").map(Box::as_ref) {
        None => Vec::new(),
        Some(raw) => parse_attack_requirements(raw, "state.combat.attack_requirements")?,
    };

    let required_attackers = match map.get("required_attackers").map(Box::as_ref) {
        None => Vec::new(),
        Some(raw) => {
            parse_sorted_unique_nonempty_strings(raw, "state.combat.required_attackers")?
        }
    };

    let required_attacker_identities =
        match map.get("required_attacker_identities").map(Box::as_ref) {
            None => Vec::new(),
            Some(raw) => parse_sorted_unique_nonempty_strings(
                raw,
                "state.combat.required_attacker_identities",
            )?,
        };

    let input = CombatDamageContinuationInput {
        damage_sequence_id,
        damage_step_index,
        damage_step_initialized,
        first_strike_step,
        ordinary_second_damage_combatants,
        damage_assignments,
        no_combat_damage_attackers,
        blocking_requirements,
        attack_bands,
        attack_requirements,
        required_attackers,
        required_attacker_identities,
    };
    validate_damage_step_invariants(&input)?;
    Ok(input)
}

/// Validate all cross-field invariants on a `CombatDamageContinuationInput`
/// before restoring or writing a checkpoint.
pub(crate) fn validate_damage_step_invariants(
    input: &CombatDamageContinuationInput,
) -> io::Result<()> {
    if let Some(seq_id) = &input.damage_sequence_id
        && seq_id.is_empty()
    {
        return Err(malformed("state.combat.damage_sequence_id"));
    }

    if input.damage_step_index > 1 {
        return Err(malformed("state.combat.damage_step_index"));
    }

    if !input.damage_step_initialized {
        if input.damage_step_index != 0 {
            return Err(malformed("state.combat.damage_step_index"));
        }
        if input.first_strike_step {
            return Err(malformed("state.combat.first_strike_step"));
        }
        if !input.damage_assignments.is_empty() {
            return Err(malformed("state.combat.damage_assignments"));
        }
        if !input.ordinary_second_damage_combatants.is_empty() {
            return Err(malformed("state.combat.ordinary_second_damage_combatants"));
        }
    } else {
        // Real stock Python `(damage_step_index, first_strike_step)` pairs:
        // - `(0, false)`: initialized ordinary-only step
        // - `(0, true)`: first-strike damage step
        // - `(1, true)`: ordinary damage step following first strike
        match (input.damage_step_index, input.first_strike_step) {
            (0, false) => {
                if !input.ordinary_second_damage_combatants.is_empty() {
                    return Err(malformed("state.combat.ordinary_second_damage_combatants"));
                }
            }
            (0, true) | (1, true) => {}
            _ => return Err(malformed("state.combat.damage_step_index")),
        }
    }

    if input
        .ordinary_second_damage_combatants
        .iter()
        .any(String::is_empty)
    {
        return Err(malformed("state.combat.ordinary_second_damage_combatants"));
    }

    validate_sorted_unique_strings(
        &input.no_combat_damage_attackers,
        "state.combat.no_combat_damage_attackers",
    )?;
    validate_sorted_unique_strings(
        &input.required_attackers,
        "state.combat.required_attackers",
    )?;
    validate_sorted_unique_strings(
        &input.required_attacker_identities,
        "state.combat.required_attacker_identities",
    )?;
    validate_blocking_requirements(&input.blocking_requirements)?;
    validate_attack_bands(&input.attack_bands)?;
    validate_attack_requirements(&input.attack_requirements)?;

    Ok(())
}

/// Strictly parse `state.combat.attack_bands` matching the closed
/// `quorune/banding_model.py` schema and rejecting unsorted bands or members.
pub(crate) fn parse_attack_bands(raw: &RawValue, path: &str) -> io::Result<Vec<VerifiedBand>> {
    let items = read_raw_array(raw, path)?;
    let mut bands = Vec::with_capacity(items.len());
    let mut global_members = BTreeSet::new();

    for (idx, item) in items.iter().enumerate() {
        let band_path = format!("{path}[{idx}]");
        let band_map = read_unique_raw_map(item.as_ref(), &band_path)?;
        require_exact_keys(&band_map, &["members"], &band_path)?;

        let members_path = format!("{band_path}.members");
        let member_items = read_raw_array(band_map["members"].as_ref(), &members_path)?;
        if member_items.is_empty() {
            return Err(malformed(&members_path));
        }

        let mut members = Vec::with_capacity(member_items.len());
        let mut band_object_ids = BTreeSet::new();
        for (m_idx, member_raw) in member_items.iter().enumerate() {
            let member_path = format!("{members_path}[{m_idx}]");
            let identity = parse_continuous_object_identity(member_raw.as_ref(), &member_path)?;
            if !band_object_ids.insert(identity.object_id.clone())
                || !global_members.insert(identity.object_id.clone())
            {
                return Err(malformed(&member_path));
            }
            members.push(ParticipantIncarnation {
                object_id: identity.object_id,
                logical_object_id: identity.logical_object_id,
            });
        }
        if members.windows(2).any(|pair| pair[0] >= pair[1]) {
            return Err(malformed(&members_path));
        }
        bands.push(VerifiedBand { members });
    }

    if bands
        .windows(2)
        .any(|pair| pair[0].members >= pair[1].members)
    {
        return Err(malformed(path));
    }
    Ok(bands)
}

fn parse_damage_assignments(
    raw: &RawValue,
    path: &str,
) -> io::Result<Vec<RawDamageAssignmentRow>> {
    let items = read_raw_array(raw, path)?;
    let mut rows = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let row_path = format!("{path}[{idx}]");
        let map = read_unique_raw_map(item.as_ref(), &row_path)?;
        let entries = map
            .into_iter()
            .map(|(key, val)| (key, val.get().trim().to_owned()))
            .collect();
        rows.push(RawDamageAssignmentRow { entries });
    }
    Ok(rows)
}

fn parse_blocking_requirements(
    raw: &RawValue,
    path: &str,
) -> io::Result<Vec<VerifiedBlockingRequirement>> {
    const CLOSED_KEYS: &[&str] = &["attacker", "blocker", "requirement_id", "schema_version"];
    let items = read_raw_array(raw, path)?;
    let mut out = Vec::with_capacity(items.len());
    let mut seen_ids = BTreeSet::new();

    for (idx, item) in items.iter().enumerate() {
        let item_path = format!("{path}[{idx}]");
        let map = read_unique_raw_map(item.as_ref(), &item_path)?;
        require_exact_keys(&map, CLOSED_KEYS, &item_path)?;

        let schema_version = parse_exact_u64(
            map["schema_version"].as_ref(),
            &format!("{item_path}.schema_version"),
        )?;
        let requirement_id = parse_nonempty_string(
            map["requirement_id"].as_ref(),
            &format!("{item_path}.requirement_id"),
        )?;
        if !seen_ids.insert(requirement_id.clone()) {
            return Err(malformed(&format!("{item_path}.requirement_id")));
        }

        let attacker = parse_continuous_object_identity(
            map["attacker"].as_ref(),
            &format!("{item_path}.attacker"),
        )?;
        let blocker_raw = map["blocker"].as_ref();
        let blocker = if is_json_null(blocker_raw) {
            None
        } else {
            Some(parse_continuous_object_identity(
                blocker_raw,
                &format!("{item_path}.blocker"),
            )?)
        };

        let expected_version = if blocker.is_some() { 1 } else { 2 };
        if schema_version != expected_version {
            return Err(malformed(&format!("{item_path}.schema_version")));
        }
        if blocker
            .as_ref()
            .is_some_and(|b| b.object_id == attacker.object_id)
        {
            return Err(malformed(&format!("{item_path}.blocker.object_id")));
        }

        out.push(VerifiedBlockingRequirement {
            schema_version,
            requirement_id,
            attacker,
            blocker,
        });
    }
    Ok(out)
}

fn parse_attack_requirements(
    raw: &RawValue,
    path: &str,
) -> io::Result<Vec<ContinuousObjectIdentityWire>> {
    let items = read_raw_array(raw, path)?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let item_path = format!("{path}[{idx}]");
        out.push(parse_continuous_object_identity(item.as_ref(), &item_path)?);
    }
    if out.windows(2).any(|pair| pair[0] >= pair[1]) {
        return Err(malformed(path));
    }
    Ok(out)
}

fn parse_continuous_object_identity(
    raw: &RawValue,
    path: &str,
) -> io::Result<ContinuousObjectIdentityWire> {
    let map = read_unique_raw_map(raw, path)?;
    require_exact_keys(&map, &["logical_object_id", "object_id"], path)?;
    let object_id = parse_nonempty_string(map["object_id"].as_ref(), &format!("{path}.object_id"))?;
    let logical_object_id = parse_nonempty_string(
        map["logical_object_id"].as_ref(),
        &format!("{path}.logical_object_id"),
    )?;
    Ok(ContinuousObjectIdentityWire {
        object_id,
        logical_object_id,
    })
}

fn validate_sorted_unique_strings(values: &[String], path: &str) -> io::Result<()> {
    if values.iter().any(String::is_empty) {
        return Err(malformed(path));
    }
    if values.windows(2).any(|pair| pair[0] >= pair[1]) {
        return Err(malformed(path));
    }
    Ok(())
}

fn validate_blocking_requirements(values: &[VerifiedBlockingRequirement]) -> io::Result<()> {
    let mut seen_ids = BTreeSet::new();
    for (idx, req) in values.iter().enumerate() {
        let item_path = format!("state.combat.blocking_requirements[{idx}]");
        if req.requirement_id.is_empty() || !seen_ids.insert(req.requirement_id.as_str()) {
            return Err(malformed(&format!("{item_path}.requirement_id")));
        }
        let expected_version = if req.blocker.is_some() { 1 } else { 2 };
        if req.schema_version != expected_version {
            return Err(malformed(&format!("{item_path}.schema_version")));
        }
        if req.attacker.object_id.is_empty() || req.attacker.logical_object_id.is_empty() {
            return Err(malformed(&format!("{item_path}.attacker")));
        }
        if let Some(blocker) = &req.blocker {
            if blocker.object_id.is_empty() || blocker.logical_object_id.is_empty() {
                return Err(malformed(&format!("{item_path}.blocker")));
            }
            if blocker.object_id == req.attacker.object_id {
                return Err(malformed(&format!("{item_path}.blocker.object_id")));
            }
        }
    }
    Ok(())
}

fn validate_attack_bands(bands: &[VerifiedBand]) -> io::Result<()> {
    let mut global_members = BTreeSet::new();
    for (idx, band) in bands.iter().enumerate() {
        let members_path = format!("state.combat.attack_bands[{idx}].members");
        if band.members.is_empty() {
            return Err(malformed(&members_path));
        }
        let mut band_object_ids = BTreeSet::new();
        for (m_idx, member) in band.members.iter().enumerate() {
            let member_path = format!("{members_path}[{m_idx}]");
            if member.object_id.is_empty()
                || member.logical_object_id.is_empty()
                || !band_object_ids.insert(member.object_id.as_str())
                || !global_members.insert(member.object_id.as_str())
            {
                return Err(malformed(&member_path));
            }
        }
        if band.members.windows(2).any(|pair| pair[0] >= pair[1]) {
            return Err(malformed(&members_path));
        }
    }
    if bands
        .windows(2)
        .any(|pair| pair[0].members >= pair[1].members)
    {
        return Err(malformed("state.combat.attack_bands"));
    }
    Ok(())
}

fn validate_attack_requirements(values: &[ContinuousObjectIdentityWire]) -> io::Result<()> {
    for (idx, req) in values.iter().enumerate() {
        if req.object_id.is_empty() || req.logical_object_id.is_empty() {
            return Err(malformed(&format!(
                "state.combat.attack_requirements[{idx}]"
            )));
        }
    }
    if values.windows(2).any(|pair| pair[0] >= pair[1]) {
        return Err(malformed("state.combat.attack_requirements"));
    }
    Ok(())
}

fn require_exact_keys(
    map: &BTreeMap<String, Box<RawValue>>,
    expected: &[&str],
    path: &str,
) -> io::Result<()> {
    if map.len() != expected.len() || !expected.iter().all(|key| map.contains_key(*key)) {
        return Err(malformed(path));
    }
    Ok(())
}

fn read_raw_array(raw: &RawValue, path: &str) -> io::Result<Vec<Box<RawValue>>> {
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed(path));
    }
    serde_json::from_str::<Vec<Box<RawValue>>>(text).map_err(|_| malformed(path))
}

fn parse_nonempty_string(raw: &RawValue, path: &str) -> io::Result<String> {
    let value = parse_exact_string(raw, path)?;
    if value.is_empty() {
        return Err(malformed(path));
    }
    Ok(value)
}

fn parse_nonempty_string_array(raw: &RawValue, path: &str) -> io::Result<Vec<String>> {
    let items = read_raw_array(raw, path)?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        out.push(parse_nonempty_string(
            item.as_ref(),
            &format!("{path}[{idx}]"),
        )?);
    }
    Ok(out)
}

fn parse_sorted_unique_nonempty_strings(raw: &RawValue, path: &str) -> io::Result<Vec<String>> {
    let out = parse_nonempty_string_array(raw, path)?;
    validate_sorted_unique_strings(&out, path)?;
    Ok(out)
}
