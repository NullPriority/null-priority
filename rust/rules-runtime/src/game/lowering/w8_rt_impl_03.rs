//! W8_HOOKLIST:
//! Wave 8T Runtime Implementation Module 03 (`w8_rt_impl_03`) — concrete,
//! self-contained, compile-clean Rust state-machine implementations, strict
//! invariant validators, snapshot serde round-trips, and 10 focused unit tests
//! covering three core rules subsystems (~45 cards est, `card_level` tier):
//!   1. **CR 702.145 / CR 730 Daybound / Nightbound** — global day/night
//!      designation tracking, active-player spell-count transitions
//!      (0 spells during own turn -> Night, 2+ spells during own turn -> Day),
//!      ETB alignment, non-manual-transform enforcement, and monotonic history.
//!   2. **CR 712 Transforming Double-Faced Cards (TDFC)** — face switching on
//!      the battlefield preserving counters/damage/attachments/incarnation,
//!      front-face mana value inheritance (CR 712.8e), stale incarnation guard
//!      (CR 701.28f), and front-only zone-change rules (CR 712.8a / CR 400.7).
//!   3. **CR 310 Battle — Siege** — opponent protector assignment (CR 310.11a),
//!      intrinsic defense counters (CR 310.4b), damage/counter removal to 0,
//!      protector reassignment on controller change (CR 310.10 / CR 704.5w),
//!      and defeat-to-exile-and-may-cast-transformed-free (CR 310.11b) for both
//!      permanent back faces and Sorcery back faces.
//!
//! Integration hooks (zero edits performed to existing files in this wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    #[allow(dead_code)]
//!    pub mod w8_rt_impl_03;
//!    ```
//! 2. `rust/rules-runtime/src/game/state.rs`:
//!    - Persist `DayNightStateMachine` designation/turn-spell counters in
//!      `State` and `Snapshot` alongside existing turn/phase fields.
//!    - Persist `FaceState` and `battle_protector: Option<SeatId>` invariants
//!      aligned with `TransformPermanentRecord` and `SiegeBattleRecord`.
//! 3. `rust/rules-runtime/src/game/scheduler/`:
//!    - Invoke `DayNightStateMachine::advance_turn_untap_check` at the start of
//!      each untap step before priority (CR 730.2a/b state-based turn check,
//!      never uses the stack).
//! 4. `rust/rules-runtime/src/game/events/zone.rs`:
//!    - Enforce CR 712.8a front-face reset and CR 400.7 incarnation bump on
//!      non-battlefield moves via `TransformingDfcEngine::move_zone`.
//!    - Trigger CR 310.11b exile/optional-cast-transformed flow via
//!      `SiegeBattleEngine::resolve_defeat_exile` / `choose_defeat_cast`.
//! 5. `rust/rules-runtime/src/game/sba.rs`:
//!    - Route `Battle — Siege` protector reassignment through
//!      `SiegeBattleEngine::reassign_protector_sba` / `handle_controller_change`
//!      (CR 310.10 / CR 704.5w).
//! 6. `rust/rules-runtime/src/game/layers/facts.rs`:
//!    - Derive back-face mana value from front face via CR 712.8e
//!      (`effective_mana_value`).
//! 7. `rust/rules-runtime/src/game/lowering/battles_vehicles.rs` &
//!    `transform_layouts.rs`:
//!    - Reference `SiegeBackFaceKind` and `TransformingDfcEngine` contracts
//!      when graduating secondary-face `transform` lowering.
//!
//! Zero-compile additive standalone module:
//! - Zero edits to existing files.
//! - Zero crate-internal imports (uses only `std`, `serde`, `serde_json`).
//! - Zero `todo!`/`unimplemented!`/`unreachable!`.
//! - Strict `#[serde(deny_unknown_fields)]` on every serialized struct/enum.
//! - Explicit `schema_version == RT_IMPL_03_SCHEMA_VERSION` snapshot gate.

#![allow(dead_code)]

use std::collections::{BTreeMap, BTreeSet};
use std::fmt;

use serde::{Deserialize, Serialize};

// ---------------------------------------------------------------------------
// Schema & shared constants
// ---------------------------------------------------------------------------

pub const RT_IMPL_03_SCHEMA_VERSION: u16 = 6;
pub const CARDS_EST_RT_IMPL_03: u32 = 45;

// ---------------------------------------------------------------------------
// Shared error type
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ImplErrorKind {
    InvalidArgument,
    InvalidState,
    RuleViolation,
    NotFound,
    StaleIncarnation,
    SchemaMismatch,
    Serialization,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ImplError {
    pub kind: ImplErrorKind,
    pub message: String,
}

impl ImplError {
    pub fn new(kind: ImplErrorKind, message: impl Into<String>) -> Self {
        Self {
            kind,
            message: message.into(),
        }
    }

    pub fn invalid_arg(message: impl Into<String>) -> Self {
        Self::new(ImplErrorKind::InvalidArgument, message)
    }

    pub fn invalid_state(message: impl Into<String>) -> Self {
        Self::new(ImplErrorKind::InvalidState, message)
    }

    pub fn rule_violation(message: impl Into<String>) -> Self {
        Self::new(ImplErrorKind::RuleViolation, message)
    }

    pub fn not_found(message: impl Into<String>) -> Self {
        Self::new(ImplErrorKind::NotFound, message)
    }

    pub fn stale_incarnation(message: impl Into<String>) -> Self {
        Self::new(ImplErrorKind::StaleIncarnation, message)
    }

    pub fn schema_mismatch(message: impl Into<String>) -> Self {
        Self::new(ImplErrorKind::SchemaMismatch, message)
    }

    pub fn serialization(message: impl Into<String>) -> Self {
        Self::new(ImplErrorKind::Serialization, message)
    }
}

impl fmt::Display for ImplError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{:?}: {}", self.kind, self.message)
    }
}

impl std::error::Error for ImplError {}

pub type ImplResult<T> = Result<T, ImplError>;

// ---------------------------------------------------------------------------
// Shared core domain primitives (mirroring canonical game::state semantics)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Default, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum FaceSide {
    #[default]
    Front,
    Back,
}

impl FaceSide {
    pub const fn opposite(self) -> Self {
        match self {
            Self::Front => Self::Back,
            Self::Back => Self::Front,
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LogicalZone {
    Library,
    Hand,
    Battlefield,
    Graveyard,
    Exile,
    Command,
    Stack,
    Outside,
}

impl LogicalZone {
    pub const fn is_battlefield(self) -> bool {
        matches!(self, Self::Battlefield)
    }

    pub const fn is_non_stack_non_battlefield(self) -> bool {
        !matches!(self, Self::Battlefield | Self::Stack)
    }
}

// ---------------------------------------------------------------------------
// 1. CR 702.145 Daybound / Nightbound (and CR 730 Day and Night)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum DayNightDesignation {
    #[default]
    Unset,
    Day,
    Night,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum DayNightTransitionReason {
    InitialDayboundEnters,
    InitialNightboundEnters,
    ExplicitEffect,
    TurnTransitionZeroSpells,
    TurnTransitionTwoPlusSpells,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DayNightObjectState {
    pub object_id: u64,
    pub incarnation: u32,
    pub is_permanent: bool,
    pub has_daybound: bool,
    pub has_nightbound: bool,
    pub face: FaceSide,
    pub can_transform_by_effect: bool,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DayNightTransitionEvent {
    pub turn_number: u64,
    pub previous: DayNightDesignation,
    pub next: DayNightDesignation,
    pub reason: DayNightTransitionReason,
    pub transformed_objects: Vec<u64>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DayNightStateMachine {
    pub designation: DayNightDesignation,
    pub current_turn: u64,
    pub active_player_seat: u16,
    pub last_turn_active_seat: Option<u16>,
    pub previous_turn_spells_cast_by_active: u32,
    pub current_turn_spells_cast_by_active: u32,
    pub tracked_objects: BTreeMap<u64, DayNightObjectState>,
    pub transition_log: Vec<DayNightTransitionEvent>,
}

impl DayNightStateMachine {
    pub fn new(starting_seat: u16) -> Self {
        Self {
            designation: DayNightDesignation::Unset,
            current_turn: 1,
            active_player_seat: starting_seat,
            last_turn_active_seat: None,
            previous_turn_spells_cast_by_active: 0,
            current_turn_spells_cast_by_active: 0,
            tracked_objects: BTreeMap::new(),
            transition_log: Vec::new(),
        }
    }

    /// Registers a permanent on the battlefield under CR 702.145b / 702.145e.
    ///
    /// Returns `Ok(true)` if the object entered transformed to match the
    /// global day/night designation.
    pub fn register_permanent(&mut self, mut obj: DayNightObjectState) -> ImplResult<bool> {
        if !obj.is_permanent {
            return Err(ImplError::invalid_arg(
                "register_permanent requires is_permanent == true",
            ));
        }
        if !obj.has_daybound && !obj.has_nightbound {
            return Err(ImplError::invalid_arg(
                "day/night tracker accepts only objects with daybound or nightbound",
            ));
        }
        if self.tracked_objects.contains_key(&obj.object_id) {
            return Err(ImplError::invalid_state(format!(
                "object {} is already tracked in DayNightStateMachine",
                obj.object_id
            )));
        }

        let mut entered_transformed = false;

        match self.designation {
            DayNightDesignation::Unset => {
                if obj.has_daybound {
                    obj.face = FaceSide::Front;
                    self.designation = DayNightDesignation::Day;
                    self.transition_log.push(DayNightTransitionEvent {
                        turn_number: self.current_turn,
                        previous: DayNightDesignation::Unset,
                        next: DayNightDesignation::Day,
                        reason: DayNightTransitionReason::InitialDayboundEnters,
                        transformed_objects: Vec::new(),
                    });
                } else {
                    obj.face = FaceSide::Back;
                    self.designation = DayNightDesignation::Night;
                    self.transition_log.push(DayNightTransitionEvent {
                        turn_number: self.current_turn,
                        previous: DayNightDesignation::Unset,
                        next: DayNightDesignation::Night,
                        reason: DayNightTransitionReason::InitialNightboundEnters,
                        transformed_objects: Vec::new(),
                    });
                }
            }
            DayNightDesignation::Day => {
                if obj.has_daybound && obj.face != FaceSide::Front {
                    obj.face = FaceSide::Front;
                    entered_transformed = true;
                } else if !obj.has_daybound && obj.has_nightbound && obj.face != FaceSide::Front {
                    obj.face = FaceSide::Front;
                    entered_transformed = true;
                }
            }
            DayNightDesignation::Night => {
                if obj.has_daybound && obj.has_nightbound && obj.face != FaceSide::Back {
                    // CR 702.145b: enters transformed with its nightbound face up.
                    obj.face = FaceSide::Back;
                    entered_transformed = true;
                } else if !obj.has_daybound && obj.has_nightbound && obj.face != FaceSide::Back {
                    obj.face = FaceSide::Back;
                    entered_transformed = true;
                }
            }
        }

        let id = obj.object_id;
        self.tracked_objects.insert(id, obj);
        Ok(entered_transformed)
    }

    pub fn remove_permanent(&mut self, object_id: u64) -> ImplResult<DayNightObjectState> {
        self.tracked_objects.remove(&object_id).ok_or_else(|| {
            ImplError::not_found(format!(
                "tracked day/night object {object_id} not found"
            ))
        })
    }

    /// Records a spell cast event. Under CR 730.2a/b only spells cast by the
    /// active player during their own turn affect the next untap check.
    pub fn record_spell_cast(&mut self, caster_seat: u16, is_spell: bool) -> ImplResult<()> {
        if is_spell && caster_seat == self.active_player_seat {
            self.current_turn_spells_cast_by_active =
                self.current_turn_spells_cast_by_active.saturating_add(1);
        }
        Ok(())
    }

    /// Advances to the next turn's untap step and performs the CR 730.2a/b
    /// day/night transition check (no stack, automatic before priority).
    pub fn advance_turn_untap_check(
        &mut self,
        next_active_seat: u16,
    ) -> ImplResult<Option<DayNightTransitionEvent>> {
        self.last_turn_active_seat = Some(self.active_player_seat);
        self.previous_turn_spells_cast_by_active = self.current_turn_spells_cast_by_active;
        self.current_turn_spells_cast_by_active = 0;
        self.active_player_seat = next_active_seat;
        self.current_turn = self
            .current_turn
            .checked_add(1)
            .ok_or_else(|| ImplError::invalid_state("turn counter overflow"))?;

        let transition = match self.designation {
            DayNightDesignation::Day if self.previous_turn_spells_cast_by_active == 0 => Some((
                DayNightDesignation::Night,
                DayNightTransitionReason::TurnTransitionZeroSpells,
            )),
            DayNightDesignation::Night if self.previous_turn_spells_cast_by_active >= 2 => Some((
                DayNightDesignation::Day,
                DayNightTransitionReason::TurnTransitionTwoPlusSpells,
            )),
            _ => None,
        };

        if let Some((next, reason)) = transition {
            Ok(Some(self.apply_designation_transition(next, reason)?))
        } else {
            Ok(None)
        }
    }

    /// Explicitly sets designation from a spell/ability effect ("it becomes day/night").
    /// CR 730.1: once it becomes day or night, it cannot revert to `Unset`.
    pub fn set_designation_explicit(
        &mut self,
        next: DayNightDesignation,
    ) -> ImplResult<Option<DayNightTransitionEvent>> {
        if next == DayNightDesignation::Unset {
            return Err(ImplError::rule_violation(
                "CR 730.1: day/night designation cannot revert to unset",
            ));
        }
        if self.designation == next {
            return Ok(None);
        }
        Ok(Some(self.apply_designation_transition(
            next,
            DayNightTransitionReason::ExplicitEffect,
        )?))
    }

    /// CR 702.145c / 702.145f: daybound and nightbound permanents cannot be
    /// transformed by arbitrary effects outside the day/night cycle.
    pub fn try_manual_transform(&mut self, object_id: u64) -> ImplResult<()> {
        let obj = self.tracked_objects.get(&object_id).ok_or_else(|| {
            ImplError::not_found(format!("tracked day/night object {object_id} not found"))
        })?;
        if obj.has_daybound || obj.has_nightbound {
            return Err(ImplError::rule_violation(format!(
                "CR 702.145c/f: object {object_id} with daybound/nightbound cannot transform except via day/night"
            )));
        }
        if !obj.can_transform_by_effect {
            return Err(ImplError::rule_violation(format!(
                "object {object_id} is not eligible to transform by effect"
            )));
        }
        Ok(())
    }

    fn apply_designation_transition(
        &mut self,
        next: DayNightDesignation,
        reason: DayNightTransitionReason,
    ) -> ImplResult<DayNightTransitionEvent> {
        let previous = self.designation;
        self.designation = next;
        let mut transformed_objects = Vec::new();

        match next {
            DayNightDesignation::Night => {
                for obj in self.tracked_objects.values_mut() {
                    if obj.is_permanent && obj.has_daybound && obj.has_nightbound && obj.face == FaceSide::Front {
                        obj.face = FaceSide::Back;
                        transformed_objects.push(obj.object_id);
                    }
                }
            }
            DayNightDesignation::Day => {
                for obj in self.tracked_objects.values_mut() {
                    if obj.is_permanent && obj.has_daybound && obj.has_nightbound && obj.face == FaceSide::Back {
                        obj.face = FaceSide::Front;
                        transformed_objects.push(obj.object_id);
                    }
                }
            }
            DayNightDesignation::Unset => {
                return Err(ImplError::rule_violation(
                    "CR 730.1: cannot transition to unset",
                ));
            }
        }

        let event = DayNightTransitionEvent {
            turn_number: self.current_turn,
            previous,
            next,
            reason,
            transformed_objects,
        };
        self.transition_log.push(event.clone());
        Ok(event)
    }

    pub fn validate(&self) -> ImplResult<()> {
        if self.current_turn == 0 {
            return Err(ImplError::invalid_state("current_turn must be >= 1"));
        }
        if self.designation == DayNightDesignation::Unset && !self.transition_log.is_empty() {
            return Err(ImplError::invalid_state(
                "designation is unset but transition_log is non-empty",
            ));
        }

        let mut last_turn = 0u64;
        for ev in &self.transition_log {
            if ev.next == DayNightDesignation::Unset {
                return Err(ImplError::invalid_state(
                    "transition_log contains illegal transition to unset",
                ));
            }
            if ev.previous == ev.next {
                return Err(ImplError::invalid_state(
                    "transition_log contains no-op transition",
                ));
            }
            if ev.turn_number < last_turn {
                return Err(ImplError::invalid_state(
                    "transition_log turn_number is not monotonic",
                ));
            }
            last_turn = ev.turn_number;
        }

        for (&key, obj) in &self.tracked_objects {
            if key != obj.object_id {
                return Err(ImplError::invalid_state(format!(
                    "tracked_objects key {key} disagrees with object_id {}",
                    obj.object_id
                )));
            }
            if !obj.is_permanent {
                return Err(ImplError::invalid_state(format!(
                    "tracked object {key} is marked non-permanent"
                )));
            }
            if !obj.has_daybound && !obj.has_nightbound {
                return Err(ImplError::invalid_state(format!(
                    "tracked object {key} lacks both daybound and nightbound"
                )));
            }
            if obj.has_daybound && obj.has_nightbound {
                match self.designation {
                    DayNightDesignation::Day if obj.face != FaceSide::Front => {
                        return Err(ImplError::invalid_state(format!(
                            "CR 702.145: object {key} is on back face while it is day"
                        )));
                    }
                    DayNightDesignation::Night if obj.face != FaceSide::Back => {
                        return Err(ImplError::invalid_state(format!(
                            "CR 702.145: object {key} is on front face while it is night"
                        )));
                    }
                    DayNightDesignation::Unset => {
                        return Err(ImplError::invalid_state(format!(
                            "object {key} is tracked while designation is unset"
                        )));
                    }
                    _ => {}
                }
            }
        }
        Ok(())
    }

    pub fn to_snapshot_json(&self) -> ImplResult<String> {
        self.validate()?;
        serde_json::to_string_pretty(self).map_err(|e| ImplError::serialization(e.to_string()))
    }

    pub fn from_snapshot_json(raw: &str) -> ImplResult<Self> {
        let parsed: Self =
            serde_json::from_str(raw).map_err(|e| ImplError::serialization(e.to_string()))?;
        parsed.validate()?;
        Ok(parsed)
    }
}

// ---------------------------------------------------------------------------
// 2. CR 712 Transforming Double-Faced Cards (TDFC)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FaceProfile {
    pub face_id: String,
    pub name: String,
    pub card_types: Vec<String>,
    pub subtypes: Vec<String>,
    pub mana_value: u32,
    pub color_mask: u8,
    pub power: Option<i32>,
    pub toughness: Option<i32>,
    pub loyalty: Option<u32>,
    pub defense: Option<u32>,
    pub is_permanent: bool,
    pub can_transform: bool,
}

impl FaceProfile {
    pub fn validate(&self, label: &str) -> ImplResult<()> {
        if self.face_id.trim().is_empty() {
            return Err(ImplError::invalid_state(format!(
                "{label}.face_id must be non-empty"
            )));
        }
        if self.name.trim().is_empty() {
            return Err(ImplError::invalid_state(format!(
                "{label}.name must be non-empty"
            )));
        }
        if self.card_types.is_empty() {
            return Err(ImplError::invalid_state(format!(
                "{label}.card_types must be non-empty"
            )));
        }
        if self.color_mask & !0b0001_1111 != 0 {
            return Err(ImplError::invalid_state(format!(
                "{label}.color_mask has invalid bits outside WUBRG"
            )));
        }
        if self.power.is_some() != self.toughness.is_some() {
            return Err(ImplError::invalid_state(format!(
                "{label} must specify both power and toughness or neither"
            )));
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TransformPermanentRecord {
    pub object_id: u64,
    pub incarnation: u32,
    pub owner_seat: u16,
    pub controller_seat: u16,
    pub zone: LogicalZone,
    pub active_face: FaceSide,
    pub stack_cast_transformed: bool,
    pub front: FaceProfile,
    pub back: FaceProfile,
    pub counters: BTreeMap<String, u32>,
    pub marked_damage: u32,
    pub attachments: BTreeSet<u64>,
    pub attached_to: Option<u64>,
    pub tapped: bool,
    pub summoning_sick: bool,
    pub is_token: bool,
    pub last_transform_incarnation: Option<u32>,
    pub transform_count: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TransformReceipt {
    pub object_id: u64,
    pub incarnation: u32,
    pub previous_face: FaceSide,
    pub new_face: FaceSide,
    pub preserved_counter_total: u64,
    pub preserved_damage: u32,
    pub preserved_attachments: usize,
    pub new_transform_count: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneMoveReceipt {
    pub object_id: u64,
    pub from_zone: LogicalZone,
    pub to_zone: LogicalZone,
    pub old_incarnation: u32,
    pub new_incarnation: u32,
    pub reset_to_front: bool,
    pub cleared_counter_total: u64,
    pub cleared_damage: u32,
    pub detached_count: usize,
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TransformingDfcEngine {
    pub objects: BTreeMap<u64, TransformPermanentRecord>,
}

impl TransformingDfcEngine {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn register_card(&mut self, record: TransformPermanentRecord) -> ImplResult<()> {
        if self.objects.contains_key(&record.object_id) {
            return Err(ImplError::invalid_state(format!(
                "TDFC object {} already exists",
                record.object_id
            )));
        }
        Self::validate_record(record.object_id, &record)?;
        self.objects.insert(record.object_id, record);
        Ok(())
    }

    /// CR 701.28a / CR 712.18: Transforms a permanent on the battlefield,
    /// preserving counters, marked damage, attachments, tap state, and
    /// object incarnation.
    ///
    /// If `expected_incarnation` is provided, rejects stale transform effects
    /// (CR 701.28f).
    pub fn transform_permanent(
        &mut self,
        object_id: u64,
        expected_incarnation: Option<u32>,
    ) -> ImplResult<TransformReceipt> {
        let obj = self.objects.get_mut(&object_id).ok_or_else(|| {
            ImplError::not_found(format!("TDFC object {object_id} not found"))
        })?;

        if let Some(expected) = expected_incarnation
            && obj.incarnation != expected
        {
            return Err(ImplError::stale_incarnation(format!(
                "CR 701.28f: expected incarnation {expected}, actual {}",
                obj.incarnation
            )));
        }
        if !obj.zone.is_battlefield() {
            return Err(ImplError::rule_violation(format!(
                "CR 712.18: only permanents on the battlefield can transform (object {object_id} is in {:?})",
                obj.zone
            )));
        }
        if !obj.front.can_transform {
            return Err(ImplError::rule_violation(format!(
                "CR 701.28c: object {object_id} cannot transform"
            )));
        }

        let previous_face = obj.active_face;
        let new_face = previous_face.opposite();
        obj.active_face = new_face;
        obj.transform_count = obj.transform_count.saturating_add(1);
        obj.last_transform_incarnation = Some(obj.incarnation);

        let preserved_counter_total = obj
            .counters
            .values()
            .fold(0u64, |acc, &v| acc.saturating_add(u64::from(v)));

        Ok(TransformReceipt {
            object_id,
            incarnation: obj.incarnation,
            previous_face,
            new_face,
            preserved_counter_total,
            preserved_damage: obj.marked_damage,
            preserved_attachments: obj.attachments.len(),
            new_transform_count: obj.transform_count,
        })
    }

    /// CR 712.8e: On the battlefield, a transforming DFC's back face derives
    /// its mana value from the front face.
    pub fn effective_mana_value(&self, object_id: u64) -> ImplResult<u32> {
        let obj = self.objects.get(&object_id).ok_or_else(|| {
            ImplError::not_found(format!("TDFC object {object_id} not found"))
        })?;
        Ok(obj.front.mana_value)
    }

    /// CR 712.8a: Outside the battlefield (unless explicitly cast transformed
    /// onto the stack), a TDFC exposes only its front face characteristics.
    pub fn effective_face_profile(&self, object_id: u64) -> ImplResult<&FaceProfile> {
        let obj = self.objects.get(&object_id).ok_or_else(|| {
            ImplError::not_found(format!("TDFC object {object_id} not found"))
        })?;
        let use_back = obj.active_face == FaceSide::Back
            && (obj.zone.is_battlefield()
                || (obj.zone == LogicalZone::Stack && obj.stack_cast_transformed));
        Ok(if use_back { &obj.back } else { &obj.front })
    }

    /// Moves a TDFC to a new zone under CR 400.7 and CR 712.8a:
    /// bumps incarnation, clears battlefield state, and always resets to Front.
    pub fn move_zone(
        &mut self,
        object_id: u64,
        to_zone: LogicalZone,
    ) -> ImplResult<ZoneMoveReceipt> {
        let obj = self.objects.get_mut(&object_id).ok_or_else(|| {
            ImplError::not_found(format!("TDFC object {object_id} not found"))
        })?;
        if obj.zone == to_zone {
            return Err(ImplError::invalid_arg(format!(
                "object {object_id} is already in zone {to_zone:?}"
            )));
        }

        let from_zone = obj.zone;
        let old_incarnation = obj.incarnation;
        let new_incarnation = old_incarnation
            .checked_add(1)
            .ok_or_else(|| ImplError::invalid_state("object incarnation overflow"))?;
        let was_back = obj.active_face == FaceSide::Back;
        let cleared_counter_total = obj
            .counters
            .values()
            .fold(0u64, |acc, &v| acc.saturating_add(u64::from(v)));
        let cleared_damage = obj.marked_damage;
        let detached_count = obj.attachments.len() + usize::from(obj.attached_to.is_some());

        obj.zone = to_zone;
        obj.incarnation = new_incarnation;
        obj.active_face = FaceSide::Front;
        obj.stack_cast_transformed = false;
        obj.counters.clear();
        obj.marked_damage = 0;
        obj.attachments.clear();
        obj.attached_to = None;
        obj.tapped = false;
        obj.summoning_sick = false;
        obj.last_transform_incarnation = None;

        Ok(ZoneMoveReceipt {
            object_id,
            from_zone,
            to_zone,
            old_incarnation,
            new_incarnation,
            reset_to_front: was_back,
            cleared_counter_total,
            cleared_damage,
            detached_count,
        })
    }

    /// CR 712.14: Moves a permanent TDFC from a non-battlefield zone directly
    /// onto the battlefield with its back face up.
    pub fn enter_battlefield_transformed(
        &mut self,
        object_id: u64,
    ) -> ImplResult<ZoneMoveReceipt> {
        let obj = self.objects.get_mut(&object_id).ok_or_else(|| {
            ImplError::not_found(format!("TDFC object {object_id} not found"))
        })?;
        if obj.zone.is_battlefield() {
            return Err(ImplError::rule_violation(format!(
                "object {object_id} is already on the battlefield"
            )));
        }
        if !obj.back.is_permanent {
            return Err(ImplError::rule_violation(format!(
                "CR 712.14: non-permanent back face '{}' cannot enter the battlefield transformed",
                obj.back.name
            )));
        }

        let from_zone = obj.zone;
        let old_incarnation = obj.incarnation;
        let new_incarnation = old_incarnation
            .checked_add(1)
            .ok_or_else(|| ImplError::invalid_state("object incarnation overflow"))?;
        let cleared_counter_total = obj
            .counters
            .values()
            .fold(0u64, |acc, &v| acc.saturating_add(u64::from(v)));
        let cleared_damage = obj.marked_damage;
        let detached_count = obj.attachments.len() + usize::from(obj.attached_to.is_some());

        obj.zone = LogicalZone::Battlefield;
        obj.incarnation = new_incarnation;
        obj.active_face = FaceSide::Back;
        obj.stack_cast_transformed = false;
        obj.counters.clear();
        obj.marked_damage = 0;
        obj.attachments.clear();
        obj.attached_to = None;
        obj.tapped = false;
        obj.summoning_sick = true;
        obj.last_transform_incarnation = None;

        Ok(ZoneMoveReceipt {
            object_id,
            from_zone,
            to_zone: LogicalZone::Battlefield,
            old_incarnation,
            new_incarnation,
            reset_to_front: false,
            cleared_counter_total,
            cleared_damage,
            detached_count,
        })
    }

    /// Casts a TDFC's back face from Exile onto the Stack (e.g., CR 310.11b).
    pub fn cast_back_face_from_exile(&mut self, object_id: u64) -> ImplResult<ZoneMoveReceipt> {
        let obj = self.objects.get_mut(&object_id).ok_or_else(|| {
            ImplError::not_found(format!("TDFC object {object_id} not found"))
        })?;
        if obj.zone != LogicalZone::Exile {
            return Err(ImplError::rule_violation(format!(
                "cast_back_face_from_exile requires object {object_id} to be in Exile, found {:?}",
                obj.zone
            )));
        }

        let old_incarnation = obj.incarnation;
        let new_incarnation = old_incarnation
            .checked_add(1)
            .ok_or_else(|| ImplError::invalid_state("object incarnation overflow"))?;

        obj.zone = LogicalZone::Stack;
        obj.incarnation = new_incarnation;
        obj.active_face = FaceSide::Back;
        obj.stack_cast_transformed = true;
        obj.last_transform_incarnation = None;

        Ok(ZoneMoveReceipt {
            object_id,
            from_zone: LogicalZone::Exile,
            to_zone: LogicalZone::Stack,
            old_incarnation,
            new_incarnation,
            reset_to_front: false,
            cleared_counter_total: 0,
            cleared_damage: 0,
            detached_count: 0,
        })
    }

    fn validate_record(key: u64, obj: &TransformPermanentRecord) -> ImplResult<()> {
        if key != obj.object_id {
            return Err(ImplError::invalid_state(format!(
                "objects key {key} disagrees with object_id {}",
                obj.object_id
            )));
        }
        obj.front.validate(&format!("object[{key}].front"))?;
        obj.back.validate(&format!("object[{key}].back"))?;
        if obj.front.face_id == obj.back.face_id {
            return Err(ImplError::invalid_state(format!(
                "object {key} front and back face_id must differ"
            )));
        }
        if obj.zone.is_non_stack_non_battlefield() {
            if obj.active_face != FaceSide::Front || obj.stack_cast_transformed {
                return Err(ImplError::invalid_state(format!(
                    "CR 712.8a: object {key} in {:?} must have front face active",
                    obj.zone
                )));
            }
        }
        if obj.zone == LogicalZone::Stack && !obj.stack_cast_transformed && obj.active_face != FaceSide::Front {
            return Err(ImplError::invalid_state(format!(
                "CR 712.8a: object {key} on Stack without transformed cast must have front face active"
            )));
        }
        if obj.zone.is_battlefield() && obj.stack_cast_transformed {
            return Err(ImplError::invalid_state(format!(
                "object {key} on Battlefield cannot retain stack_cast_transformed"
            )));
        }
        if obj.zone.is_battlefield() && obj.active_face == FaceSide::Back && !obj.back.is_permanent {
            return Err(ImplError::invalid_state(format!(
                "non-permanent back face '{}' cannot be on Battlefield",
                obj.back.name
            )));
        }
        if !obj.zone.is_battlefield()
            && (!obj.counters.is_empty()
                || obj.marked_damage != 0
                || !obj.attachments.is_empty()
                || obj.attached_to.is_some()
                || obj.tapped)
        {
            return Err(ImplError::invalid_state(format!(
                "object {key} in non-battlefield zone {:?} retains battlefield state",
                obj.zone
            )));
        }
        Ok(())
    }

    pub fn validate(&self) -> ImplResult<()> {
        for (&key, obj) in &self.objects {
            Self::validate_record(key, obj)?;
        }
        Ok(())
    }

    pub fn to_snapshot_json(&self) -> ImplResult<String> {
        self.validate()?;
        serde_json::to_string_pretty(self).map_err(|e| ImplError::serialization(e.to_string()))
    }

    pub fn from_snapshot_json(raw: &str) -> ImplResult<Self> {
        let parsed: Self =
            serde_json::from_str(raw).map_err(|e| ImplError::serialization(e.to_string()))?;
        parsed.validate()?;
        Ok(parsed)
    }
}

// ---------------------------------------------------------------------------
// 3. CR 310 Battle — Siege
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BattleSubtype {
    Siege,
    ControlPoint,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SiegeBackFaceKind {
    PermanentCreature,
    PermanentEnchantment,
    PermanentPlaneswalker,
    PermanentArtifact,
    PermanentVehicle,
    PermanentEquipment,
    PermanentSaga,
    CastSpellSorcery,
}

impl SiegeBackFaceKind {
    pub const fn is_permanent(self) -> bool {
        !matches!(self, Self::CastSpellSorcery)
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SiegeLifecycleState {
    Entering,
    OnBattlefield,
    DefeatedPendingExile,
    ExiledMayCastBack,
    BackFaceOnStack,
    BackFaceOnBattlefield,
    FinishedInGraveyard,
    DeclinedInExile,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntrinsicCounterSpec {
    pub counter_kind: String,
    pub amount: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SiegeBattleRecord {
    pub object_id: u64,
    pub incarnation: u32,
    pub owner_seat: u16,
    pub controller_seat: u16,
    pub protector_seat: Option<u16>,
    pub subtype: BattleSubtype,
    pub printed_defense: u32,
    pub defense_counters: u32,
    pub front_mana_value: u32,
    pub back_face_id: String,
    pub back_face_kind: SiegeBackFaceKind,
    pub back_intrinsic_counter: Option<IntrinsicCounterSpec>,
    pub lifecycle: SiegeLifecycleState,
    pub zone: LogicalZone,
    pub active_face: FaceSide,
    pub cast_without_paying_mana_cost: bool,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", tag = "event")]
pub enum SiegeEvent {
    EnteredWithDefense {
        object_id: u64,
        defense: u32,
        protector: u16,
    },
    DefenseRemoved {
        object_id: u64,
        damage_source: bool,
        requested: u32,
        removed: u32,
        remaining: u32,
    },
    ProtectorAssigned {
        object_id: u64,
        previous: Option<u16>,
        next: u16,
    },
    DefeatedTriggered {
        object_id: u64,
        incarnation: u32,
    },
    ExiledForCastChoice {
        object_id: u64,
        new_incarnation: u32,
    },
    CastTransformedFree {
        object_id: u64,
        back_face_id: String,
        kind: SiegeBackFaceKind,
    },
    DeclinedCastLeftInExile {
        object_id: u64,
    },
    BackFaceResolved {
        object_id: u64,
        final_zone: LogicalZone,
        intrinsic_counter: Option<IntrinsicCounterSpec>,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SiegeBattleEngine {
    pub seats: BTreeSet<u16>,
    pub battles: BTreeMap<u64, SiegeBattleRecord>,
    pub events: Vec<SiegeEvent>,
}

impl SiegeBattleEngine {
    pub fn new(seats: Vec<u16>) -> ImplResult<Self> {
        let seat_set: BTreeSet<u16> = seats.into_iter().collect();
        if seat_set.len() < 2 {
            return Err(ImplError::invalid_arg(
                "CR 310.11a: SiegeBattleEngine requires at least two distinct seats",
            ));
        }
        Ok(Self {
            seats: seat_set,
            battles: BTreeMap::new(),
            events: Vec::new(),
        })
    }

    fn require_valid_opponent_protector(
        &self,
        controller_seat: u16,
        protector_seat: u16,
    ) -> ImplResult<()> {
        if !self.seats.contains(&controller_seat) {
            return Err(ImplError::invalid_arg(format!(
                "unknown controller seat {controller_seat}"
            )));
        }
        if !self.seats.contains(&protector_seat) {
            return Err(ImplError::invalid_arg(format!(
                "unknown protector seat {protector_seat}"
            )));
        }
        if protector_seat == controller_seat {
            return Err(ImplError::rule_violation(format!(
                "CR 310.11a: controller seat {controller_seat} cannot protect its own Siege"
            )));
        }
        Ok(())
    }

    /// CR 310.4b / CR 310.11a: Enters a Siege battle with printed defense
    /// counters and a chosen opponent protector.
    pub fn enter_siege(
        &mut self,
        mut record: SiegeBattleRecord,
        chosen_protector: u16,
    ) -> ImplResult<()> {
        if record.subtype != BattleSubtype::Siege {
            return Err(ImplError::rule_violation(
                "enter_siege requires BattleSubtype::Siege",
            ));
        }
        if self.battles.contains_key(&record.object_id) {
            return Err(ImplError::invalid_state(format!(
                "battle {} already tracked",
                record.object_id
            )));
        }
        if record.printed_defense == 0 {
            return Err(ImplError::invalid_arg(
                "CR 310.4b: printed_defense must be >= 1",
            ));
        }
        if record.back_face_id.trim().is_empty() {
            return Err(ImplError::invalid_arg("back_face_id must be non-empty"));
        }
        if !self.seats.contains(&record.owner_seat) {
            return Err(ImplError::invalid_arg(format!(
                "unknown owner seat {}",
                record.owner_seat
            )));
        }
        self.require_valid_opponent_protector(record.controller_seat, chosen_protector)?;

        record.protector_seat = Some(chosen_protector);
        record.defense_counters = record.printed_defense;
        record.lifecycle = SiegeLifecycleState::OnBattlefield;
        record.zone = LogicalZone::Battlefield;
        record.active_face = FaceSide::Front;
        record.cast_without_paying_mana_cost = false;

        let id = record.object_id;
        let defense = record.defense_counters;
        self.battles.insert(id, record);
        self.events.push(SiegeEvent::EnteredWithDefense {
            object_id: id,
            defense,
            protector: chosen_protector,
        });
        Ok(())
    }

    /// CR 310.6: Damage dealt to a battle removes that many defense counters.
    /// Returns `Ok(true)` if the last defense counter was removed (defeated).
    pub fn apply_damage(&mut self, object_id: u64, damage: u32) -> ImplResult<bool> {
        self.remove_defense_internal(object_id, damage, true)
    }

    /// Removes defense counters due to an effect (non-damage).
    /// Returns `Ok(true)` if the last defense counter was removed (defeated).
    pub fn remove_defense_counters(&mut self, object_id: u64, amount: u32) -> ImplResult<bool> {
        self.remove_defense_internal(object_id, amount, false)
    }

    fn remove_defense_internal(
        &mut self,
        object_id: u64,
        amount: u32,
        damage_source: bool,
    ) -> ImplResult<bool> {
        let battle = self.battles.get_mut(&object_id).ok_or_else(|| {
            ImplError::not_found(format!("battle {object_id} not found"))
        })?;
        if battle.lifecycle != SiegeLifecycleState::OnBattlefield
            || battle.zone != LogicalZone::Battlefield
        {
            return Err(ImplError::rule_violation(format!(
                "battle {object_id} is not active on the battlefield (state: {:?})",
                battle.lifecycle
            )));
        }

        let removed = battle.defense_counters.min(amount);
        battle.defense_counters -= removed;
        let remaining = battle.defense_counters;
        let incarnation = battle.incarnation;
        let defeated = removed > 0 && remaining == 0;

        self.events.push(SiegeEvent::DefenseRemoved {
            object_id,
            damage_source,
            requested: amount,
            removed,
            remaining,
        });

        if defeated {
            battle.lifecycle = SiegeLifecycleState::DefeatedPendingExile;
            self.events.push(SiegeEvent::DefeatedTriggered {
                object_id,
                incarnation,
            });
        }

        Ok(defeated)
    }

    /// CR 310.10 / CR 704.5w: Reassigns a battle's protector to a valid opponent.
    pub fn reassign_protector_sba(
        &mut self,
        object_id: u64,
        new_protector: u16,
    ) -> ImplResult<()> {
        let controller_seat = self
            .battles
            .get(&object_id)
            .ok_or_else(|| ImplError::not_found(format!("battle {object_id} not found")))?
            .controller_seat;
        self.require_valid_opponent_protector(controller_seat, new_protector)?;

        let battle = self.battles.get_mut(&object_id).ok_or_else(|| {
            ImplError::not_found(format!("battle {object_id} not found"))
        })?;
        if !matches!(
            battle.lifecycle,
            SiegeLifecycleState::OnBattlefield | SiegeLifecycleState::DefeatedPendingExile
        ) {
            return Err(ImplError::rule_violation(format!(
                "cannot assign protector while battle {object_id} is in state {:?}",
                battle.lifecycle
            )));
        }
        let previous = battle.protector_seat;
        battle.protector_seat = Some(new_protector);
        self.events.push(SiegeEvent::ProtectorAssigned {
            object_id,
            previous,
            next: new_protector,
        });
        Ok(())
    }

    /// Updates a battle's controller. If the new controller equals the current
    /// protector (illegal under CR 310.11a), `replacement_protector` must be
    /// supplied to immediately assign a new opponent protector (CR 704.5w).
    pub fn handle_controller_change(
        &mut self,
        object_id: u64,
        new_controller: u16,
        replacement_protector: Option<u16>,
    ) -> ImplResult<bool> {
        if !self.seats.contains(&new_controller) {
            return Err(ImplError::invalid_arg(format!(
                "unknown controller seat {new_controller}"
            )));
        }
        let current_protector = self
            .battles
            .get(&object_id)
            .ok_or_else(|| ImplError::not_found(format!("battle {object_id} not found")))?
            .protector_seat;

        let needs_reassign = current_protector == Some(new_controller);
        if needs_reassign {
            let next_protector = replacement_protector.ok_or_else(|| {
                ImplError::rule_violation(format!(
                    "CR 704.5w: controller changed to current protector {new_controller}; replacement_protector required"
                ))
            })?;
            self.require_valid_opponent_protector(new_controller, next_protector)?;

            let battle = self.battles.get_mut(&object_id).ok_or_else(|| {
                ImplError::not_found(format!("battle {object_id} not found"))
            })?;
            battle.controller_seat = new_controller;
            battle.protector_seat = Some(next_protector);
            self.events.push(SiegeEvent::ProtectorAssigned {
                object_id,
                previous: current_protector,
                next: next_protector,
            });
            Ok(true)
        } else {
            let battle = self.battles.get_mut(&object_id).ok_or_else(|| {
                ImplError::not_found(format!("battle {object_id} not found"))
            })?;
            battle.controller_seat = new_controller;
            Ok(false)
        }
    }

    /// CR 310.11b step 1: Exiles a defeated Siege (new incarnation, front face).
    pub fn resolve_defeat_exile(&mut self, object_id: u64) -> ImplResult<()> {
        let battle = self.battles.get_mut(&object_id).ok_or_else(|| {
            ImplError::not_found(format!("battle {object_id} not found"))
        })?;
        if battle.lifecycle != SiegeLifecycleState::DefeatedPendingExile {
            return Err(ImplError::rule_violation(format!(
                "battle {object_id} is not in DefeatedPendingExile (state: {:?})",
                battle.lifecycle
            )));
        }

        battle.incarnation = battle
            .incarnation
            .checked_add(1)
            .ok_or_else(|| ImplError::invalid_state("battle incarnation overflow"))?;
        battle.zone = LogicalZone::Exile;
        battle.active_face = FaceSide::Front;
        battle.protector_seat = None;
        battle.defense_counters = 0;
        battle.cast_without_paying_mana_cost = false;
        battle.lifecycle = SiegeLifecycleState::ExiledMayCastBack;

        let new_incarnation = battle.incarnation;
        self.events.push(SiegeEvent::ExiledForCastChoice {
            object_id,
            new_incarnation,
        });
        Ok(())
    }

    /// CR 310.11b step 2: Controller optionally casts the exiled Siege's back
    /// face transformed without paying its mana cost.
    pub fn choose_defeat_cast(&mut self, object_id: u64, cast_back: bool) -> ImplResult<()> {
        let battle = self.battles.get_mut(&object_id).ok_or_else(|| {
            ImplError::not_found(format!("battle {object_id} not found"))
        })?;
        if battle.lifecycle != SiegeLifecycleState::ExiledMayCastBack
            || battle.zone != LogicalZone::Exile
        {
            return Err(ImplError::rule_violation(format!(
                "battle {object_id} is not awaiting cast choice in Exile (state: {:?})",
                battle.lifecycle
            )));
        }

        if cast_back {
            battle.zone = LogicalZone::Stack;
            battle.active_face = FaceSide::Back;
            battle.cast_without_paying_mana_cost = true;
            battle.lifecycle = SiegeLifecycleState::BackFaceOnStack;
            let back_face_id = battle.back_face_id.clone();
            let kind = battle.back_face_kind;
            self.events.push(SiegeEvent::CastTransformedFree {
                object_id,
                back_face_id,
                kind,
            });
        } else {
            battle.lifecycle = SiegeLifecycleState::DeclinedInExile;
            self.events.push(SiegeEvent::DeclinedCastLeftInExile { object_id });
        }
        Ok(())
    }

    /// Resolves the transformed back-face spell from the Stack:
    /// - `CastSpellSorcery` -> Graveyard (reset to Front face).
    /// - All permanent kinds -> Battlefield (Back face active, intrinsic counters reported).
    pub fn resolve_back_face_spell(&mut self, object_id: u64) -> ImplResult<LogicalZone> {
        let battle = self.battles.get_mut(&object_id).ok_or_else(|| {
            ImplError::not_found(format!("battle {object_id} not found"))
        })?;
        if battle.lifecycle != SiegeLifecycleState::BackFaceOnStack
            || battle.zone != LogicalZone::Stack
        {
            return Err(ImplError::rule_violation(format!(
                "battle {object_id} back face is not on the Stack (state: {:?})",
                battle.lifecycle
            )));
        }

        battle.incarnation = battle
            .incarnation
            .checked_add(1)
            .ok_or_else(|| ImplError::invalid_state("battle incarnation overflow"))?;
        battle.cast_without_paying_mana_cost = false;

        let (final_zone, intrinsic_counter) = if battle.back_face_kind.is_permanent() {
            battle.zone = LogicalZone::Battlefield;
            battle.active_face = FaceSide::Back;
            battle.lifecycle = SiegeLifecycleState::BackFaceOnBattlefield;
            (LogicalZone::Battlefield, battle.back_intrinsic_counter.clone())
        } else {
            battle.zone = LogicalZone::Graveyard;
            battle.active_face = FaceSide::Front;
            battle.lifecycle = SiegeLifecycleState::FinishedInGraveyard;
            (LogicalZone::Graveyard, None)
        };

        self.events.push(SiegeEvent::BackFaceResolved {
            object_id,
            final_zone,
            intrinsic_counter,
        });
        Ok(final_zone)
    }

    /// CR 712.8e: Transformed Siege back faces inherit the front face's mana value.
    pub fn effective_mana_value(&self, object_id: u64) -> ImplResult<u32> {
        let battle = self.battles.get(&object_id).ok_or_else(|| {
            ImplError::not_found(format!("battle {object_id} not found"))
        })?;
        Ok(battle.front_mana_value)
    }

    pub fn validate(&self) -> ImplResult<()> {
        if self.seats.len() < 2 {
            return Err(ImplError::invalid_state(
                "SiegeBattleEngine requires at least 2 seats",
            ));
        }
        for (&key, b) in &self.battles {
            if key != b.object_id {
                return Err(ImplError::invalid_state(format!(
                    "battles key {key} disagrees with object_id {}",
                    b.object_id
                )));
            }
            if !self.seats.contains(&b.owner_seat) || !self.seats.contains(&b.controller_seat) {
                return Err(ImplError::invalid_state(format!(
                    "battle {key} references unknown owner/controller seat"
                )));
            }
            if b.printed_defense == 0 {
                return Err(ImplError::invalid_state(format!(
                    "battle {key} printed_defense must be >= 1"
                )));
            }
            if b.back_face_id.trim().is_empty() {
                return Err(ImplError::invalid_state(format!(
                    "battle {key} back_face_id must be non-empty"
                )));
            }
            if let Some(prot) = b.protector_seat {
                if !self.seats.contains(&prot) {
                    return Err(ImplError::invalid_state(format!(
                        "battle {key} protector seat {prot} not in seats"
                    )));
                }
                if b.subtype == BattleSubtype::Siege && prot == b.controller_seat {
                    return Err(ImplError::invalid_state(format!(
                        "CR 310.11a: battle {key} protector cannot equal controller ({prot})"
                    )));
                }
            }

            match b.lifecycle {
                SiegeLifecycleState::Entering => {}
                SiegeLifecycleState::OnBattlefield => {
                    if b.zone != LogicalZone::Battlefield
                        || b.active_face != FaceSide::Front
                        || b.protector_seat.is_none()
                        || b.defense_counters == 0
                    {
                        return Err(ImplError::invalid_state(format!(
                            "battle {key} violates OnBattlefield invariants"
                        )));
                    }
                }
                SiegeLifecycleState::DefeatedPendingExile => {
                    if b.zone != LogicalZone::Battlefield
                        || b.active_face != FaceSide::Front
                        || b.defense_counters != 0
                    {
                        return Err(ImplError::invalid_state(format!(
                            "battle {key} violates DefeatedPendingExile invariants"
                        )));
                    }
                }
                SiegeLifecycleState::ExiledMayCastBack | SiegeLifecycleState::DeclinedInExile => {
                    if b.zone != LogicalZone::Exile
                        || b.active_face != FaceSide::Front
                        || b.protector_seat.is_some()
                        || b.defense_counters != 0
                    {
                        return Err(ImplError::invalid_state(format!(
                            "battle {key} violates Exile invariants"
                        )));
                    }
                }
                SiegeLifecycleState::BackFaceOnStack => {
                    if b.zone != LogicalZone::Stack
                        || b.active_face != FaceSide::Back
                        || !b.cast_without_paying_mana_cost
                    {
                        return Err(ImplError::invalid_state(format!(
                            "battle {key} violates BackFaceOnStack invariants"
                        )));
                    }
                }
                SiegeLifecycleState::BackFaceOnBattlefield => {
                    if b.zone != LogicalZone::Battlefield
                        || b.active_face != FaceSide::Back
                        || !b.back_face_kind.is_permanent()
                        || b.cast_without_paying_mana_cost
                    {
                        return Err(ImplError::invalid_state(format!(
                            "battle {key} violates BackFaceOnBattlefield invariants"
                        )));
                    }
                }
                SiegeLifecycleState::FinishedInGraveyard => {
                    if b.zone != LogicalZone::Graveyard
                        || b.active_face != FaceSide::Front
                        || b.back_face_kind.is_permanent()
                        || b.cast_without_paying_mana_cost
                    {
                        return Err(ImplError::invalid_state(format!(
                            "battle {key} violates FinishedInGraveyard invariants"
                        )));
                    }
                }
            }
        }
        Ok(())
    }

    pub fn to_snapshot_json(&self) -> ImplResult<String> {
        self.validate()?;
        serde_json::to_string_pretty(self).map_err(|e| ImplError::serialization(e.to_string()))
    }

    pub fn from_snapshot_json(raw: &str) -> ImplResult<Self> {
        let parsed: Self =
            serde_json::from_str(raw).map_err(|e| ImplError::serialization(e.to_string()))?;
        parsed.validate()?;
        Ok(parsed)
    }
}

// ---------------------------------------------------------------------------
// Combined versioned snapshot envelope
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RtImpl03Snapshot {
    pub schema_version: u16,
    pub day_night: DayNightStateMachine,
    pub transform_dfc: TransformingDfcEngine,
    pub siege: SiegeBattleEngine,
}

impl RtImpl03Snapshot {
    pub fn new(
        day_night: DayNightStateMachine,
        transform_dfc: TransformingDfcEngine,
        siege: SiegeBattleEngine,
    ) -> Self {
        Self {
            schema_version: RT_IMPL_03_SCHEMA_VERSION,
            day_night,
            transform_dfc,
            siege,
        }
    }

    pub fn validate(&self) -> ImplResult<()> {
        if self.schema_version != RT_IMPL_03_SCHEMA_VERSION {
            return Err(ImplError::schema_mismatch(format!(
                "expected schema_version {RT_IMPL_03_SCHEMA_VERSION}, found {}",
                self.schema_version
            )));
        }
        self.day_night.validate()?;
        self.transform_dfc.validate()?;
        self.siege.validate()?;
        Ok(())
    }

    pub fn to_json(&self) -> ImplResult<String> {
        self.validate()?;
        serde_json::to_string_pretty(self).map_err(|e| ImplError::serialization(e.to_string()))
    }

    pub fn from_json(raw: &str) -> ImplResult<Self> {
        let parsed: Self =
            serde_json::from_str(raw).map_err(|e| ImplError::serialization(e.to_string()))?;
        parsed.validate()?;
        Ok(parsed)
    }
}

// ---------------------------------------------------------------------------
// 10 Focused Unit Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_daybound_object(id: u64) -> DayNightObjectState {
        DayNightObjectState {
            object_id: id,
            incarnation: 1,
            is_permanent: true,
            has_daybound: true,
            has_nightbound: true,
            face: FaceSide::Front,
            can_transform_by_effect: false,
        }
    }

    fn sample_tdfc(id: u64, back_is_permanent: bool) -> TransformPermanentRecord {
        TransformPermanentRecord {
            object_id: id,
            incarnation: 1,
            owner_seat: 0,
            controller_seat: 0,
            zone: LogicalZone::Battlefield,
            active_face: FaceSide::Front,
            stack_cast_transformed: false,
            front: FaceProfile {
                face_id: format!("front_{id}"),
                name: "Dayside Seeker".to_string(),
                card_types: vec!["Creature".to_string()],
                subtypes: vec!["Human".to_string()],
                mana_value: 3,
                color_mask: 0b00100,
                power: Some(2),
                toughness: Some(2),
                loyalty: None,
                defense: None,
                is_permanent: true,
                can_transform: true,
            },
            back: FaceProfile {
                face_id: format!("back_{id}"),
                name: if back_is_permanent {
                    "Nightside Stalker".to_string()
                } else {
                    "Awaken Surge".to_string()
                },
                card_types: vec![if back_is_permanent {
                    "Creature".to_string()
                } else {
                    "Sorcery".to_string()
                }],
                subtypes: if back_is_permanent {
                    vec!["Werewolf".to_string()]
                } else {
                    Vec::new()
                },
                mana_value: 0,
                color_mask: 0b01000,
                power: back_is_permanent.then_some(4),
                toughness: back_is_permanent.then_some(4),
                loyalty: None,
                defense: None,
                is_permanent: back_is_permanent,
                can_transform: back_is_permanent,
            },
            counters: BTreeMap::new(),
            marked_damage: 0,
            attachments: BTreeSet::new(),
            attached_to: None,
            tapped: false,
            summoning_sick: false,
            is_token: false,
            last_transform_incarnation: None,
            transform_count: 0,
        }
    }

    fn sample_siege(
        id: u64,
        kind: SiegeBackFaceKind,
        intrinsic: Option<IntrinsicCounterSpec>,
    ) -> SiegeBattleRecord {
        SiegeBattleRecord {
            object_id: id,
            incarnation: 1,
            owner_seat: 0,
            controller_seat: 0,
            protector_seat: None,
            subtype: BattleSubtype::Siege,
            printed_defense: 5,
            defense_counters: 0,
            front_mana_value: 4,
            back_face_id: format!("siege_back_{id}"),
            back_face_kind: kind,
            back_intrinsic_counter: intrinsic,
            lifecycle: SiegeLifecycleState::Entering,
            zone: LogicalZone::Stack,
            active_face: FaceSide::Front,
            cast_without_paying_mana_cost: false,
        }
    }

    // Test 1
    #[test]
    fn day_night_initial_daybound_and_zero_spell_night_transition() {
        let mut sm = DayNightStateMachine::new(0);
        assert_eq!(sm.designation, DayNightDesignation::Unset);

        let entered_transformed = sm.register_permanent(sample_daybound_object(10)).unwrap();
        assert!(!entered_transformed);
        assert_eq!(sm.designation, DayNightDesignation::Day);
        assert_eq!(sm.tracked_objects[&10].face, FaceSide::Front);

        // Zero spells cast by active player seat 0 -> becomes Night on next untap.
        let ev = sm.advance_turn_untap_check(1).unwrap().unwrap();
        assert_eq!(ev.previous, DayNightDesignation::Day);
        assert_eq!(ev.next, DayNightDesignation::Night);
        assert_eq!(ev.reason, DayNightTransitionReason::TurnTransitionZeroSpells);
        assert_eq!(ev.transformed_objects, vec![10]);
        assert_eq!(sm.tracked_objects[&10].face, FaceSide::Back);
        sm.validate().unwrap();
    }

    // Test 2
    #[test]
    fn day_night_two_plus_spells_transitions_to_day_and_ignores_opponents() {
        let mut sm = DayNightStateMachine::new(0);
        sm.register_permanent(sample_daybound_object(20)).unwrap();
        sm.advance_turn_untap_check(1).unwrap();
        assert_eq!(sm.designation, DayNightDesignation::Night);

        // Opponent (seat 0) casts 2 spells during seat 1's turn -> must NOT count.
        sm.record_spell_cast(0, true).unwrap();
        sm.record_spell_cast(0, true).unwrap();
        // Active player (seat 1) casts only 1 spell -> stays Night.
        sm.record_spell_cast(1, true).unwrap();
        assert!(sm.advance_turn_untap_check(0).unwrap().is_none());
        assert_eq!(sm.designation, DayNightDesignation::Night);

        // Active player (seat 0) casts 2 spells -> transitions to Day on untap.
        sm.record_spell_cast(0, true).unwrap();
        sm.record_spell_cast(0, true).unwrap();
        let ev = sm.advance_turn_untap_check(1).unwrap().unwrap();
        assert_eq!(ev.previous, DayNightDesignation::Night);
        assert_eq!(ev.next, DayNightDesignation::Day);
        assert_eq!(ev.reason, DayNightTransitionReason::TurnTransitionTwoPlusSpells);
        assert_eq!(ev.transformed_objects, vec![20]);
        assert_eq!(sm.tracked_objects[&20].face, FaceSide::Front);

        // Entering during Day keeps Front; entering during Night flips to Back.
        assert!(sm.set_designation_explicit(DayNightDesignation::Night).unwrap().is_some());
        let entered_night = sm.register_permanent(sample_daybound_object(21)).unwrap();
        assert!(entered_night);
        assert_eq!(sm.tracked_objects[&21].face, FaceSide::Back);
        sm.validate().unwrap();
    }

    // Test 3
    #[test]
    fn day_night_rejects_manual_transform_and_unset_reset() {
        let mut sm = DayNightStateMachine::new(0);
        sm.register_permanent(sample_daybound_object(30)).unwrap();

        let err = sm.try_manual_transform(30).unwrap_err();
        assert_eq!(err.kind, ImplErrorKind::RuleViolation);

        let err = sm
            .set_designation_explicit(DayNightDesignation::Unset)
            .unwrap_err();
        assert_eq!(err.kind, ImplErrorKind::RuleViolation);

        let raw = sm.to_snapshot_json().unwrap();
        let restored = DayNightStateMachine::from_snapshot_json(&raw).unwrap();
        assert_eq!(sm, restored);

        let mut tampered = restored;
        tampered.tracked_objects.get_mut(&30).unwrap().face = FaceSide::Back;
        assert!(tampered.validate().is_err());
    }

    // Test 4
    #[test]
    fn tdfc_transform_preserves_counters_damage_attachments_and_front_mv() {
        let mut eng = TransformingDfcEngine::new();
        let mut card = sample_tdfc(100, true);
        card.counters.insert("+1/+1".to_string(), 3);
        card.marked_damage = 1;
        card.attachments.insert(501);
        card.attachments.insert(502);
        card.tapped = true;
        card.summoning_sick = true;
        eng.register_card(card).unwrap();

        let receipt = eng.transform_permanent(100, Some(1)).unwrap();
        assert_eq!(receipt.previous_face, FaceSide::Front);
        assert_eq!(receipt.new_face, FaceSide::Back);
        assert_eq!(receipt.incarnation, 1);
        assert_eq!(receipt.preserved_counter_total, 3);
        assert_eq!(receipt.preserved_damage, 1);
        assert_eq!(receipt.preserved_attachments, 2);
        assert_eq!(receipt.new_transform_count, 1);

        let obj = &eng.objects[&100];
        assert!(obj.tapped && obj.summoning_sick);
        assert_eq!(eng.effective_face_profile(100).unwrap().name, "Nightside Stalker");
        assert_eq!(eng.effective_mana_value(100).unwrap(), 3);
        eng.validate().unwrap();
    }

    // Test 5
    #[test]
    fn tdfc_zone_change_resets_to_front_and_bumps_incarnation() {
        let mut eng = TransformingDfcEngine::new();
        let mut card = sample_tdfc(101, true);
        card.counters.insert("charge".to_string(), 2);
        card.marked_damage = 1;
        card.attachments.insert(700);
        eng.register_card(card).unwrap();

        eng.transform_permanent(101, Some(1)).unwrap();
        assert_eq!(eng.objects[&101].active_face, FaceSide::Back);

        let moved = eng.move_zone(101, LogicalZone::Graveyard).unwrap();
        assert_eq!(moved.old_incarnation, 1);
        assert_eq!(moved.new_incarnation, 2);
        assert!(moved.reset_to_front);
        assert_eq!(moved.cleared_counter_total, 2);
        assert_eq!(moved.cleared_damage, 1);
        assert_eq!(moved.detached_count, 1);
        assert_eq!(eng.objects[&101].active_face, FaceSide::Front);
        assert_eq!(eng.effective_face_profile(101).unwrap().name, "Dayside Seeker");

        // Stale incarnation guard rejects transform with old incarnation 1.
        let err = eng.transform_permanent(101, Some(1)).unwrap_err();
        assert_eq!(err.kind, ImplErrorKind::StaleIncarnation);
        eng.validate().unwrap();
    }

    // Test 6
    #[test]
    fn tdfc_enter_transformed_and_stack_back_face_invariants() {
        let mut eng = TransformingDfcEngine::new();

        // Permanent back face can enter battlefield transformed from Exile.
        let mut perm = sample_tdfc(102, true);
        perm.zone = LogicalZone::Exile;
        eng.register_card(perm).unwrap();
        let entered = eng.enter_battlefield_transformed(102).unwrap();
        assert_eq!(entered.to_zone, LogicalZone::Battlefield);
        assert_eq!(eng.objects[&102].active_face, FaceSide::Back);
        assert_eq!(eng.effective_face_profile(102).unwrap().name, "Nightside Stalker");

        // Non-permanent Sorcery back face cannot enter battlefield transformed,
        // only cast onto stack from Exile.
        let mut sorcery = sample_tdfc(103, false);
        sorcery.zone = LogicalZone::Exile;
        eng.register_card(sorcery).unwrap();
        assert_eq!(
            eng.enter_battlefield_transformed(103).unwrap_err().kind,
            ImplErrorKind::RuleViolation
        );
        eng.cast_back_face_from_exile(103).unwrap();
        assert_eq!(eng.objects[&103].zone, LogicalZone::Stack);
        assert_eq!(eng.effective_face_profile(103).unwrap().name, "Awaken Surge");
        eng.validate().unwrap();

        // Validator catches illegal Back face in Hand.
        eng.objects.get_mut(&103).unwrap().zone = LogicalZone::Hand;
        assert!(eng.validate().is_err());
    }

    // Test 7
    #[test]
    fn siege_enter_defense_damage_and_defeat_exile_flow() {
        let mut eng = SiegeBattleEngine::new(vec![0, 1, 2]).unwrap();
        let siege = sample_siege(200, SiegeBackFaceKind::PermanentCreature, None);

        // Self-protection must fail under CR 310.11a.
        assert_eq!(
            eng.enter_siege(siege.clone(), 0).unwrap_err().kind,
            ImplErrorKind::RuleViolation
        );

        eng.enter_siege(siege, 1).unwrap();
        assert_eq!(eng.battles[&200].defense_counters, 5);
        assert_eq!(eng.battles[&200].protector_seat, Some(1));

        assert!(!eng.apply_damage(200, 3).unwrap());
        assert_eq!(eng.battles[&200].defense_counters, 2);
        assert!(eng.remove_defense_counters(200, 4).unwrap());
        assert_eq!(eng.battles[&200].defense_counters, 0);
        assert_eq!(eng.battles[&200].lifecycle, SiegeLifecycleState::DefeatedPendingExile);

        eng.resolve_defeat_exile(200).unwrap();
        assert_eq!(eng.battles[&200].zone, LogicalZone::Exile);
        assert_eq!(eng.battles[&200].active_face, FaceSide::Front);
        assert_eq!(eng.battles[&200].incarnation, 2);
        assert_eq!(eng.battles[&200].lifecycle, SiegeLifecycleState::ExiledMayCastBack);
        eng.validate().unwrap();
    }

    // Test 8
    #[test]
    fn siege_cast_permanent_and_sorcery_back_faces_and_decline() {
        let mut eng = SiegeBattleEngine::new(vec![0, 1]).unwrap();

        // Planeswalker back face resolves to Battlefield with loyalty spec & front MV.
        let pw = sample_siege(
            201,
            SiegeBackFaceKind::PermanentPlaneswalker,
            Some(IntrinsicCounterSpec {
                counter_kind: "loyalty".to_string(),
                amount: 4,
            }),
        );
        eng.enter_siege(pw, 1).unwrap();
        eng.apply_damage(201, 5).unwrap();
        eng.resolve_defeat_exile(201).unwrap();
        eng.choose_defeat_cast(201, true).unwrap();
        assert_eq!(eng.battles[&201].lifecycle, SiegeLifecycleState::BackFaceOnStack);
        assert_eq!(eng.resolve_back_face_spell(201).unwrap(), LogicalZone::Battlefield);
        assert_eq!(eng.battles[&201].active_face, FaceSide::Back);
        assert_eq!(eng.effective_mana_value(201).unwrap(), 4);

        // Sorcery back face resolves to Graveyard reset to Front.
        let sorc = sample_siege(202, SiegeBackFaceKind::CastSpellSorcery, None);
        eng.enter_siege(sorc, 1).unwrap();
        eng.apply_damage(202, 5).unwrap();
        eng.resolve_defeat_exile(202).unwrap();
        eng.choose_defeat_cast(202, true).unwrap();
        assert_eq!(eng.resolve_back_face_spell(202).unwrap(), LogicalZone::Graveyard);
        assert_eq!(eng.battles[&202].active_face, FaceSide::Front);

        // Declining cast leaves front face in Exile.
        let decl = sample_siege(203, SiegeBackFaceKind::PermanentEnchantment, None);
        eng.enter_siege(decl, 1).unwrap();
        eng.apply_damage(203, 5).unwrap();
        eng.resolve_defeat_exile(203).unwrap();
        eng.choose_defeat_cast(203, false).unwrap();
        assert_eq!(eng.battles[&203].lifecycle, SiegeLifecycleState::DeclinedInExile);
        assert_eq!(eng.battles[&203].zone, LogicalZone::Exile);
        eng.validate().unwrap();
    }

    // Test 9
    #[test]
    fn siege_controller_change_reassigns_protector_and_validates() {
        let mut eng = SiegeBattleEngine::new(vec![0, 1, 2]).unwrap();
        eng.enter_siege(sample_siege(204, SiegeBackFaceKind::PermanentArtifact, None), 1)
            .unwrap();

        // Changing controller to current protector 1 without replacement fails.
        assert_eq!(
            eng.handle_controller_change(204, 1, None).unwrap_err().kind,
            ImplErrorKind::RuleViolation
        );
        // Assigning self as replacement protector fails.
        assert_eq!(
            eng.handle_controller_change(204, 1, Some(1)).unwrap_err().kind,
            ImplErrorKind::RuleViolation
        );

        let reassigned = eng.handle_controller_change(204, 1, Some(2)).unwrap();
        assert!(reassigned);
        assert_eq!(eng.battles[&204].controller_seat, 1);
        assert_eq!(eng.battles[&204].protector_seat, Some(2));

        // Direct SBA reassignment to another opponent succeeds.
        eng.reassign_protector_sba(204, 0).unwrap();
        assert_eq!(eng.battles[&204].protector_seat, Some(0));
        eng.validate().unwrap();

        // Validator catches illegal protector == controller state.
        eng.battles.get_mut(&204).unwrap().protector_seat = Some(1);
        assert!(eng.validate().is_err());
    }

    // Test 10
    #[test]
    fn combined_snapshot_serde_round_trip_and_strict_rejection() {
        let mut dn = DayNightStateMachine::new(0);
        dn.register_permanent(sample_daybound_object(1)).unwrap();

        let mut tdfc = TransformingDfcEngine::new();
        tdfc.register_card(sample_tdfc(2, true)).unwrap();
        tdfc.transform_permanent(2, Some(1)).unwrap();

        let mut siege = SiegeBattleEngine::new(vec![0, 1]).unwrap();
        siege
            .enter_siege(sample_siege(3, SiegeBackFaceKind::PermanentSaga, None), 1)
            .unwrap();

        let snap = RtImpl03Snapshot::new(dn, tdfc, siege);
        let json = snap.to_json().unwrap();
        let restored = RtImpl03Snapshot::from_json(&json).unwrap();
        assert_eq!(snap, restored);

        // Wrong schema_version is rejected.
        let mut bad_ver = restored;
        bad_ver.schema_version = 5;
        assert_eq!(
            bad_ver.validate().unwrap_err().kind,
            ImplErrorKind::SchemaMismatch
        );

        // Unknown fields are rejected by deny_unknown_fields.
        let bad_json = json.replace(
            "\"schema_version\": 6,",
            "\"schema_version\": 6, \"unexpected\": true,",
        );
        assert_eq!(
            RtImpl03Snapshot::from_json(&bad_json).unwrap_err().kind,
            ImplErrorKind::Serialization
        );
    }
}
