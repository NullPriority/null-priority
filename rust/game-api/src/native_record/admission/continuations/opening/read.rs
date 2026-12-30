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

use std::collections::BTreeMap;
use std::io;

use _quorune_rules_native::game::state::GameConfig;
use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::{
    is_json_null, parse_exact_bool, parse_exact_string, parse_exact_u64, read_unique_raw_map,
};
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

/// Validate `config.giant_order` shape (`[[seat, seat], [seat, seat]]`).
pub(crate) fn validate_giant_order_shape(raw: &RawValue, path: &str) -> io::Result<()> {
    let parsed: [[String; 2]; 2] = serde_json::from_str(raw.get()).map_err(|_| malformed(path))?;
    for team in &parsed {
        for seat in team {
            if seat.is_empty() {
                return Err(malformed(path));
            }
        }
    }
    Ok(())
}

/// Read and strictly validate all 14 `opening` continuation fields from a
/// `VerifiedCheckpoint`.
pub(crate) fn read_opening(verified: &VerifiedCheckpoint) -> io::Result<AdmittedOpening> {
    reject_private_state_keys(verified)?;

    let mulligan_round = match verified.state_member(MULLIGAN_ROUND_KEY) {
        None => 0,
        Some(raw) if is_json_null(raw) => return Err(malformed("state.mulligan_round")),
        Some(raw) => parse_exact_u64(raw, "state.mulligan_round")?,
    };

    let config_raw = verified
        .state_member("config")
        .ok_or_else(|| malformed("config"))?;
    let config_map = read_unique_raw_map(config_raw, "config")?;

    reject_unsupported_variants(&config_map)?;

    let policy = OpeningPolicy {
        auto_untap: read_bool_default_true(&config_map, AUTO_UNTAP_KEY, "config.auto_untap")?,
        auto_draw: read_bool_default_true(&config_map, AUTO_DRAW_KEY, "config.auto_draw")?,
        realistic_mulligan_guard: read_bool_default_true(
            &config_map,
            REALISTIC_MULLIGAN_GUARD_KEY,
            "config.realistic_mulligan_guard",
        )?,
    };

    let opening_hand_size = match config_map.get(OPENING_HAND_SIZE_KEY).map(Box::as_ref) {
        None => GameConfig::default().opening_hand_size,
        Some(raw) if is_json_null(raw) => return Err(malformed("config.opening_hand_size")),
        Some(raw) => {
            let value = parse_exact_u64(raw, "config.opening_hand_size")?;
            usize::try_from(value).map_err(|_| malformed("config.opening_hand_size"))?
        }
    };

    let free_mulligans = match config_map.get(FREE_MULLIGANS_KEY).map(Box::as_ref) {
        None => None,
        Some(raw) if is_json_null(raw) => None,
        Some(raw) => {
            let value = parse_exact_u64(raw, "config.free_mulligans")?;
            Some(u32::try_from(value).map_err(|_| malformed("config.free_mulligans"))?)
        }
    };

    let mulligan_bottom_on_keep_version =
        match config_map
            .get(MULLIGAN_BOTTOM_ON_KEEP_VERSION_KEY)
            .map(Box::as_ref)
        {
            None => None,
            Some(raw) if is_json_null(raw) => {
                return Err(malformed("config.mulligan_bottom_on_keep_version"));
            }
            Some(raw) => {
                let value = parse_exact_u64(raw, "config.mulligan_bottom_on_keep_version")?;
                if value == 1 {
                    Some(1)
                } else {
                    return Err(unsupported("config.mulligan_bottom_on_keep_version"));
                }
            }
        };

    let players_raw = verified
        .state_member("players")
        .ok_or_else(|| malformed("players"))?;
    let players_map = read_unique_raw_map(players_raw, "players")?;
    if players_map.is_empty() {
        return Err(malformed("players"));
    }

    let free = effective_free_mulligans(free_mulligans, players_map.len());
    let mut players = BTreeMap::new();

    for (seat, raw_player) in &players_map {
        let player_path = format!("players.{seat}");
        let player_map = read_unique_raw_map(raw_player, &player_path)?;

        let taken_path = format!("players.{seat}.mulligans_taken");
        let mulligans_taken = read_u32_default_zero(&player_map, "mulligans_taken", &taken_path)?;

        let penalty_path = format!("players.{seat}.mulligan_penalty");
        let mulligan_penalty =
            read_u32_default_zero(&player_map, "mulligan_penalty", &penalty_path)?;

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
        let kept_hand = match player_map.get("kept_hand").map(Box::as_ref) {
            None => false,
            Some(raw) if is_json_null(raw) => return Err(malformed(&kept_path)),
            Some(raw) => parse_exact_bool(raw, &kept_path)?,
        };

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

fn read_bool_default_true(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<bool> {
    match map.get(key).map(Box::as_ref) {
        None => Ok(true),
        Some(raw) if is_json_null(raw) => Err(malformed(path)),
        Some(raw) => parse_exact_bool(raw, path),
    }
}

fn read_u32_default_zero(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<u32> {
    match map.get(key).map(Box::as_ref) {
        None => Ok(0),
        Some(raw) if is_json_null(raw) => Err(malformed(path)),
        Some(raw) => {
            let value = parse_exact_u64(raw, path)?;
            u32::try_from(value).map_err(|_| malformed(path))
        }
    }
}
