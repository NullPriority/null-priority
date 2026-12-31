//! W8_HOOKLIST:
//! Wave 8T Runtime Implementation 04 (`w8_rt_impl_04`) — concrete,
//! self-contained, compile-clean Rust state machines, strict validators,
//! snapshot serde round-trips, and 10 focused unit tests covering:
//!   1. **CR 709 Split / Fuse / Aftermath / Room Doors**
//!      - Off-stack combined mana value (CR 709.4b) vs on-stack cast half(ves) MV + X
//!      - Fuse hand-only dual cast (CR 702.102)
//!      - Aftermath graveyard-only second-half cast and exile replacement on leave-stack (CR 702.127)
//!      - Room unlocked left/right door flags, battlefield MV sum of unlocked doors only,
//!        sorcery-speed unlock special action, unlock trigger queue, and zone-change reset (CR 709.5)
//!   2. **CR 715 Adventure / Omen / Prepare**
//!      - Adventure off-stack primary characteristics (CR 715.4), secondary resolves to
//!        exile with `on_adventure` designation bound to caster and exile incarnation,
//!        cast-from-exile primary/creature only (CR 715.3d)
//!      - Omen secondary resolves by shuffling into owner's library instead of graveyard/exile
//!      - Prepare counter tracking, battlefield prepared designation, spell-copy cast
//!        consumption leaving the physical permanent on the battlefield, and zone-change reset
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    #[allow(dead_code)]
//!    pub mod w8_rt_impl_04;
//!    ```
//!
//! 2. Companion specification modules (read-only references; zero edits here):
//!    - `lowering/w8_layout_specs.rs` -> `MultiFaceSpec` / `LayoutKind`
//!    - `lowering/w8_card_level_a.rs` -> `SplitCardLevelSpec`, `AdventureCardLevelSpec`,
//!      `PrepareCardLevelSpec`
//!
//! 3. Wave 9 runtime target wiring:
//!    - `actions/cast_paths.rs`: route split/fuse/aftermath/room/adventure/omen/prepare
//!      cast eligibility through `can_cast_split_half`, `cast_split_half`,
//!      `can_cast_adventure_face`, `cast_adventure_face`, and `cast_prepared_inset_copy`.
//!    - `layers/facts.rs`: derive effective mana values via `split_effective_mana_value`
//!      and `adventure_effective_mana_value`.
//!    - `events/zone.rs`: enforce leave-stack / leave-battlefield cleanup via
//!      `split_leave_stack_non_resolve`, `split_leave_battlefield`,
//!      `adventure_leave_stack_non_resolve`, `adventure_leave_exile`, and
//!      `prepare_leave_battlefield`.
//!    - `state/snapshot.rs`: serialize/deserialize `W8RtImpl04Snapshot` with
//!      `validate_snapshot` and `snapshot_round_trip_json`.
//!
//! Zero-compile additive standalone module: zero edits to existing files,
//! zero card-name dispatch, strict `#[serde(deny_unknown_fields)]` on every
//! struct and enum, explicit `schema_version >= 6` gating, and rollback-safe
//! transitions (no partial mutation on `Err`).

#![allow(dead_code)]

use std::collections::BTreeMap;
use std::error::Error as StdError;
use std::fmt;

use serde::{Deserialize, Serialize};

// ---------------------------------------------------------------------------
// Constants & error model
// ---------------------------------------------------------------------------

pub const MIN_W8_RT_IMPL_04_SCHEMA_VERSION: u16 = 6;
pub const MAX_SEATS: u8 = 8;
pub const SPLIT_FAMILY_CARDS_EST: u32 = 25;
pub const ADVENTURE_FAMILY_CARDS_EST: u32 = 20;
pub const TOTAL_CARDS_EST: u32 = SPLIT_FAMILY_CARDS_EST + ADVENTURE_FAMILY_CARDS_EST;

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RtImplErrorCode {
    InvalidSchemaVersion,
    InvalidBlueprint,
    InvalidState,
    IllegalZone,
    IllegalTiming,
    IllegalSeat,
    IllegalFace,
    AlreadyUnlocked,
    NotPrepared,
    InsufficientCounters,
    CounterOverflow,
    SerdeFailure,
    RoundTripMismatch,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RtImplError {
    pub code: RtImplErrorCode,
    pub message: String,
}

impl RtImplError {
    pub fn new(code: RtImplErrorCode, message: impl Into<String>) -> Self {
        Self {
            code,
            message: message.into(),
        }
    }
}

impl fmt::Display for RtImplError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{:?}: {}", self.code, self.message)
    }
}

impl StdError for RtImplError {}

pub type RtImplResult<T> = Result<T, RtImplError>;

fn check_schema_version(version: u16, label: &str) -> RtImplResult<()> {
    if version < MIN_W8_RT_IMPL_04_SCHEMA_VERSION {
        return Err(RtImplError::new(
            RtImplErrorCode::InvalidSchemaVersion,
            format!(
                "{label}: schema_version {version} must be >= {MIN_W8_RT_IMPL_04_SCHEMA_VERSION}"
            ),
        ));
    }
    Ok(())
}

fn check_seat(seat: u8, label: &str) -> RtImplResult<()> {
    if seat >= MAX_SEATS {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalSeat,
            format!("{label}: seat {seat} must be < {MAX_SEATS}"),
        ));
    }
    Ok(())
}

fn require_nonempty_trimmed(value: &str, label: &str) -> RtImplResult<()> {
    if value.trim().is_empty() {
        return Err(RtImplError::new(
            RtImplErrorCode::InvalidBlueprint,
            format!("{label} must be non-empty"),
        ));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Shared card-type taxonomy
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RtCardType {
    Artifact,
    Battle,
    Creature,
    Enchantment,
    Instant,
    Kindred,
    Land,
    Planeswalker,
    Sorcery,
    Room,
    Adventure,
    Omen,
}

fn has_type(types: &[RtCardType], needle: RtCardType) -> bool {
    types.contains(&needle)
}

fn is_instant_or_sorcery(types: &[RtCardType]) -> bool {
    has_type(types, RtCardType::Instant) || has_type(types, RtCardType::Sorcery)
}

// ===========================================================================
// PART 1: CR 709 Split / Fuse / Aftermath / Room Doors
// ===========================================================================

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SplitVariant {
    Plain,
    Fuse,
    Aftermath,
    Room,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SplitZone {
    Hand,
    Library,
    Graveyard,
    Exile,
    Stack,
    Battlefield,
    Command,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CastHalfChoice {
    Left,
    Right,
    BothFused,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RoomDoor {
    Left,
    Right,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SplitFaceProfile {
    pub name: String,
    pub mana_value: u32,
    pub types: Vec<RtCardType>,
    pub instant_speed: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SplitCardBlueprint {
    pub schema_version: u16,
    pub variant: SplitVariant,
    pub left: SplitFaceProfile,
    pub right: SplitFaceProfile,
    pub has_fuse_keyword: bool,
    pub has_aftermath_keyword: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SplitCardState {
    pub zone: SplitZone,
    pub active_cast: Option<CastHalfChoice>,
    pub left_door_unlocked: bool,
    pub right_door_unlocked: bool,
    pub exile_on_leave_stack: bool,
    pub chosen_x: u32,
    pub owner_seat: u8,
    pub controller_seat: u8,
    pub incarnation: u64,
    pub pending_unlock_triggers: Vec<RoomDoor>,
}

impl SplitCardState {
    pub fn in_zone(zone: SplitZone, owner_seat: u8) -> Self {
        Self {
            zone,
            active_cast: None,
            left_door_unlocked: false,
            right_door_unlocked: false,
            exile_on_leave_stack: false,
            chosen_x: 0,
            owner_seat,
            controller_seat: owner_seat,
            incarnation: 0,
            pending_unlock_triggers: Vec::new(),
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SplitTransitionReceipt {
    pub from_zone: SplitZone,
    pub to_zone: SplitZone,
    pub previous_incarnation: u64,
    pub new_incarnation: u64,
    pub cast_choice: Option<CastHalfChoice>,
    pub exiled_by_aftermath_replacement: bool,
    pub unlocked_door: Option<RoomDoor>,
    pub effective_mana_value_after: u32,
}

fn validate_split_face(face: &SplitFaceProfile, label: &str) -> RtImplResult<()> {
    require_nonempty_trimmed(&face.name, &format!("{label}.name"))?;
    if face.types.is_empty() {
        return Err(RtImplError::new(
            RtImplErrorCode::InvalidBlueprint,
            format!("{label}.types must be non-empty"),
        ));
    }
    if has_type(&face.types, RtCardType::Land) {
        return Err(RtImplError::new(
            RtImplErrorCode::InvalidBlueprint,
            format!("{label} split face cannot have Land type"),
        ));
    }
    Ok(())
}

pub fn validate_split_blueprint(bp: &SplitCardBlueprint) -> RtImplResult<()> {
    check_schema_version(bp.schema_version, "split")?;
    validate_split_face(&bp.left, "split.left")?;
    validate_split_face(&bp.right, "split.right")?;
    if bp.left.name.trim().eq_ignore_ascii_case(bp.right.name.trim()) {
        return Err(RtImplError::new(
            RtImplErrorCode::InvalidBlueprint,
            "CR 709: split card halves must have distinct names",
        ));
    }

    match bp.variant {
        SplitVariant::Plain => {
            if bp.has_fuse_keyword || bp.has_aftermath_keyword {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidBlueprint,
                    "Plain split card must not declare fuse or aftermath",
                ));
            }
            if has_type(&bp.left.types, RtCardType::Room)
                || has_type(&bp.right.types, RtCardType::Room)
            {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidBlueprint,
                    "Room subtype requires SplitVariant::Room",
                ));
            }
        }
        SplitVariant::Fuse => {
            if !bp.has_fuse_keyword || bp.has_aftermath_keyword {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidBlueprint,
                    "CR 702.102: Fuse requires has_fuse_keyword=true and has_aftermath_keyword=false",
                ));
            }
            if !is_instant_or_sorcery(&bp.left.types) || !is_instant_or_sorcery(&bp.right.types) {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidBlueprint,
                    "CR 702.102: both Fuse halves must be Instant or Sorcery",
                ));
            }
        }
        SplitVariant::Aftermath => {
            if !bp.has_aftermath_keyword || bp.has_fuse_keyword {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidBlueprint,
                    "CR 702.127: Aftermath requires has_aftermath_keyword=true and has_fuse_keyword=false",
                ));
            }
            if has_type(&bp.left.types, RtCardType::Room)
                || has_type(&bp.right.types, RtCardType::Room)
            {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidBlueprint,
                    "CR 702.127: Aftermath halves cannot be Room cards",
                ));
            }
        }
        SplitVariant::Room => {
            if bp.has_fuse_keyword || bp.has_aftermath_keyword {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidBlueprint,
                    "CR 709.5: Room split card must not declare fuse or aftermath",
                ));
            }
            for (label, face) in [("left", &bp.left), ("right", &bp.right)] {
                if !has_type(&face.types, RtCardType::Enchantment)
                    || !has_type(&face.types, RtCardType::Room)
                {
                    return Err(RtImplError::new(
                        RtImplErrorCode::InvalidBlueprint,
                        format!("CR 709.5: Room {label} face must have Enchantment and Room types"),
                    ));
                }
            }
        }
    }
    Ok(())
}

pub fn validate_split_state(bp: &SplitCardBlueprint, state: &SplitCardState) -> RtImplResult<()> {
    validate_split_blueprint(bp)?;
    check_seat(state.owner_seat, "split.owner_seat")?;
    check_seat(state.controller_seat, "split.controller_seat")?;

    match state.zone {
        SplitZone::Stack => {
            let choice = state.active_cast.ok_or_else(|| {
                RtImplError::new(
                    RtImplErrorCode::InvalidState,
                    "CR 709.3: split spell on stack must record active_cast",
                )
            })?;
            if choice == CastHalfChoice::BothFused && bp.variant != SplitVariant::Fuse {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidState,
                    "CR 702.102: BothFused active_cast is legal only for Fuse cards",
                ));
            }
            if bp.variant == SplitVariant::Aftermath
                && choice == CastHalfChoice::Right
                && !state.exile_on_leave_stack
            {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidState,
                    "CR 702.127a: Aftermath right half on stack must set exile_on_leave_stack=true",
                ));
            }
            if !(bp.variant == SplitVariant::Aftermath && choice == CastHalfChoice::Right)
                && state.exile_on_leave_stack
            {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidState,
                    "exile_on_leave_stack may only be set for an Aftermath right half on stack",
                ));
            }
        }
        _ => {
            if state.active_cast.is_some() {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidState,
                    "active_cast must be None outside the stack",
                ));
            }
            if state.exile_on_leave_stack {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidState,
                    "exile_on_leave_stack must be false outside the stack",
                ));
            }
            if state.chosen_x != 0 {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidState,
                    "chosen_x must be 0 outside the stack",
                ));
            }
        }
    }

    let any_door_state = state.left_door_unlocked
        || state.right_door_unlocked
        || !state.pending_unlock_triggers.is_empty();
    if any_door_state && (bp.variant != SplitVariant::Room || state.zone != SplitZone::Battlefield)
    {
        return Err(RtImplError::new(
            RtImplErrorCode::InvalidState,
            "CR 709.5: Room door flags and unlock triggers exist only for a Room on the battlefield",
        ));
    }

    Ok(())
}

/// Computes the mana value of a split card in its current zone:
/// - Off-stack / non-battlefield (CR 709.4b): sum of both halves' mana values.
/// - On stack (CR 709.3b / 702.102d): mana value of the cast half(ves) plus chosen X.
/// - On battlefield (CR 709.5b): for Room permanents, sum of unlocked doors only.
pub fn split_effective_mana_value(bp: &SplitCardBlueprint, state: &SplitCardState) -> u32 {
    match state.zone {
        SplitZone::Stack => match state.active_cast {
            Some(CastHalfChoice::Left) => bp.left.mana_value.saturating_add(state.chosen_x),
            Some(CastHalfChoice::Right) => bp.right.mana_value.saturating_add(state.chosen_x),
            Some(CastHalfChoice::BothFused) => bp
                .left
                .mana_value
                .saturating_add(bp.right.mana_value)
                .saturating_add(state.chosen_x),
            None => bp.left.mana_value.saturating_add(bp.right.mana_value),
        },
        SplitZone::Battlefield => {
            if bp.variant != SplitVariant::Room {
                return 0;
            }
            let mut total = 0u32;
            if state.left_door_unlocked {
                total = total.saturating_add(bp.left.mana_value);
            }
            if state.right_door_unlocked {
                total = total.saturating_add(bp.right.mana_value);
            }
            total
        }
        _ => bp.left.mana_value.saturating_add(bp.right.mana_value),
    }
}

pub fn split_active_face_names<'a>(
    bp: &'a SplitCardBlueprint,
    state: &SplitCardState,
) -> Vec<&'a str> {
    match state.zone {
        SplitZone::Stack => match state.active_cast {
            Some(CastHalfChoice::Left) => vec![bp.left.name.as_str()],
            Some(CastHalfChoice::Right) => vec![bp.right.name.as_str()],
            Some(CastHalfChoice::BothFused) => vec![bp.left.name.as_str(), bp.right.name.as_str()],
            None => Vec::new(),
        },
        SplitZone::Battlefield => {
            if bp.variant != SplitVariant::Room {
                return Vec::new();
            }
            let mut names = Vec::new();
            if state.left_door_unlocked {
                names.push(bp.left.name.as_str());
            }
            if state.right_door_unlocked {
                names.push(bp.right.name.as_str());
            }
            names
        }
        _ => vec![bp.left.name.as_str(), bp.right.name.as_str()],
    }
}

pub fn can_cast_split_half(
    bp: &SplitCardBlueprint,
    state: &SplitCardState,
    choice: CastHalfChoice,
    caster_seat: u8,
    has_sorcery_timing: bool,
) -> RtImplResult<()> {
    validate_split_state(bp, state)?;
    check_seat(caster_seat, "cast.caster_seat")?;

    if caster_seat != state.owner_seat {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalSeat,
            "only the card owner may cast this split card from hand or graveyard",
        ));
    }

    match (bp.variant, choice, state.zone) {
        (SplitVariant::Fuse, CastHalfChoice::BothFused, SplitZone::Hand) => {}
        (SplitVariant::Fuse, CastHalfChoice::BothFused, other) => {
            return Err(RtImplError::new(
                RtImplErrorCode::IllegalZone,
                format!("CR 702.102a: Fuse dual cast is legal only from Hand, not {other:?}"),
            ));
        }
        (_, CastHalfChoice::BothFused, _) => {
            return Err(RtImplError::new(
                RtImplErrorCode::IllegalFace,
                "CR 702.102: BothFused cast is legal only for Fuse split cards",
            ));
        }
        (SplitVariant::Aftermath, CastHalfChoice::Right, SplitZone::Graveyard) => {}
        (SplitVariant::Aftermath, CastHalfChoice::Right, other) => {
            return Err(RtImplError::new(
                RtImplErrorCode::IllegalZone,
                format!(
                    "CR 702.127a: Aftermath right half may be cast only from Graveyard, not {other:?}"
                ),
            ));
        }
        (SplitVariant::Aftermath, CastHalfChoice::Left, SplitZone::Hand) => {}
        (SplitVariant::Aftermath, CastHalfChoice::Left, other) => {
            return Err(RtImplError::new(
                RtImplErrorCode::IllegalZone,
                format!("CR 702.127: Aftermath left half must be cast from Hand, not {other:?}"),
            ));
        }
        (_, CastHalfChoice::Left | CastHalfChoice::Right, SplitZone::Hand) => {}
        (_, CastHalfChoice::Left | CastHalfChoice::Right, other) => {
            return Err(RtImplError::new(
                RtImplErrorCode::IllegalZone,
                format!("cannot cast split half from {other:?} without a zone-cast permission"),
            ));
        }
    }

    let timing_ok = match choice {
        CastHalfChoice::Left => has_sorcery_timing || bp.left.instant_speed,
        CastHalfChoice::Right => has_sorcery_timing || bp.right.instant_speed,
        CastHalfChoice::BothFused => {
            has_sorcery_timing || (bp.left.instant_speed && bp.right.instant_speed)
        }
    };
    if !timing_ok {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalTiming,
            "chosen split half(ves) require sorcery timing",
        ));
    }
    Ok(())
}

pub fn cast_split_half(
    bp: &SplitCardBlueprint,
    state: &mut SplitCardState,
    choice: CastHalfChoice,
    caster_seat: u8,
    chosen_x: u32,
    has_sorcery_timing: bool,
) -> RtImplResult<SplitTransitionReceipt> {
    can_cast_split_half(bp, state, choice, caster_seat, has_sorcery_timing)?;

    let from_zone = state.zone;
    let prev_inc = state.incarnation;
    let new_inc = prev_inc.saturating_add(1);
    let exile_flag = bp.variant == SplitVariant::Aftermath && choice == CastHalfChoice::Right;

    state.zone = SplitZone::Stack;
    state.active_cast = Some(choice);
    state.exile_on_leave_stack = exile_flag;
    state.chosen_x = chosen_x;
    state.controller_seat = caster_seat;
    state.left_door_unlocked = false;
    state.right_door_unlocked = false;
    state.pending_unlock_triggers.clear();
    state.incarnation = new_inc;

    Ok(SplitTransitionReceipt {
        from_zone,
        to_zone: SplitZone::Stack,
        previous_incarnation: prev_inc,
        new_incarnation: new_inc,
        cast_choice: Some(choice),
        exiled_by_aftermath_replacement: false,
        unlocked_door: None,
        effective_mana_value_after: split_effective_mana_value(bp, state),
    })
}

pub fn resolve_split_spell(
    bp: &SplitCardBlueprint,
    state: &mut SplitCardState,
) -> RtImplResult<SplitTransitionReceipt> {
    validate_split_state(bp, state)?;
    if state.zone != SplitZone::Stack {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalZone,
            "cannot resolve a split card that is not on the stack",
        ));
    }

    let choice = state.active_cast.ok_or_else(|| {
        RtImplError::new(
            RtImplErrorCode::InvalidState,
            "split spell on stack missing active_cast",
        )
    })?;
    let prev_inc = state.incarnation;
    let new_inc = prev_inc.saturating_add(1);

    if state.exile_on_leave_stack {
        state.zone = SplitZone::Exile;
        state.active_cast = None;
        state.exile_on_leave_stack = false;
        state.chosen_x = 0;
        state.controller_seat = state.owner_seat;
        state.incarnation = new_inc;
        return Ok(SplitTransitionReceipt {
            from_zone: SplitZone::Stack,
            to_zone: SplitZone::Exile,
            previous_incarnation: prev_inc,
            new_incarnation: new_inc,
            cast_choice: Some(choice),
            exiled_by_aftermath_replacement: true,
            unlocked_door: None,
            effective_mana_value_after: split_effective_mana_value(bp, state),
        });
    }

    if bp.variant == SplitVariant::Room {
        let unlocked = match choice {
            CastHalfChoice::Left => RoomDoor::Left,
            CastHalfChoice::Right => RoomDoor::Right,
            CastHalfChoice::BothFused => {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidState,
                    "Room cannot resolve as BothFused",
                ));
            }
        };
        state.zone = SplitZone::Battlefield;
        state.active_cast = None;
        state.exile_on_leave_stack = false;
        state.chosen_x = 0;
        state.left_door_unlocked = unlocked == RoomDoor::Left;
        state.right_door_unlocked = unlocked == RoomDoor::Right;
        state.pending_unlock_triggers.clear();
        state.pending_unlock_triggers.push(unlocked);
        state.incarnation = new_inc;
        return Ok(SplitTransitionReceipt {
            from_zone: SplitZone::Stack,
            to_zone: SplitZone::Battlefield,
            previous_incarnation: prev_inc,
            new_incarnation: new_inc,
            cast_choice: Some(choice),
            exiled_by_aftermath_replacement: false,
            unlocked_door: Some(unlocked),
            effective_mana_value_after: split_effective_mana_value(bp, state),
        });
    }

    state.zone = SplitZone::Graveyard;
    state.active_cast = None;
    state.exile_on_leave_stack = false;
    state.chosen_x = 0;
    state.controller_seat = state.owner_seat;
    state.incarnation = new_inc;
    Ok(SplitTransitionReceipt {
        from_zone: SplitZone::Stack,
        to_zone: SplitZone::Graveyard,
        previous_incarnation: prev_inc,
        new_incarnation: new_inc,
        cast_choice: Some(choice),
        exiled_by_aftermath_replacement: false,
        unlocked_door: None,
        effective_mana_value_after: split_effective_mana_value(bp, state),
    })
}

/// Handles a split spell leaving the stack without resolving (countered, bounced,
/// tucked, etc.). Under CR 702.127a, an Aftermath second half cast from a graveyard
/// is exiled instead of moving to any other zone.
pub fn split_leave_stack_non_resolve(
    bp: &SplitCardBlueprint,
    state: &mut SplitCardState,
    attempted_destination: SplitZone,
) -> RtImplResult<SplitTransitionReceipt> {
    validate_split_state(bp, state)?;
    if state.zone != SplitZone::Stack {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalZone,
            "split_leave_stack_non_resolve requires Stack zone",
        ));
    }
    if attempted_destination == SplitZone::Stack || attempted_destination == SplitZone::Battlefield
    {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalZone,
            format!("invalid non-resolve stack exit destination {attempted_destination:?}"),
        ));
    }

    let choice = state.active_cast;
    let prev_inc = state.incarnation;
    let new_inc = prev_inc.saturating_add(1);
    let replaced_to_exile = state.exile_on_leave_stack && attempted_destination != SplitZone::Exile;
    let final_dest = if state.exile_on_leave_stack {
        SplitZone::Exile
    } else {
        attempted_destination
    };

    state.zone = final_dest;
    state.active_cast = None;
    state.exile_on_leave_stack = false;
    state.chosen_x = 0;
    state.controller_seat = state.owner_seat;
    state.incarnation = new_inc;

    Ok(SplitTransitionReceipt {
        from_zone: SplitZone::Stack,
        to_zone: final_dest,
        previous_incarnation: prev_inc,
        new_incarnation: new_inc,
        cast_choice: choice,
        exiled_by_aftermath_replacement: replaced_to_exile,
        unlocked_door: None,
        effective_mana_value_after: split_effective_mana_value(bp, state),
    })
}

/// CR 709.5e: Special action to unlock a locked door of a Room permanent you control.
pub fn unlock_room_door(
    bp: &SplitCardBlueprint,
    state: &mut SplitCardState,
    door: RoomDoor,
    actor_seat: u8,
    has_sorcery_timing: bool,
) -> RtImplResult<SplitTransitionReceipt> {
    validate_split_state(bp, state)?;
    check_seat(actor_seat, "unlock_room_door.actor_seat")?;
    if bp.variant != SplitVariant::Room {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalFace,
            "CR 709.5: only Room permanents have unlockable doors",
        ));
    }
    if state.zone != SplitZone::Battlefield {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalZone,
            "CR 709.5e: Room door can only be unlocked on the battlefield",
        ));
    }
    if actor_seat != state.controller_seat {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalSeat,
            "CR 709.5e: only the Room's controller may unlock a door",
        ));
    }
    if !has_sorcery_timing {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalTiming,
            "CR 709.5e: unlocking a Room door is a sorcery-speed special action",
        ));
    }
    let already_unlocked = match door {
        RoomDoor::Left => state.left_door_unlocked,
        RoomDoor::Right => state.right_door_unlocked,
    };
    if already_unlocked {
        return Err(RtImplError::new(
            RtImplErrorCode::AlreadyUnlocked,
            format!("CR 709.5e: Room {door:?} door is already unlocked"),
        ));
    }

    match door {
        RoomDoor::Left => state.left_door_unlocked = true,
        RoomDoor::Right => state.right_door_unlocked = true,
    }
    state.pending_unlock_triggers.push(door);

    Ok(SplitTransitionReceipt {
        from_zone: SplitZone::Battlefield,
        to_zone: SplitZone::Battlefield,
        previous_incarnation: state.incarnation,
        new_incarnation: state.incarnation,
        cast_choice: None,
        exiled_by_aftermath_replacement: false,
        unlocked_door: Some(door),
        effective_mana_value_after: split_effective_mana_value(bp, state),
    })
}

pub fn drain_room_unlock_triggers(state: &mut SplitCardState) -> Vec<RoomDoor> {
    std::mem::take(&mut state.pending_unlock_triggers)
}

/// Clears Room unlocked-door designations and queued unlock triggers on zone departure.
pub fn split_leave_battlefield(
    bp: &SplitCardBlueprint,
    state: &mut SplitCardState,
    destination: SplitZone,
) -> RtImplResult<SplitTransitionReceipt> {
    validate_split_state(bp, state)?;
    if state.zone != SplitZone::Battlefield {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalZone,
            "split_leave_battlefield requires Battlefield zone",
        ));
    }
    if destination == SplitZone::Battlefield || destination == SplitZone::Stack {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalZone,
            format!("invalid leave-battlefield destination {destination:?}"),
        ));
    }

    let prev_inc = state.incarnation;
    let new_inc = prev_inc.saturating_add(1);

    state.zone = destination;
    state.left_door_unlocked = false;
    state.right_door_unlocked = false;
    state.pending_unlock_triggers.clear();
    state.active_cast = None;
    state.exile_on_leave_stack = false;
    state.chosen_x = 0;
    state.controller_seat = state.owner_seat;
    state.incarnation = new_inc;

    Ok(SplitTransitionReceipt {
        from_zone: SplitZone::Battlefield,
        to_zone: destination,
        previous_incarnation: prev_inc,
        new_incarnation: new_inc,
        cast_choice: None,
        exiled_by_aftermath_replacement: false,
        unlocked_door: None,
        effective_mana_value_after: split_effective_mana_value(bp, state),
    })
}

// ===========================================================================
// PART 2: CR 715 Adventure / Omen / Prepare
// ===========================================================================

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AdventureVariant {
    Adventure,
    Omen,
    Prepare,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AdvZone {
    Hand,
    Library,
    Stack,
    Battlefield,
    Exile,
    Graveyard,
    Command,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CastAdvFace {
    Primary,
    Secondary,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibraryPlacement {
    Top,
    Bottom,
    Shuffled,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AdvFaceProfile {
    pub name: String,
    pub mana_value: u32,
    pub types: Vec<RtCardType>,
    pub instant_speed: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AdventureCardBlueprint {
    pub schema_version: u16,
    pub variant: AdventureVariant,
    pub primary: AdvFaceProfile,
    pub secondary: AdvFaceProfile,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AdventureCardState {
    pub zone: AdvZone,
    pub active_cast: Option<CastAdvFace>,
    pub on_adventure: bool,
    pub adventurer_owner_seat: Option<u8>,
    pub exile_generation: Option<u64>,
    pub prepared: bool,
    pub prepare_counters: u32,
    pub library_placement: Option<LibraryPlacement>,
    pub shuffle_nonce: u64,
    pub owner_seat: u8,
    pub controller_seat: u8,
    pub incarnation: u64,
}

impl AdventureCardState {
    pub fn in_zone(zone: AdvZone, owner_seat: u8) -> Self {
        Self {
            zone,
            active_cast: None,
            on_adventure: false,
            adventurer_owner_seat: None,
            exile_generation: None,
            prepared: false,
            prepare_counters: 0,
            library_placement: None,
            shuffle_nonce: 0,
            owner_seat,
            controller_seat: owner_seat,
            incarnation: 0,
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AdventureTransitionReceipt {
    pub from_zone: AdvZone,
    pub to_zone: AdvZone,
    pub previous_incarnation: u64,
    pub new_incarnation: u64,
    pub cast_face: Option<CastAdvFace>,
    pub marked_on_adventure: bool,
    pub shuffled_into_library: bool,
    pub shuffle_nonce_after: u64,
    pub prepared_copy_created: bool,
    pub prepare_counters_after: u32,
    pub effective_mana_value_after: u32,
}

pub fn validate_adventure_blueprint(bp: &AdventureCardBlueprint) -> RtImplResult<()> {
    check_schema_version(bp.schema_version, "adventure")?;
    require_nonempty_trimmed(&bp.primary.name, "adventure.primary.name")?;
    require_nonempty_trimmed(&bp.secondary.name, "adventure.secondary.name")?;
    if bp.primary.types.is_empty() || bp.secondary.types.is_empty() {
        return Err(RtImplError::new(
            RtImplErrorCode::InvalidBlueprint,
            "adventure primary and secondary types must be non-empty",
        ));
    }
    if bp
        .primary
        .name
        .trim()
        .eq_ignore_ascii_case(bp.secondary.name.trim())
    {
        return Err(RtImplError::new(
            RtImplErrorCode::InvalidBlueprint,
            "CR 715: primary and secondary faces must have distinct names",
        ));
    }
    if !is_instant_or_sorcery(&bp.secondary.types) {
        return Err(RtImplError::new(
            RtImplErrorCode::InvalidBlueprint,
            "CR 715: secondary face must be Instant or Sorcery",
        ));
    }

    match bp.variant {
        AdventureVariant::Adventure => {
            if !has_type(&bp.secondary.types, RtCardType::Adventure) {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidBlueprint,
                    "CR 715.2: Adventure secondary face must carry the Adventure subtype",
                ));
            }
            if has_type(&bp.secondary.types, RtCardType::Omen) {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidBlueprint,
                    "Adventure secondary face must not carry the Omen subtype",
                ));
            }
        }
        AdventureVariant::Omen => {
            if !has_type(&bp.secondary.types, RtCardType::Omen) {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidBlueprint,
                    "Omen secondary face must carry the Omen subtype",
                ));
            }
            if has_type(&bp.secondary.types, RtCardType::Adventure) {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidBlueprint,
                    "Omen secondary face must not carry the Adventure subtype",
                ));
            }
        }
        AdventureVariant::Prepare => {
            if !has_type(&bp.primary.types, RtCardType::Creature) {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidBlueprint,
                    "Prepare primary face must be a Creature",
                ));
            }
            if has_type(&bp.secondary.types, RtCardType::Adventure)
                || has_type(&bp.secondary.types, RtCardType::Omen)
            {
                return Err(RtImplError::new(
                    RtImplErrorCode::InvalidBlueprint,
                    "Prepare inset face must not carry Adventure or Omen subtype",
                ));
            }
        }
    }
    Ok(())
}

pub fn validate_adventure_state(
    bp: &AdventureCardBlueprint,
    state: &AdventureCardState,
) -> RtImplResult<()> {
    validate_adventure_blueprint(bp)?;
    check_seat(state.owner_seat, "adventure.owner_seat")?;
    check_seat(state.controller_seat, "adventure.controller_seat")?;

    if state.zone == AdvZone::Stack {
        if state.active_cast.is_none() {
            return Err(RtImplError::new(
                RtImplErrorCode::InvalidState,
                "adventure card on stack must record active_cast",
            ));
        }
    } else if state.active_cast.is_some() {
        return Err(RtImplError::new(
            RtImplErrorCode::InvalidState,
            "active_cast must be None outside the stack",
        ));
    }

    if state.on_adventure {
        if bp.variant != AdventureVariant::Adventure {
            return Err(RtImplError::new(
                RtImplErrorCode::InvalidState,
                "CR 715.3d: only Adventure cards may have on_adventure=true",
            ));
        }
        if state.zone != AdvZone::Exile {
            return Err(RtImplError::new(
                RtImplErrorCode::InvalidState,
                "CR 715.3d: on_adventure is valid only in Exile",
            ));
        }
        let adv_owner = state.adventurer_owner_seat.ok_or_else(|| {
            RtImplError::new(
                RtImplErrorCode::InvalidState,
                "on_adventure requires adventurer_owner_seat",
            )
        })?;
        check_seat(adv_owner, "adventure.adventurer_owner_seat")?;
        if state.exile_generation != Some(state.incarnation) {
            return Err(RtImplError::new(
                RtImplErrorCode::InvalidState,
                "on_adventure exile_generation must match current exile incarnation",
            ));
        }
    } else if state.adventurer_owner_seat.is_some() || state.exile_generation.is_some() {
        return Err(RtImplError::new(
            RtImplErrorCode::InvalidState,
            "adventurer_owner_seat and exile_generation must be None when on_adventure is false",
        ));
    }

    if bp.variant == AdventureVariant::Prepare {
        if state.zone != AdvZone::Battlefield && (state.prepared || state.prepare_counters > 0) {
            return Err(RtImplError::new(
                RtImplErrorCode::InvalidState,
                "Prepare designation and prepare counters exist only on the battlefield",
            ));
        }
        if state.prepared != (state.prepare_counters > 0) {
            return Err(RtImplError::new(
                RtImplErrorCode::InvalidState,
                "Prepare invariant violated: prepared must equal (prepare_counters > 0)",
            ));
        }
    } else if state.prepared || state.prepare_counters > 0 {
        return Err(RtImplError::new(
            RtImplErrorCode::InvalidState,
            "prepared and prepare_counters must be cleared for non-Prepare variants",
        ));
    }

    if state.zone != AdvZone::Library && state.library_placement.is_some() {
        return Err(RtImplError::new(
            RtImplErrorCode::InvalidState,
            "library_placement may only be set when zone is Library",
        ));
    }

    Ok(())
}

/// CR 715.4: An adventurer card has only its primary (normal) characteristics
/// everywhere except while on the stack as the secondary (Adventure/Omen) spell.
pub fn adventure_effective_mana_value(
    bp: &AdventureCardBlueprint,
    state: &AdventureCardState,
) -> u32 {
    if state.zone == AdvZone::Stack && state.active_cast == Some(CastAdvFace::Secondary) {
        bp.secondary.mana_value
    } else {
        bp.primary.mana_value
    }
}

pub fn can_cast_adventure_face(
    bp: &AdventureCardBlueprint,
    state: &AdventureCardState,
    face: CastAdvFace,
    caster_seat: u8,
    has_sorcery_timing: bool,
) -> RtImplResult<()> {
    validate_adventure_state(bp, state)?;
    check_seat(caster_seat, "adventure.caster_seat")?;

    if face == CastAdvFace::Primary && has_type(&bp.primary.types, RtCardType::Land) {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalFace,
            "Land primary face is played as a land, not cast as a spell",
        ));
    }

    match state.zone {
        AdvZone::Hand => {
            if caster_seat != state.owner_seat {
                return Err(RtImplError::new(
                    RtImplErrorCode::IllegalSeat,
                    "only the card owner may cast from hand",
                ));
            }
            if bp.variant == AdventureVariant::Prepare && face == CastAdvFace::Secondary {
                return Err(RtImplError::new(
                    RtImplErrorCode::IllegalFace,
                    "Prepare inset face cannot be cast directly from hand",
                ));
            }
        }
        AdvZone::Exile => {
            if bp.variant != AdventureVariant::Adventure || !state.on_adventure {
                return Err(RtImplError::new(
                    RtImplErrorCode::IllegalZone,
                    "CR 715.3d: card is not exiled on an adventure",
                ));
            }
            if state.adventurer_owner_seat != Some(caster_seat) {
                return Err(RtImplError::new(
                    RtImplErrorCode::IllegalSeat,
                    "CR 715.3d: only the player who cast the Adventure may cast the creature from exile",
                ));
            }
            if face != CastAdvFace::Primary {
                return Err(RtImplError::new(
                    RtImplErrorCode::IllegalFace,
                    "CR 715.3d: only the primary (creature) face may be cast from exile on an adventure",
                ));
            }
        }
        other => {
            return Err(RtImplError::new(
                RtImplErrorCode::IllegalZone,
                format!("cannot cast adventure/omen/prepare card from {other:?}"),
            ));
        }
    }

    let profile = match face {
        CastAdvFace::Primary => &bp.primary,
        CastAdvFace::Secondary => &bp.secondary,
    };
    if !has_sorcery_timing && !profile.instant_speed {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalTiming,
            "chosen face requires sorcery timing",
        ));
    }
    Ok(())
}

pub fn cast_adventure_face(
    bp: &AdventureCardBlueprint,
    state: &mut AdventureCardState,
    face: CastAdvFace,
    caster_seat: u8,
    has_sorcery_timing: bool,
) -> RtImplResult<AdventureTransitionReceipt> {
    can_cast_adventure_face(bp, state, face, caster_seat, has_sorcery_timing)?;

    let from_zone = state.zone;
    let prev_inc = state.incarnation;
    let new_inc = prev_inc.saturating_add(1);

    state.zone = AdvZone::Stack;
    state.active_cast = Some(face);
    state.on_adventure = false;
    state.adventurer_owner_seat = None;
    state.exile_generation = None;
    state.library_placement = None;
    state.controller_seat = caster_seat;
    state.incarnation = new_inc;

    Ok(AdventureTransitionReceipt {
        from_zone,
        to_zone: AdvZone::Stack,
        previous_incarnation: prev_inc,
        new_incarnation: new_inc,
        cast_face: Some(face),
        marked_on_adventure: false,
        shuffled_into_library: false,
        shuffle_nonce_after: state.shuffle_nonce,
        prepared_copy_created: false,
        prepare_counters_after: state.prepare_counters,
        effective_mana_value_after: adventure_effective_mana_value(bp, state),
    })
}

pub fn resolve_adventure_spell(
    bp: &AdventureCardBlueprint,
    state: &mut AdventureCardState,
) -> RtImplResult<AdventureTransitionReceipt> {
    validate_adventure_state(bp, state)?;
    if state.zone != AdvZone::Stack {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalZone,
            "cannot resolve a card that is not on the stack",
        ));
    }
    let face = state.active_cast.ok_or_else(|| {
        RtImplError::new(
            RtImplErrorCode::InvalidState,
            "stack object missing active_cast",
        )
    })?;
    let prev_inc = state.incarnation;
    let new_inc = prev_inc.saturating_add(1);

    match (bp.variant, face) {
        (AdventureVariant::Adventure, CastAdvFace::Secondary) => {
            let caster = state.controller_seat;
            state.zone = AdvZone::Exile;
            state.active_cast = None;
            state.on_adventure = true;
            state.adventurer_owner_seat = Some(caster);
            state.exile_generation = Some(new_inc);
            state.controller_seat = state.owner_seat;
            state.incarnation = new_inc;
            Ok(AdventureTransitionReceipt {
                from_zone: AdvZone::Stack,
                to_zone: AdvZone::Exile,
                previous_incarnation: prev_inc,
                new_incarnation: new_inc,
                cast_face: Some(face),
                marked_on_adventure: true,
                shuffled_into_library: false,
                shuffle_nonce_after: state.shuffle_nonce,
                prepared_copy_created: false,
                prepare_counters_after: 0,
                effective_mana_value_after: adventure_effective_mana_value(bp, state),
            })
        }
        (AdventureVariant::Omen, CastAdvFace::Secondary) => {
            state.zone = AdvZone::Library;
            state.active_cast = None;
            state.on_adventure = false;
            state.adventurer_owner_seat = None;
            state.exile_generation = None;
            state.library_placement = Some(LibraryPlacement::Shuffled);
            state.shuffle_nonce = state.shuffle_nonce.saturating_add(1);
            state.controller_seat = state.owner_seat;
            state.incarnation = new_inc;
            Ok(AdventureTransitionReceipt {
                from_zone: AdvZone::Stack,
                to_zone: AdvZone::Library,
                previous_incarnation: prev_inc,
                new_incarnation: new_inc,
                cast_face: Some(face),
                marked_on_adventure: false,
                shuffled_into_library: true,
                shuffle_nonce_after: state.shuffle_nonce,
                prepared_copy_created: false,
                prepare_counters_after: 0,
                effective_mana_value_after: adventure_effective_mana_value(bp, state),
            })
        }
        (AdventureVariant::Prepare, CastAdvFace::Primary) => {
            state.zone = AdvZone::Battlefield;
            state.active_cast = None;
            state.prepared = true;
            state.prepare_counters = 1;
            state.incarnation = new_inc;
            Ok(AdventureTransitionReceipt {
                from_zone: AdvZone::Stack,
                to_zone: AdvZone::Battlefield,
                previous_incarnation: prev_inc,
                new_incarnation: new_inc,
                cast_face: Some(face),
                marked_on_adventure: false,
                shuffled_into_library: false,
                shuffle_nonce_after: state.shuffle_nonce,
                prepared_copy_created: false,
                prepare_counters_after: state.prepare_counters,
                effective_mana_value_after: adventure_effective_mana_value(bp, state),
            })
        }
        (_, CastAdvFace::Primary) => {
            state.zone = AdvZone::Battlefield;
            state.active_cast = None;
            state.incarnation = new_inc;
            Ok(AdventureTransitionReceipt {
                from_zone: AdvZone::Stack,
                to_zone: AdvZone::Battlefield,
                previous_incarnation: prev_inc,
                new_incarnation: new_inc,
                cast_face: Some(face),
                marked_on_adventure: false,
                shuffled_into_library: false,
                shuffle_nonce_after: state.shuffle_nonce,
                prepared_copy_created: false,
                prepare_counters_after: 0,
                effective_mana_value_after: adventure_effective_mana_value(bp, state),
            })
        }
        (AdventureVariant::Prepare, CastAdvFace::Secondary) => Err(RtImplError::new(
            RtImplErrorCode::InvalidState,
            "Prepare inset face resolves as a spell copy, never as the physical card on stack",
        )),
    }
}

/// Leaving the stack without resolving (countered, bounced, exiled by another effect)
/// never grants `on_adventure` and never shuffles an Omen into the library.
pub fn adventure_leave_stack_non_resolve(
    bp: &AdventureCardBlueprint,
    state: &mut AdventureCardState,
    destination: AdvZone,
) -> RtImplResult<AdventureTransitionReceipt> {
    validate_adventure_state(bp, state)?;
    if state.zone != AdvZone::Stack {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalZone,
            "adventure_leave_stack_non_resolve requires Stack zone",
        ));
    }
    if destination == AdvZone::Stack || destination == AdvZone::Battlefield {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalZone,
            format!("invalid non-resolve destination {destination:?}"),
        ));
    }

    let face = state.active_cast;
    let prev_inc = state.incarnation;
    let new_inc = prev_inc.saturating_add(1);

    state.zone = destination;
    state.active_cast = None;
    state.on_adventure = false;
    state.adventurer_owner_seat = None;
    state.exile_generation = None;
    state.library_placement = if destination == AdvZone::Library {
        Some(LibraryPlacement::Top)
    } else {
        None
    };
    state.controller_seat = state.owner_seat;
    state.incarnation = new_inc;

    Ok(AdventureTransitionReceipt {
        from_zone: AdvZone::Stack,
        to_zone: destination,
        previous_incarnation: prev_inc,
        new_incarnation: new_inc,
        cast_face: face,
        marked_on_adventure: false,
        shuffled_into_library: false,
        shuffle_nonce_after: state.shuffle_nonce,
        prepared_copy_created: false,
        prepare_counters_after: state.prepare_counters,
        effective_mana_value_after: adventure_effective_mana_value(bp, state),
    })
}

/// Moving an exiled card to another zone revokes its `on_adventure` designation.
pub fn adventure_leave_exile(
    bp: &AdventureCardBlueprint,
    state: &mut AdventureCardState,
    destination: AdvZone,
) -> RtImplResult<AdventureTransitionReceipt> {
    validate_adventure_state(bp, state)?;
    if state.zone != AdvZone::Exile {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalZone,
            "adventure_leave_exile requires Exile zone",
        ));
    }
    if destination == AdvZone::Exile || destination == AdvZone::Stack {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalZone,
            format!("invalid leave-exile destination {destination:?}"),
        ));
    }

    let prev_inc = state.incarnation;
    let new_inc = prev_inc.saturating_add(1);

    state.zone = destination;
    state.on_adventure = false;
    state.adventurer_owner_seat = None;
    state.exile_generation = None;
    state.library_placement = if destination == AdvZone::Library {
        Some(LibraryPlacement::Top)
    } else {
        None
    };
    state.controller_seat = state.owner_seat;
    state.incarnation = new_inc;

    Ok(AdventureTransitionReceipt {
        from_zone: AdvZone::Exile,
        to_zone: destination,
        previous_incarnation: prev_inc,
        new_incarnation: new_inc,
        cast_face: None,
        marked_on_adventure: false,
        shuffled_into_library: false,
        shuffle_nonce_after: state.shuffle_nonce,
        prepared_copy_created: false,
        prepare_counters_after: 0,
        effective_mana_value_after: adventure_effective_mana_value(bp, state),
    })
}

/// Adds prepare counters to a Prepare creature on the battlefield.
pub fn add_prepare_counters(
    bp: &AdventureCardBlueprint,
    state: &mut AdventureCardState,
    delta: u32,
) -> RtImplResult<u32> {
    validate_adventure_state(bp, state)?;
    if bp.variant != AdventureVariant::Prepare {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalFace,
            "add_prepare_counters is valid only for Prepare cards",
        ));
    }
    if state.zone != AdvZone::Battlefield {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalZone,
            "prepare counters can only be added on the battlefield",
        ));
    }
    let next = state.prepare_counters.checked_add(delta).ok_or_else(|| {
        RtImplError::new(
            RtImplErrorCode::CounterOverflow,
            "prepare_counters u32 overflow",
        )
    })?;
    state.prepare_counters = next;
    state.prepared = next > 0;
    Ok(next)
}

/// Casts the inset spell copy of a prepared creature, consuming one prepare counter
/// while keeping the physical creature permanent on the battlefield.
pub fn cast_prepared_inset_copy(
    bp: &AdventureCardBlueprint,
    state: &mut AdventureCardState,
    caster_seat: u8,
    has_sorcery_timing: bool,
) -> RtImplResult<AdventureTransitionReceipt> {
    validate_adventure_state(bp, state)?;
    check_seat(caster_seat, "prepare.caster_seat")?;
    if bp.variant != AdventureVariant::Prepare {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalFace,
            "cast_prepared_inset_copy is valid only for Prepare cards",
        ));
    }
    if state.zone != AdvZone::Battlefield {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalZone,
            "Prepare creature must be on the battlefield to cast its prepared inset copy",
        ));
    }
    if caster_seat != state.controller_seat {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalSeat,
            "only the Prepare permanent's controller may cast its prepared copy",
        ));
    }
    if !has_sorcery_timing && !bp.secondary.instant_speed {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalTiming,
            "Prepare inset copy requires sorcery timing",
        ));
    }
    if !state.prepared || state.prepare_counters == 0 {
        return Err(RtImplError::new(
            RtImplErrorCode::NotPrepared,
            "creature is not prepared (no prepare counters remaining)",
        ));
    }

    let next_counters = state.prepare_counters.checked_sub(1).ok_or_else(|| {
        RtImplError::new(
            RtImplErrorCode::InsufficientCounters,
            "prepare_counters underflow",
        )
    })?;
    state.prepare_counters = next_counters;
    state.prepared = next_counters > 0;

    Ok(AdventureTransitionReceipt {
        from_zone: AdvZone::Battlefield,
        to_zone: AdvZone::Battlefield,
        previous_incarnation: state.incarnation,
        new_incarnation: state.incarnation,
        cast_face: Some(CastAdvFace::Secondary),
        marked_on_adventure: false,
        shuffled_into_library: false,
        shuffle_nonce_after: state.shuffle_nonce,
        prepared_copy_created: true,
        prepare_counters_after: state.prepare_counters,
        effective_mana_value_after: adventure_effective_mana_value(bp, state),
    })
}

/// Clears `prepared` and all prepare counters when a Prepare creature leaves the battlefield.
pub fn prepare_leave_battlefield(
    bp: &AdventureCardBlueprint,
    state: &mut AdventureCardState,
    destination: AdvZone,
) -> RtImplResult<AdventureTransitionReceipt> {
    validate_adventure_state(bp, state)?;
    if state.zone != AdvZone::Battlefield {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalZone,
            "prepare_leave_battlefield requires Battlefield zone",
        ));
    }
    if destination == AdvZone::Battlefield || destination == AdvZone::Stack {
        return Err(RtImplError::new(
            RtImplErrorCode::IllegalZone,
            format!("invalid leave-battlefield destination {destination:?}"),
        ));
    }

    let prev_inc = state.incarnation;
    let new_inc = prev_inc.saturating_add(1);

    state.zone = destination;
    state.prepared = false;
    state.prepare_counters = 0;
    state.active_cast = None;
    state.library_placement = if destination == AdvZone::Library {
        Some(LibraryPlacement::Top)
    } else {
        None
    };
    state.controller_seat = state.owner_seat;
    state.incarnation = new_inc;

    Ok(AdventureTransitionReceipt {
        from_zone: AdvZone::Battlefield,
        to_zone: destination,
        previous_incarnation: prev_inc,
        new_incarnation: new_inc,
        cast_face: None,
        marked_on_adventure: false,
        shuffled_into_library: false,
        shuffle_nonce_after: state.shuffle_nonce,
        prepared_copy_created: false,
        prepare_counters_after: 0,
        effective_mana_value_after: adventure_effective_mana_value(bp, state),
    })
}

// ===========================================================================
// PART 3: Snapshot envelope, validator & serde round-trip
// ===========================================================================

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SplitSnapshotEntry {
    pub blueprint: SplitCardBlueprint,
    pub state: SplitCardState,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AdventureSnapshotEntry {
    pub blueprint: AdventureCardBlueprint,
    pub state: AdventureCardState,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct W8RtImpl04Snapshot {
    pub schema_version: u16,
    pub split_entries: BTreeMap<String, SplitSnapshotEntry>,
    pub adventure_entries: BTreeMap<String, AdventureSnapshotEntry>,
}

pub fn validate_snapshot(snapshot: &W8RtImpl04Snapshot) -> RtImplResult<()> {
    check_schema_version(snapshot.schema_version, "w8_rt_impl_04_snapshot")?;
    for (id, entry) in &snapshot.split_entries {
        require_nonempty_trimmed(id, "split_entries.key")?;
        validate_split_state(&entry.blueprint, &entry.state)?;
    }
    for (id, entry) in &snapshot.adventure_entries {
        require_nonempty_trimmed(id, "adventure_entries.key")?;
        validate_adventure_state(&entry.blueprint, &entry.state)?;
    }
    Ok(())
}

pub fn snapshot_round_trip_json(
    snapshot: &W8RtImpl04Snapshot,
) -> RtImplResult<W8RtImpl04Snapshot> {
    validate_snapshot(snapshot)?;
    let encoded = serde_json::to_string(snapshot)
        .map_err(|err| RtImplError::new(RtImplErrorCode::SerdeFailure, err.to_string()))?;
    let decoded: W8RtImpl04Snapshot = serde_json::from_str(&encoded)
        .map_err(|err| RtImplError::new(RtImplErrorCode::SerdeFailure, err.to_string()))?;
    validate_snapshot(&decoded)?;
    if decoded != *snapshot {
        return Err(RtImplError::new(
            RtImplErrorCode::RoundTripMismatch,
            "decoded snapshot does not equal input snapshot",
        ));
    }
    Ok(decoded)
}

// ===========================================================================
// PART 4: 10 focused unit tests
// ===========================================================================

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_plain_split() -> SplitCardBlueprint {
        SplitCardBlueprint {
            schema_version: MIN_W8_RT_IMPL_04_SCHEMA_VERSION,
            variant: SplitVariant::Plain,
            left: SplitFaceProfile {
                name: "Fire".to_string(),
                mana_value: 2,
                types: vec![RtCardType::Instant],
                instant_speed: true,
            },
            right: SplitFaceProfile {
                name: "Ice".to_string(),
                mana_value: 2,
                types: vec![RtCardType::Instant],
                instant_speed: true,
            },
            has_fuse_keyword: false,
            has_aftermath_keyword: false,
        }
    }

    fn sample_fuse_split() -> SplitCardBlueprint {
        SplitCardBlueprint {
            schema_version: MIN_W8_RT_IMPL_04_SCHEMA_VERSION,
            variant: SplitVariant::Fuse,
            left: SplitFaceProfile {
                name: "Wear".to_string(),
                mana_value: 2,
                types: vec![RtCardType::Instant],
                instant_speed: true,
            },
            right: SplitFaceProfile {
                name: "Tear".to_string(),
                mana_value: 1,
                types: vec![RtCardType::Instant],
                instant_speed: true,
            },
            has_fuse_keyword: true,
            has_aftermath_keyword: false,
        }
    }

    fn sample_aftermath_split() -> SplitCardBlueprint {
        SplitCardBlueprint {
            schema_version: MIN_W8_RT_IMPL_04_SCHEMA_VERSION,
            variant: SplitVariant::Aftermath,
            left: SplitFaceProfile {
                name: "Cut".to_string(),
                mana_value: 2,
                types: vec![RtCardType::Sorcery],
                instant_speed: false,
            },
            right: SplitFaceProfile {
                name: "Ribbons".to_string(),
                mana_value: 2,
                types: vec![RtCardType::Sorcery],
                instant_speed: false,
            },
            has_fuse_keyword: false,
            has_aftermath_keyword: true,
        }
    }

    fn sample_room_split() -> SplitCardBlueprint {
        SplitCardBlueprint {
            schema_version: MIN_W8_RT_IMPL_04_SCHEMA_VERSION,
            variant: SplitVariant::Room,
            left: SplitFaceProfile {
                name: "Smoky Lounge".to_string(),
                mana_value: 3,
                types: vec![RtCardType::Enchantment, RtCardType::Room],
                instant_speed: false,
            },
            right: SplitFaceProfile {
                name: "Misty Salon".to_string(),
                mana_value: 5,
                types: vec![RtCardType::Enchantment, RtCardType::Room],
                instant_speed: false,
            },
            has_fuse_keyword: false,
            has_aftermath_keyword: false,
        }
    }

    fn sample_adventure() -> AdventureCardBlueprint {
        AdventureCardBlueprint {
            schema_version: MIN_W8_RT_IMPL_04_SCHEMA_VERSION,
            variant: AdventureVariant::Adventure,
            primary: AdvFaceProfile {
                name: "Bonecrusher Giant".to_string(),
                mana_value: 3,
                types: vec![RtCardType::Creature],
                instant_speed: false,
            },
            secondary: AdvFaceProfile {
                name: "Stomp".to_string(),
                mana_value: 2,
                types: vec![RtCardType::Instant, RtCardType::Adventure],
                instant_speed: true,
            },
        }
    }

    fn sample_omen() -> AdventureCardBlueprint {
        AdventureCardBlueprint {
            schema_version: MIN_W8_RT_IMPL_04_SCHEMA_VERSION,
            variant: AdventureVariant::Omen,
            primary: AdvFaceProfile {
                name: "Marang River Regent".to_string(),
                mana_value: 6,
                types: vec![RtCardType::Creature],
                instant_speed: false,
            },
            secondary: AdvFaceProfile {
                name: "Coil and Catch".to_string(),
                mana_value: 4,
                types: vec![RtCardType::Instant, RtCardType::Omen],
                instant_speed: true,
            },
        }
    }

    fn sample_prepare() -> AdventureCardBlueprint {
        AdventureCardBlueprint {
            schema_version: MIN_W8_RT_IMPL_04_SCHEMA_VERSION,
            variant: AdventureVariant::Prepare,
            primary: AdvFaceProfile {
                name: "Prepared Duelist".to_string(),
                mana_value: 2,
                types: vec![RtCardType::Creature],
                instant_speed: false,
            },
            secondary: AdvFaceProfile {
                name: "Quick Strike".to_string(),
                mana_value: 1,
                types: vec![RtCardType::Instant],
                instant_speed: true,
            },
        }
    }

    #[test]
    fn test_01_split_plain_off_stack_mv_sum_and_stack_single_face_mv() {
        let bp = sample_plain_split();
        let mut st = SplitCardState::in_zone(SplitZone::Hand, 0);
        assert_eq!(split_effective_mana_value(&bp, &st), 4);
        assert_eq!(split_active_face_names(&bp, &st), vec!["Fire", "Ice"]);

        let receipt = cast_split_half(&bp, &mut st, CastHalfChoice::Left, 0, 1, false).unwrap();
        assert_eq!(receipt.to_zone, SplitZone::Stack);
        assert_eq!(split_effective_mana_value(&bp, &st), 3);
        assert_eq!(split_active_face_names(&bp, &st), vec!["Fire"]);

        let res = resolve_split_spell(&bp, &mut st).unwrap();
        assert_eq!(res.to_zone, SplitZone::Graveyard);
        assert_eq!(split_effective_mana_value(&bp, &st), 4);
    }

    #[test]
    fn test_02_split_fuse_hand_only_and_combined_stack_mv() {
        let bp = sample_fuse_split();
        let mut st = SplitCardState::in_zone(SplitZone::Graveyard, 0);
        let err = cast_split_half(&bp, &mut st, CastHalfChoice::BothFused, 0, 0, true).unwrap_err();
        assert_eq!(err.code, RtImplErrorCode::IllegalZone);
        assert_eq!(st.zone, SplitZone::Graveyard);

        st.zone = SplitZone::Hand;
        let receipt =
            cast_split_half(&bp, &mut st, CastHalfChoice::BothFused, 0, 0, false).unwrap();
        assert_eq!(receipt.effective_mana_value_after, 3);
        assert_eq!(split_active_face_names(&bp, &st), vec!["Wear", "Tear"]);
        let resolved = resolve_split_spell(&bp, &mut st).unwrap();
        assert_eq!(resolved.to_zone, SplitZone::Graveyard);
        assert!(!resolved.exiled_by_aftermath_replacement);
    }

    #[test]
    fn test_03_split_aftermath_graveyard_only_and_exile_on_leave_stack() {
        let bp = sample_aftermath_split();
        let mut st = SplitCardState::in_zone(SplitZone::Hand, 0);
        let err = cast_split_half(&bp, &mut st, CastHalfChoice::Right, 0, 0, true).unwrap_err();
        assert_eq!(err.code, RtImplErrorCode::IllegalZone);

        cast_split_half(&bp, &mut st, CastHalfChoice::Left, 0, 0, true).unwrap();
        resolve_split_spell(&bp, &mut st).unwrap();
        assert_eq!(st.zone, SplitZone::Graveyard);

        let left_from_gy =
            cast_split_half(&bp, &mut st, CastHalfChoice::Left, 0, 0, true).unwrap_err();
        assert_eq!(left_from_gy.code, RtImplErrorCode::IllegalZone);

        cast_split_half(&bp, &mut st, CastHalfChoice::Right, 0, 3, true).unwrap();
        assert!(st.exile_on_leave_stack);
        assert_eq!(split_effective_mana_value(&bp, &st), 5);

        let bounced = split_leave_stack_non_resolve(&bp, &mut st, SplitZone::Hand).unwrap();
        assert_eq!(bounced.to_zone, SplitZone::Exile);
        assert!(bounced.exiled_by_aftermath_replacement);
        assert!(!st.exile_on_leave_stack);
    }

    #[test]
    fn test_04_split_room_doors_unlock_mv_triggers_and_zone_reset() {
        let bp = sample_room_split();
        let mut st = SplitCardState::in_zone(SplitZone::Hand, 1);
        assert_eq!(split_effective_mana_value(&bp, &st), 8);

        cast_split_half(&bp, &mut st, CastHalfChoice::Left, 1, 0, true).unwrap();
        let entered = resolve_split_spell(&bp, &mut st).unwrap();
        assert_eq!(entered.to_zone, SplitZone::Battlefield);
        assert!(st.left_door_unlocked);
        assert!(!st.right_door_unlocked);
        assert_eq!(split_effective_mana_value(&bp, &st), 3);
        assert_eq!(drain_room_unlock_triggers(&mut st), vec![RoomDoor::Left]);

        let dup = unlock_room_door(&bp, &mut st, RoomDoor::Left, 1, true).unwrap_err();
        assert_eq!(dup.code, RtImplErrorCode::AlreadyUnlocked);

        let instant_err = unlock_room_door(&bp, &mut st, RoomDoor::Right, 1, false).unwrap_err();
        assert_eq!(instant_err.code, RtImplErrorCode::IllegalTiming);

        let unlocked = unlock_room_door(&bp, &mut st, RoomDoor::Right, 1, true).unwrap();
        assert_eq!(unlocked.effective_mana_value_after, 8);
        assert_eq!(split_active_face_names(&bp, &st), vec!["Smoky Lounge", "Misty Salon"]);
        assert_eq!(drain_room_unlock_triggers(&mut st), vec![RoomDoor::Right]);

        split_leave_battlefield(&bp, &mut st, SplitZone::Graveyard).unwrap();
        assert!(!st.left_door_unlocked);
        assert!(!st.right_door_unlocked);
        assert!(st.pending_unlock_triggers.is_empty());
        assert_eq!(split_effective_mana_value(&bp, &st), 8);
    }

    #[test]
    fn test_05_split_invalid_blueprint_and_rollback_safety() {
        let mut bad_room = sample_room_split();
        bad_room.right.types = vec![RtCardType::Enchantment];
        assert_eq!(
            validate_split_blueprint(&bad_room).unwrap_err().code,
            RtImplErrorCode::InvalidBlueprint
        );

        let mut bad_fuse = sample_fuse_split();
        bad_fuse.left.types = vec![RtCardType::Creature];
        assert_eq!(
            validate_split_blueprint(&bad_fuse).unwrap_err().code,
            RtImplErrorCode::InvalidBlueprint
        );

        let mut old_schema = sample_plain_split();
        old_schema.schema_version = 5;
        assert_eq!(
            validate_split_blueprint(&old_schema).unwrap_err().code,
            RtImplErrorCode::InvalidSchemaVersion
        );

        let bp = sample_plain_split();
        let mut st = SplitCardState::in_zone(SplitZone::Hand, 0);
        let before = st.clone();
        let err = cast_split_half(&bp, &mut st, CastHalfChoice::BothFused, 0, 0, true).unwrap_err();
        assert_eq!(err.code, RtImplErrorCode::IllegalFace);
        assert_eq!(st, before);
    }

    #[test]
    fn test_06_adventure_exile_designation_and_creature_only_cast() {
        let bp = sample_adventure();
        let mut st = AdventureCardState::in_zone(AdvZone::Hand, 0);
        assert_eq!(adventure_effective_mana_value(&bp, &st), 3);

        cast_adventure_face(&bp, &mut st, CastAdvFace::Secondary, 0, false).unwrap();
        assert_eq!(adventure_effective_mana_value(&bp, &st), 2);

        let exiled = resolve_adventure_spell(&bp, &mut st).unwrap();
        assert_eq!(exiled.to_zone, AdvZone::Exile);
        assert!(exiled.marked_on_adventure);
        assert_eq!(st.adventurer_owner_seat, Some(0));
        assert_eq!(adventure_effective_mana_value(&bp, &st), 3);

        let wrong_seat =
            cast_adventure_face(&bp, &mut st, CastAdvFace::Primary, 1, true).unwrap_err();
        assert_eq!(wrong_seat.code, RtImplErrorCode::IllegalSeat);

        let wrong_face =
            cast_adventure_face(&bp, &mut st, CastAdvFace::Secondary, 0, false).unwrap_err();
        assert_eq!(wrong_face.code, RtImplErrorCode::IllegalFace);

        cast_adventure_face(&bp, &mut st, CastAdvFace::Primary, 0, true).unwrap();
        assert!(!st.on_adventure);
        assert_eq!(st.adventurer_owner_seat, None);
        let entered = resolve_adventure_spell(&bp, &mut st).unwrap();
        assert_eq!(entered.to_zone, AdvZone::Battlefield);
    }

    #[test]
    fn test_07_adventure_countered_does_not_exile_on_adventure() {
        let bp = sample_adventure();
        let mut st = AdventureCardState::in_zone(AdvZone::Hand, 0);
        cast_adventure_face(&bp, &mut st, CastAdvFace::Secondary, 0, false).unwrap();
        let countered =
            adventure_leave_stack_non_resolve(&bp, &mut st, AdvZone::Graveyard).unwrap();
        assert_eq!(countered.to_zone, AdvZone::Graveyard);
        assert!(!countered.marked_on_adventure);
        assert!(!st.on_adventure);
        assert!(st.adventurer_owner_seat.is_none());

        let err = cast_adventure_face(&bp, &mut st, CastAdvFace::Primary, 0, true).unwrap_err();
        assert_eq!(err.code, RtImplErrorCode::IllegalZone);
    }

    #[test]
    fn test_08_omen_shuffles_into_library_on_resolve_and_graveyard_on_counter() {
        let bp = sample_omen();
        let mut st = AdventureCardState::in_zone(AdvZone::Hand, 2);
        cast_adventure_face(&bp, &mut st, CastAdvFace::Secondary, 2, false).unwrap();
        assert_eq!(adventure_effective_mana_value(&bp, &st), 4);

        let resolved = resolve_adventure_spell(&bp, &mut st).unwrap();
        assert_eq!(resolved.to_zone, AdvZone::Library);
        assert!(resolved.shuffled_into_library);
        assert!(!resolved.marked_on_adventure);
        assert_eq!(st.library_placement, Some(LibraryPlacement::Shuffled));
        assert_eq!(st.shuffle_nonce, 1);

        let mut st2 = AdventureCardState::in_zone(AdvZone::Hand, 2);
        cast_adventure_face(&bp, &mut st2, CastAdvFace::Secondary, 2, false).unwrap();
        let countered =
            adventure_leave_stack_non_resolve(&bp, &mut st2, AdvZone::Graveyard).unwrap();
        assert_eq!(countered.to_zone, AdvZone::Graveyard);
        assert!(!countered.shuffled_into_library);
        assert_eq!(st2.shuffle_nonce, 0);
    }

    #[test]
    fn test_09_prepare_counter_tracking_cast_copy_and_zone_reset() {
        let bp = sample_prepare();
        let mut st = AdventureCardState::in_zone(AdvZone::Hand, 0);

        let direct_inset =
            cast_adventure_face(&bp, &mut st, CastAdvFace::Secondary, 0, false).unwrap_err();
        assert_eq!(direct_inset.code, RtImplErrorCode::IllegalFace);

        cast_adventure_face(&bp, &mut st, CastAdvFace::Primary, 0, true).unwrap();
        let entered = resolve_adventure_spell(&bp, &mut st).unwrap();
        assert_eq!(entered.to_zone, AdvZone::Battlefield);
        assert!(st.prepared);
        assert_eq!(st.prepare_counters, 1);

        assert_eq!(add_prepare_counters(&bp, &mut st, 1).unwrap(), 2);
        let copy1 = cast_prepared_inset_copy(&bp, &mut st, 0, false).unwrap();
        assert!(copy1.prepared_copy_created);
        assert_eq!(copy1.to_zone, AdvZone::Battlefield);
        assert_eq!(copy1.prepare_counters_after, 1);
        assert!(st.prepared);

        let copy2 = cast_prepared_inset_copy(&bp, &mut st, 0, false).unwrap();
        assert_eq!(copy2.prepare_counters_after, 0);
        assert!(!st.prepared);

        let empty_err = cast_prepared_inset_copy(&bp, &mut st, 0, false).unwrap_err();
        assert_eq!(empty_err.code, RtImplErrorCode::NotPrepared);

        add_prepare_counters(&bp, &mut st, 2).unwrap();
        prepare_leave_battlefield(&bp, &mut st, AdvZone::Graveyard).unwrap();
        assert!(!st.prepared);
        assert_eq!(st.prepare_counters, 0);
    }

    #[test]
    fn test_10_snapshot_serde_round_trip_and_strict_unknown_field_rejection() {
        let room_bp = sample_room_split();
        let mut room_st = SplitCardState::in_zone(SplitZone::Hand, 0);
        cast_split_half(&room_bp, &mut room_st, CastHalfChoice::Left, 0, 0, true).unwrap();
        resolve_split_spell(&room_bp, &mut room_st).unwrap();

        let adv_bp = sample_adventure();
        let mut adv_st = AdventureCardState::in_zone(AdvZone::Hand, 1);
        cast_adventure_face(&adv_bp, &mut adv_st, CastAdvFace::Secondary, 1, false).unwrap();
        resolve_adventure_spell(&adv_bp, &mut adv_st).unwrap();

        let mut split_entries = BTreeMap::new();
        split_entries.insert(
            "room_1".to_string(),
            SplitSnapshotEntry {
                blueprint: room_bp,
                state: room_st,
            },
        );
        let mut adventure_entries = BTreeMap::new();
        adventure_entries.insert(
            "adv_1".to_string(),
            AdventureSnapshotEntry {
                blueprint: adv_bp,
                state: adv_st,
            },
        );

        let snapshot = W8RtImpl04Snapshot {
            schema_version: MIN_W8_RT_IMPL_04_SCHEMA_VERSION,
            split_entries,
            adventure_entries,
        };
        let rt = snapshot_round_trip_json(&snapshot).unwrap();
        assert_eq!(rt, snapshot);

        let bad_json =
            r#"{"schema_version":6,"split_entries":{},"adventure_entries":{},"extra":1}"#;
        assert!(serde_json::from_str::<W8RtImpl04Snapshot>(bad_json).is_err());

        let mut tampered = snapshot;
        tampered
            .adventure_entries
            .get_mut("adv_1")
            .unwrap()
            .state
            .adventurer_owner_seat = None;
        assert_eq!(
            validate_snapshot(&tampered).unwrap_err().code,
            RtImplErrorCode::InvalidState
        );
    }
}
