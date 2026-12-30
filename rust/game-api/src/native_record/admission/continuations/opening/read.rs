//! Strict fail-closed decoder for the 14 `opening` continuation fields:
//! - private (rejected on wire): `_draft_colors`, `_registered_reveals`,
//!   `_scheme_registration`
//! - state: `mulligan_round`
//! - config policy: `auto_untap`, `auto_draw`, `realistic_mulligan_guard`
//! - config variants (explicitly gated): `giant_teams`, `vanguard_modifiers`,
//!   `archenemy_seat`, `multiplayer`, `giant_order`
//! - players: `mulligan_penalty`, `mulligan_status` (paired with
//!   `mulligans_taken` and `kept_hand`)
//!
//! No `serde_json::Value` catch-alls are used. All objects reject duplicate keys
//! and all integer/boolean/string fields are parsed strictly under `serde_json`'s
//! `arbitrary_precision` feature.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _quorune_rules_native::game::state::GameConfig;
use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::schedule::read::MULLIGAN_BOTTOM_ON_KEEP_VERSION_SPEC;
use crate::native_record::admission::{
    NullPolicy, is_json_null, parse_exact_string, read_checkpoint_object, read_map_marker,
    read_optional_bool_strict, read_optional_u32_strict, read_optional_u64_strict,
    read_unique_raw_map, read_unique_seat_order, validate_trimmed_id,
};
use crate::native_record::dialect::MarkerPresence;
use crate::native_record_state::{malformed, unsupported};

/// Private opening-setup keys that must never appear on the saved-game wire.
pub(crate) const PRIVATE_OPENING_KEYS: &[&str] = &[
    "_draft_colors",
    "_registered_reveals",
    "_scheme_registration",
];

/// Variant config keys that have no native `rules-runtime` owner on stock Commander.
pub(crate) const VARIANT_CONFIG_KEYS: &[&str] = &[
    "giant_teams",
    "vanguard_modifiers",
    "archenemy_seat",
    "multiplayer",
    "giant_order",
];

pub(crate) const MULLIGAN_ROUND_KEY: &str = "mulligan_round";
pub(crate) const AUTO_UNTAP_KEY: &str = "auto_untap";
pub(crate) const AUTO_DRAW_KEY: &str = "auto_draw";
pub(crate) const REALISTIC_MULLIGAN_GUARD_KEY: &str = "realistic_mulligan_guard";
pub(crate) const MULLIGAN_BOTTOM_ON_KEEP_VERSION_KEY: &str = "mulligan_bottom_on_keep_version";
pub(crate) const OPENING_HAND_SIZE_KEY: &str = "opening_hand_size";
pub(crate) const FREE_MULLIGANS_KEY: &str = "free_mulligans";

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum MulliganStatus {
    Pending,
    Bottoming,
    Kept,
}

impl MulliganStatus {
    pub(crate) const fn as_str(self) -> &'static str {
        match self {
            Self::Pending => "pending",
            Self::Bottoming => "bottoming",
            Self::Kept => "kept",
        }
    }

    pub(crate) fn parse_exact(value: &str) -> Option<Self> {
        match value {
            "pending" => Some(Self::Pending),
            "bottoming" => Some(Self::Bottoming),
            "kept" => Some(Self::Kept),
            _ => None,
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct OpeningPolicy {
    pub(crate) auto_untap: bool,
    pub(crate) auto_draw: bool,
    pub(crate) realistic_mulligan_guard: bool,
}

impl Default for OpeningPolicy {
    fn default() -> Self {
        Self {
            auto_untap: true,
            auto_draw: true,
            realistic_mulligan_guard: true,
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct PlayerMulliganState {
    pub(crate) seat: String,
    pub(crate) mulligans_taken: u32,
    pub(crate) mulligan_penalty: u32,
    pub(crate) mulligan_status: MulliganStatus,
    pub(crate) kept_hand: bool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct AdmittedOpening {
    pub(crate) turn_order: Vec<String>,
    pub(crate) mulligan_round: u64,
    pub(crate) policy: OpeningPolicy,
    pub(crate) players: BTreeMap<String, PlayerMulliganState>,
    pub(crate) opening_hand_size: usize,
    pub(crate) free_mulligans: Option<u32>,
    pub(crate) mulligan_bottom_on_keep_version: Option<u64>,
}

/// Reuse `GameConfig::effective_free_mulligans` as the single source of truth.
pub(crate) fn effective_free_mulligans(free_mulligans: Option<u32>, player_count: usize) -> u32 {
    let config = GameConfig {
        free_mulligans,
        ..GameConfig::default()
    };
    config.effective_free_mulligans(player_count)
}

/// Validate `config.giant_order` shape (`[[seat, seat], [seat, seat]]`) with
/// non-empty, trimmed, unique seats.
pub(crate) fn validate_giant_order_shape(raw: &RawValue, path: &str) -> io::Result<()> {
    let parsed: [[String; 2]; 2] = serde_json::from_str(raw.get()).map_err(|_| malformed(path))?;
    let mut seen = BTreeSet::new();
    for team in &parsed {
        for seat in team {
            validate_trimmed_id(seat, path)?;
            if !seen.insert(seat.as_str()) {
                return Err(malformed(path));
            }
        }
    }
    Ok(())
}

/// Read and strictly validate all 14 `opening` continuation fields from a
/// `VerifiedCheckpoint`, plus `state.turn_order` parity and per-seat identity.
pub(crate) fn read_opening(verified: &VerifiedCheckpoint) -> io::Result<AdmittedOpening> {
    reject_private_state_keys(verified)?;

    let turn_order_raw = verified
        .state_member("turn_order")
        .ok_or_else(|| malformed("state.turn_order"))?;
    let turn_order = read_unique_seat_order(turn_order_raw, "state.turn_order")?;

    let mulligan_round = read_optional_u64_strict(
        verified.state_member(MULLIGAN_ROUND_KEY),
        "state.mulligan_round",
        NullPolicy::RejectMalformed,
    )?
    .unwrap_or(0);

    let config_map = read_checkpoint_object(verified, "config")?;

    reject_unsupported_variants(&config_map)?;

    let policy = OpeningPolicy {
        auto_untap: read_optional_bool_strict(
            config_map.get(AUTO_UNTAP_KEY).map(Box::as_ref),
            "config.auto_untap",
            NullPolicy::RejectMalformed,
        )?
        .unwrap_or(true),
        auto_draw: read_optional_bool_strict(
            config_map.get(AUTO_DRAW_KEY).map(Box::as_ref),
            "config.auto_draw",
            NullPolicy::RejectMalformed,
        )?
        .unwrap_or(true),
        realistic_mulligan_guard: read_optional_bool_strict(
            config_map
                .get(REALISTIC_MULLIGAN_GUARD_KEY)
                .map(Box::as_ref),
            "config.realistic_mulligan_guard",
            NullPolicy::RejectMalformed,
        )?
        .unwrap_or(true),
    };

    let opening_hand_size = match read_optional_u64_strict(
        config_map.get(OPENING_HAND_SIZE_KEY).map(Box::as_ref),
        "config.opening_hand_size",
        NullPolicy::RejectMalformed,
    )? {
        None => GameConfig::default().opening_hand_size,
        Some(value) => {
            if value >= 100 {
                return Err(malformed("config.opening_hand_size"));
            }
            usize::try_from(value).map_err(|_| malformed("config.opening_hand_size"))?
        }
    };

    let free_mulligans = read_optional_u32_strict(
        config_map.get(FREE_MULLIGANS_KEY).map(Box::as_ref),
        "config.free_mulligans",
        NullPolicy::AcceptAsNone,
    )?;

    let mulligan_bottom_on_keep_version =
        match read_map_marker(&config_map, MULLIGAN_BOTTOM_ON_KEEP_VERSION_SPEC)? {
            MarkerPresence::Absent => None,
            MarkerPresence::Null => {
                return Err(malformed(MULLIGAN_BOTTOM_ON_KEEP_VERSION_SPEC.path));
            }
            MarkerPresence::Version(1) => Some(1),
            MarkerPresence::Version(_) => {
                return Err(unsupported(MULLIGAN_BOTTOM_ON_KEEP_VERSION_SPEC.path));
            }
        };

    let players_map = read_checkpoint_object(verified, "players")?;
    if players_map.is_empty() {
        return Err(malformed("players"));
    }
    if turn_order.len() != players_map.len()
        || !turn_order.iter().all(|seat| players_map.contains_key(seat))
    {
        return Err(malformed("state.turn_order"));
    }

    let free = effective_free_mulligans(free_mulligans, players_map.len());
    let mut players = BTreeMap::new();

    for (seat, raw_player) in &players_map {
        let player_path = format!("players.{seat}");
        validate_trimmed_id(seat, &player_path)?;
        let player_map = read_unique_raw_map(raw_player, &player_path)?;

        if let Some(raw_seat) = player_map.get("seat").map(Box::as_ref) {
            let declared = parse_exact_string(raw_seat, &format!("{player_path}.seat"))?;
            if declared != *seat {
                return Err(malformed(&format!("{player_path}.seat")));
            }
        }

        let taken_path = format!("players.{seat}.mulligans_taken");
        let mulligans_taken = read_optional_u32_strict(
            player_map.get("mulligans_taken").map(Box::as_ref),
            &taken_path,
            NullPolicy::RejectMalformed,
        )?
        .unwrap_or(0);

        let penalty_path = format!("players.{seat}.mulligan_penalty");
        let mulligan_penalty = read_optional_u32_strict(
            player_map.get("mulligan_penalty").map(Box::as_ref),
            &penalty_path,
            NullPolicy::RejectMalformed,
        )?
        .unwrap_or(0);

        let status_path = format!("players.{seat}.mulligan_status");
        let mulligan_status = match player_map.get("mulligan_status").map(Box::as_ref) {
            None => MulliganStatus::Pending,
            Some(raw) if is_json_null(raw) => return Err(malformed(&status_path)),
            Some(raw) => {
                let text = parse_exact_string(raw, &status_path)?;
                MulliganStatus::parse_exact(&text).ok_or_else(|| malformed(&status_path))?
            }
        };

        let kept_path = format!("players.{seat}.kept_hand");
        let kept_hand = read_optional_bool_strict(
            player_map.get("kept_hand").map(Box::as_ref),
            &kept_path,
            NullPolicy::RejectMalformed,
        )?
        .unwrap_or(false);

        let expected_penalty = mulligans_taken.saturating_sub(free);
        if mulligan_penalty != expected_penalty {
            return Err(malformed(&penalty_path));
        }

        if kept_hand != (mulligan_status == MulliganStatus::Kept) {
            return Err(malformed(&status_path));
        }

        if mulligan_status == MulliganStatus::Bottoming {
            if mulligan_bottom_on_keep_version == Some(1) {
                return Err(malformed(&status_path));
            }
            if kept_hand || mulligan_penalty == 0 {
                return Err(malformed(&status_path));
            }
            return Err(unsupported(&status_path));
        }

        players.insert(
            seat.clone(),
            PlayerMulliganState {
                seat: seat.clone(),
                mulligans_taken,
                mulligan_penalty,
                mulligan_status,
                kept_hand,
            },
        );
    }

    Ok(AdmittedOpening {
        turn_order,
        mulligan_round,
        policy,
        players,
        opening_hand_size,
        free_mulligans,
        mulligan_bottom_on_keep_version,
    })
}

fn reject_private_state_keys(verified: &VerifiedCheckpoint) -> io::Result<()> {
    for &key in PRIVATE_OPENING_KEYS {
        if verified.state_member(key).is_some() {
            return Err(malformed(&format!("state.{key}")));
        }
    }
    Ok(())
}

fn reject_unsupported_variants(config_map: &BTreeMap<String, Box<RawValue>>) -> io::Result<()> {
    for &key in VARIANT_CONFIG_KEYS {
        let Some(raw) = config_map.get(key).map(Box::as_ref) else {
            continue;
        };
        if is_json_null(raw) {
            continue;
        }
        let path = format!("config.{key}");
        if key == "giant_order" {
            validate_giant_order_shape(raw, &path)?;
        }
        return Err(unsupported(&path));
    }
    Ok(())
}
