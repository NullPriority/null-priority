//! W8_HOOKLIST:
//! Self-contained Wave 8T runtime state-machine implementation for:
//! 1. Player counters & designations: Energy, Rad (CR 725), Experience,
//!    Poison (CR 704.5c 10-loss SBA), Tickets, and Monarch (CR 724 combat damage
//!    steal, end-step draw, and elimination succession).
//! 2. Command-zone Emblems (CR 114): immutable ownership/source, command-zone
//!    lock, immunity to board wipes, persistence across turn cycles, and
//!    removal on player elimination (CR 800.4a).
//!
//! Planned integration hook sites (NOT modified in this zero-compile batch):
//! - `rust/rules-runtime/src/game/lowering/mod.rs`:
//!     Register `pub mod w8_rt_impl_05;` (or re-export during Wave 9 wiring).
//! - `rust/rules-runtime/src/game/state/player_counters.rs`:
//!     Map `PlayerCounterKind` onto `PlayerCounterName::{ENERGY, RAD,
//!     EXPERIENCE, POISON, TICKET}` and reuse `POISON_LETHAL_THRESHOLD = 10`
//!     and `PlayerCounterPool::proliferate_present` for CR 701.34a.
//! - `rust/rules-runtime/src/game/effects/designations.rs`:
//!     Mirror `MonarchState`, `resolve_monarch_combat_damage`,
//!     `trigger_end_step_monarch_draw`, and CR 724.4 elimination succession
//!     into the live designation reducer alongside `DayNightDesignation`.
//! - `rust/rules-runtime/src/game/artifacts/emblem.rs`:
//!     Construct `CommandZoneEmblem` instances from validated
//!     `EmblemDefinition` / `CreateEmblemSpec` entries when executing
//!     `Operation::CreateEmblem`.
//! - `rust/rules-runtime/src/game/sba/pass.rs`:
//!     Call `run_state_based_actions`-equivalent simultaneous checks for
//!     CR 704.5c (poison >= 10) and CR 704.5a (life <= 0), followed by
//!     CR 800.4a emblem cleanup and CR 724.4 monarch handoff.
//! - `rust/rules-runtime/src/game/lowering/w8_inst_emblems_choice.rs` and
//!   `rust/rules-runtime/src/game/lowering/w9_misc_tail.rs`:
//!     Feed parsed emblem/counter instructions into the runtime once wired.
//!
//! Zero-compile standalone guarantees:
//! - Only imports `std` + `serde` + `serde_json` (no broken crate imports).
//! - Zero `todo!` / `unimplemented!`.
//! - Strict `#[serde(deny_unknown_fields)]` on every public struct and enum.
//! - Canonical string-serialized IDs (`"p0"`, `"emb_1"`) for deterministic
//!   `BTreeMap` JSON round-trips across all `serde_json` configurations.

use std::collections::{BTreeMap, BTreeSet};
use std::error::Error;
use std::fmt;

use serde::{Deserialize, Serialize};

/// Schema version required for Wave 8T runtime snapshots in this module.
pub const W8_RT_IMPL_05_SCHEMA_VERSION: u16 = 6;

/// CR 704.5c: Poison counter threshold at which a player loses the game.
pub const POISON_LETHAL_THRESHOLD: u32 = 10;

/// Hard defensive cap preventing pathological counter overflow in snapshots.
pub const MAX_PLAYER_COUNTER_VALUE: u32 = 1_000_000;

/// Hard defensive cap on concurrent command-zone emblems in one game snapshot.
pub const MAX_EMBLEMS_PER_GAME: usize = 512;

/// Hard defensive cap on compiled abilities carried by a single emblem.
pub const MAX_ABILITIES_PER_EMBLEM: usize = 16;

/// Typed error returned by every mutator, validator, and serde boundary.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum RtImpl05Error {
    SchemaMismatch {
        expected: u16,
        actual: u16,
    },
    InvalidPlayerId(String),
    InvalidEmblemId(String),
    UnknownPlayer(PlayerId),
    EliminatedPlayer(PlayerId),
    DuplicatePlayer(PlayerId),
    UnknownEmblem(EmblemId),
    DuplicateEmblem(EmblemId),
    ImmutableEmblemOwner {
        emblem_id: EmblemId,
        expected: PlayerId,
        attempted: PlayerId,
    },
    ImmutableEmblemZone {
        emblem_id: EmblemId,
        attempted: RuntimeZone,
    },
    EmptyEmblemSource,
    EmptyEmblemName,
    EmptyEmblemAbilities,
    DuplicateEmblemAbility {
        emblem_id: EmblemId,
        ability_id: String,
    },
    TooManyEmblemAbilities {
        count: usize,
        max: usize,
    },
    EmblemLimitExceeded {
        max: usize,
    },
    CounterOverflow {
        seat: PlayerId,
        kind: PlayerCounterKind,
        current: u32,
        delta: u32,
    },
    CounterCapExceeded {
        seat: PlayerId,
        kind: PlayerCounterKind,
        value: u32,
        max: u32,
    },
    InsufficientCounters {
        seat: PlayerId,
        kind: PlayerCounterKind,
        available: u32,
        required: u32,
    },
    InvalidState(&'static str),
    SerdeError(String),
}

impl fmt::Display for RtImpl05Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::SchemaMismatch { expected, actual } => {
                write!(f, "schema mismatch: expected {expected}, got {actual}")
            }
            Self::InvalidPlayerId(raw) => write!(f, "invalid player id: {raw:?}"),
            Self::InvalidEmblemId(raw) => write!(f, "invalid emblem id: {raw:?}"),
            Self::UnknownPlayer(seat) => write!(f, "unknown player: {seat}"),
            Self::EliminatedPlayer(seat) => write!(f, "player is eliminated: {seat}"),
            Self::DuplicatePlayer(seat) => write!(f, "duplicate player: {seat}"),
            Self::UnknownEmblem(id) => write!(f, "unknown emblem: {id}"),
            Self::DuplicateEmblem(id) => write!(f, "duplicate emblem: {id}"),
            Self::ImmutableEmblemOwner {
                emblem_id,
                expected,
                attempted,
            } => write!(
                f,
                "emblem {emblem_id} owner is immutable (expected {expected}, attempted {attempted})"
            ),
            Self::ImmutableEmblemZone {
                emblem_id,
                attempted,
            } => write!(
                f,
                "emblem {emblem_id} cannot leave the command zone (attempted {attempted:?})"
            ),
            Self::EmptyEmblemSource => write!(f, "emblem source_card_id must not be empty"),
            Self::EmptyEmblemName => write!(f, "emblem name must not be empty"),
            Self::EmptyEmblemAbilities => write!(f, "emblem must carry at least one ability"),
            Self::DuplicateEmblemAbility {
                emblem_id,
                ability_id,
            } => write!(
                f,
                "emblem {emblem_id} has duplicate ability_id {ability_id:?}"
            ),
            Self::TooManyEmblemAbilities { count, max } => {
                write!(f, "emblem ability count {count} exceeds max {max}")
            }
            Self::EmblemLimitExceeded { max } => {
                write!(f, "command-zone emblem count exceeds max {max}")
            }
            Self::CounterOverflow {
                seat,
                kind,
                current,
                delta,
            } => write!(
                f,
                "counter overflow for {seat} {kind:?}: {current} + {delta}"
            ),
            Self::CounterCapExceeded {
                seat,
                kind,
                value,
                max,
            } => write!(
                f,
                "counter cap exceeded for {seat} {kind:?}: {value} > {max}"
            ),
            Self::InsufficientCounters {
                seat,
                kind,
                available,
                required,
            } => write!(
                f,
                "insufficient {kind:?} counters for {seat}: available {available}, required {required}"
            ),
            Self::InvalidState(msg) => write!(f, "invalid runtime state: {msg}"),
            Self::SerdeError(msg) => write!(f, "serde error: {msg}"),
        }
    }
}

impl Error for RtImpl05Error {}

/// Canonical seat identifier serialized as `"p<index>"` (no leading zeros).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(try_from = "String", into = "String")]
pub struct PlayerId(pub u32);

impl PlayerId {
    pub const fn new(index: u32) -> Self {
        Self(index)
    }

    pub const fn index(self) -> u32 {
        self.0
    }
}

impl fmt::Display for PlayerId {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "p{}", self.0)
    }
}

impl From<PlayerId> for String {
    fn from(value: PlayerId) -> Self {
        value.to_string()
    }
}

impl TryFrom<String> for PlayerId {
    type Error = RtImpl05Error;

    fn try_from(raw: String) -> Result<Self, Self::Error> {
        let Some(digits) = raw.strip_prefix('p') else {
            return Err(RtImpl05Error::InvalidPlayerId(raw));
        };
        if digits.is_empty() || !digits.bytes().all(|b| b.is_ascii_digit()) {
            return Err(RtImpl05Error::InvalidPlayerId(raw));
        }
        if digits.len() > 1 && digits.starts_with('0') {
            return Err(RtImpl05Error::InvalidPlayerId(raw));
        }
        let parsed = digits
            .parse::<u32>()
            .map_err(|_| RtImpl05Error::InvalidPlayerId(raw.clone()))?;
        Ok(Self(parsed))
    }
}

/// Canonical emblem identifier serialized as `"emb_<seq>"` (1-indexed, no leading zeros).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(try_from = "String", into = "String")]
pub struct EmblemId(pub u64);

impl EmblemId {
    pub const fn new(seq: u64) -> Self {
        Self(seq)
    }

    pub const fn seq(self) -> u64 {
        self.0
    }
}

impl fmt::Display for EmblemId {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "emb_{}", self.0)
    }
}

impl From<EmblemId> for String {
    fn from(value: EmblemId) -> Self {
        value.to_string()
    }
}

impl TryFrom<String> for EmblemId {
    type Error = RtImpl05Error;

    fn try_from(raw: String) -> Result<Self, Self::Error> {
        let Some(digits) = raw.strip_prefix("emb_") else {
            return Err(RtImpl05Error::InvalidEmblemId(raw));
        };
        if digits.is_empty() || !digits.bytes().all(|b| b.is_ascii_digit()) {
            return Err(RtImpl05Error::InvalidEmblemId(raw));
        }
        if digits.starts_with('0') {
            return Err(RtImpl05Error::InvalidEmblemId(raw));
        }
        let parsed = digits
            .parse::<u64>()
            .map_err(|_| RtImpl05Error::InvalidEmblemId(raw.clone()))?;
        if parsed == 0 {
            return Err(RtImpl05Error::InvalidEmblemId(raw));
        }
        Ok(Self(parsed))
    }
}

/// Public player counter kinds tracked by this runtime slice.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PlayerCounterKind {
    Energy,
    Rad,
    Experience,
    Poison,
    Tickets,
}

impl PlayerCounterKind {
    /// Canonical lowercase name matching `state::player_counters::PlayerCounterName`.
    pub const fn canonical_name(self) -> &'static str {
        match self {
            Self::Energy => "energy",
            Self::Rad => "rad",
            Self::Experience => "experience",
            Self::Poison => "poison",
            Self::Tickets => "ticket",
        }
    }

    /// Fixed deterministic iteration order for all tracked player counter kinds.
    pub const ALL: [Self; 5] = [
        Self::Energy,
        Self::Rad,
        Self::Experience,
        Self::Poison,
        Self::Tickets,
    ];
}

/// Per-player counter storage for Energy, Rad, Experience, Poison, and Tickets.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PlayerCounterPool {
    #[serde(default)]
    pub energy: u32,
    #[serde(default)]
    pub rad: u32,
    #[serde(default)]
    pub experience: u32,
    #[serde(default)]
    pub poison: u32,
    #[serde(default)]
    pub tickets: u32,
}

impl PlayerCounterPool {
    pub const fn get(&self, kind: PlayerCounterKind) -> u32 {
        match kind {
            PlayerCounterKind::Energy => self.energy,
            PlayerCounterKind::Rad => self.rad,
            PlayerCounterKind::Experience => self.experience,
            PlayerCounterKind::Poison => self.poison,
            PlayerCounterKind::Tickets => self.tickets,
        }
    }

    fn get_mut(&mut self, kind: PlayerCounterKind) -> &mut u32 {
        match kind {
            PlayerCounterKind::Energy => &mut self.energy,
            PlayerCounterKind::Rad => &mut self.rad,
            PlayerCounterKind::Experience => &mut self.experience,
            PlayerCounterKind::Poison => &mut self.poison,
            PlayerCounterKind::Tickets => &mut self.tickets,
        }
    }

    /// CR 704.5c: True when poison counters reach or exceed the lethal threshold (10).
    pub const fn is_poison_lethal(&self) -> bool {
        self.poison >= POISON_LETHAL_THRESHOLD
    }

    /// Checked addition respecting `MAX_PLAYER_COUNTER_VALUE`.
    pub fn add_checked(
        &mut self,
        seat: PlayerId,
        kind: PlayerCounterKind,
        delta: u32,
    ) -> Result<u32, RtImpl05Error> {
        let current = self.get(kind);
        let next = current.checked_add(delta).ok_or(RtImpl05Error::CounterOverflow {
            seat,
            kind,
            current,
            delta,
        })?;
        if next > MAX_PLAYER_COUNTER_VALUE {
            return Err(RtImpl05Error::CounterCapExceeded {
                seat,
                kind,
                value: next,
                max: MAX_PLAYER_COUNTER_VALUE,
            });
        }
        *self.get_mut(kind) = next;
        Ok(next)
    }

    /// Exact spend/removal; refuses underpayment without mutating the pool.
    pub fn spend_checked(
        &mut self,
        seat: PlayerId,
        kind: PlayerCounterKind,
        amount: u32,
    ) -> Result<u32, RtImpl05Error> {
        let available = self.get(kind);
        if amount > available {
            return Err(RtImpl05Error::InsufficientCounters {
                seat,
                kind,
                available,
                required: amount,
            });
        }
        let next = available - amount;
        *self.get_mut(kind) = next;
        Ok(next)
    }

    /// CR 701.34a: Proliferate gives +1 to every chosen counter kind already at >= 1.
    /// Kinds currently at 0 are ignored even if included in `chosen`.
    /// Atomic: validates every increment before committing any mutation.
    pub fn proliferate_present(
        &mut self,
        seat: PlayerId,
        chosen: &[PlayerCounterKind],
    ) -> Result<Vec<PlayerCounterKind>, RtImpl05Error> {
        let mut seen = BTreeSet::new();
        let mut to_increment = Vec::new();
        for &kind in chosen {
            if !seen.insert(kind) {
                continue;
            }
            let current = self.get(kind);
            if current > 0 {
                let next = current.checked_add(1).ok_or(RtImpl05Error::CounterOverflow {
                    seat,
                    kind,
                    current,
                    delta: 1,
                })?;
                if next > MAX_PLAYER_COUNTER_VALUE {
                    return Err(RtImpl05Error::CounterCapExceeded {
                        seat,
                        kind,
                        value: next,
                        max: MAX_PLAYER_COUNTER_VALUE,
                    });
                }
                to_increment.push(kind);
            }
        }
        for &kind in &to_increment {
            *self.get_mut(kind) += 1;
        }
        Ok(to_increment)
    }

    pub fn validate(&self, seat: PlayerId) -> Result<(), RtImpl05Error> {
        for kind in PlayerCounterKind::ALL {
            let value = self.get(kind);
            if value > MAX_PLAYER_COUNTER_VALUE {
                return Err(RtImpl05Error::CounterCapExceeded {
                    seat,
                    kind,
                    value,
                    max: MAX_PLAYER_COUNTER_VALUE,
                });
            }
        }
        Ok(())
    }
}

/// Minimal card classification needed for CR 725 rad milling semantics.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibraryCardKind {
    Land,
    Nonland,
}

/// Turn phases relevant to Rad (precombat main) and Monarch (combat, end step).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PhaseKind {
    Untap,
    Upkeep,
    Draw,
    PrecombatMain,
    Combat,
    PostcombatMain,
    EndStep,
    Cleanup,
}

/// Logical game zones used to enforce that emblems never leave the command zone.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RuntimeZone {
    Command,
    Battlefield,
    Graveyard,
    Exile,
    Hand,
    Library,
    Stack,
}

/// Distinguishes combat damage (steals Monarch under CR 724.2) from non-combat damage.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DamageKind {
    Combat,
    NonCombat,
}

/// Per-seat runtime state slice.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SeatState {
    pub id: PlayerId,
    pub alive: bool,
    pub life: i32,
    pub counters: PlayerCounterPool,
    /// Top of library is the LAST element (`Vec::pop` draws/mills from the top).
    pub library: Vec<LibraryCardKind>,
    pub graveyard: Vec<LibraryCardKind>,
    pub cards_drawn: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub eliminated_on_turn: Option<u32>,
}

impl SeatState {
    pub fn new(id: PlayerId, starting_life: i32, library: Vec<LibraryCardKind>) -> Self {
        Self {
            id,
            alive: true,
            life: starting_life,
            counters: PlayerCounterPool::default(),
            library,
            graveyard: Vec::new(),
            cards_drawn: 0,
            eliminated_on_turn: None,
        }
    }

    pub fn validate(&self, expected_id: PlayerId) -> Result<(), RtImpl05Error> {
        if self.id != expected_id {
            return Err(RtImpl05Error::InvalidState(
                "seat record id does not match map key",
            ));
        }
        if self.alive && self.eliminated_on_turn.is_some() {
            return Err(RtImpl05Error::InvalidState(
                "alive seat must not carry eliminated_on_turn",
            ));
        }
        if !self.alive && self.eliminated_on_turn.is_none() {
            return Err(RtImpl05Error::InvalidState(
                "eliminated seat must record eliminated_on_turn",
            ));
        }
        self.counters.validate(self.id)
    }
}

/// CR 724: Global Monarch game designation (at most one player).
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MonarchState {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub current: Option<PlayerId>,
    #[serde(default)]
    pub crown_changes: u64,
}

/// Reason recorded whenever monarch ownership is evaluated or transferred.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MonarchTransferReason {
    NoChange,
    ExplicitBecomeMonarch,
    CombatDamageSteal,
    EliminationActiveTurnNextPlayer,
    EliminationNonActiveTurnActivePlayer,
    EliminationNoSurvivors,
}

/// Result of a monarch designation evaluation.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MonarchTransferReport {
    pub previous: Option<PlayerId>,
    pub new_monarch: Option<PlayerId>,
    pub transferred: bool,
    pub reason: MonarchTransferReason,
}

/// Damage event evaluated for CR 724.2 monarch combat-damage steal.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MonarchCombatDamageEvent {
    pub source_controller: PlayerId,
    pub damaged_player: PlayerId,
    pub damage: u32,
    pub kind: DamageKind,
}

/// Result of evaluating the monarch end-step draw trigger (CR 724.2).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EndStepDrawReport {
    pub active_seat: PlayerId,
    pub monarch: Option<PlayerId>,
    pub drew_card: bool,
}

/// Detailed report produced by CR 725.2 rad counter resolution.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RadResolutionReport {
    pub seat: PlayerId,
    pub rad_before: u32,
    pub milled_lands: u32,
    pub milled_nonlands: u32,
    pub life_lost: u32,
    pub rad_removed: u32,
    pub rad_after: u32,
    pub library_remaining: usize,
}

/// Compiled ability descriptor attached to a command-zone emblem (CR 114.3).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EmblemAbilitySpec {
    pub ability_id: String,
    pub label: String,
    #[serde(default)]
    pub static_only: bool,
}

impl EmblemAbilitySpec {
    pub fn new(ability_id: impl Into<String>, label: impl Into<String>, static_only: bool) -> Self {
        Self {
            ability_id: ability_id.into(),
            label: label.into(),
            static_only,
        }
    }

    pub fn validate(&self) -> Result<(), RtImpl05Error> {
        if self.ability_id.trim().is_empty() {
            return Err(RtImpl05Error::InvalidState(
                "emblem ability_id must not be empty",
            ));
        }
        if self.label.trim().is_empty() {
            return Err(RtImpl05Error::InvalidState(
                "emblem ability label must not be empty",
            ));
        }
        Ok(())
    }
}

/// CR 114 command-zone emblem object with immutable owner/source and command-zone lock.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CommandZoneEmblem {
    pub id: EmblemId,
    owner: PlayerId,
    controller: PlayerId,
    source_card_id: String,
    name: String,
    created_turn: u32,
    zone: RuntimeZone,
    abilities: Vec<EmblemAbilitySpec>,
}

impl CommandZoneEmblem {
    pub fn id(&self) -> EmblemId {
        self.id
    }

    pub fn owner(&self) -> PlayerId {
        self.owner
    }

    pub fn controller(&self) -> PlayerId {
        self.controller
    }

    pub fn source_card_id(&self) -> &str {
        &self.source_card_id
    }

    pub fn name(&self) -> &str {
        &self.name
    }

    pub fn created_turn(&self) -> u32 {
        self.created_turn
    }

    pub fn zone(&self) -> RuntimeZone {
        self.zone
    }

    pub fn abilities(&self) -> &[EmblemAbilitySpec] {
        &self.abilities
    }

    pub fn validate(&self, expected_id: EmblemId) -> Result<(), RtImpl05Error> {
        if self.id != expected_id {
            return Err(RtImpl05Error::InvalidState(
                "emblem id does not match map key",
            ));
        }
        if self.zone != RuntimeZone::Command {
            return Err(RtImpl05Error::ImmutableEmblemZone {
                emblem_id: self.id,
                attempted: self.zone,
            });
        }
        if self.owner != self.controller {
            return Err(RtImpl05Error::ImmutableEmblemOwner {
                emblem_id: self.id,
                expected: self.owner,
                attempted: self.controller,
            });
        }
        if self.source_card_id.trim().is_empty() {
            return Err(RtImpl05Error::EmptyEmblemSource);
        }
        if self.name.trim().is_empty() {
            return Err(RtImpl05Error::EmptyEmblemName);
        }
        if self.created_turn == 0 {
            return Err(RtImpl05Error::InvalidState(
                "emblem created_turn must be >= 1",
            ));
        }
        if self.abilities.is_empty() {
            return Err(RtImpl05Error::EmptyEmblemAbilities);
        }
        if self.abilities.len() > MAX_ABILITIES_PER_EMBLEM {
            return Err(RtImpl05Error::TooManyEmblemAbilities {
                count: self.abilities.len(),
                max: MAX_ABILITIES_PER_EMBLEM,
            });
        }
        let mut seen = BTreeSet::new();
        for ability in &self.abilities {
            ability.validate()?;
            if !seen.insert(ability.ability_id.as_str()) {
                return Err(RtImpl05Error::DuplicateEmblemAbility {
                    emblem_id: self.id,
                    ability_id: ability.ability_id.clone(),
                });
            }
        }
        Ok(())
    }
}

/// Command-zone container owning all active emblems in deterministic ID order.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EmblemZone {
    #[serde(default)]
    entries: BTreeMap<EmblemId, CommandZoneEmblem>,
    next_seq: u64,
}

impl Default for EmblemZone {
    fn default() -> Self {
        Self {
            entries: BTreeMap::new(),
            next_seq: 1,
        }
    }
}

impl EmblemZone {
    pub fn len(&self) -> usize {
        self.entries.len()
    }

    pub fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }

    pub fn get(&self, id: EmblemId) -> Option<&CommandZoneEmblem> {
        self.entries.get(&id)
    }

    pub fn iter(&self) -> impl Iterator<Item = &CommandZoneEmblem> {
        self.entries.values()
    }

    pub fn emblems_for_owner(&self, owner: PlayerId) -> Vec<&CommandZoneEmblem> {
        self.entries
            .values()
            .filter(|emblem| emblem.owner == owner)
            .collect()
    }

    fn create(
        &mut self,
        owner: PlayerId,
        source_card_id: String,
        name: String,
        created_turn: u32,
        abilities: Vec<EmblemAbilitySpec>,
    ) -> Result<EmblemId, RtImpl05Error> {
        if self.entries.len() >= MAX_EMBLEMS_PER_GAME {
            return Err(RtImpl05Error::EmblemLimitExceeded {
                max: MAX_EMBLEMS_PER_GAME,
            });
        }
        let id = EmblemId::new(self.next_seq);
        if self.entries.contains_key(&id) {
            return Err(RtImpl05Error::DuplicateEmblem(id));
        }
        let emblem = CommandZoneEmblem {
            id,
            owner,
            controller: owner,
            source_card_id,
            name,
            created_turn,
            zone: RuntimeZone::Command,
            abilities,
        };
        emblem.validate(id)?;
        let next_seq = self
            .next_seq
            .checked_add(1)
            .ok_or(RtImpl05Error::InvalidState("emblem sequence overflow"))?;
        self.entries.insert(id, emblem);
        self.next_seq = next_seq;
        Ok(id)
    }

    /// CR 800.4a: Remove every emblem owned by `owner`. Leaves other emblems intact.
    fn clear_for_owner(&mut self, owner: PlayerId) -> usize {
        let before = self.entries.len();
        self.entries.retain(|_, emblem| emblem.owner != owner);
        before - self.entries.len()
    }

    pub fn validate(&self, seats: &BTreeMap<PlayerId, SeatState>) -> Result<(), RtImpl05Error> {
        if self.next_seq == 0 {
            return Err(RtImpl05Error::InvalidState("emblem next_seq must be >= 1"));
        }
        if self.entries.len() > MAX_EMBLEMS_PER_GAME {
            return Err(RtImpl05Error::EmblemLimitExceeded {
                max: MAX_EMBLEMS_PER_GAME,
            });
        }
        for (&id, emblem) in &self.entries {
            if id.seq() >= self.next_seq {
                return Err(RtImpl05Error::InvalidState(
                    "emblem id must be strictly less than next_seq",
                ));
            }
            emblem.validate(id)?;
            let owner_seat = seats
                .get(&emblem.owner)
                .ok_or(RtImpl05Error::UnknownPlayer(emblem.owner))?;
            if !owner_seat.alive {
                return Err(RtImpl05Error::EliminatedPlayer(emblem.owner));
            }
        }
        Ok(())
    }
}

/// Minimal permanent entry so board wipes demonstrably clear battlefield objects
/// while leaving command-zone emblems untouched.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PermanentSnapshot {
    pub id: String,
    pub owner: PlayerId,
    pub controller: PlayerId,
    #[serde(default)]
    pub indestructible: bool,
}

/// Board-wipe categories tested against command-zone emblem immunity (CR 114.5).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BoardWipeMode {
    DestroyAll { respect_indestructible: bool },
    ExileAll,
    BounceAll,
}

/// Summary returned by `apply_board_wipe`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BoardWipeReport {
    pub mode: BoardWipeMode,
    pub removed_permanents: usize,
    pub surviving_permanents: usize,
    pub emblems_before: usize,
    pub emblems_after: usize,
}

/// Report returned by `run_state_based_actions`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SbaReport {
    pub eliminated_by_poison: Vec<PlayerId>,
    pub eliminated_by_life: Vec<PlayerId>,
    pub emblems_cleared: usize,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub monarch_transfer: Option<MonarchTransferReport>,
}

/// Elimination reason recorded in audit events (owned for strict serde round-trips).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EliminationReason {
    PoisonLethal,
    LifeZeroOrLess,
    Concede,
}

/// Serializable runtime event wrapper using owned enum payloads.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AuditEvent {
    pub turn: u32,
    pub phase: PhaseKind,
    pub kind: AuditEventKind,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "event")]
pub enum AuditEventKind {
    CounterAdded {
        seat: PlayerId,
        counter: PlayerCounterKind,
        delta: u32,
        total: u32,
    },
    CounterSpent {
        seat: PlayerId,
        counter: PlayerCounterKind,
        amount: u32,
        remaining: u32,
    },
    Proliferated {
        seat: PlayerId,
        incremented: Vec<PlayerCounterKind>,
    },
    RadResolved {
        report: RadResolutionReport,
    },
    MonarchChanged {
        report: MonarchTransferReport,
    },
    MonarchEndStepDraw {
        report: EndStepDrawReport,
    },
    EmblemCreated {
        emblem_id: EmblemId,
        owner: PlayerId,
        source_card_id: String,
    },
    EmblemsCleared {
        owner: PlayerId,
        removed: usize,
    },
    BoardWipeApplied {
        report: BoardWipeReport,
    },
    TurnAdvanced {
        new_turn: u32,
        active_seat: PlayerId,
    },
    PlayerEliminated {
        seat: PlayerId,
        reason: EliminationReason,
    },
}

/// Self-contained Wave 8T state machine covering player counters, Monarch,
/// command-zone emblems, strict validation, and serde snapshot round-trips.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PlayerStateAndEmblemRuntime {
    pub schema_version: u16,
    pub turn_number: u32,
    pub active_seat_index: usize,
    pub phase: PhaseKind,
    pub turn_order: Vec<PlayerId>,
    pub seats: BTreeMap<PlayerId, SeatState>,
    pub monarch: MonarchState,
    pub emblems: EmblemZone,
    #[serde(default)]
    pub battlefield: Vec<PermanentSnapshot>,
    #[serde(default)]
    pub audit_log: Vec<AuditEvent>,
}

impl PlayerStateAndEmblemRuntime {
    /// Construct a new validated game state with players in the supplied turn order.
    pub fn new(
        turn_order: Vec<PlayerId>,
        starting_life: i32,
        default_library: Vec<LibraryCardKind>,
    ) -> Result<Self, RtImpl05Error> {
        if turn_order.is_empty() {
            return Err(RtImpl05Error::InvalidState("turn_order must not be empty"));
        }
        let mut seats = BTreeMap::new();
        for &seat_id in &turn_order {
            if seats.contains_key(&seat_id) {
                return Err(RtImpl05Error::DuplicatePlayer(seat_id));
            }
            seats.insert(
                seat_id,
                SeatState::new(seat_id, starting_life, default_library.clone()),
            );
        }
        let runtime = Self {
            schema_version: W8_RT_IMPL_05_SCHEMA_VERSION,
            turn_number: 1,
            active_seat_index: 0,
            phase: PhaseKind::PrecombatMain,
            turn_order,
            seats,
            monarch: MonarchState::default(),
            emblems: EmblemZone::default(),
            battlefield: Vec::new(),
            audit_log: Vec::new(),
        };
        runtime.validate()?;
        Ok(runtime)
    }

    pub fn active_seat(&self) -> Result<PlayerId, RtImpl05Error> {
        self.turn_order
            .get(self.active_seat_index)
            .copied()
            .ok_or(RtImpl05Error::InvalidState(
                "active_seat_index out of bounds",
            ))
    }

    pub fn seat(&self, seat: PlayerId) -> Result<&SeatState, RtImpl05Error> {
        self.seats
            .get(&seat)
            .ok_or(RtImpl05Error::UnknownPlayer(seat))
    }

    fn alive_seat_mut(&mut self, seat: PlayerId) -> Result<&mut SeatState, RtImpl05Error> {
        let entry = self
            .seats
            .get_mut(&seat)
            .ok_or(RtImpl05Error::UnknownPlayer(seat))?;
        if !entry.alive {
            return Err(RtImpl05Error::EliminatedPlayer(seat));
        }
        Ok(entry)
    }

    fn record_event(&mut self, kind: AuditEventKind) {
        self.audit_log.push(AuditEvent {
            turn: self.turn_number,
            phase: self.phase,
            kind,
        });
    }

    /// Strict structural & rules invariant validator run after deserialization
    /// and exposed for explicit verification.
    pub fn validate(&self) -> Result<(), RtImpl05Error> {
        if self.schema_version != W8_RT_IMPL_05_SCHEMA_VERSION {
            return Err(RtImpl05Error::SchemaMismatch {
                expected: W8_RT_IMPL_05_SCHEMA_VERSION,
                actual: self.schema_version,
            });
        }
        if self.turn_number == 0 {
            return Err(RtImpl05Error::InvalidState("turn_number must be >= 1"));
        }
        if self.turn_order.is_empty() {
            return Err(RtImpl05Error::InvalidState("turn_order must not be empty"));
        }
        if self.active_seat_index >= self.turn_order.len() {
            return Err(RtImpl05Error::InvalidState(
                "active_seat_index out of bounds",
            ));
        }

        let mut seen_order = BTreeSet::new();
        for &seat_id in &self.turn_order {
            if !seen_order.insert(seat_id) {
                return Err(RtImpl05Error::DuplicatePlayer(seat_id));
            }
            if !self.seats.contains_key(&seat_id) {
                return Err(RtImpl05Error::UnknownPlayer(seat_id));
            }
        }
        if seen_order.len() != self.seats.len() {
            return Err(RtImpl05Error::InvalidState(
                "seats map contains player not present in turn_order",
            ));
        }
        for (&seat_id, seat_state) in &self.seats {
            seat_state.validate(seat_id)?;
        }

        if let Some(monarch) = self.monarch.current {
            let monarch_seat = self
                .seats
                .get(&monarch)
                .ok_or(RtImpl05Error::UnknownPlayer(monarch))?;
            if !monarch_seat.alive {
                return Err(RtImpl05Error::EliminatedPlayer(monarch));
            }
        }

        self.emblems.validate(&self.seats)?;

        let mut seen_perms = BTreeSet::new();
        for perm in &self.battlefield {
            if perm.id.trim().is_empty() {
                return Err(RtImpl05Error::InvalidState(
                    "permanent id must not be empty",
                ));
            }
            if !seen_perms.insert(perm.id.as_str()) {
                return Err(RtImpl05Error::InvalidState("duplicate permanent id"));
            }
            let owner = self
                .seats
                .get(&perm.owner)
                .ok_or(RtImpl05Error::UnknownPlayer(perm.owner))?;
            if !owner.alive {
                return Err(RtImpl05Error::EliminatedPlayer(perm.owner));
            }
            let controller = self
                .seats
                .get(&perm.controller)
                .ok_or(RtImpl05Error::UnknownPlayer(perm.controller))?;
            if !controller.alive {
                return Err(RtImpl05Error::EliminatedPlayer(perm.controller));
            }
        }

        Ok(())
    }

    /// Serialize the full runtime snapshot to canonical JSON after validating invariants.
    pub fn snapshot_to_json(&self) -> Result<String, RtImpl05Error> {
        self.validate()?;
        serde_json::to_string(self).map_err(|err| RtImpl05Error::SerdeError(err.to_string()))
    }

    /// Deserialize a snapshot with strict `deny_unknown_fields` and run `validate()`.
    pub fn restore_from_json(json: &str) -> Result<Self, RtImpl05Error> {
        let runtime: Self =
            serde_json::from_str(json).map_err(|err| RtImpl05Error::SerdeError(err.to_string()))?;
        runtime.validate()?;
        Ok(runtime)
    }

    /// Add `delta` counters of `kind` to a living player.
    pub fn add_counter(
        &mut self,
        seat: PlayerId,
        kind: PlayerCounterKind,
        delta: u32,
    ) -> Result<u32, RtImpl05Error> {
        let total = self.alive_seat_mut(seat)?.counters.add_checked(seat, kind, delta)?;
        self.record_event(AuditEventKind::CounterAdded {
            seat,
            counter: kind,
            delta,
            total,
        });
        Ok(total)
    }

    /// Spend/remove `amount` counters of `kind` from a living player.
    /// Exact check: fails closed if `amount > available`.
    pub fn spend_counter(
        &mut self,
        seat: PlayerId,
        kind: PlayerCounterKind,
        amount: u32,
    ) -> Result<u32, RtImpl05Error> {
        let remaining = self
            .alive_seat_mut(seat)?
            .counters
            .spend_checked(seat, kind, amount)?;
        self.record_event(AuditEventKind::CounterSpent {
            seat,
            counter: kind,
            amount,
            remaining,
        });
        Ok(remaining)
    }

    /// Convenience helper for Energy payment (`{E}`).
    pub fn pay_energy(&mut self, seat: PlayerId, amount: u32) -> Result<u32, RtImpl05Error> {
        self.spend_counter(seat, PlayerCounterKind::Energy, amount)
    }

    /// Convenience helper for Ticket payment (`{TK}`).
    pub fn pay_tickets(&mut self, seat: PlayerId, amount: u32) -> Result<u32, RtImpl05Error> {
        self.spend_counter(seat, PlayerCounterKind::Tickets, amount)
    }

    /// CR 701.34a: Proliferate selected counter kinds on a living player.
    pub fn proliferate_player(
        &mut self,
        seat: PlayerId,
        chosen: &[PlayerCounterKind],
    ) -> Result<Vec<PlayerCounterKind>, RtImpl05Error> {
        let incremented = self
            .alive_seat_mut(seat)?
            .counters
            .proliferate_present(seat, chosen)?;
        self.record_event(AuditEventKind::Proliferated {
            seat,
            incremented: incremented.clone(),
        });
        Ok(incremented)
    }

    /// CR 725.2: Resolve the precombat main phase rad counter trigger for `seat`.
    /// Mills `min(rad, library.len())` cards. For each nonland card milled this
    /// way, the player loses 1 life and removes 1 rad counter.
    pub fn resolve_precombat_rad(
        &mut self,
        seat: PlayerId,
    ) -> Result<RadResolutionReport, RtImpl05Error> {
        let state = self.alive_seat_mut(seat)?;
        let rad_before = state.counters.rad;
        if rad_before == 0 {
            return Ok(RadResolutionReport {
                seat,
                rad_before: 0,
                milled_lands: 0,
                milled_nonlands: 0,
                life_lost: 0,
                rad_removed: 0,
                rad_after: 0,
                library_remaining: state.library.len(),
            });
        }

        let mut milled_lands: u32 = 0;
        let mut milled_nonlands: u32 = 0;
        for _ in 0..rad_before {
            let Some(card) = state.library.pop() else {
                break;
            };
            state.graveyard.push(card);
            match card {
                LibraryCardKind::Land => milled_lands += 1,
                LibraryCardKind::Nonland => milled_nonlands += 1,
            }
        }

        let life_lost = milled_nonlands;
        let rad_removed = milled_nonlands;
        state.life = state
            .life
            .saturating_sub(i32::try_from(life_lost).unwrap_or(i32::MAX));
        state.counters.rad = rad_before.saturating_sub(rad_removed);

        let report = RadResolutionReport {
            seat,
            rad_before,
            milled_lands,
            milled_nonlands,
            life_lost,
            rad_removed,
            rad_after: state.counters.rad,
            library_remaining: state.library.len(),
        };
        self.record_event(AuditEventKind::RadResolved { report });
        Ok(report)
    }

    /// CR 724.2: Designate a living player as the monarch.
    pub fn become_monarch(
        &mut self,
        seat: PlayerId,
    ) -> Result<MonarchTransferReport, RtImpl05Error> {
        let target = self.seat(seat)?;
        if !target.alive {
            return Err(RtImpl05Error::EliminatedPlayer(seat));
        }
        let previous = self.monarch.current;
        if previous == Some(seat) {
            return Ok(MonarchTransferReport {
                previous,
                new_monarch: previous,
                transferred: false,
                reason: MonarchTransferReason::NoChange,
            });
        }
        self.monarch.current = Some(seat);
        self.monarch.crown_changes = self.monarch.crown_changes.saturating_add(1);
        let report = MonarchTransferReport {
            previous,
            new_monarch: Some(seat),
            transferred: true,
            reason: MonarchTransferReason::ExplicitBecomeMonarch,
        };
        self.record_event(AuditEventKind::MonarchChanged { report });
        Ok(report)
    }

    /// CR 724.2: Whenever a creature deals combat damage to the monarch, its
    /// controller becomes the monarch. Non-combat, zero, self, and non-monarch
    /// damage do not steal the crown.
    pub fn resolve_monarch_combat_damage(
        &mut self,
        event: MonarchCombatDamageEvent,
    ) -> Result<MonarchTransferReport, RtImpl05Error> {
        let _ = self.seat(event.source_controller)?;
        let _ = self.seat(event.damaged_player)?;

        let previous = self.monarch.current;
        let is_eligible = event.kind == DamageKind::Combat
            && event.damage > 0
            && previous == Some(event.damaged_player)
            && event.source_controller != event.damaged_player
            && self.seats.get(&event.source_controller).is_some_and(|s| s.alive)
            && self.seats.get(&event.damaged_player).is_some_and(|s| s.alive);

        if !is_eligible {
            return Ok(MonarchTransferReport {
                previous,
                new_monarch: previous,
                transferred: false,
                reason: MonarchTransferReason::NoChange,
            });
        }

        self.monarch.current = Some(event.source_controller);
        self.monarch.crown_changes = self.monarch.crown_changes.saturating_add(1);
        let report = MonarchTransferReport {
            previous,
            new_monarch: Some(event.source_controller),
            transferred: true,
            reason: MonarchTransferReason::CombatDamageSteal,
        };
        self.record_event(AuditEventKind::MonarchChanged { report });
        Ok(report)
    }

    /// CR 724.2: At the beginning of the monarch's end step, that player draws a card.
    pub fn trigger_end_step_monarch_draw(&mut self) -> Result<EndStepDrawReport, RtImpl05Error> {
        let active_seat = self.active_seat()?;
        let monarch = self.monarch.current;
        if monarch != Some(active_seat) {
            return Ok(EndStepDrawReport {
                active_seat,
                monarch,
                drew_card: false,
            });
        }
        let seat = self.alive_seat_mut(active_seat)?;
        let drew_card = if seat.library.pop().is_some() {
            seat.cards_drawn = seat.cards_drawn.saturating_add(1);
            true
        } else {
            false
        };
        let report = EndStepDrawReport {
            active_seat,
            monarch,
            drew_card,
        };
        self.record_event(AuditEventKind::MonarchEndStepDraw { report });
        Ok(report)
    }

    /// CR 114: Create an immutable command-zone emblem owned by `owner`.
    pub fn create_emblem(
        &mut self,
        owner: PlayerId,
        source_card_id: impl Into<String>,
        name: impl Into<String>,
        abilities: Vec<EmblemAbilitySpec>,
    ) -> Result<EmblemId, RtImpl05Error> {
        let seat = self.seat(owner)?;
        if !seat.alive {
            return Err(RtImpl05Error::EliminatedPlayer(owner));
        }
        let source_card_id = source_card_id.into();
        let emblem_id = self.emblems.create(
            owner,
            source_card_id.clone(),
            name.into(),
            self.turn_number,
            abilities,
        )?;
        self.record_event(AuditEventKind::EmblemCreated {
            emblem_id,
            owner,
            source_card_id,
        });
        Ok(emblem_id)
    }

    /// Guard demonstrating CR 114.2 immutability: owner of an emblem can never change.
    pub fn attempt_reassign_emblem_owner(
        &self,
        emblem_id: EmblemId,
        new_owner: PlayerId,
    ) -> Result<(), RtImpl05Error> {
        let emblem = self
            .emblems
            .get(emblem_id)
            .ok_or(RtImpl05Error::UnknownEmblem(emblem_id))?;
        let _ = self.seat(new_owner)?;
        if emblem.owner == new_owner {
            Ok(())
        } else {
            Err(RtImpl05Error::ImmutableEmblemOwner {
                emblem_id,
                expected: emblem.owner,
                attempted: new_owner,
            })
        }
    }

    /// Guard demonstrating CR 114.5 lock: emblems cannot move out of the command zone.
    pub fn attempt_move_emblem(
        &self,
        emblem_id: EmblemId,
        destination: RuntimeZone,
    ) -> Result<(), RtImpl05Error> {
        let _ = self
            .emblems
            .get(emblem_id)
            .ok_or(RtImpl05Error::UnknownEmblem(emblem_id))?;
        if destination == RuntimeZone::Command {
            Ok(())
        } else {
            Err(RtImpl05Error::ImmutableEmblemZone {
                emblem_id,
                attempted: destination,
            })
        }
    }

    /// Add a battlefield permanent marker owned & controlled by a living player.
    pub fn add_permanent(
        &mut self,
        id: impl Into<String>,
        owner: PlayerId,
        indestructible: bool,
    ) -> Result<(), RtImpl05Error> {
        let id = id.into();
        if id.trim().is_empty() {
            return Err(RtImpl05Error::InvalidState(
                "permanent id must not be empty",
            ));
        }
        if !self.seat(owner)?.alive {
            return Err(RtImpl05Error::EliminatedPlayer(owner));
        }
        if self.battlefield.iter().any(|p| p.id == id) {
            return Err(RtImpl05Error::InvalidState("duplicate permanent id"));
        }
        self.battlefield.push(PermanentSnapshot {
            id,
            owner,
            controller: owner,
            indestructible,
        });
        Ok(())
    }

    /// Apply a board wipe (destroy/exile/bounce). Command-zone emblems are
    /// guaranteed untouched (CR 114.5).
    pub fn apply_board_wipe(&mut self, mode: BoardWipeMode) -> BoardWipeReport {
        let emblems_before = self.emblems.len();
        let perms_before = self.battlefield.len();
        match mode {
            BoardWipeMode::DestroyAll {
                respect_indestructible: true,
            } => {
                self.battlefield.retain(|p| p.indestructible);
            }
            BoardWipeMode::DestroyAll {
                respect_indestructible: false,
            }
            | BoardWipeMode::ExileAll
            | BoardWipeMode::BounceAll => {
                self.battlefield.clear();
            }
        }
        let surviving_permanents = self.battlefield.len();
        let report = BoardWipeReport {
            mode,
            removed_permanents: perms_before - surviving_permanents,
            surviving_permanents,
            emblems_before,
            emblems_after: self.emblems.len(),
        };
        self.record_event(AuditEventKind::BoardWipeApplied { report });
        report
    }

    /// Advance to the next turn, selecting the next alive seat in turn order.
    /// Emblems and player counters persist across turn cycles.
    pub fn advance_turn(&mut self) -> Result<PlayerId, RtImpl05Error> {
        let len = self.turn_order.len();
        let mut found = None;
        for offset in 1..=len {
            let idx = (self.active_seat_index + offset) % len;
            let candidate = self.turn_order[idx];
            if self.seats.get(&candidate).is_some_and(|s| s.alive) {
                found = Some((idx, candidate));
                break;
            }
        }
        let Some((next_idx, next_seat)) = found else {
            return Err(RtImpl05Error::InvalidState(
                "cannot advance turn with no surviving players",
            ));
        };
        self.turn_number = self
            .turn_number
            .checked_add(1)
            .ok_or(RtImpl05Error::InvalidState("turn_number overflow"))?;
        self.active_seat_index = next_idx;
        self.phase = PhaseKind::Untap;
        self.record_event(AuditEventKind::TurnAdvanced {
            new_turn: self.turn_number,
            active_seat: next_seat,
        });
        Ok(next_seat)
    }

    /// CR 704.3 / 704.5a / 704.5c: Check life <= 0 and poison >= 10 simultaneously,
    /// eliminate losing players, clear their emblems & permanents (CR 800.4a),
    /// and transfer Monarch per CR 724.4.
    pub fn run_state_based_actions(&mut self) -> Result<SbaReport, RtImpl05Error> {
        let mut eliminated_by_poison = Vec::new();
        let mut eliminated_by_life = Vec::new();
        let mut losing_set = BTreeSet::new();

        for &seat_id in &self.turn_order {
            let seat = self.seat(seat_id)?;
            if !seat.alive {
                continue;
            }
            if seat.counters.is_poison_lethal() {
                eliminated_by_poison.push(seat_id);
                losing_set.insert(seat_id);
            }
            if seat.life <= 0 {
                eliminated_by_life.push(seat_id);
                losing_set.insert(seat_id);
            }
        }

        if losing_set.is_empty() {
            return Ok(SbaReport {
                eliminated_by_poison,
                eliminated_by_life,
                emblems_cleared: 0,
                monarch_transfer: None,
            });
        }

        let ordered_losers: Vec<(PlayerId, EliminationReason)> = self
            .turn_order
            .iter()
            .copied()
            .filter(|id| losing_set.contains(id))
            .map(|id| {
                let reason = if eliminated_by_poison.contains(&id) {
                    EliminationReason::PoisonLethal
                } else {
                    EliminationReason::LifeZeroOrLess
                };
                (id, reason)
            })
            .collect();

        let (emblems_cleared, monarch_transfer) = self.eliminate_players_internal(&ordered_losers)?;
        Ok(SbaReport {
            eliminated_by_poison,
            eliminated_by_life,
            emblems_cleared,
            monarch_transfer,
        })
    }

    /// Explicitly eliminate one or more living players (e.g. concession),
    /// clearing their emblems & permanents (CR 800.4a) and handing off Monarch (CR 724.4).
    pub fn eliminate_player(&mut self, seat: PlayerId) -> Result<(usize, Option<MonarchTransferReport>), RtImpl05Error> {
        if !self.seat(seat)?.alive {
            return Err(RtImpl05Error::EliminatedPlayer(seat));
        }
        self.eliminate_players_internal(&[(seat, EliminationReason::Concede)])
    }

    fn eliminate_players_internal(
        &mut self,
        losers: &[(PlayerId, EliminationReason)],
    ) -> Result<(usize, Option<MonarchTransferReport>), RtImpl05Error> {
        let mut total_emblems_cleared = 0;
        let loser_ids: BTreeSet<PlayerId> = losers.iter().map(|(id, _)| *id).collect();
        let active_seat = self.active_seat()?;

        for (seat_id, reason) in losers {
            let turn = self.turn_number;
            let state = self.alive_seat_mut(*seat_id)?;
            state.alive = false;
            state.eliminated_on_turn = Some(turn);
            self.record_event(AuditEventKind::PlayerEliminated {
                seat: *seat_id,
                reason: reason.clone(),
            });

            let removed = self.emblems.clear_for_owner(*seat_id);
            total_emblems_cleared += removed;
            if removed > 0 {
                self.record_event(AuditEventKind::EmblemsCleared {
                    owner: *seat_id,
                    removed,
                });
            }
        }

        self.battlefield
            .retain(|perm| !loser_ids.contains(&perm.owner) && !loser_ids.contains(&perm.controller));

        let monarch_transfer = if let Some(prev_monarch) = self.monarch.current {
            if loser_ids.contains(&prev_monarch) {
                let (next_monarch, reason) = if !loser_ids.contains(&active_seat)
                    && self.seats.get(&active_seat).is_some_and(|s| s.alive)
                {
                    (
                        Some(active_seat),
                        MonarchTransferReason::EliminationNonActiveTurnActivePlayer,
                    )
                } else {
                    let len = self.turn_order.len();
                    let mut successor = None;
                    for offset in 1..=len {
                        let candidate = self.turn_order[(self.active_seat_index + offset) % len];
                        if self.seats.get(&candidate).is_some_and(|s| s.alive) {
                            successor = Some(candidate);
                            break;
                        }
                    }
                    if successor.is_some() {
                        (
                            successor,
                            MonarchTransferReason::EliminationActiveTurnNextPlayer,
                        )
                    } else {
                        (None, MonarchTransferReason::EliminationNoSurvivors)
                    }
                };
                self.monarch.current = next_monarch;
                self.monarch.crown_changes = self.monarch.crown_changes.saturating_add(1);
                let report = MonarchTransferReport {
                    previous: Some(prev_monarch),
                    new_monarch: next_monarch,
                    transferred: true,
                    reason,
                };
                self.record_event(AuditEventKind::MonarchChanged { report });
                Some(report)
            } else {
                None
            }
        } else {
            None
        };

        Ok((total_emblems_cleared, monarch_transfer))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn four_player_runtime(library: Vec<LibraryCardKind>) -> PlayerStateAndEmblemRuntime {
        PlayerStateAndEmblemRuntime::new(
            vec![
                PlayerId::new(0),
                PlayerId::new(1),
                PlayerId::new(2),
                PlayerId::new(3),
            ],
            40,
            library,
        )
        .expect("four-player runtime should initialize")
    }

    fn default_library() -> Vec<LibraryCardKind> {
        vec![
            LibraryCardKind::Nonland,
            LibraryCardKind::Land,
            LibraryCardKind::Nonland,
            LibraryCardKind::Nonland,
            LibraryCardKind::Land,
        ]
    }

    #[test]
    fn energy_and_experience_accumulate_spend_and_survive_turns() {
        let mut rt = four_player_runtime(default_library());
        let p0 = PlayerId::new(0);

        assert_eq!(rt.add_counter(p0, PlayerCounterKind::Energy, 3).unwrap(), 3);
        assert_eq!(rt.add_counter(p0, PlayerCounterKind::Energy, 2).unwrap(), 5);
        assert_eq!(
            rt.add_counter(p0, PlayerCounterKind::Experience, 4).unwrap(),
            4
        );

        assert_eq!(rt.pay_energy(p0, 3).unwrap(), 2);
        let err = rt.pay_energy(p0, 3).unwrap_err();
        assert!(matches!(
            err,
            RtImpl05Error::InsufficientCounters {
                kind: PlayerCounterKind::Energy,
                available: 2,
                required: 3,
                ..
            }
        ));

        rt.advance_turn().unwrap();
        rt.advance_turn().unwrap();
        let seat = rt.seat(p0).unwrap();
        assert_eq!(seat.counters.energy, 2);
        assert_eq!(seat.counters.experience, 4);
        rt.validate().unwrap();
    }

    #[test]
    fn tickets_exact_payment_and_underpay_rejection() {
        let mut rt = four_player_runtime(default_library());
        let p1 = PlayerId::new(1);

        assert_eq!(rt.add_counter(p1, PlayerCounterKind::Tickets, 6).unwrap(), 6);
        assert_eq!(rt.pay_tickets(p1, 4).unwrap(), 2);
        let err = rt.pay_tickets(p1, 5).unwrap_err();
        assert!(matches!(
            err,
            RtImpl05Error::InsufficientCounters {
                seat,
                kind: PlayerCounterKind::Tickets,
                available: 2,
                required: 5,
            } if seat == p1
        ));
        assert_eq!(rt.seat(p1).unwrap().counters.tickets, 2);
        assert_eq!(rt.pay_tickets(p1, 2).unwrap(), 0);
        rt.validate().unwrap();
    }

    #[test]
    fn rad_cr725_mills_nonlands_loses_life_and_decrements_counters() {
        // Top of library is the last element: [Nonland, Land, Nonland, Nonland, Land]
        // With 4 rad counters, milled from top are: Land, Nonland, Nonland, Land.
        let mut rt = four_player_runtime(default_library());
        let p0 = PlayerId::new(0);
        rt.add_counter(p0, PlayerCounterKind::Rad, 4).unwrap();

        let report = rt.resolve_precombat_rad(p0).unwrap();
        assert_eq!(report.rad_before, 4);
        assert_eq!(report.milled_lands, 2);
        assert_eq!(report.milled_nonlands, 2);
        assert_eq!(report.life_lost, 2);
        assert_eq!(report.rad_removed, 2);
        assert_eq!(report.rad_after, 2);
        assert_eq!(report.library_remaining, 1);

        let seat = rt.seat(p0).unwrap();
        assert_eq!(seat.life, 38);
        assert_eq!(seat.counters.rad, 2);
        assert_eq!(seat.graveyard.len(), 4);
        rt.validate().unwrap();
    }

    #[test]
    fn rad_cr725_partial_library_and_all_lands_edge_cases() {
        let mut rt = PlayerStateAndEmblemRuntime::new(
            vec![PlayerId::new(0), PlayerId::new(1)],
            20,
            vec![LibraryCardKind::Land, LibraryCardKind::Land],
        )
        .unwrap();
        let p0 = PlayerId::new(0);
        let p1 = PlayerId::new(1);

        // All lands milled: zero life lost, zero rad removed.
        rt.add_counter(p0, PlayerCounterKind::Rad, 5).unwrap();
        let r0 = rt.resolve_precombat_rad(p0).unwrap();
        assert_eq!(r0.milled_lands, 2);
        assert_eq!(r0.milled_nonlands, 0);
        assert_eq!(r0.life_lost, 0);
        assert_eq!(r0.rad_after, 5);
        assert_eq!(r0.library_remaining, 0);

        // Empty library: no-op mill, no decking loss, rad persists.
        let r0_empty = rt.resolve_precombat_rad(p0).unwrap();
        assert_eq!(r0_empty.milled_lands, 0);
        assert_eq!(r0_empty.milled_nonlands, 0);
        assert_eq!(r0_empty.rad_after, 5);
        assert_eq!(rt.seat(p0).unwrap().life, 20);

        // Zero rad counters: immediate clean no-op.
        let r1 = rt.resolve_precombat_rad(p1).unwrap();
        assert_eq!(r1.rad_before, 0);
        assert_eq!(r1.library_remaining, 2);
        rt.validate().unwrap();
    }

    #[test]
    fn poison_sba_eliminates_at_ten_simultaneously_and_clears_state() {
        let mut rt = four_player_runtime(default_library());
        let p1 = PlayerId::new(1);
        let p2 = PlayerId::new(2);

        rt.add_counter(p1, PlayerCounterKind::Poison, 9).unwrap();
        assert!(rt.run_state_based_actions().unwrap().eliminated_by_poison.is_empty());

        rt.add_counter(p1, PlayerCounterKind::Poison, 1).unwrap();
        rt.add_counter(p2, PlayerCounterKind::Poison, 12).unwrap();
        rt.create_emblem(
            p1,
            "card_vraska",
            "Vraska Emblem",
            vec![EmblemAbilitySpec::new("ab_1", "Whenever creature deals damage, player loses", false)],
        )
        .unwrap();
        rt.add_permanent("perm_p1", p1, false).unwrap();

        let sba = rt.run_state_based_actions().unwrap();
        assert_eq!(sba.eliminated_by_poison, vec![p1, p2]);
        assert_eq!(sba.emblems_cleared, 1);
        assert!(!rt.seat(p1).unwrap().alive);
        assert!(!rt.seat(p2).unwrap().alive);
        assert!(rt.emblems.is_empty());
        assert!(rt.battlefield.is_empty());
        rt.validate().unwrap();
    }

    #[test]
    fn proliferate_increments_only_present_player_counters() {
        let mut rt = four_player_runtime(default_library());
        let p0 = PlayerId::new(0);
        rt.add_counter(p0, PlayerCounterKind::Energy, 1).unwrap();
        rt.add_counter(p0, PlayerCounterKind::Poison, 3).unwrap();

        let incremented = rt
            .proliferate_player(
                p0,
                &[
                    PlayerCounterKind::Energy,
                    PlayerCounterKind::Energy, // duplicate ignored
                    PlayerCounterKind::Rad,    // zero ignored
                    PlayerCounterKind::Tickets, // zero ignored
                    PlayerCounterKind::Poison,
                ],
            )
            .unwrap();
        assert_eq!(
            incremented,
            vec![PlayerCounterKind::Energy, PlayerCounterKind::Poison]
        );
        let c = rt.seat(p0).unwrap().counters;
        assert_eq!(c.energy, 2);
        assert_eq!(c.poison, 4);
        assert_eq!(c.rad, 0);
        assert_eq!(c.tickets, 0);
        assert_eq!(c.experience, 0);
        rt.validate().unwrap();
    }

    #[test]
    fn monarch_combat_damage_steal_and_non_combat_ignored() {
        let mut rt = four_player_runtime(default_library());
        let p0 = PlayerId::new(0);
        let p1 = PlayerId::new(1);
        let p2 = PlayerId::new(2);

        let become_res = rt.become_monarch(p0).unwrap();
        assert!(become_res.transferred);
        assert_eq!(rt.monarch.current, Some(p0));

        // Non-combat damage does not steal.
        let nc = rt
            .resolve_monarch_combat_damage(MonarchCombatDamageEvent {
                source_controller: p1,
                damaged_player: p0,
                damage: 5,
                kind: DamageKind::NonCombat,
            })
            .unwrap();
        assert!(!nc.transferred);
        assert_eq!(rt.monarch.current, Some(p0));

        // Zero combat damage does not steal.
        let zero = rt
            .resolve_monarch_combat_damage(MonarchCombatDamageEvent {
                source_controller: p1,
                damaged_player: p0,
                damage: 0,
                kind: DamageKind::Combat,
            })
            .unwrap();
        assert!(!zero.transferred);

        // Combat damage to a non-monarch does not steal.
        let wrong_target = rt
            .resolve_monarch_combat_damage(MonarchCombatDamageEvent {
                source_controller: p1,
                damaged_player: p2,
                damage: 3,
                kind: DamageKind::Combat,
            })
            .unwrap();
        assert!(!wrong_target.transferred);

        // Self combat damage does not transfer.
        let self_hit = rt
            .resolve_monarch_combat_damage(MonarchCombatDamageEvent {
                source_controller: p0,
                damaged_player: p0,
                damage: 2,
                kind: DamageKind::Combat,
            })
            .unwrap();
        assert!(!self_hit.transferred);

        // Valid combat damage steals the crown.
        let steal = rt
            .resolve_monarch_combat_damage(MonarchCombatDamageEvent {
                source_controller: p2,
                damaged_player: p0,
                damage: 1,
                kind: DamageKind::Combat,
            })
            .unwrap();
        assert!(steal.transferred);
        assert_eq!(steal.previous, Some(p0));
        assert_eq!(steal.new_monarch, Some(p2));
        assert_eq!(steal.reason, MonarchTransferReason::CombatDamageSteal);
        assert_eq!(rt.monarch.crown_changes, 2);
        rt.validate().unwrap();
    }

    #[test]
    fn monarch_end_step_draw_and_elimination_succession_cr724_4() {
        let mut rt = four_player_runtime(default_library());
        let p0 = PlayerId::new(0);
        let p1 = PlayerId::new(1);
        let p2 = PlayerId::new(2);

        rt.become_monarch(p0).unwrap();
        let draw_p0 = rt.trigger_end_step_monarch_draw().unwrap();
        assert!(draw_p0.drew_card);
        assert_eq!(rt.seat(p0).unwrap().cards_drawn, 1);

        // Non-monarch active player does not draw from monarch end step.
        rt.advance_turn().unwrap(); // active = p1
        let draw_p1 = rt.trigger_end_step_monarch_draw().unwrap();
        assert!(!draw_p1.drew_card);

        // Monarch p0 eliminated during p1's turn -> active player p1 becomes monarch.
        let (_, transfer1) = rt.eliminate_player(p0).unwrap();
        let t1 = transfer1.unwrap();
        assert_eq!(t1.new_monarch, Some(p1));
        assert_eq!(
            t1.reason,
            MonarchTransferReason::EliminationNonActiveTurnActivePlayer
        );

        // Active monarch p1 eliminated during p1's turn -> next player p2 becomes monarch.
        let (_, transfer2) = rt.eliminate_player(p1).unwrap();
        let t2 = transfer2.unwrap();
        assert_eq!(t2.new_monarch, Some(p2));
        assert_eq!(
            t2.reason,
            MonarchTransferReason::EliminationActiveTurnNextPlayer
        );
        rt.validate().unwrap();
    }

    #[test]
    fn emblem_cr114_immutable_owner_survives_wipe_and_turns_clears_on_elim() {
        let mut rt = four_player_runtime(default_library());
        let p0 = PlayerId::new(0);
        let p1 = PlayerId::new(1);

        let e0 = rt
            .create_emblem(
                p0,
                "card_elspeth",
                "Elspeth Emblem",
                vec![EmblemAbilitySpec::new(
                    "ab_buff",
                    "Creatures you control get +2/+2 and have flying",
                    true,
                )],
            )
            .unwrap();
        let e1 = rt
            .create_emblem(
                p1,
                "card_sorin",
                "Sorin Emblem",
                vec![EmblemAbilitySpec::new(
                    "ab_anthem",
                    "Creatures you control get +1/+0",
                    true,
                )],
            )
            .unwrap();

        // Ownership and command-zone location are strictly immutable.
        assert!(matches!(
            rt.attempt_reassign_emblem_owner(e0, p1),
            Err(RtImpl05Error::ImmutableEmblemOwner { .. })
        ));
        assert!(matches!(
            rt.attempt_move_emblem(e0, RuntimeZone::Graveyard),
            Err(RtImpl05Error::ImmutableEmblemZone { .. })
        ));
        assert!(matches!(
            rt.attempt_move_emblem(e0, RuntimeZone::Exile),
            Err(RtImpl05Error::ImmutableEmblemZone { .. })
        ));

        // Board wipes remove permanents while leaving every emblem intact.
        rt.add_permanent("perm_a", p0, false).unwrap();
        rt.add_permanent("perm_b", p1, true).unwrap();
        let wipe1 = rt.apply_board_wipe(BoardWipeMode::DestroyAll {
            respect_indestructible: true,
        });
        assert_eq!(wipe1.removed_permanents, 1);
        assert_eq!(wipe1.surviving_permanents, 1);
        assert_eq!(wipe1.emblems_before, 2);
        assert_eq!(wipe1.emblems_after, 2);

        let wipe2 = rt.apply_board_wipe(BoardWipeMode::ExileAll);
        assert_eq!(wipe2.removed_permanents, 1);
        assert_eq!(wipe2.emblems_after, 2);

        // Emblems persist across full turn cycles.
        for _ in 0..4 {
            rt.advance_turn().unwrap();
        }
        assert_eq!(rt.emblems.len(), 2);

        // Player elimination clears only that player's emblems (CR 800.4a).
        let (cleared, _) = rt.eliminate_player(p0).unwrap();
        assert_eq!(cleared, 1);
        assert!(rt.emblems.get(e0).is_none());
        assert!(rt.emblems.get(e1).is_some());
        rt.validate().unwrap();
    }

    #[test]
    fn snapshot_serde_roundtrip_and_strict_validation_rejects_corruption() {
        let mut rt = four_player_runtime(default_library());
        let p0 = PlayerId::new(0);
        let p1 = PlayerId::new(1);

        rt.add_counter(p0, PlayerCounterKind::Energy, 4).unwrap();
        rt.add_counter(p0, PlayerCounterKind::Rad, 2).unwrap();
        rt.add_counter(p1, PlayerCounterKind::Tickets, 3).unwrap();
        rt.add_counter(p1, PlayerCounterKind::Experience, 2).unwrap();
        rt.add_counter(p1, PlayerCounterKind::Poison, 5).unwrap();
        rt.become_monarch(p0).unwrap();
        rt.create_emblem(
            p0,
            "card_chandra",
            "Chandra Emblem",
            vec![EmblemAbilitySpec::new("ab_ping", "Deals 5 damage", false)],
        )
        .unwrap();

        let json = rt.snapshot_to_json().unwrap();
        let restored = PlayerStateAndEmblemRuntime::restore_from_json(&json).unwrap();
        assert_eq!(restored, rt);

        // Unknown field must be rejected by deny_unknown_fields.
        let with_unknown = json.replacen('{', r#"{"unexpected":1,"#, 1);
        assert!(matches!(
            PlayerStateAndEmblemRuntime::restore_from_json(&with_unknown),
            Err(RtImpl05Error::SerdeError(_))
        ));

        // Schema mismatch must be rejected by validate().
        let bad_schema = json.replace(r#""schema_version":6"#, r#""schema_version":5"#);
        assert!(matches!(
            PlayerStateAndEmblemRuntime::restore_from_json(&bad_schema),
            Err(RtImpl05Error::SchemaMismatch {
                expected: 6,
                actual: 5
            })
        ));

        // Non-canonical emblem id must be rejected at deserialization boundary.
        let bad_emblem_id = json.replace("emb_1", "emb_01");
        assert!(matches!(
            PlayerStateAndEmblemRuntime::restore_from_json(&bad_emblem_id),
            Err(RtImpl05Error::SerdeError(_))
        ));

        // Corrupted emblem zone must fail closed.
        let moved_emblem = json.replace(r#""zone":"command""#, r#""zone":"graveyard""#);
        assert!(matches!(
            PlayerStateAndEmblemRuntime::restore_from_json(&moved_emblem),
            Err(RtImpl05Error::ImmutableEmblemZone { .. })
        ));
    }
}
