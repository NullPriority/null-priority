//! Strict read-side admission and validation for the 21 saved-game v3 `turns`
//! continuation fields.
//!
//! Reuses `crate::native_record::admission` codecs,
//! `crate::native_record_state::{malformed, unsupported}`, and existing
//! `_quorune_rules_native::game::scheduler::{Direction, Step}` types without
//! introducing a second state model or `serde_json::Value` catch-alls.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _quorune_rules_native::game::scheduler::{Direction, Step};
use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{
    is_json_null, parse_exact_bool, parse_exact_string, parse_exact_u64, read_unique_raw_map,
};
use crate::native_record_state::malformed;

const MAX_REVERSAL_COUNT: u64 = (1u64 << 63) - 1;

const TURN_STEP_WIRE: &[(&str, &str, Step)] = &[
    ("beginning", "untap", Step::Untap),
    ("beginning", "upkeep", Step::Upkeep),
    ("beginning", "draw", Step::Draw),
    ("precombat_main", "main", Step::PrecombatMain),
    ("combat", "beginning_combat", Step::BeginningCombat),
    ("combat", "declare_attackers", Step::DeclareAttackers),
    ("combat", "declare_blockers", Step::DeclareBlockers),
    ("combat", "combat_damage", Step::CombatDamage),
    ("combat", "end_combat", Step::EndCombat),
    ("postcombat_main", "main", Step::PostcombatMain),
    ("ending", "end_step", Step::End),
    ("ending", "cleanup", Step::Cleanup),
];

const KNOWN_STEP_NAMES: &[&str] = &[
    "untap",
    "upkeep",
    "draw",
    "main",
    "beginning_combat",
    "declare_attackers",
    "declare_blockers",
    "combat_damage",
    "end_combat",
    "end_step",
    "cleanup",
];

/// Map a wire `(phase, step)` pair to the authoritative `rules-runtime` `Step`.
pub(crate) fn wire_step(phase: &str, step: &str) -> Option<Step> {
    TURN_STEP_WIRE
        .iter()
        .find(|&&(p, s, _)| p == phase && s == step)
        .map(|&(_, _, st)| st)
}

/// Exact legacy `TurnEntry` decoded from `current_turn` or `extra_turns[*]`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct LegacyTurnEntry {
    pub(crate) turn_id: String,
    pub(crate) player: String,
    pub(crate) source: Option<String>,
    pub(crate) created_sequence: u64,
    pub(crate) skip_steps: Vec<String>,
    pub(crate) extra: Option<bool>,
}

/// Closed schema for `GameState.additional_beginning_phases`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct AdditionalBeginningPhases {
    pub(crate) pending: u64,
    pub(crate) active: bool,
    pub(crate) draws_completed: u64,
}

/// Closed schema for `GameState.additional_end_steps`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct AdditionalEndStepsSchedule {
    pub(crate) schema_version: u64,
    pub(crate) turn_sequence: u64,
    pub(crate) entered: Vec<u64>,
    pub(crate) pending: Vec<u64>,
}

/// Insertion kind in `main_phase_extra_combats` / `main_phase_combat_schedule`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum InsertionKind {
    Combat,
    Main,
    Beginning,
}

impl InsertionKind {
    pub(crate) fn parse(raw: &str, path: &str) -> io::Result<Self> {
        match raw {
            "combat" => Ok(Self::Combat),
            "main" => Ok(Self::Main),
            "beginning" => Ok(Self::Beginning),
            _ => Err(malformed(path)),
        }
    }

    pub(crate) fn wire(self) -> &'static str {
        match self {
            Self::Combat => "combat",
            Self::Main => "main",
            Self::Beginning => "beginning",
        }
    }
}

/// Main phase anchor for inserted combat schedules.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum MainPhaseAnchor {
    PrecombatMain,
    PostcombatMain,
}

impl MainPhaseAnchor {
    pub(crate) fn parse(raw: &str, path: &str) -> io::Result<Self> {
        match raw {
            "precombat_main" => Ok(Self::PrecombatMain),
            "postcombat_main" => Ok(Self::PostcombatMain),
            _ => Err(malformed(path)),
        }
    }

    pub(crate) fn wire(self) -> &'static str {
        match self {
            Self::PrecombatMain => "precombat_main",
            Self::PostcombatMain => "postcombat_main",
        }
    }
}

/// One pending insertion item in a main-phase combat schedule.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct CombatScheduleItem {
    pub(crate) kind: InsertionKind,
    pub(crate) grant: Option<String>,
}

/// Closed schema shared by `main_phase_extra_combats` (legacy) and
/// `main_phase_combat_schedule`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct MainPhaseCombatPlan {
    pub(crate) schema_version: u64,
    pub(crate) after_phase: MainPhaseAnchor,
    pub(crate) turn_sequence: u64,
    pub(crate) pending: Vec<CombatScheduleItem>,
    pub(crate) engaged: bool,
    pub(crate) combat_grant: Option<String>,
    pub(crate) reached_added_main: bool,
}

/// Skip boundary in `GameState.scheduled_turn_skips`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum SkipBoundary {
    Turn,
    Main,
    Combat,
    Untap,
    Upkeep,
    Draw,
}

impl SkipBoundary {
    pub(crate) fn parse(raw: &str, path: &str) -> io::Result<Self> {
        match raw {
            "turn" => Ok(Self::Turn),
            "main" => Ok(Self::Main),
            "combat" => Ok(Self::Combat),
            "untap" => Ok(Self::Untap),
            "upkeep" => Ok(Self::Upkeep),
            "draw" => Ok(Self::Draw),
            _ => Err(malformed(path)),
        }
    }

    pub(crate) fn wire(self) -> &'static str {
        match self {
            Self::Turn => "turn",
            Self::Main => "main",
            Self::Combat => "combat",
            Self::Untap => "untap",
            Self::Upkeep => "upkeep",
            Self::Draw => "draw",
        }
    }
}

/// Skip scope in `GameState.scheduled_turn_skips`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum SkipScope {
    Next,
    ThisTurn,
    AllOfNextTurn,
    AllOfThisTurn,
}

impl SkipScope {
    pub(crate) fn parse(raw: &str, path: &str) -> io::Result<Self> {
        match raw {
            "next" => Ok(Self::Next),
            "this_turn" => Ok(Self::ThisTurn),
            "all_of_next_turn" => Ok(Self::AllOfNextTurn),
            "all_of_this_turn" => Ok(Self::AllOfThisTurn),
            _ => Err(malformed(path)),
        }
    }

    pub(crate) fn wire(self) -> &'static str {
        match self {
            Self::Next => "next",
            Self::ThisTurn => "this_turn",
            Self::AllOfNextTurn => "all_of_next_turn",
            Self::AllOfThisTurn => "all_of_this_turn",
        }
    }
}

/// Closed schema for `ScheduledTurnSkip.spec`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ScheduledSkipSpec {
    pub(crate) boundary: SkipBoundary,
    pub(crate) scope: SkipScope,
    pub(crate) count: u64,
}

/// Closed schema for `GameState.scheduled_turn_skips[*]`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ScheduledTurnSkip {
    pub(crate) grant_id: String,
    pub(crate) player: String,
    pub(crate) spec: ScheduledSkipSpec,
    pub(crate) turn_sequence: Option<u64>,
}

/// Closed scope for `GameState.next_player_untap_restrictions[*]`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum UntapRestrictionScope {
    Lands,
    CreaturesAndLands,
}

impl UntapRestrictionScope {
    pub(crate) fn parse(raw: &str, path: &str) -> io::Result<Self> {
        match raw {
            "lands" => Ok(Self::Lands),
            "creatures_and_lands" => Ok(Self::CreaturesAndLands),
            _ => Err(malformed(path)),
        }
    }

    pub(crate) fn wire(self) -> &'static str {
        match self {
            Self::Lands => "lands",
            Self::CreaturesAndLands => "creatures_and_lands",
        }
    }
}

/// Closed schema for `GameState.next_player_untap_restrictions[*]`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct NextPlayerUntapRestriction {
    pub(crate) schema_version: u64,
    pub(crate) player: String,
    pub(crate) scope: UntapRestrictionScope,
}

/// Bounded validated envelope for `GameState.turn_history`.
/// Preserves the raw JSON text for lossless draft restoration without using
/// `serde_json::Value` catch-alls.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct TurnHistoryEnvelope {
    pub(crate) schema_version: u64,
    pub(crate) turn_sequence: u64,
    pub(crate) raw_json: String,
}

/// Strictly validated read payload for all 21 `turns` continuation fields.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct TurnsAdmissionInput {
    pub(crate) turn_order: Vec<String>,
    pub(crate) active_player: String,
    pub(crate) turn_sequence: u64,
    pub(crate) phase: String,
    pub(crate) step_name: String,
    pub(crate) step: Step,
    pub(crate) phase_index: u64,
    pub(crate) current_turn: Option<LegacyTurnEntry>,
    pub(crate) last_normal_turn_player: Option<String>,
    pub(crate) extra_turns: Vec<LegacyTurnEntry>,
    pub(crate) extra_combat_phases: u64,
    pub(crate) main_phase_extra_combats: Option<MainPhaseCombatPlan>,
    pub(crate) main_phase_combat_schedule: Option<MainPhaseCombatPlan>,
    pub(crate) inserted_main_phase_count: u64,
    pub(crate) additional_beginning_phases: Option<AdditionalBeginningPhases>,
    pub(crate) additional_end_steps: Option<AdditionalEndStepsSchedule>,
    pub(crate) scheduled_turn_skips: Vec<ScheduledTurnSkip>,
    pub(crate) next_player_untap_restrictions: Vec<NextPlayerUntapRestriction>,
    pub(crate) turn_history: Option<TurnHistoryEnvelope>,
    pub(crate) upkeep_completed: Option<bool>,
    pub(crate) turn_reversal_count: u64,
    pub(crate) player_last_upkeep_timestamp: BTreeMap<String, u64>,
}

impl TurnsAdmissionInput {
    /// Physical traversal direction derived from `turn_reversal_count` parity.
    pub(crate) fn direction(&self) -> Direction {
        if self.turn_reversal_count % 2 == 0 {
            Direction::Forward
        } else {
            Direction::Reverse
        }
    }

    /// True if any step/phase-level skip (non-`Turn` boundary) is scheduled.
    pub(crate) fn has_step_level_skips(&self) -> bool {
        self.scheduled_turn_skips
            .iter()
            .any(|skip| skip.spec.boundary != SkipBoundary::Turn)
    }

    /// True if any `TurnEntry` carries per-entry `skip_steps`.
    pub(crate) fn has_entry_skip_steps(&self) -> bool {
        self.current_turn
            .as_ref()
            .is_some_and(|e| !e.skip_steps.is_empty())
            || self.extra_turns.iter().any(|e| !e.skip_steps.is_empty())
    }

    /// True if any draft-only inserted phase/step queue is active.
    pub(crate) fn has_inserted_queues(&self) -> bool {
        self.extra_combat_phases > 0
            || self.inserted_main_phase_count > 0
            || self.main_phase_extra_combats.is_some()
            || self.main_phase_combat_schedule.is_some()
            || self.additional_beginning_phases.is_some()
            || self.additional_end_steps.is_some()
    }
}

/// Strictly decode and cross-validate all 21 `turns` fields from a verified
/// checkpoint without introducing fallback defaults or `serde_json::Value`.
pub(crate) fn read_turns(verified: &VerifiedCheckpoint) -> io::Result<TurnsAdmissionInput> {
    let turn_order = read_turn_order(verified)?;
    let known_seats: BTreeSet<&str> = turn_order.iter().map(String::as_str).collect();

    let active_player = read_required_string(verified.state_member("active_player"), "state.active_player")?;
    if !known_seats.contains(active_player.as_str()) {
        return Err(malformed("state.active_player"));
    }

    let turn_sequence = read_required_u64(verified.state_member("turn_sequence"), "state.turn_sequence")?;
    let phase = read_required_string(verified.state_member("phase"), "state.phase")?;
    let step_name = read_required_string(verified.state_member("step"), "state.step")?;
    let step = wire_step(&phase, &step_name).ok_or_else(|| malformed("state.step"))?;
    let phase_index = read_required_u64(verified.state_member("phase_index"), "state.phase_index")?;

    let mut seen_turn_ids = BTreeSet::new();
    let current_turn = read_optional_turn_entry(
        verified.state_member("current_turn"),
        "state.current_turn",
        &known_seats,
        false,
        turn_sequence,
        &mut seen_turn_ids,
    )?;
    if let Some(ref cur) = current_turn
        && cur.player != active_player
    {
        return Err(malformed("state.current_turn.player"));
    }

    let last_normal_turn_player = match verified.state_member("last_normal_turn_player") {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => {
            let seat = parse_exact_string(raw, "state.last_normal_turn_player")?;
            if seat.is_empty() || !known_seats.contains(seat.as_str()) {
                return Err(malformed("state.last_normal_turn_player"));
            }
            Some(seat)
        }
    };

    let extra_turns = read_extra_turns(
        verified.state_member("extra_turns"),
        &known_seats,
        turn_sequence,
        &mut seen_turn_ids,
    )?;

    let extra_combat_phases = match verified.state_member("extra_combat_phases") {
        None => 0,
        Some(raw) => {
            let value = parse_exact_u64(raw, "state.extra_combat_phases")?;
            if value == 0 {
                return Err(malformed("state.extra_combat_phases"));
            }
            value
        }
    };

    let inserted_main_phase_count = match verified.state_member("inserted_main_phase_count") {
        None => 0,
        Some(raw) => parse_exact_u64(raw, "state.inserted_main_phase_count")?,
    };

    let additional_beginning_phases =
        read_additional_beginning(verified.state_member("additional_beginning_phases"))?;

    let additional_end_steps = read_additional_end_steps(
        verified.state_member("additional_end_steps"),
        turn_sequence,
        &phase,
        &step_name,
    )?;

    let main_phase_extra_combats = read_main_phase_combat_plan(
        verified.state_member("main_phase_extra_combats"),
        "state.main_phase_extra_combats",
        turn_sequence,
        false,
    )?;

    let main_phase_combat_schedule = read_main_phase_combat_plan(
        verified.state_member("main_phase_combat_schedule"),
        "state.main_phase_combat_schedule",
        turn_sequence,
        true,
    )?;

    let scheduled_turn_skips = read_scheduled_turn_skips(
        verified.state_member("scheduled_turn_skips"),
        &known_seats,
        &active_player,
        turn_sequence,
    )?;

    let next_player_untap_restrictions = read_untap_restrictions(
        verified.state_member("next_player_untap_restrictions"),
        &known_seats,
    )?;

    let turn_history = read_turn_history(verified.state_member("turn_history"))?;

    let upkeep_completed = match verified.state_member("upkeep_completed") {
        None => None,
        Some(raw) => Some(parse_exact_bool(raw, "state.upkeep_completed")?),
    };

    let turn_reversal_count = read_turn_direction(verified.state_member("turn_direction"))?;

    let player_last_upkeep_timestamp =
        read_player_upkeep_timestamps(verified.state_member("players"), &known_seats)?;

    Ok(TurnsAdmissionInput {
        turn_order,
        active_player,
        turn_sequence,
        phase,
        step_name,
        step,
        phase_index,
        current_turn,
        last_normal_turn_player,
        extra_turns,
        extra_combat_phases,
        main_phase_extra_combats,
        main_phase_combat_schedule,
        inserted_main_phase_count,
        additional_beginning_phases,
        additional_end_steps,
        scheduled_turn_skips,
        next_player_untap_restrictions,
        turn_history,
        upkeep_completed,
        turn_reversal_count,
        player_last_upkeep_timestamp,
    })
}

fn read_raw_array<'a>(raw: &'a RawValue, path: &str) -> io::Result<Vec<&'a RawValue>> {
    let trimmed = raw.get().trim();
    if !trimmed.starts_with('[') {
        return Err(malformed(path));
    }
    serde_json::from_str::<Vec<&'a RawValue>>(trimmed).map_err(|_| malformed(path))
}

fn read_required_string(raw: Option<&RawValue>, path: &str) -> io::Result<String> {
    let raw = raw.ok_or_else(|| malformed(path))?;
    let s = parse_exact_string(raw, path)?;
    if s.is_empty() {
        return Err(malformed(path));
    }
    Ok(s)
}

fn read_required_u64(raw: Option<&RawValue>, path: &str) -> io::Result<u64> {
    let raw = raw.ok_or_else(|| malformed(path))?;
    parse_exact_u64(raw, path)
}

fn read_turn_order(verified: &VerifiedCheckpoint) -> io::Result<Vec<String>> {
    let raw = verified
        .state_member("turn_order")
        .ok_or_else(|| malformed("state.turn_order"))?;
    let items = read_raw_array(raw, "state.turn_order")?;
    let mut out = Vec::with_capacity(items.len());
    let mut seen = BTreeSet::new();
    for item in items {
        let seat = parse_exact_string(item, "state.turn_order")?;
        if seat.is_empty() || !seen.insert(seat.clone()) {
            return Err(malformed("state.turn_order"));
        }
        out.push(seat);
    }
    if out.is_empty() {
        return Err(malformed("state.turn_order"));
    }
    Ok(out)
}

fn validate_closed_keys(
    map: &BTreeMap<String, Box<RawValue>>,
    allowed: &[&str],
    path: &str,
) -> io::Result<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(malformed(path));
        }
    }
    Ok(())
}

fn read_optional_turn_entry(
    raw: Option<&RawValue>,
    path: &str,
    known_seats: &BTreeSet<&str>,
    is_extra: bool,
    turn_sequence: u64,
    seen_turn_ids: &mut BTreeSet<String>,
) -> io::Result<Option<LegacyTurnEntry>> {
    let Some(raw) = raw else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return if is_extra {
            Err(malformed(path))
        } else {
            Ok(None)
        };
    }
    read_turn_entry(raw, path, known_seats, is_extra, turn_sequence, seen_turn_ids).map(Some)
}

fn read_turn_entry(
    raw: &RawValue,
    path: &str,
    known_seats: &BTreeSet<&str>,
    is_extra: bool,
    turn_sequence: u64,
    seen_turn_ids: &mut BTreeSet<String>,
) -> io::Result<LegacyTurnEntry> {
    let map = read_unique_raw_map(raw, path)?;
    validate_closed_keys(
        &map,
        &[
            "turn_id",
            "player",
            "source",
            "created_sequence",
            "skip_steps",
            "extra",
        ],
        path,
    )?;
    let turn_id = read_required_string(map.get("turn_id").map(Box::as_ref), path)?;
    if !seen_turn_ids.insert(turn_id.clone()) {
        return Err(malformed(path));
    }
    let player = read_required_string(map.get("player").map(Box::as_ref), path)?;
    if !known_seats.contains(player.as_str()) {
        return Err(malformed(path));
    }
    let source = match map.get("source").map(Box::as_ref) {
        None => None,
        Some(sraw) if is_json_null(sraw) => None,
        Some(sraw) => {
            let s = parse_exact_string(sraw, path)?;
            if s.is_empty() {
                return Err(malformed(path));
            }
            Some(s)
        }
    };
    if is_extra && source.is_none() {
        return Err(malformed(path));
    }
    let created_sequence = match map.get("created_sequence").map(Box::as_ref) {
        None => 0,
        Some(craw) => parse_exact_u64(craw, path)?,
    };
    if is_extra {
        if created_sequence > turn_sequence {
            return Err(malformed(path));
        }
    } else if turn_sequence > 0 && created_sequence >= turn_sequence {
        return Err(malformed(path));
    }
    let skip_steps = match map.get("skip_steps").map(Box::as_ref) {
        None => Vec::new(),
        Some(sraw) => {
            let items = read_raw_array(sraw, path)?;
            let mut out = Vec::with_capacity(items.len());
            for item in items {
                let name = parse_exact_string(item, path)?;
                if !KNOWN_STEP_NAMES.contains(&name.as_str()) {
                    return Err(malformed(path));
                }
                out.push(name);
            }
            out
        }
    };
    let extra = match map.get("extra").map(Box::as_ref) {
        None => None,
        Some(eraw) => Some(parse_exact_bool(eraw, path)?),
    };
    if is_extra && extra == Some(false) {
        return Err(malformed(path));
    }
    if !is_extra && extra == Some(true) && source.is_none() {
        return Err(malformed(path));
    }
    Ok(LegacyTurnEntry {
        turn_id,
        player,
        source,
        created_sequence,
        skip_steps,
        extra,
    })
}

fn read_extra_turns(
    raw: Option<&RawValue>,
    known_seats: &BTreeSet<&str>,
    turn_sequence: u64,
    seen_turn_ids: &mut BTreeSet<String>,
) -> io::Result<Vec<LegacyTurnEntry>> {
    let Some(raw) = raw else {
        return Ok(Vec::new());
    };
    let items = read_raw_array(raw, "state.extra_turns")?;
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        out.push(read_turn_entry(
            item,
            "state.extra_turns",
            known_seats,
            true,
            turn_sequence,
            seen_turn_ids,
        )?);
    }
    Ok(out)
}

fn read_additional_beginning(
    raw: Option<&RawValue>,
) -> io::Result<Option<AdditionalBeginningPhases>> {
    let Some(raw) = raw else {
        return Ok(None);
    };
    let path = "state.additional_beginning_phases";
    let map = read_unique_raw_map(raw, path)?;
    validate_closed_keys(&map, &["pending", "active", "draws_completed"], path)?;
    let pending = read_required_u64(map.get("pending").map(Box::as_ref), path)?;
    let active_raw = map.get("active").map(Box::as_ref).ok_or_else(|| malformed(path))?;
    let active = parse_exact_bool(active_raw, path)?;
    let draws_completed = read_required_u64(map.get("draws_completed").map(Box::as_ref), path)?;
    if !active && (pending == 0 || draws_completed != 0) {
        return Err(malformed(path));
    }
    Ok(Some(AdditionalBeginningPhases {
        pending,
        active,
        draws_completed,
    }))
}

fn read_additional_end_steps(
    raw: Option<&RawValue>,
    turn_sequence: u64,
    phase: &str,
    step_name: &str,
) -> io::Result<Option<AdditionalEndStepsSchedule>> {
    let Some(raw) = raw else {
        return Ok(None);
    };
    let path = "state.additional_end_steps";
    let map = read_unique_raw_map(raw, path)?;
    validate_closed_keys(
        &map,
        &["schema_version", "turn_sequence", "entered", "pending"],
        path,
    )?;
    let schema_version = read_required_u64(map.get("schema_version").map(Box::as_ref), path)?;
    let seq = read_required_u64(map.get("turn_sequence").map(Box::as_ref), path)?;
    if schema_version != 1 || seq != turn_sequence || phase != "ending" || step_name != "end_step" {
        return Err(malformed(path));
    }
    let entered_raw = map.get("entered").map(Box::as_ref).ok_or_else(|| malformed(path))?;
    let pending_raw = map.get("pending").map(Box::as_ref).ok_or_else(|| malformed(path))?;
    let entered: Vec<u64> = read_raw_array(entered_raw, path)?
        .into_iter()
        .map(|v| parse_exact_u64(v, path))
        .collect::<io::Result<_>>()?;
    let pending: Vec<u64> = read_raw_array(pending_raw, path)?
        .into_iter()
        .map(|v| parse_exact_u64(v, path))
        .collect::<io::Result<_>>()?;
    if entered.is_empty() || entered[0] != 0 {
        return Err(malformed(path));
    }
    let total = entered.len() + pending.len();
    if total < 2 {
        return Err(malformed(path));
    }
    let mut combined: Vec<u64> = entered.iter().chain(&pending).copied().collect();
    combined.sort_unstable();
    for (idx, val) in combined.iter().enumerate() {
        if *val != idx as u64 {
            return Err(malformed(path));
        }
    }
    Ok(Some(AdditionalEndStepsSchedule {
        schema_version,
        turn_sequence: seq,
        entered,
        pending,
    }))
}

fn read_main_phase_combat_plan(
    raw: Option<&RawValue>,
    path: &str,
    turn_sequence: u64,
    strict_combat_grants: bool,
) -> io::Result<Option<MainPhaseCombatPlan>> {
    let Some(raw) = raw else {
        return Ok(None);
    };
    let map = read_unique_raw_map(raw, path)?;
    validate_closed_keys(
        &map,
        &[
            "schema_version",
            "after_phase",
            "turn_sequence",
            "pending",
            "engaged",
            "combat_grant",
            "reached_added_main",
        ],
        path,
    )?;
    let schema_version = read_required_u64(map.get("schema_version").map(Box::as_ref), path)?;
    if schema_version != 1 {
        return Err(malformed(path));
    }
    let after_raw = read_required_string(map.get("after_phase").map(Box::as_ref), path)?;
    let after_phase = MainPhaseAnchor::parse(&after_raw, path)?;
    let seq = read_required_u64(map.get("turn_sequence").map(Box::as_ref), path)?;
    if seq != turn_sequence {
        return Err(malformed(path));
    }
    let engaged_raw = map.get("engaged").map(Box::as_ref).ok_or_else(|| malformed(path))?;
    let engaged = parse_exact_bool(engaged_raw, path)?;
    let grant_raw = map
        .get("combat_grant")
        .map(Box::as_ref)
        .ok_or_else(|| malformed(path))?;
    let combat_grant = if is_json_null(grant_raw) {
        None
    } else {
        let g = parse_exact_string(grant_raw, path)?;
        if g.is_empty() {
            return Err(malformed(path));
        }
        Some(g)
    };
    let reached_added_main = match map.get("reached_added_main").map(Box::as_ref) {
        None => false,
        Some(rraw) => parse_exact_bool(rraw, path)?,
    };
    let pending_raw = map.get("pending").map(Box::as_ref).ok_or_else(|| malformed(path))?;
    let pending_items = read_raw_array(pending_raw, path)?;
    let mut pending = Vec::with_capacity(pending_items.len());
    let mut seen_grants = BTreeSet::new();
    let mut prev_kind = None;
    for item in pending_items {
        let imap = read_unique_raw_map(item, path)?;
        validate_closed_keys(&imap, &["kind", "grant"], path)?;
        let kind_str = read_required_string(imap.get("kind").map(Box::as_ref), path)?;
        let kind = InsertionKind::parse(&kind_str, path)?;
        let ig_raw = imap.get("grant").map(Box::as_ref).ok_or_else(|| malformed(path))?;
        let grant = if is_json_null(ig_raw) {
            None
        } else {
            let g = parse_exact_string(ig_raw, path)?;
            if g.is_empty() {
                return Err(malformed(path));
            }
            Some(g)
        };
        if strict_combat_grants {
            if kind == InsertionKind::Main && prev_kind != Some(InsertionKind::Combat) {
                return Err(malformed(path));
            }
            if kind == InsertionKind::Combat
                && let Some(ref g) = grant
            {
                if combat_grant.as_deref() == Some(g.as_str()) || !seen_grants.insert(g.clone()) {
                    return Err(malformed(path));
                }
            }
        }
        prev_kind = Some(kind);
        pending.push(CombatScheduleItem { kind, grant });
    }
    if !engaged && pending.is_empty() {
        return Err(malformed(path));
    }
    Ok(Some(MainPhaseCombatPlan {
        schema_version,
        after_phase,
        turn_sequence: seq,
        pending,
        engaged,
        combat_grant,
        reached_added_main,
    }))
}

fn read_scheduled_turn_skips(
    raw: Option<&RawValue>,
    known_seats: &BTreeSet<&str>,
    active_player: &str,
    turn_sequence: u64,
) -> io::Result<Vec<ScheduledTurnSkip>> {
    let Some(raw) = raw else {
        return Ok(Vec::new());
    };
    let path = "state.scheduled_turn_skips";
    let items = read_raw_array(raw, path)?;
    let mut out = Vec::with_capacity(items.len());
    let mut grant_ids = BTreeSet::new();
    let mut whole_turn_seats = BTreeSet::new();
    for item in items {
        let map = read_unique_raw_map(item, path)?;
        validate_closed_keys(&map, &["grant_id", "player", "spec", "turn_sequence"], path)?;
        let grant_id = read_required_string(map.get("grant_id").map(Box::as_ref), path)?;
        if !grant_ids.insert(grant_id.clone()) {
            return Err(malformed(path));
        }
        let player = read_required_string(map.get("player").map(Box::as_ref), path)?;
        if !known_seats.contains(player.as_str()) {
            return Err(malformed(path));
        }
        let spec_raw = map.get("spec").map(Box::as_ref).ok_or_else(|| malformed(path))?;
        let spec_map = read_unique_raw_map(spec_raw, path)?;
        validate_closed_keys(&spec_map, &["boundary", "scope", "count"], path)?;
        let boundary = SkipBoundary::parse(
            &read_required_string(spec_map.get("boundary").map(Box::as_ref), path)?,
            path,
        )?;
        let scope = SkipScope::parse(
            &read_required_string(spec_map.get("scope").map(Box::as_ref), path)?,
            path,
        )?;
        let count = read_required_u64(spec_map.get("count").map(Box::as_ref), path)?;
        if count == 0 || (boundary != SkipBoundary::Turn && count != 1) {
            return Err(malformed(path));
        }
        let seq_raw = map
            .get("turn_sequence")
            .map(Box::as_ref)
            .ok_or_else(|| malformed(path))?;
        let bound_seq = if is_json_null(seq_raw) {
            None
        } else {
            Some(parse_exact_u64(seq_raw, path)?)
        };
        let scope_ok = match scope {
            SkipScope::Next => boundary != SkipBoundary::Main && bound_seq.is_none(),
            SkipScope::ThisTurn => boundary == SkipBoundary::Combat && bound_seq.is_some(),
            SkipScope::AllOfNextTurn => boundary == SkipBoundary::Combat,
            SkipScope::AllOfThisTurn => {
                bound_seq.is_some()
                    && matches!(
                        boundary,
                        SkipBoundary::Draw | SkipBoundary::Main | SkipBoundary::Combat
                    )
            }
        };
        if !scope_ok {
            return Err(malformed(path));
        }
        if let Some(bound) = bound_seq
            && (bound != turn_sequence || player != active_player)
        {
            return Err(malformed(path));
        }
        if boundary == SkipBoundary::Turn && !whole_turn_seats.insert(player.clone()) {
            return Err(malformed(path));
        }
        out.push(ScheduledTurnSkip {
            grant_id,
            player,
            spec: ScheduledSkipSpec {
                boundary,
                scope,
                count,
            },
            turn_sequence: bound_seq,
        });
    }
    Ok(out)
}

fn read_untap_restrictions(
    raw: Option<&RawValue>,
    known_seats: &BTreeSet<&str>,
) -> io::Result<Vec<NextPlayerUntapRestriction>> {
    let Some(raw) = raw else {
        return Ok(Vec::new());
    };
    let path = "state.next_player_untap_restrictions";
    let items = read_raw_array(raw, path)?;
    let mut out = Vec::with_capacity(items.len());
    let mut prev_player: Option<String> = None;
    for item in items {
        let map = read_unique_raw_map(item, path)?;
        validate_closed_keys(&map, &["schema_version", "player", "scope"], path)?;
        let schema_version = read_required_u64(map.get("schema_version").map(Box::as_ref), path)?;
        if schema_version != 1 {
            return Err(malformed(path));
        }
        let player = read_required_string(map.get("player").map(Box::as_ref), path)?;
        if !known_seats.contains(player.as_str()) {
            return Err(malformed(path));
        }
        if let Some(ref prev) = prev_player
            && player <= *prev
        {
            return Err(malformed(path));
        }
        let scope = UntapRestrictionScope::parse(
            &read_required_string(map.get("scope").map(Box::as_ref), path)?,
            path,
        )?;
        prev_player = Some(player.clone());
        out.push(NextPlayerUntapRestriction {
            schema_version,
            player,
            scope,
        });
    }
    Ok(out)
}

fn read_turn_history(raw: Option<&RawValue>) -> io::Result<Option<TurnHistoryEnvelope>> {
    let Some(raw) = raw else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return Ok(None);
    }
    let path = "state.turn_history";
    let map = read_unique_raw_map(raw, path)?;
    let schema_version = read_required_u64(map.get("schema_version").map(Box::as_ref), path)?;
    if schema_version != 1 {
        return Err(malformed(path));
    }
    let turn_sequence = read_required_u64(map.get("turn_sequence").map(Box::as_ref), path)?;
    Ok(Some(TurnHistoryEnvelope {
        schema_version,
        turn_sequence,
        raw_json: raw.get().to_owned(),
    }))
}

fn read_turn_direction(raw: Option<&RawValue>) -> io::Result<u64> {
    let Some(raw) = raw else {
        return Ok(0);
    };
    let path = "state.turn_direction";
    let map = read_unique_raw_map(raw, path)?;
    validate_closed_keys(&map, &["version", "reversals"], path)?;
    let version = read_required_u64(map.get("version").map(Box::as_ref), path)?;
    let reversals = read_required_u64(map.get("reversals").map(Box::as_ref), path)?;
    if version != 1 || reversals == 0 || reversals > MAX_REVERSAL_COUNT {
        return Err(malformed(path));
    }
    Ok(reversals)
}

fn read_player_upkeep_timestamps(
    raw: Option<&RawValue>,
    known_seats: &BTreeSet<&str>,
) -> io::Result<BTreeMap<String, u64>> {
    let mut out = BTreeMap::new();
    let Some(raw) = raw else {
        return Ok(out);
    };
    let path = "state.players";
    let players = read_unique_raw_map(raw, path)?;
    for (seat, praw) in players {
        if !known_seats.contains(seat.as_str()) {
            continue;
        }
        let pmap = read_unique_raw_map(&praw, path)?;
        if let Some(ts_raw) = pmap.get("last_upkeep_timestamp").map(Box::as_ref) {
            let ts = parse_exact_u64(ts_raw, "state.players.last_upkeep_timestamp")?;
            out.insert(seat, ts);
        } else {
            out.insert(seat, 0);
        }
    }
    Ok(out)
}
