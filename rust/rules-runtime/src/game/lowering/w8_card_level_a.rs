//! W8_HOOKLIST:
//! - `rust/rules-runtime/src/game/lowering/mod.rs`:
//!   - Add `#[allow(dead_code)] pub mod w8_card_level_a;` alongside `w8_layout_specs`,
//!     `w8_battle_ext`, `w8_saga_ext`, and `w8_kindred_ext`.
//!   - Route card-level layout pre-validation through
//!     `w8_card_level_a::validate_card_level_envelope` / per-family validators once each
//!     layout exits fail-closed gating.
//! - `rust/rules-runtime/src/game/lowering/transform_layouts.rs`:
//!   - Cover the 310 non-Battle, non-Saga `layout == "transform"` cards (305 CL) after
//!     `w8_battle_ext` (37 Battle — Siege) and `w8_saga_ext` (43 Saga DFCs) are excluded.
//!   - Route secondary-face ability/oracle blockers via `TransformSecondaryFaceSpec`.
//! - `rust/rules-runtime/src/game/lowering/layouts_extra.rs`:
//!   - Wire `AdventureCardLevelSpec` (167 total / 151 CL: 151 Adventure, 16 Omen).
//!   - Wire `SplitCardLevelSpec` (137 total / 123 CL: 58 Plain, 30 Room, 27 Aftermath, 22 Fuse).
//!   - Wire `ModalDfcCardLevelSpec` (99 total / 98 CL: 50 Spell/Land, 39 Other, 10 Land/Land).
//!   - Wire `PrepareCardLevelSpec` (73 total / 67 CL), `ClassCardLevelSpec` (35 total / 34 CL),
//!     `MutateCardLevelSpec` (34 total / 34 CL), and `FlipCardLevelSpec` (26 total / 19 CL).
//! - `rust/rules-runtime/src/game/actions/cast_paths.rs`:
//!   - Gate face casting strictly by face cast zone (e.g., Aftermath graveyard-only secondary,
//!     Fuse hand-only dual cast, Adventure/Omen exiled-cast permission, Mutate alternate cast
//!     targeting a non-Human creature you own, Modal DFC choose-face-at-cast/play).
//! - `rust/rules-runtime/src/game/layers/facts.rs`:
//!   - Enforce CR 712.8e / CR 710.1b (Transform/Flip back face inherits front mana value) and
//!     CR 709.4b (Split off-stack combined mana value).
//! - `rust/rules-runtime/src/game/events/zone.rs`:
//!   - Clear stack-/battlefield-scoped multi-face state (`cast_face`, `fused`, `prepared`,
//!     `unlocked_doors`, `class_level`, `mutated_stack`, `flipped`) on zone departure.
//!
//! Wave 8P zero-compile additive specification module for the top 8 uncovered
//! card-level-native `layout` families mined from
//! `np_project_v6_wave7_final/results.jsonl` (where `status == "blocked_native"`
//! and `findings` is empty — all `card_level_only == true`, `blocker_class == "card_level_native"`),
//! excluding `Battle` (`w8_battle_ext`), `Saga` (`w8_saga_ext`), and `Kindred` (`w8_kindred_ext`):
//!
//! 1. `transform` (excluding 37 Battle — Siege & 43 Saga DFCs): 310 total (305 CL)
//! 2. `adventure` (Adventure 151, Omen 16):                      167 total (151 CL)
//! 3. `split` (Plain 58, Room 30, Aftermath 27, Fuse 22):        137 total (123 CL)
//! 4. `modal_dfc` (Spell/Land 50, Other 39, Land/Land 10):        99 total ( 98 CL)
//! 5. `prepare` (Creature primary + Instant/Sorcery inset):       73 total ( 67 CL)
//! 6. `class` (Enchantment — Class progressive levels):           35 total ( 34 CL)
//! 7. `mutate` (CR 702.140 alternate cast + merge stack):         34 total ( 34 CL)
//! 8. `flip` (CR 710 single-card flip):                           26 total ( 19 CL)
//!
//! Total covered across these 8 families: **881** blocked_native cards (**831** commander-legal).
//! Immediate follow-up card-level tail (not in this module): `prototype` (21 / 19 CL),
//! `case` (15 / 13 CL), `meld` (7 / 7 CL).
//!
//! Zero shortcuts, zero `todo!()`/`unimplemented!()`, zero card-name dispatch,
//! zero silent fallbacks, zero modifications to existing files.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::Value;

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants (exact counts from np_project_v6_wave7_final/results.jsonl)
// ---------------------------------------------------------------------------

pub const MIN_CARD_LEVEL_SCHEMA_VERSION: u16 = 6;

pub const TRANSFORM_TOTAL_EMPTY_FINDINGS: usize = 390;
pub const TRANSFORM_EXCLUDED_BATTLE_SIEGE: usize = 37;
pub const TRANSFORM_EXCLUDED_SAGA_DFC: usize = 43;
pub const TRANSFORM_UNCOVERED_BLOCKED: usize = 310;
pub const TRANSFORM_UNCOVERED_CL: usize = 305;

pub const ADVENTURE_BLOCKED: usize = 167;
pub const ADVENTURE_CL: usize = 151;
pub const ADVENTURE_SUBTYPE_ADVENTURE: usize = 151;
pub const ADVENTURE_SUBTYPE_OMEN: usize = 16;

pub const SPLIT_BLOCKED: usize = 137;
pub const SPLIT_CL: usize = 123;
pub const SPLIT_PLAIN: usize = 58;
pub const SPLIT_ROOM: usize = 30;
pub const SPLIT_AFTERMATH: usize = 27;
pub const SPLIT_FUSE: usize = 22;

pub const MODAL_DFC_BLOCKED: usize = 99;
pub const MODAL_DFC_CL: usize = 98;
pub const MODAL_DFC_SPELL_LAND: usize = 50;
pub const MODAL_DFC_OTHER: usize = 39;
pub const MODAL_DFC_LAND_LAND: usize = 10;

pub const PREPARE_BLOCKED: usize = 73;
pub const PREPARE_CL: usize = 67;

pub const CLASS_BLOCKED: usize = 35;
pub const CLASS_CL: usize = 34;

pub const MUTATE_BLOCKED: usize = 34;
pub const MUTATE_CL: usize = 34;

pub const FLIP_BLOCKED: usize = 26;
pub const FLIP_CL: usize = 19;

pub const CARD_LEVEL_A_TOTAL: usize = TRANSFORM_UNCOVERED_BLOCKED
    + ADVENTURE_BLOCKED
    + SPLIT_BLOCKED
    + MODAL_DFC_BLOCKED
    + PREPARE_BLOCKED
    + CLASS_BLOCKED
    + MUTATE_BLOCKED
    + FLIP_BLOCKED;

pub const CARD_LEVEL_A_CL_TOTAL: usize = TRANSFORM_UNCOVERED_CL
    + ADVENTURE_CL
    + SPLIT_CL
    + MODAL_DFC_CL
    + PREPARE_CL
    + CLASS_CL
    + MUTATE_CL
    + FLIP_CL;

// ---------------------------------------------------------------------------
// 1. Transform (non-Battle, non-Saga) — CR 712
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum TransformBlockerKind {
    UnloweredSecondaryAbilities { unlowered_count: u16 },
    UnloweredSecondaryOracleText { face_name: String },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TransformBackFaceKind {
    PermanentCreature,
    PermanentArtifact,
    PermanentEnchantment,
    PermanentPlaneswalker,
    PermanentLand,
    CastSpellResolveOnly,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TransformSecondaryFaceSpec {
    pub schema_version: u16,
    pub front_name: String,
    pub back_name: String,
    pub front_type_line: String,
    pub back_type_line: String,
    pub front_mana_cost: String,
    pub back_mana_cost: String,
    pub back_face_kind: TransformBackFaceKind,
    pub blocker: TransformBlockerKind,
    pub inherits_front_mana_value: bool,
}

// ---------------------------------------------------------------------------
// 2. Adventure / Omen — CR 715
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AdventureKind {
    Adventure,
    Omen,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum AdventureBlockerKind {
    UnloweredSecondaryAbilities { unlowered_count: u16 },
    UnloweredSecondaryOracleText { face_name: String },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AdventureCardLevelSpec {
    pub schema_version: u16,
    pub primary_name: String,
    pub secondary_name: String,
    pub primary_type_line: String,
    pub secondary_type_line: String,
    pub secondary_mana_cost: String,
    pub adventure_kind: AdventureKind,
    pub secondary_characteristics_stack_only: bool,
    pub blocker: AdventureBlockerKind,
}

// ---------------------------------------------------------------------------
// 3. Split (Plain / Room / Aftermath / Fuse) — CR 709 / 702.102 / 702.127 / 709.5
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SplitSubtype {
    Plain,
    Room,
    Aftermath,
    Fuse,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SplitFaceEntry {
    pub name: String,
    pub type_line: String,
    pub mana_cost: String,
    pub cast_from_graveyard_only: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SplitCardLevelSpec {
    pub schema_version: u16,
    pub subtype: SplitSubtype,
    pub faces: Vec<SplitFaceEntry>,
    pub has_fuse_keyword: bool,
    pub has_aftermath_keyword: bool,
    pub combined_off_stack_mana_value: Option<u32>,
}

// ---------------------------------------------------------------------------
// 4. Modal DFC — CR 712
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ModalDfcVariant {
    SpellLand,
    LandLand,
    OtherDualFace,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ModalDfcCardLevelSpec {
    pub schema_version: u16,
    pub variant: ModalDfcVariant,
    pub front_name: String,
    pub back_name: String,
    pub front_type_line: String,
    pub back_type_line: String,
    pub front_mana_cost: String,
    pub back_mana_cost: String,
    pub front_is_land: bool,
    pub back_is_land: bool,
    pub unlowered_secondary_count: u16,
}

// ---------------------------------------------------------------------------
// 5. Prepare (Creature primary + Instant/Sorcery inset face)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PrepareCardLevelSpec {
    pub schema_version: u16,
    pub primary_name: String,
    pub inset_name: String,
    pub primary_type_line: String,
    pub inset_type_line: String,
    pub primary_mana_cost: String,
    pub inset_mana_cost: String,
    pub enters_prepared: bool,
    pub inset_cast_from_prepared_copy: bool,
}

// ---------------------------------------------------------------------------
// 6. Class (Enchantment — Class) — CR 716
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ClassLevelEntrySpec {
    pub level: u8,
    pub level_up_mana_cost: String,
    pub ability_text: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ClassCardLevelSpec {
    pub schema_version: u16,
    pub card_name: String,
    pub type_line: String,
    pub base_mana_cost: String,
    pub levels: Vec<ClassLevelEntrySpec>,
}

// ---------------------------------------------------------------------------
// 7. Mutate — CR 702.140
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MutateCardLevelSpec {
    pub schema_version: u16,
    pub card_name: String,
    pub type_line: String,
    pub base_mana_cost: String,
    pub mutate_mana_cost: String,
    pub target_must_be_non_human_creature_you_own: bool,
    pub allow_top_or_bottom_merge: bool,
    pub has_mutate_trigger: bool,
}

// ---------------------------------------------------------------------------
// 8. Flip — CR 710
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FlipCardLevelSpec {
    pub schema_version: u16,
    pub front_name: String,
    pub flipped_name: String,
    pub front_type_line: String,
    pub flipped_type_line: String,
    pub front_mana_cost: String,
    pub flipped_mana_cost: String,
    pub inherits_front_mana_value: bool,
    pub unlowered_secondary_count: u16,
}

// ---------------------------------------------------------------------------
// Unified Envelope
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "layout", content = "spec")]
pub enum CardLevelFamilySpec {
    Transform(TransformSecondaryFaceSpec),
    Adventure(AdventureCardLevelSpec),
    Split(SplitCardLevelSpec),
    ModalDfc(ModalDfcCardLevelSpec),
    Prepare(PrepareCardLevelSpec),
    Class(ClassCardLevelSpec),
    Mutate(MutateCardLevelSpec),
    Flip(FlipCardLevelSpec),
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct CardLevelLayoutEnvelope {
    pub schema_version: u16,
    #[serde(flatten)]
    pub family: CardLevelFamilySpec,
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

fn check_schema_version(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_CARD_LEVEL_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_CARD_LEVEL_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn require_nonempty(value: &str, label: &str) -> LoweringResult<()> {
    if value.trim().is_empty() {
        return Err(LoweringError::native(format!("{label} must be non-empty")));
    }
    Ok(())
}

fn has_type_token(type_line: &str, token: &str) -> bool {
    type_line
        .split(|c: char| !c.is_ascii_alphabetic())
        .any(|word| word.eq_ignore_ascii_case(token))
}

// ---------------------------------------------------------------------------
// Validators (strict schema_version >= 6 + CR invariants)
// ---------------------------------------------------------------------------

pub fn validate_transform_secondary_face_spec(
    spec: &TransformSecondaryFaceSpec,
) -> LoweringResult<()> {
    check_schema_version(spec.schema_version, "transform_secondary_face")?;
    require_nonempty(&spec.front_name, "transform.front_name")?;
    require_nonempty(&spec.back_name, "transform.back_name")?;
    require_nonempty(&spec.front_type_line, "transform.front_type_line")?;
    require_nonempty(&spec.back_type_line, "transform.back_type_line")?;
    require_nonempty(&spec.front_mana_cost, "transform.front_mana_cost")?;

    // Battle — Siege (37) and Saga DFCs (43) are owned by w8_battle_ext / w8_saga_ext.
    if has_type_token(&spec.front_type_line, "Battle") {
        return Err(LoweringError::native(
            "transform Battle — Siege cards are covered by w8_battle_ext, not w8_card_level_a",
        ));
    }
    if has_type_token(&spec.front_type_line, "Saga") {
        return Err(LoweringError::native(
            "transform Saga DFC cards are covered by w8_saga_ext, not w8_card_level_a",
        ));
    }
    if !spec.back_mana_cost.trim().is_empty() {
        return Err(LoweringError::native(
            "CR 712.8e: transform back face must have an empty printed mana cost",
        ));
    }
    if !spec.inherits_front_mana_value {
        return Err(LoweringError::native(
            "CR 712.8e: transform back face must inherit front face mana value",
        ));
    }
    match &spec.blocker {
        TransformBlockerKind::UnloweredSecondaryAbilities { unlowered_count } => {
            if *unlowered_count == 0 {
                return Err(LoweringError::native(
                    "transform unlowered_count must be > 0",
                ));
            }
        }
        TransformBlockerKind::UnloweredSecondaryOracleText { face_name } => {
            require_nonempty(face_name, "transform.blocker.face_name")?;
        }
    }
    Ok(())
}

pub fn validate_adventure_card_level_spec(spec: &AdventureCardLevelSpec) -> LoweringResult<()> {
    check_schema_version(spec.schema_version, "adventure")?;
    require_nonempty(&spec.primary_name, "adventure.primary_name")?;
    require_nonempty(&spec.secondary_name, "adventure.secondary_name")?;
    require_nonempty(&spec.primary_type_line, "adventure.primary_type_line")?;
    require_nonempty(&spec.secondary_type_line, "adventure.secondary_type_line")?;
    require_nonempty(&spec.secondary_mana_cost, "adventure.secondary_mana_cost")?;

    let is_instant_or_sorcery = has_type_token(&spec.secondary_type_line, "Instant")
        || has_type_token(&spec.secondary_type_line, "Sorcery");
    if !is_instant_or_sorcery {
        return Err(LoweringError::native(
            "CR 715: adventure/omen secondary face must be Instant or Sorcery",
        ));
    }
    match spec.adventure_kind {
        AdventureKind::Adventure => {
            if !has_type_token(&spec.secondary_type_line, "Adventure") {
                return Err(LoweringError::native(
                    "CR 715: Adventure variant requires Adventure subtype on secondary face",
                ));
            }
        }
        AdventureKind::Omen => {
            if !has_type_token(&spec.secondary_type_line, "Omen") {
                return Err(LoweringError::native(
                    "Omen variant requires Omen subtype on secondary face",
                ));
            }
        }
    }
    if !spec.secondary_characteristics_stack_only {
        return Err(LoweringError::native(
            "CR 715.4: secondary face characteristics must be stack-only",
        ));
    }
    match &spec.blocker {
        AdventureBlockerKind::UnloweredSecondaryAbilities { unlowered_count } => {
            if *unlowered_count == 0 {
                return Err(LoweringError::native(
                    "adventure unlowered_count must be > 0",
                ));
            }
        }
        AdventureBlockerKind::UnloweredSecondaryOracleText { face_name } => {
            require_nonempty(face_name, "adventure.blocker.face_name")?;
        }
    }
    Ok(())
}

pub fn validate_split_card_level_spec(spec: &SplitCardLevelSpec) -> LoweringResult<()> {
    check_schema_version(spec.schema_version, "split")?;
    if spec.faces.len() < 2 {
        return Err(LoweringError::native(
            "CR 709: split card must have at least 2 faces",
        ));
    }
    for (idx, face) in spec.faces.iter().enumerate() {
        require_nonempty(&face.name, &format!("split.faces[{idx}].name"))?;
        require_nonempty(&face.type_line, &format!("split.faces[{idx}].type_line"))?;
        require_nonempty(&face.mana_cost, &format!("split.faces[{idx}].mana_cost"))?;
    }
    match spec.subtype {
        SplitSubtype::Plain => {
            if spec.has_fuse_keyword || spec.has_aftermath_keyword {
                return Err(LoweringError::native(
                    "Plain split card must not declare fuse or aftermath keyword",
                ));
            }
        }
        SplitSubtype::Room => {
            if spec.faces.len() != 2 {
                return Err(LoweringError::native(
                    "CR 709.5: Room split card must have exactly 2 faces",
                ));
            }
            for (idx, face) in spec.faces.iter().enumerate() {
                if !has_type_token(&face.type_line, "Enchantment")
                    || !has_type_token(&face.type_line, "Room")
                {
                    return Err(LoweringError::native(format!(
                        "CR 709.5: Room face {idx} must be Enchantment — Room"
                    )));
                }
            }
        }
        SplitSubtype::Aftermath => {
            if spec.faces.len() != 2 {
                return Err(LoweringError::native(
                    "CR 702.127: Aftermath split card must have exactly 2 faces",
                ));
            }
            if !spec.has_aftermath_keyword || !spec.faces[1].cast_from_graveyard_only {
                return Err(LoweringError::native(
                    "CR 702.127: Aftermath requires aftermath keyword and graveyard-only face 1",
                ));
            }
        }
        SplitSubtype::Fuse => {
            if spec.faces.len() != 2 {
                return Err(LoweringError::native(
                    "CR 702.102: Fuse split card must have exactly 2 faces",
                ));
            }
            if !spec.has_fuse_keyword {
                return Err(LoweringError::native(
                    "CR 702.102: Fuse requires has_fuse_keyword = true",
                ));
            }
            for (idx, face) in spec.faces.iter().enumerate() {
                if !(has_type_token(&face.type_line, "Instant")
                    || has_type_token(&face.type_line, "Sorcery"))
                {
                    return Err(LoweringError::native(format!(
                        "CR 702.102: Fuse face {idx} must be Instant or Sorcery"
                    )));
                }
            }
        }
    }
    Ok(())
}

pub fn validate_modal_dfc_card_level_spec(spec: &ModalDfcCardLevelSpec) -> LoweringResult<()> {
    check_schema_version(spec.schema_version, "modal_dfc")?;
    require_nonempty(&spec.front_name, "modal_dfc.front_name")?;
    require_nonempty(&spec.back_name, "modal_dfc.back_name")?;
    require_nonempty(&spec.front_type_line, "modal_dfc.front_type_line")?;
    require_nonempty(&spec.back_type_line, "modal_dfc.back_type_line")?;

    if spec.front_is_land != has_type_token(&spec.front_type_line, "Land") {
        return Err(LoweringError::native(
            "modal_dfc.front_is_land disagrees with front_type_line",
        ));
    }
    if spec.back_is_land != has_type_token(&spec.back_type_line, "Land") {
        return Err(LoweringError::native(
            "modal_dfc.back_is_land disagrees with back_type_line",
        ));
    }
    if spec.front_is_land && !spec.front_mana_cost.trim().is_empty() {
        return Err(LoweringError::native(
            "CR 712: MDFC Land front face must have empty mana cost",
        ));
    }
    if !spec.front_is_land && spec.front_mana_cost.trim().is_empty() {
        return Err(LoweringError::native(
            "CR 712: MDFC non-Land front face must have non-empty mana cost",
        ));
    }
    if spec.back_is_land && !spec.back_mana_cost.trim().is_empty() {
        return Err(LoweringError::native(
            "CR 712: MDFC Land back face must have empty mana cost",
        ));
    }
    if !spec.back_is_land && spec.back_mana_cost.trim().is_empty() {
        return Err(LoweringError::native(
            "CR 712: MDFC non-Land back face must have non-empty mana cost",
        ));
    }
    match spec.variant {
        ModalDfcVariant::SpellLand => {
            if spec.front_is_land || !spec.back_is_land {
                return Err(LoweringError::native(
                    "ModalDfcVariant::SpellLand requires non-Land front and Land back",
                ));
            }
        }
        ModalDfcVariant::LandLand => {
            if !spec.front_is_land || !spec.back_is_land {
                return Err(LoweringError::native(
                    "ModalDfcVariant::LandLand requires both faces to be Land",
                ));
            }
        }
        ModalDfcVariant::OtherDualFace => {
            if !spec.front_is_land && spec.back_is_land {
                return Err(LoweringError::native(
                    "Spell/Land MDFC should use ModalDfcVariant::SpellLand",
                ));
            }
            if spec.front_is_land && spec.back_is_land {
                return Err(LoweringError::native(
                    "Land/Land MDFC should use ModalDfcVariant::LandLand",
                ));
            }
        }
    }
    Ok(())
}

pub fn validate_prepare_card_level_spec(spec: &PrepareCardLevelSpec) -> LoweringResult<()> {
    check_schema_version(spec.schema_version, "prepare")?;
    require_nonempty(&spec.primary_name, "prepare.primary_name")?;
    require_nonempty(&spec.inset_name, "prepare.inset_name")?;
    require_nonempty(&spec.primary_type_line, "prepare.primary_type_line")?;
    require_nonempty(&spec.inset_type_line, "prepare.inset_type_line")?;
    require_nonempty(&spec.primary_mana_cost, "prepare.primary_mana_cost")?;
    require_nonempty(&spec.inset_mana_cost, "prepare.inset_mana_cost")?;

    if !has_type_token(&spec.primary_type_line, "Creature") {
        return Err(LoweringError::native(
            "prepare primary face must be a Creature",
        ));
    }
    if !(has_type_token(&spec.inset_type_line, "Instant")
        || has_type_token(&spec.inset_type_line, "Sorcery"))
    {
        return Err(LoweringError::native(
            "prepare inset face must be an Instant or Sorcery",
        ));
    }
    if !spec.inset_cast_from_prepared_copy {
        return Err(LoweringError::native(
            "prepare inset face must be castable only as a prepared copy",
        ));
    }
    Ok(())
}

pub fn validate_class_card_level_spec(spec: &ClassCardLevelSpec) -> LoweringResult<()> {
    check_schema_version(spec.schema_version, "class")?;
    require_nonempty(&spec.card_name, "class.card_name")?;
    require_nonempty(&spec.type_line, "class.type_line")?;
    require_nonempty(&spec.base_mana_cost, "class.base_mana_cost")?;

    if !has_type_token(&spec.type_line, "Enchantment")
        || !has_type_token(&spec.type_line, "Class")
    {
        return Err(LoweringError::native(
            "CR 716: class card must be Enchantment — Class",
        ));
    }
    if spec.levels.is_empty() {
        return Err(LoweringError::native(
            "CR 716: class card must declare at least one level >= 2",
        ));
    }
    let mut expected_level: u8 = 2;
    for entry in &spec.levels {
        if entry.level != expected_level {
            return Err(LoweringError::native(format!(
                "CR 716: expected Class level {expected_level}, got {}",
                entry.level
            )));
        }
        require_nonempty(&entry.level_up_mana_cost, "class.level_up_mana_cost")?;
        require_nonempty(&entry.ability_text, "class.ability_text")?;
        expected_level = expected_level
            .checked_add(1)
            .ok_or_else(|| LoweringError::native("class level overflow"))?;
    }
    Ok(())
}

pub fn validate_mutate_card_level_spec(spec: &MutateCardLevelSpec) -> LoweringResult<()> {
    check_schema_version(spec.schema_version, "mutate")?;
    require_nonempty(&spec.card_name, "mutate.card_name")?;
    require_nonempty(&spec.type_line, "mutate.type_line")?;
    require_nonempty(&spec.base_mana_cost, "mutate.base_mana_cost")?;
    require_nonempty(&spec.mutate_mana_cost, "mutate.mutate_mana_cost")?;

    if !has_type_token(&spec.type_line, "Creature") {
        return Err(LoweringError::native(
            "CR 702.140: mutate card must be a Creature",
        ));
    }
    if !spec.target_must_be_non_human_creature_you_own {
        return Err(LoweringError::native(
            "CR 702.140a: mutate target must be a non-Human creature you own",
        ));
    }
    if !spec.allow_top_or_bottom_merge {
        return Err(LoweringError::native(
            "CR 702.140c: mutate must allow merging on top or bottom",
        ));
    }
    Ok(())
}

pub fn validate_flip_card_level_spec(spec: &FlipCardLevelSpec) -> LoweringResult<()> {
    check_schema_version(spec.schema_version, "flip")?;
    require_nonempty(&spec.front_name, "flip.front_name")?;
    require_nonempty(&spec.flipped_name, "flip.flipped_name")?;
    require_nonempty(&spec.front_type_line, "flip.front_type_line")?;
    require_nonempty(&spec.flipped_type_line, "flip.flipped_type_line")?;
    require_nonempty(&spec.front_mana_cost, "flip.front_mana_cost")?;

    if !spec.flipped_mana_cost.trim().is_empty() {
        return Err(LoweringError::native(
            "CR 710.1b: flipped face must have an empty printed mana cost",
        ));
    }
    if !spec.inherits_front_mana_value {
        return Err(LoweringError::native(
            "CR 710.1b: flipped face must inherit front face mana value",
        ));
    }
    Ok(())
}

pub fn parse_card_level_envelope(value: &Value) -> LoweringResult<CardLevelLayoutEnvelope> {
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native("card_level envelope must be a JSON object"))?;
    const ENVELOPE_KEYS: &[&str] = &["schema_version", "layout", "spec"];
    if obj.len() != ENVELOPE_KEYS.len() || !ENVELOPE_KEYS.iter().all(|k| obj.contains_key(*k)) {
        return Err(LoweringError::native(
            "card_level envelope keys must be exactly [\"schema_version\", \"layout\", \"spec\"]",
        ));
    }
    let envelope: CardLevelLayoutEnvelope = serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("invalid card_level envelope: {err}")))?;
    validate_card_level_envelope(&envelope)?;
    Ok(envelope)
}

pub fn validate_card_level_envelope(envelope: &CardLevelLayoutEnvelope) -> LoweringResult<()> {
    check_schema_version(envelope.schema_version, "card_level_envelope")?;
    match &envelope.family {
        CardLevelFamilySpec::Transform(spec) => validate_transform_secondary_face_spec(spec),
        CardLevelFamilySpec::Adventure(spec) => validate_adventure_card_level_spec(spec),
        CardLevelFamilySpec::Split(spec) => validate_split_card_level_spec(spec),
        CardLevelFamilySpec::ModalDfc(spec) => validate_modal_dfc_card_level_spec(spec),
        CardLevelFamilySpec::Prepare(spec) => validate_prepare_card_level_spec(spec),
        CardLevelFamilySpec::Class(spec) => validate_class_card_level_spec(spec),
        CardLevelFamilySpec::Mutate(spec) => validate_mutate_card_level_spec(spec),
        CardLevelFamilySpec::Flip(spec) => validate_flip_card_level_spec(spec),
    }
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (5)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_version_below_6_and_unknown_fields() {
        let low_schema = json!({
            "schema_version": 5,
            "layout": "mutate",
            "spec": {
                "schema_version": 5,
                "card_name": "Vulpikeet",
                "type_line": "Creature — Fox Bird",
                "base_mana_cost": "{3}{W}",
                "mutate_mana_cost": "{2}{W}",
                "target_must_be_non_human_creature_you_own": true,
                "allow_top_or_bottom_merge": true,
                "has_mutate_trigger": true
            }
        });
        assert!(parse_card_level_envelope(&low_schema).is_err());

        let unknown_field = json!({
            "schema_version": 6,
            "layout": "mutate",
            "spec": {
                "schema_version": 6,
                "card_name": "Vulpikeet",
                "type_line": "Creature — Fox Bird",
                "base_mana_cost": "{3}{W}",
                "mutate_mana_cost": "{2}{W}",
                "target_must_be_non_human_creature_you_own": true,
                "allow_top_or_bottom_merge": true,
                "has_mutate_trigger": true,
                "extra_bogus_field": 1
            }
        });
        assert!(parse_card_level_envelope(&unknown_field).is_err());
    }

    #[test]
    fn validates_transform_and_excludes_battle_and_saga() {
        let ok = TransformSecondaryFaceSpec {
            schema_version: 6,
            front_name: "Ulvenwald Captive".to_string(),
            back_name: "Ulvenwald Abomination".to_string(),
            front_type_line: "Creature — Werewolf Horror".to_string(),
            back_type_line: "Creature — Eldrazi Werewolf".to_string(),
            front_mana_cost: "{1}{G}".to_string(),
            back_mana_cost: String::new(),
            back_face_kind: TransformBackFaceKind::PermanentCreature,
            blocker: TransformBlockerKind::UnloweredSecondaryAbilities { unlowered_count: 2 },
            inherits_front_mana_value: true,
        };
        assert!(validate_transform_secondary_face_spec(&ok).is_ok());

        let mut battle = ok.clone();
        battle.front_type_line = "Battle — Siege".to_string();
        assert!(validate_transform_secondary_face_spec(&battle).is_err());

        let mut saga = ok;
        saga.front_type_line = "Enchantment — Saga".to_string();
        assert!(validate_transform_secondary_face_spec(&saga).is_err());
    }

    #[test]
    fn validates_adventure_omen_and_split_variants() {
        let adv = AdventureCardLevelSpec {
            schema_version: 6,
            primary_name: "Faerie Guidemother".to_string(),
            secondary_name: "Gift of the Fae".to_string(),
            primary_type_line: "Creature — Faerie".to_string(),
            secondary_type_line: "Sorcery — Adventure".to_string(),
            secondary_mana_cost: "{W}".to_string(),
            adventure_kind: AdventureKind::Adventure,
            secondary_characteristics_stack_only: true,
            blocker: AdventureBlockerKind::UnloweredSecondaryAbilities { unlowered_count: 1 },
        };
        assert!(validate_adventure_card_level_spec(&adv).is_ok());

        let room = SplitCardLevelSpec {
            schema_version: 6,
            subtype: SplitSubtype::Room,
            faces: vec![
                SplitFaceEntry {
                    name: "Left Door".to_string(),
                    type_line: "Enchantment — Room".to_string(),
                    mana_cost: "{1}{U}".to_string(),
                    cast_from_graveyard_only: false,
                },
                SplitFaceEntry {
                    name: "Right Door".to_string(),
                    type_line: "Enchantment — Room".to_string(),
                    mana_cost: "{3}{U}".to_string(),
                    cast_from_graveyard_only: false,
                },
            ],
            has_fuse_keyword: false,
            has_aftermath_keyword: false,
            combined_off_stack_mana_value: Some(6),
        };
        assert!(validate_split_card_level_spec(&room).is_ok());

        let mut bad_aftermath = room;
        bad_aftermath.subtype = SplitSubtype::Aftermath;
        assert!(validate_split_card_level_spec(&bad_aftermath).is_err());
    }

    #[test]
    fn validates_modal_dfc_and_prepare_specs() {
        let mdfc = ModalDfcCardLevelSpec {
            schema_version: 6,
            variant: ModalDfcVariant::SpellLand,
            front_name: "Fell the Profane".to_string(),
            back_name: "Fell Mire".to_string(),
            front_type_line: "Instant".to_string(),
            back_type_line: "Land".to_string(),
            front_mana_cost: "{2}{B}{B}".to_string(),
            back_mana_cost: String::new(),
            front_is_land: false,
            back_is_land: true,
            unlowered_secondary_count: 1,
        };
        assert!(validate_modal_dfc_card_level_spec(&mdfc).is_ok());

        let mut bad_mdfc = mdfc;
        bad_mdfc.back_mana_cost = "{B}".to_string();
        assert!(validate_modal_dfc_card_level_spec(&bad_mdfc).is_err());

        let prepare = PrepareCardLevelSpec {
            schema_version: 6,
            primary_name: "Adventurous Eater".to_string(),
            inset_name: "Have a Bite".to_string(),
            primary_type_line: "Creature — Halfling".to_string(),
            inset_type_line: "Sorcery".to_string(),
            primary_mana_cost: "{1}{G}".to_string(),
            inset_mana_cost: "{G}".to_string(),
            enters_prepared: true,
            inset_cast_from_prepared_copy: true,
        };
        assert!(validate_prepare_card_level_spec(&prepare).is_ok());
    }

    #[test]
    fn validates_class_mutate_and_flip_specs() {
        let class_spec = ClassCardLevelSpec {
            schema_version: 6,
            card_name: "Stormchaser's Talent".to_string(),
            type_line: "Enchantment — Class".to_string(),
            base_mana_cost: "{U}".to_string(),
            levels: vec![
                ClassLevelEntrySpec {
                    level: 2,
                    level_up_mana_cost: "{3}{U}".to_string(),
                    ability_text: "When this Class becomes level 2, return target instant or sorcery card from your graveyard to your hand.".to_string(),
                },
                ClassLevelEntrySpec {
                    level: 3,
                    level_up_mana_cost: "{5}{U}".to_string(),
                    ability_text: "Whenever you cast an instant or sorcery spell, create a 1/1 blue Otter creature token with prowess.".to_string(),
                },
            ],
        };
        assert!(validate_class_card_level_spec(&class_spec).is_ok());

        let mutate_spec = MutateCardLevelSpec {
            schema_version: 6,
            card_name: "Sea-Dasher Octopus".to_string(),
            type_line: "Creature — Octopus".to_string(),
            base_mana_cost: "{1}{U}{U}".to_string(),
            mutate_mana_cost: "{1}{U}".to_string(),
            target_must_be_non_human_creature_you_own: true,
            allow_top_or_bottom_merge: true,
            has_mutate_trigger: false,
        };
        assert!(validate_mutate_card_level_spec(&mutate_spec).is_ok());

        let flip_spec = FlipCardLevelSpec {
            schema_version: 6,
            front_name: "Nezumi Graverobber".to_string(),
            flipped_name: "Nighteyes the Desecrator".to_string(),
            front_type_line: "Creature — Rat Rogue".to_string(),
            flipped_type_line: "Legendary Creature — Rat Wizard".to_string(),
            front_mana_cost: "{1}{B}".to_string(),
            flipped_mana_cost: String::new(),
            inherits_front_mana_value: true,
            unlowered_secondary_count: 1,
        };
        assert!(validate_flip_card_level_spec(&flip_spec).is_ok());

        assert_eq!(CARD_LEVEL_A_TOTAL, 881);
        assert_eq!(CARD_LEVEL_A_CL_TOTAL, 831);
    }
}
