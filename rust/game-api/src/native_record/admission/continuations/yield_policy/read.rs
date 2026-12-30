//! Strict read-side admission codec for the 23 `yield_policy` continuation fields:
//! `PlayerState.yield_policy` plus the 22 inner fields of
//! `_quorune_rules_native::priority::yield_policy::YieldPolicy`.
//!
//! Reuses `crate::native_record::admission` helpers,
//! `crate::native_record_state::malformed`, and existing `rules-runtime`
//! `priority::yield_policy` types without introducing a parallel yield state model.

use std::collections::BTreeMap;
use std::io;

use _quorune_rules_native::priority::yield_policy::{
    Phase, Step, YieldMode, YieldPolicy, YieldStopStep,
};
use serde_json::{Map, Value, value::RawValue};

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{
    is_json_null, parse_exact_bool, parse_exact_string, parse_exact_u64, read_checkpoint_object,
    read_unique_raw_map,
};
use crate::native_record_state::malformed;

/// Exact allowlist of the 22 inner keys on `PlayerState.yield_policy`
/// (matching `native_record_state::YIELD_KEYS`).
pub(crate) const YIELD_POLICY_KEYS: &[&str] = &[
    "action_signature",
    "created_action_change_epoch",
    "created_active_player",
    "created_draw_epoch",
    "created_event_sequence",
    "created_land_plays_remaining",
    "created_phase",
    "created_priority_epoch",
    "created_public_change_epoch",
    "created_revision",
    "created_stack_change_epoch",
    "created_step",
    "created_turn_sequence",
    "expires_on_battlefield_change",
    "expires_on_hand_change",
    "expires_on_stack_change",
    "expires_turn_sequence",
    "mode",
    "note",
    "stack_signature",
    "stop_phase",
    "stop_step",
];

/// Strictly decoded legacy `yield_policy` payload wrapping the stock
/// `rules-runtime` `YieldPolicy<String, [u8; 32], [u8; 32]>` alongside exact
/// historical wire strings for lossless round-trip serialization.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ParsedYieldPolicy {
    pub(crate) policy: YieldPolicy<String, [u8; 32], [u8; 32]>,
    pub(crate) action_signature_hex: Option<String>,
    pub(crate) stack_signature_hex: Option<String>,
    pub(crate) created_step_wire: Option<String>,
    pub(crate) stop_step_wire: Option<String>,
}

impl ParsedYieldPolicy {
    /// Returns `true` when the policy is in the neutral default `YieldMode::None` state
    /// with default stamps, continuity flags, stops, and empty note.
    pub(crate) fn is_neutral(&self) -> bool {
        self.policy == YieldPolicy::default()
    }

    /// Serialize all 22 inner fields verbatim to a JSON object, preserving
    /// historical aliases (`"main"`, `"combat_damage"`), hex digest strings,
    /// all 4 stock continuity-only `expires_*` fields, and `note`.
    pub(crate) fn to_json_value(&self) -> Value {
        let p = &self.policy;
        let mut map = Map::new();
        map.insert(
            "mode".to_owned(),
            Value::String(yield_mode_wire(p.mode).to_owned()),
        );
        map.insert(
            "created_revision".to_owned(),
            Value::from(p.created_revision),
        );
        map.insert(
            "created_event_sequence".to_owned(),
            Value::from(p.created_event_sequence),
        );
        map.insert(
            "created_stack_change_epoch".to_owned(),
            Value::from(p.created_stack_change_epoch),
        );
        map.insert(
            "created_public_change_epoch".to_owned(),
            Value::from(p.created_public_change_epoch),
        );
        map.insert(
            "created_draw_epoch".to_owned(),
            Value::from(p.created_draw_epoch),
        );
        map.insert(
            "created_action_change_epoch".to_owned(),
            Value::from(p.created_action_change_epoch),
        );
        map.insert(
            "created_turn_sequence".to_owned(),
            Value::from(p.created_turn_sequence),
        );
        map.insert(
            "created_priority_epoch".to_owned(),
            Value::from(p.created_priority_epoch),
        );
        map.insert(
            "created_active_player".to_owned(),
            opt_string_value(p.created_active_player.as_deref()),
        );
        map.insert(
            "created_phase".to_owned(),
            opt_string_value(p.created_phase.map(phase_wire)),
        );
        let created_step = self
            .created_step_wire
            .as_deref()
            .or_else(|| p.created_step.map(step_wire));
        map.insert("created_step".to_owned(), opt_string_value(created_step));
        map.insert(
            "created_land_plays_remaining".to_owned(),
            match p.created_land_plays_remaining {
                Some(n) => Value::from(n as u64),
                None => Value::Null,
            },
        );
        let action_sig = self
            .action_signature_hex
            .clone()
            .or_else(|| p.action_signature.as_ref().map(encode_signature_hex));
        map.insert(
            "action_signature".to_owned(),
            opt_string_value(action_sig.as_deref()),
        );
        let stack_sig = self
            .stack_signature_hex
            .clone()
            .or_else(|| p.stack_signature.as_ref().map(encode_signature_hex));
        map.insert(
            "stack_signature".to_owned(),
            opt_string_value(stack_sig.as_deref()),
        );
        map.insert(
            "expires_turn_sequence".to_owned(),
            match p.expires_turn_sequence {
                Some(n) => Value::from(n),
                None => Value::Null,
            },
        );
        map.insert(
            "expires_on_stack_change".to_owned(),
            Value::Bool(p.expires_on_stack_change),
        );
        map.insert(
            "expires_on_hand_change".to_owned(),
            Value::Bool(p.expires_on_hand_change),
        );
        map.insert(
            "expires_on_battlefield_change".to_owned(),
            Value::Bool(p.expires_on_battlefield_change),
        );
        map.insert(
            "stop_phase".to_owned(),
            opt_string_value(p.stop_phase.map(phase_wire)),
        );
        let stop_step = self
            .stop_step_wire
            .as_deref()
            .or_else(|| p.stop_step.map(stop_step_default_wire));
        map.insert("stop_step".to_owned(), opt_string_value(stop_step));
        map.insert("note".to_owned(), Value::String(p.note.clone()));
        Value::Object(map)
    }
}

/// Strictly parse a legacy `yield_policy` JSON object from `raw`.
///
/// Enforces:
/// - Unique JSON object keys and exact `YIELD_POLICY_KEYS` allowlist.
/// - Exact integer/bool/string/null parsing (`serde_json` `arbitrary_precision`-safe).
/// - Legacy `"main"` step alias resolved via enclosing `created_phase` / `stop_phase`.
/// - Legacy `"combat_damage"` stop step mapped to `YieldStopStep::EitherCombatDamage`.
/// - Rejects `Opening` and `Untap` as `stop_step`, and phase/step mismatches.
/// - Preserves all 4 stock continuity-only `expires_*` fields and `note` verbatim.
pub(crate) fn parse_legacy_yield_policy(raw: &RawValue, path: &str) -> io::Result<ParsedYieldPolicy> {
    let map = read_unique_raw_map(raw, path)?;
    for key in map.keys() {
        if !YIELD_POLICY_KEYS.contains(&key.as_str()) {
            return Err(malformed(&format!("{path}.{key}")));
        }
    }

    let mut policy = YieldPolicy::default();

    if let Some(v) = map.get("mode") {
        let mode_str = parse_exact_string(v, &format!("{path}.mode"))?;
        policy.mode = decode_yield_mode(&mode_str).ok_or_else(|| malformed(&format!("{path}.mode")))?;
    }

    policy.created_revision = read_u64_or_default(&map, "created_revision", path, 0)?;
    policy.created_event_sequence = read_u64_or_default(&map, "created_event_sequence", path, 0)?;
    policy.created_stack_change_epoch =
        read_u64_or_default(&map, "created_stack_change_epoch", path, 0)?;
    policy.created_public_change_epoch =
        read_u64_or_default(&map, "created_public_change_epoch", path, 0)?;
    policy.created_draw_epoch = read_u64_or_default(&map, "created_draw_epoch", path, 0)?;
    policy.created_action_change_epoch =
        read_u64_or_default(&map, "created_action_change_epoch", path, 0)?;
    policy.created_turn_sequence = read_u64_or_default(&map, "created_turn_sequence", path, 0)?;
    policy.created_priority_epoch = read_u64_or_default(&map, "created_priority_epoch", path, 0)?;

    policy.created_active_player = read_opt_string(&map, "created_active_player", path)?;

    let created_phase_wire = read_opt_string(&map, "created_phase", path)?;
    policy.created_phase = match created_phase_wire.as_deref() {
        Some(p) => Some(decode_phase(p).ok_or_else(|| malformed(&format!("{path}.created_phase")))?),
        None => None,
    };

    let created_step_wire = read_opt_string(&map, "created_step", path)?;
    policy.created_step = match created_step_wire.as_deref() {
        Some(step_str) => {
            let phase_str = created_phase_wire
                .as_deref()
                .ok_or_else(|| malformed(&format!("{path}.created_step")))?;
            let step = decode_step(phase_str, step_str)
                .ok_or_else(|| malformed(&format!("{path}.created_step")))?;
            Some(step)
        }
        None => None,
    };

    policy.created_land_plays_remaining = match read_opt_u64(&map, "created_land_plays_remaining", path)? {
        Some(n) => Some(
            usize::try_from(n)
                .map_err(|_| malformed(&format!("{path}.created_land_plays_remaining")))?,
        ),
        None => None,
    };

    let action_signature_hex = read_opt_string(&map, "action_signature", path)?;
    policy.action_signature = match action_signature_hex.as_deref() {
        Some(hex) => Some(
            decode_signature_hex(hex)
                .ok_or_else(|| malformed(&format!("{path}.action_signature")))?,
        ),
        None => None,
    };

    let stack_signature_hex = read_opt_string(&map, "stack_signature", path)?;
    policy.stack_signature = match stack_signature_hex.as_deref() {
        Some(hex) => Some(
            decode_signature_hex(hex)
                .ok_or_else(|| malformed(&format!("{path}.stack_signature")))?,
        ),
        None => None,
    };

    // Stock continuity-only lifetime fields: preserved verbatim without inventing
    // alternate invalidation semantics.
    policy.expires_turn_sequence = read_opt_u64(&map, "expires_turn_sequence", path)?;
    policy.expires_on_stack_change =
        read_bool_or_default(&map, "expires_on_stack_change", path, true)?;
    policy.expires_on_hand_change =
        read_bool_or_default(&map, "expires_on_hand_change", path, true)?;
    policy.expires_on_battlefield_change =
        read_bool_or_default(&map, "expires_on_battlefield_change", path, true)?;

    let stop_phase_wire = read_opt_string(&map, "stop_phase", path)?;
    policy.stop_phase = match stop_phase_wire.as_deref() {
        Some(p) => {
            let phase = decode_phase(p).ok_or_else(|| malformed(&format!("{path}.stop_phase")))?;
            if phase == Phase::Opening {
                return Err(malformed(&format!("{path}.stop_phase")));
            }
            Some(phase)
        }
        None => None,
    };

    let stop_step_wire = read_opt_string(&map, "stop_step", path)?;
    policy.stop_step = match stop_step_wire.as_deref() {
        Some(step_str) => {
            let phase_str = stop_phase_wire
                .as_deref()
                .ok_or_else(|| malformed(&format!("{path}.stop_step")))?;
            let step = decode_step(phase_str, step_str)
                .ok_or_else(|| malformed(&format!("{path}.stop_step")))?;
            if matches!(step, Step::Opening | Step::Untap) {
                return Err(malformed(&format!("{path}.stop_step")));
            }
            Some(if step == Step::CombatDamage {
                YieldStopStep::EitherCombatDamage
            } else {
                YieldStopStep::Exact(step)
            })
        }
        None => None,
    };

    if let Some(v) = map.get("note") {
        policy.note = parse_exact_string(v, &format!("{path}.note"))?;
    }

    Ok(ParsedYieldPolicy {
        policy,
        action_signature_hex,
        stack_signature_hex,
        created_step_wire,
        stop_step_wire,
    })
}

/// Read and strictly parse `players.<seat>.yield_policy` from a `VerifiedCheckpoint`.
pub(crate) fn read_player_yield_policy(
    verified: &VerifiedCheckpoint,
    seat: &str,
) -> io::Result<ParsedYieldPolicy> {
    let players = read_checkpoint_object(verified, "players")?;
    let player_raw = players
        .get(seat)
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&format!("players.{seat}")))?;
    let player_map = read_unique_raw_map(player_raw, &format!("players.{seat}"))?;
    let path = format!("players.{seat}.yield_policy");
    let policy_raw = player_map
        .get("yield_policy")
        .map(Box::as_ref)
        .ok_or_else(|| malformed(&path))?;
    parse_legacy_yield_policy(policy_raw, &path)
}

/// Read and strictly parse `yield_policy` for every seat in `seats`.
pub(crate) fn read_all_yield_policies(
    verified: &VerifiedCheckpoint,
    seats: &[String],
) -> io::Result<BTreeMap<String, ParsedYieldPolicy>> {
    let players = read_checkpoint_object(verified, "players")?;
    let mut out = BTreeMap::new();
    for seat in seats {
        let player_raw = players
            .get(seat)
            .map(Box::as_ref)
            .ok_or_else(|| malformed(&format!("players.{seat}")))?;
        let player_map = read_unique_raw_map(player_raw, &format!("players.{seat}"))?;
        let path = format!("players.{seat}.yield_policy");
        let policy_raw = player_map
            .get("yield_policy")
            .map(Box::as_ref)
            .ok_or_else(|| malformed(&path))?;
        out.insert(seat.clone(), parse_legacy_yield_policy(policy_raw, &path)?);
    }
    Ok(out)
}

pub(crate) fn decode_yield_mode(value: &str) -> Option<YieldMode> {
    match value {
        "none" => Some(YieldMode::None),
        "until_public_change" => Some(YieldMode::UntilPublicChange),
        "until_my_turn" => Some(YieldMode::UntilMyTurn),
        "auto_if_no_response" => Some(YieldMode::AutoIfNoResponse),
        _ => None,
    }
}

pub(crate) const fn yield_mode_wire(mode: YieldMode) -> &'static str {
    match mode {
        YieldMode::None => "none",
        YieldMode::UntilPublicChange => "until_public_change",
        YieldMode::UntilMyTurn => "until_my_turn",
        YieldMode::AutoIfNoResponse => "auto_if_no_response",
    }
}

pub(crate) fn decode_phase(phase: &str) -> Option<Phase> {
    match phase {
        "opening" => Some(Phase::Opening),
        "beginning" => Some(Phase::Beginning),
        "precombat_main" => Some(Phase::PrecombatMain),
        "combat" => Some(Phase::Combat),
        "postcombat_main" => Some(Phase::PostcombatMain),
        "ending" => Some(Phase::Ending),
        _ => None,
    }
}

pub(crate) const fn phase_wire(phase: Phase) -> &'static str {
    match phase {
        Phase::Opening => "opening",
        Phase::Beginning => "beginning",
        Phase::PrecombatMain => "precombat_main",
        Phase::Combat => "combat",
        Phase::PostcombatMain => "postcombat_main",
        Phase::Ending => "ending",
    }
}

/// Decode a step string in the context of its enclosing phase string.
/// Resolves the legacy Python `"main"` alias unambiguously via
/// `precombat_main` / `postcombat_main`, and rejects phase/step mismatches.
pub(crate) fn decode_step(phase: &str, step: &str) -> Option<Step> {
    let decoded = match step {
        "opening" => Step::Opening,
        "untap" => Step::Untap,
        "upkeep" => Step::Upkeep,
        "draw" => Step::Draw,
        "precombat_main" => Step::PrecombatMain,
        "postcombat_main" => Step::PostcombatMain,
        "main" if phase == "precombat_main" => Step::PrecombatMain,
        "main" if phase == "postcombat_main" => Step::PostcombatMain,
        "beginning_combat" => Step::BeginningCombat,
        "declare_attackers" => Step::DeclareAttackers,
        "declare_blockers" => Step::DeclareBlockers,
        "first_strike_damage" => Step::FirstStrikeDamage,
        "combat_damage" => Step::CombatDamage,
        "end_combat" => Step::EndCombat,
        "end_step" => Step::End,
        "cleanup" => Step::Cleanup,
        _ => return None,
    };
    (decode_phase(phase) == Some(decoded.phase())).then_some(decoded)
}

pub(crate) const fn step_wire(step: Step) -> &'static str {
    match step {
        Step::Opening => "opening",
        Step::Untap => "untap",
        Step::Upkeep => "upkeep",
        Step::Draw => "draw",
        Step::PrecombatMain => "precombat_main",
        Step::BeginningCombat => "beginning_combat",
        Step::DeclareAttackers => "declare_attackers",
        Step::DeclareBlockers => "declare_blockers",
        Step::FirstStrikeDamage => "first_strike_damage",
        Step::CombatDamage => "combat_damage",
        Step::EndCombat => "end_combat",
        Step::PostcombatMain => "postcombat_main",
        Step::End => "end_step",
        Step::Cleanup => "cleanup",
    }
}

const fn stop_step_default_wire(stop: YieldStopStep) -> &'static str {
    match stop {
        YieldStopStep::Exact(step) => step_wire(step),
        YieldStopStep::EitherCombatDamage => "combat_damage",
    }
}

/// Decode a lowercase 64-character hex digest string into `[u8; 32]`.
pub(crate) fn decode_signature_hex(value: &str) -> Option<[u8; 32]> {
    if value.len() != 64
        || !value
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return None;
    }
    let mut out = [0u8; 32];
    for (index, byte) in out.iter_mut().enumerate() {
        *byte = u8::from_str_radix(&value[index * 2..index * 2 + 2], 16).ok()?;
    }
    Some(out)
}

/// Encode `[u8; 32]` back to a lowercase 64-character hex digest string.
pub(crate) fn encode_signature_hex(bytes: &[u8; 32]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut out = String::with_capacity(64);
    for &b in bytes {
        out.push(HEX[(b >> 4) as usize] as char);
        out.push(HEX[(b & 0x0f) as usize] as char);
    }
    out
}

fn opt_string_value(value: Option<&str>) -> Value {
    match value {
        Some(s) => Value::String(s.to_owned()),
        None => Value::Null,
    }
}

fn read_u64_or_default(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
    default: u64,
) -> io::Result<u64> {
    match map.get(key) {
        Some(raw) => parse_exact_u64(raw, &format!("{path}.{key}")),
        None => Ok(default),
    }
}

fn read_bool_or_default(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
    default: bool,
) -> io::Result<bool> {
    match map.get(key) {
        Some(raw) => parse_exact_bool(raw, &format!("{path}.{key}")),
        None => Ok(default),
    }
}

fn read_opt_string(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<Option<String>> {
    match map.get(key) {
        None => Ok(None),
        Some(raw) if is_json_null(raw) => Ok(None),
        Some(raw) => parse_exact_string(raw, &format!("{path}.{key}")).map(Some),
    }
}

fn read_opt_u64(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<Option<u64>> {
    match map.get(key) {
        None => Ok(None),
        Some(raw) if is_json_null(raw) => Ok(None),
        Some(raw) => parse_exact_u64(raw, &format!("{path}.{key}")).map(Some),
    }
}
