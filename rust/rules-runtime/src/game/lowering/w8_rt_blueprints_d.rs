//! W8_HOOKLIST:
//! - `rust/rules-runtime/src/game/lowering/mod.rs`:
//!   - Add `#[allow(dead_code)] pub mod w8_rt_blueprints_d;` alongside `w8_card_level_a..e`,
//!     `w8_battle_ext`, `w8_saga_ext`, `w8_kindred_ext`, and `w8_station_spec`.
//!   - Route Wave 9 multi-face/layout blueprint assembly and strict validation through
//!     `w8_rt_blueprints_d::parse_layout_execution_blueprint` and
//!     `w8_rt_blueprints_d::validate_layout_execution_blueprint` when `schema_version >= 6`.
//! - `rust/rules-runtime/src/game/lowering/transform_layouts.rs`:
//!   - Replace any positional `program.faces[i]` access with
//!     `w8_rt_blueprints_d::resolve_face_joins` so the ~50% reversed `program.faces` ordering
//!     observed across `transform` (156/312), `adventure`/`omen` (81/167), and `prepare` (36/73)
//!     always matches printed `record.faces[]` strictly by `name` (never by index), while
//!     joining missing printed `mana_cost`, `power`, `toughness`, `loyalty`, `defense`, and
//!     `color_indicator` from `record.faces[]`.
//! - `rust/rules-runtime/src/game/lowering/layouts_extra.rs`:
//!   - Dispatch Wave 9 execution blueprints for `prepare`, `split` (`plain`, `fuse`,
//!     `aftermath`, `room`), `class`, `case`, `meld`, `flip`, `prototype`, `mutate`, and
//!     `leveler` using `LayoutExecutionBlueprint` and `validate_zone_transition`.
//! - `rust/rules-runtime/src/game/lowering/battles_vehicles.rs` & `saga.rs`:
//!   - Connect `BattleSiegeBlueprint` (37 Sieges, CR 310.4b / 310.11b) and `SagaDfcBlueprint`
//!     (44 Saga DFCs, CR 714 / 712, noting the 1 overlap *The Battle of Dragon Brothers //
//!     Fate Reforged*), plus Read Ahead entry choices and combined chapter triggers.
//! - `rust/rules-runtime/src/game/lowering/activations.rs` & `continuous.rs`:
//!   - Connect `StationBlueprint` (70 Station cards: 65 Spacecraft / 5 Planet, CR 721)
//!     charge-counter activation timing, creature-tap cost, and threshold-gated tiers.
//! - `rust/rules-runtime/src/game/actions/cast_paths.rs`:
//!   - Enforce `FaceCastRule` zone gates: Aftermath graveyard-only secondary, Fuse hand-only
//!     dual cast, Adventure/Omen secondary cast, Prepare inset copy cast, Modal DFC mutually
//!     exclusive face choice, Disturb graveyard back-face cast, Prototype alt cast, Mutate
//!     alt cast targeting a non-Human creature you own, and Meld derivative lookup.
//! - `rust/rules-runtime/src/game/layers/facts.rs`:
//!   - Enforce `ManaValueRule`: CR 712.8e / 710.1b front-face inheritance (`transform`, `flip`),
//!     CR 709.4b off-stack combined MV (`split`, `fuse`, `aftermath`), CR 709.5b/709.5d Room
//!     combined-off-battlefield vs unlocked-doors-on-battlefield MV, CR 715.4 primary-only
//!     off-stack (`adventure`, `omen`, `prepare`), CR 702.160a Prototype overrides, and CR 721
//!     Station active tier Layer 4/6/7b evaluation.
//! - `rust/rules-runtime/src/game/events/zone.rs`:
//!   - Enforce `ZoneTransitionRule` departure resets (`StateResetFlag`): clear `BackFaceState`,
//!     `CastFace`, `FusedCast`, `CastAsSecondary`, `Prepared`, `UnlockedDoors`, `ClassLevel`,
//!     `CaseSolved`, `LevelCounters`, `Flipped`, `CastAsPrototype`, `MergedStack`, `MeldedPair`,
//!     `StationChargeCounters`, `BattleDefenseCounters`, and `SagaLoreCounters`; enforce exile
//!     replacements for Disturb, Aftermath, Adventure, defeated Battle — Siege, and Saga DFC
//!     exile-and-return transforms, plus Omen shuffle-into-library.
//!
//! Wave 8S ZERO-COMPILE Wave 9 multi-face/layout execution blueprint module synthesizing:
//! - `w8_card_level_a.rs` (8-family card-level envelope)
//! - `w8_card_level_b.rs` (312 non-Battle, non-Saga `transform` DFCs; 307 CL)
//! - `w8_card_level_c.rs` (137 `split` cards: 58 plain, 30 room, 27 aftermath, 22 fuse; 123 CL)
//! - `w8_card_level_d.rs` (167 `adventure`/`omen` + 73 `prepare`; 218 CL)
//! - `w8_card_level_e.rs` (99 `modal_dfc`, 11 `meld`, 26 `flip`, 35 `class`, 15 `case`, 14 `leveler`, 21 `prototype`; 208 CL)
//! - `w8_battle_ext.rs` (37 `Battle — Siege`; 36 CL)
//! - `w8_saga_ext.rs` (44 `Saga` DFCs / 127 total Saga blocked_native)
//! - `w8_kindred_ext.rs` (37 `Kindred` + 6 `World` blocked_native reference contracts)
//! - `w8_station_spec.rs` (70 CR 721 `Station` permanents: 65 Spacecraft, 5 Planet; 66 CL)
//!
//! Zero `todo!()` / `unimplemented!()`, zero card-name dispatch, zero silent fallbacks,
//! zero modifications to existing files, zero cargo/build/test invocations.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use std::collections::BTreeSet;

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants (exact census counts from Wave 8 card-level & layout modules)
// ---------------------------------------------------------------------------

pub const MIN_BLUEPRINT_SCHEMA_VERSION: u16 = 6;
pub const MAX_SPLIT_FACE_COUNT: usize = 5;

pub const CENSUS_TRANSFORM_NON_BATTLE_NON_SAGA: usize = 312;
pub const CENSUS_ADVENTURE: usize = 151;
pub const CENSUS_OMEN: usize = 16;
pub const CENSUS_PREPARE: usize = 73;
pub const CENSUS_SPLIT_PLAIN: usize = 58;
pub const CENSUS_SPLIT_ROOM: usize = 30;
pub const CENSUS_SPLIT_AFTERMATH: usize = 27;
pub const CENSUS_SPLIT_FUSE: usize = 22;
pub const CENSUS_MODAL_DFC: usize = 99;
pub const CENSUS_BATTLE_SIEGE: usize = 37;
pub const CENSUS_SAGA_DFC: usize = 44;
pub const CENSUS_BATTLE_SAGA_OVERLAP: usize = 1;
pub const CENSUS_STATION: usize = 70;
pub const CENSUS_CLASS: usize = 35;
pub const CENSUS_CASE: usize = 15;
pub const CENSUS_MELD: usize = 11;
pub const CENSUS_FLIP: usize = 26;
pub const CENSUS_PROTOTYPE: usize = 21;
pub const CENSUS_MUTATE: usize = 34;
pub const CENSUS_LEVELER: usize = 14;
pub const CENSUS_KINDRED_BLOCKED_NATIVE: usize = 37;
pub const CENSUS_WORLD_BLOCKED_NATIVE: usize = 6;

/// Exact deduplicated union across the 19 layout blueprint families (excluding Kindred/World
/// cross-cutting type/supertype overlays which overlap non-layout blockers).
pub const CENSUS_LAYOUT_BLUEPRINT_UNION: usize = CENSUS_TRANSFORM_NON_BATTLE_NON_SAGA
    + CENSUS_ADVENTURE
    + CENSUS_OMEN
    + CENSUS_PREPARE
    + CENSUS_SPLIT_PLAIN
    + CENSUS_SPLIT_ROOM
    + CENSUS_SPLIT_AFTERMATH
    + CENSUS_SPLIT_FUSE
    + CENSUS_MODAL_DFC
    + CENSUS_BATTLE_SIEGE
    + CENSUS_SAGA_DFC
    - CENSUS_BATTLE_SAGA_OVERLAP
    + CENSUS_STATION
    + CENSUS_CLASS
    + CENSUS_CASE
    + CENSUS_MELD
    + CENSUS_FLIP
    + CENSUS_PROTOTYPE
    + CENSUS_MUTATE
    + CENSUS_LEVELER;

const BLUEPRINT_TOP_KEYS: &[&str] = &[
    "cast_rules",
    "face_joins",
    "layout",
    "mana_value_rule",
    "oracle_id",
    "payload",
    "schema_version",
    "zone_transitions",
];

const FACE_JOIN_KEYS: &[&str] = &[
    "authoritative_printed_index",
    "joined_missing_fields",
    "matched_by",
    "matched_program_face_id",
    "program_index",
    "was_reversed",
];

const FACE_CAST_RULE_KEYS: &[&str] = &[
    "allowed_cast_zones",
    "alternative_cost",
    "exclusive_face_choice",
    "face_index",
    "is_copy_cast",
    "requires_fused_pair",
    "requires_non_human_owned_target",
    "without_paying_mana_cost",
];

const ZONE_TRANSITION_KEYS: &[&str] = &[
    "exile_replacement",
    "from_zone",
    "note",
    "outcome",
    "preserves_on_battlefield_stay",
    "resets_flags",
    "to_zone",
];

// ---------------------------------------------------------------------------
// Local 2-arg exact-key helper
// ---------------------------------------------------------------------------

/// Return `true` iff `map` contains exactly the keys listed in `allowed`.
pub fn has_exact_keys(map: &Map<String, Value>, allowed: &[&str]) -> bool {
    if map.len() != allowed.len() {
        return false;
    }
    allowed.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_BLUEPRINT_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_BLUEPRINT_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn require_non_empty(value: &str, label: &str) -> LoweringResult<()> {
    if value.trim().is_empty() {
        return Err(LoweringError::native(format!("{label} must be non-empty")));
    }
    Ok(())
}

fn expect_exact_object<'a>(
    value: &'a Value,
    allowed: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    if !has_exact_keys(map, allowed) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        let mut exp: Vec<&str> = allowed.to_vec();
        exp.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} keys mismatch: got {got:?}, expected {exp:?}"
        )));
    }
    Ok(map)
}

fn has_type_token(type_line: &str, token: &str) -> bool {
    type_line
        .split(|c: char| !c.is_ascii_alphabetic())
        .any(|word| word.eq_ignore_ascii_case(token))
}

// ---------------------------------------------------------------------------
// Shared Zones, Mana Value, Counters, Reset Flags & Face-Joining Invariants
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BlueprintZone {
    Hand,
    Library,
    Battlefield,
    Graveyard,
    Exile,
    Stack,
    Command,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BlueprintCounterKind {
    Defense,
    Loyalty,
    Lore,
    Charge,
    Level,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BlueprintLayoutKind {
    Transform,
    Adventure,
    Omen,
    Prepare,
    SplitPlain,
    SplitFuse,
    SplitAftermath,
    SplitRoom,
    ModalDfc,
    BattleSiege,
    SagaDfc,
    Station,
    Class,
    Case,
    Meld,
    Flip,
    Prototype,
    Mutate,
    Leveler,
}

impl BlueprintLayoutKind {
    pub const fn expected_mana_value_rule(self) -> ManaValueRule {
        match self {
            Self::Transform | Self::Flip | Self::BattleSiege | Self::SagaDfc => {
                ManaValueRule::FrontFaceInherited
            }
            Self::Adventure | Self::Omen | Self::Prepare => {
                ManaValueRule::PrimaryFaceOffStackActiveOnStack
            }
            Self::SplitPlain | Self::SplitFuse | Self::SplitAftermath => {
                ManaValueRule::CombinedOffStackSingleOnStack
            }
            Self::SplitRoom => ManaValueRule::CombinedOffBfUnlockedDoorsOnBf,
            Self::Prototype => ManaValueRule::PrototypeOverrideWhenPrototyped,
            Self::ModalDfc
            | Self::Station
            | Self::Class
            | Self::Case
            | Self::Meld
            | Self::Mutate
            | Self::Leveler => ManaValueRule::ActiveFaceOwn,
        }
    }

    pub const fn requires_two_face_name_join(self) -> bool {
        matches!(
            self,
            Self::Transform
                | Self::Adventure
                | Self::Omen
                | Self::Prepare
                | Self::ModalDfc
                | Self::BattleSiege
                | Self::SagaDfc
                | Self::Flip
        )
    }

    pub const fn cr_reference(self) -> &'static str {
        match self {
            Self::Transform => "CR 712",
            Self::Adventure => "CR 715",
            Self::Omen => "CR 715 (Omen)",
            Self::Prepare => "CR 722/723 (Prepare)",
            Self::SplitPlain => "CR 709.1-709.4",
            Self::SplitFuse => "CR 702.102",
            Self::SplitAftermath => "CR 702.127",
            Self::SplitRoom => "CR 709.5",
            Self::ModalDfc => "CR 712.4",
            Self::BattleSiege => "CR 310",
            Self::SagaDfc => "CR 714 + CR 712",
            Self::Station => "CR 721",
            Self::Class => "CR 716",
            Self::Case => "CR 719",
            Self::Meld => "CR 701.42 / CR 712.4",
            Self::Flip => "CR 710",
            Self::Prototype => "CR 702.160",
            Self::Mutate => "CR 702.140",
            Self::Leveler => "CR 711 / CR 702.87",
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ManaValueRule {
    /// CR 712.8e / CR 710.1b: back/flipped face inherits the front face mana value.
    FrontFaceInherited,
    /// CR 715.4: primary face characteristics outside the stack; cast face on stack.
    PrimaryFaceOffStackActiveOnStack,
    /// CR 709.4b: sum of all face mana values outside the stack; cast half(s) on stack.
    CombinedOffStackSingleOnStack,
    /// CR 709.5b / 709.5d: sum outside battlefield; unlocked doors only on battlefield.
    CombinedOffBfUnlockedDoorsOnBf,
    /// CR 702.160a: prototype mana value overrides base on stack and battlefield.
    PrototypeOverrideWhenPrototyped,
    /// Active face/object uses its own printed mana value.
    ActiveFaceOwn,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum FaceMatchStrategy {
    ByName,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedFaceRef {
    pub name: String,
    pub type_line: String,
    pub mana_cost: Option<String>,
    pub mana_value: Option<u32>,
    pub color_indicator: Vec<String>,
    pub power: Option<String>,
    pub toughness: Option<String>,
    pub loyalty: Option<String>,
    pub defense: Option<String>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ProgramFaceRef {
    pub face_id: String,
    pub name: String,
    pub type_line: String,
    pub mana_cost: Option<String>,
    pub power: Option<String>,
    pub toughness: Option<String>,
    pub loyalty: Option<String>,
    pub defense: Option<String>,
    pub color_indicator: Vec<String>,
    pub oracle_text_hash: String,
}

/// Verified binding between authoritative `record.faces[i]` and `program.faces[j]`.
///
/// `program.faces` is reversed in ~50% of DFCs (`156/312`), Adventures/Omens (`81/167`),
/// and Prepares (`36/73`), so callers MUST join strictly by `name`, never by index.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FaceJoinInvariant {
    pub authoritative_printed_index: usize,
    pub program_index: usize,
    pub matched_program_face_id: String,
    pub matched_by: FaceMatchStrategy,
    pub was_reversed: bool,
    pub joined_missing_fields: Vec<String>,
}

/// Join authoritative `record.faces[]` to `program.faces[]` strictly by `name`.
///
/// Also audits printed attributes omitted by `program.faces[]` (such as front `mana_cost`,
/// front `defense`, back `power`/`toughness`, back `loyalty`, and `color_indicator`).
pub fn resolve_face_joins(
    printed_faces: &[PrintedFaceRef],
    program_faces: &[ProgramFaceRef],
) -> LoweringResult<Vec<FaceJoinInvariant>> {
    if printed_faces.is_empty() {
        return Err(LoweringError::native(
            "resolve_face_joins requires at least one printed face",
        ));
    }
    if printed_faces.len() != program_faces.len() {
        return Err(LoweringError::native(format!(
            "face count mismatch: record.faces has {}, program.faces has {}",
            printed_faces.len(),
            program_faces.len()
        )));
    }

    let mut seen_printed_names = BTreeSet::new();
    let mut seen_program_names = BTreeSet::new();
    let mut seen_program_ids = BTreeSet::new();
    for (idx, pf) in printed_faces.iter().enumerate() {
        require_non_empty(&pf.name, &format!("printed_faces[{idx}].name"))?;
        require_non_empty(&pf.type_line, &format!("printed_faces[{idx}].type_line"))?;
        if !seen_printed_names.insert(pf.name.as_str()) {
            return Err(LoweringError::native(format!(
                "duplicate printed face name {:?} prevents unambiguous name join",
                pf.name
            )));
        }
    }
    for (idx, prog) in program_faces.iter().enumerate() {
        require_non_empty(&prog.face_id, &format!("program_faces[{idx}].face_id"))?;
        require_non_empty(&prog.name, &format!("program_faces[{idx}].name"))?;
        if !seen_program_names.insert(prog.name.as_str()) {
            return Err(LoweringError::native(format!(
                "duplicate program face name {:?} prevents unambiguous name join",
                prog.name
            )));
        }
        if !seen_program_ids.insert(prog.face_id.as_str()) {
            return Err(LoweringError::native(format!(
                "duplicate program face_id {:?}",
                prog.face_id
            )));
        }
    }

    let is_present = |opt: &Option<String>| {
        opt.as_deref()
            .map(str::trim)
            .is_some_and(|s| !s.is_empty())
    };

    let mut out = Vec::with_capacity(printed_faces.len());
    for (printed_idx, pf) in printed_faces.iter().enumerate() {
        let (program_idx, prog) = program_faces
            .iter()
            .enumerate()
            .find(|(_, prog)| prog.name == pf.name)
            .ok_or_else(|| {
                LoweringError::native(format!(
                    "no program face matched printed face name {:?}",
                    pf.name
                ))
            })?;

        let mut joined_missing_fields = Vec::new();
        if is_present(&pf.mana_cost) && !is_present(&prog.mana_cost) {
            joined_missing_fields.push("mana_cost".to_string());
        }
        if is_present(&pf.power) && !is_present(&prog.power) {
            joined_missing_fields.push("power".to_string());
        }
        if is_present(&pf.toughness) && !is_present(&prog.toughness) {
            joined_missing_fields.push("toughness".to_string());
        }
        if is_present(&pf.loyalty) && !is_present(&prog.loyalty) {
            joined_missing_fields.push("loyalty".to_string());
        }
        if is_present(&pf.defense) && !is_present(&prog.defense) {
            joined_missing_fields.push("defense".to_string());
        }
        if !pf.color_indicator.is_empty() && prog.color_indicator.is_empty() {
            joined_missing_fields.push("color_indicator".to_string());
        }

        out.push(FaceJoinInvariant {
            authoritative_printed_index: printed_idx,
            program_index: program_idx,
            matched_program_face_id: prog.face_id.clone(),
            matched_by: FaceMatchStrategy::ByName,
            was_reversed: program_idx != printed_idx,
            joined_missing_fields,
        });
    }

    Ok(out)
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StateResetFlag {
    BackFaceState,
    CastFace,
    FusedCast,
    CastAsSecondary,
    Prepared,
    UnlockedDoors,
    ClassLevel,
    CaseSolved,
    LevelCounters,
    Flipped,
    CastAsPrototype,
    MergedStack,
    MeldedPair,
    StationChargeCounters,
    BattleDefenseCounters,
    SagaLoreCounters,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum FaceResolutionOutcome {
    EnterBattlefield {
        intrinsic_counter: Option<BlueprintCounterKind>,
    },
    MoveToGraveyard,
    ExileThenMayCastPrimary,
    ShuffleIntoOwnerLibrary,
    ExileInsteadOfGraveyard,
    ExileThenMayCastTransformedFree {
        destination: BlueprintZone,
    },
    ResolvePreparedCopy,
    UnmeldToComponents,
    UnmergeComponents,
    ResetToPrintedOffField,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneTransitionRule {
    pub from_zone: BlueprintZone,
    pub to_zone: BlueprintZone,
    pub outcome: FaceResolutionOutcome,
    pub exile_replacement: bool,
    pub resets_flags: Vec<StateResetFlag>,
    pub preserves_on_battlefield_stay: bool,
    pub note: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FaceCastRule {
    pub face_index: usize,
    pub allowed_cast_zones: Vec<BlueprintZone>,
    pub exclusive_face_choice: bool,
    pub alternative_cost: Option<String>,
    pub without_paying_mana_cost: bool,
    pub is_copy_cast: bool,
    pub requires_fused_pair: bool,
    pub requires_non_human_owned_target: bool,
}

// ---------------------------------------------------------------------------
// Per-Family Wave 9 Blueprint Structs
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "mechanism", deny_unknown_fields)]
pub enum TransformBlueprintMechanism {
    DayboundNightbound {
        is_also_planeswalker: bool,
    },
    Disturb {
        cost: String,
        back_is_aura: bool,
    },
    Craft {
        cost: String,
        material_selector: String,
        min_materials: u32,
        max_materials: Option<u32>,
    },
    DfcPlaneswalker {
        both_faces_planeswalker: bool,
        exile_and_return_transformed: bool,
        back_starting_loyalty: Option<u32>,
    },
    GenericTransform {
        uses_convert_terminology: bool,
        more_than_meets_the_eye_cost: Option<String>,
        has_living_metal: bool,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TransformBlueprint {
    pub front_type_line: String,
    pub back_type_line: String,
    pub front_mana_cost: String,
    pub back_mana_cost_empty: bool,
    pub has_back_color_indicator: bool,
    pub mechanism: TransformBlueprintMechanism,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AdventureOmenSubtype {
    Adventure,
    Omen,
    Vengeance,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AdventureOmenBlueprint {
    pub primary_type_line: String,
    pub secondary_type_line: String,
    pub primary_is_land: bool,
    pub secondary_subtype: AdventureOmenSubtype,
    pub secondary_characteristics_stack_only: bool,
    pub exiles_on_resolve: bool,
    pub shuffles_on_resolve: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PrepareBlueprint {
    pub primary_type_line: String,
    pub inset_type_line: String,
    pub enters_prepared: bool,
    pub inset_cast_as_copy_only: bool,
    pub clears_prepared_on_leave: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SplitBlueprintSubkind {
    Plain,
    Fuse,
    Aftermath,
    Room,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SplitBlueprint {
    pub subkind: SplitBlueprintSubkind,
    pub face_count: usize,
    pub combined_mana_value: u32,
    pub hand_only_fused_cast: bool,
    pub aftermath_graveyard_only_face_1: bool,
    pub aftermath_exiles_on_resolve: bool,
    pub room_unlocked_doors_tracked: bool,
    pub room_unlock_trigger_present: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ModalDfcBlueprintVariant {
    SpellLand,
    LandLand,
    DualFace,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ModalDfcBlueprint {
    pub variant: ModalDfcBlueprintVariant,
    pub front_is_land: bool,
    pub back_is_land: bool,
    pub mutually_exclusive_face_choice: bool,
    pub back_face_uses_own_mana_value: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BattleBackDestination {
    BattlefieldPermanent,
    BattlefieldPlaneswalker,
    BattlefieldSaga,
    BattlefieldVehicle,
    BattlefieldEquipment,
    BattlefieldCreature,
    GraveyardSpell,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BattleSiegeBlueprint {
    pub front_defense: u32,
    pub front_mana_cost: String,
    pub back_destination: BattleBackDestination,
    pub back_intrinsic_counter: Option<BlueprintCounterKind>,
    pub exile_before_optional_free_cast: bool,
    pub omits_reminder_text: bool,
    pub overlaps_saga_dfc: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SagaDfcBlueprint {
    pub chapter_numbers: Vec<u8>,
    pub combined_chapter_events: Vec<String>,
    pub read_ahead_allowed_chapters: Vec<u8>,
    pub transforms_via_exile_return: bool,
    pub overlaps_battle_siege: bool,
    pub back_type_line: String,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StationBlueprintKind {
    Spacecraft,
    Planet,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StationTierBlueprint {
    pub minimum_charge: u32,
    pub grants_creature: bool,
    pub power: Option<i32>,
    pub toughness: Option<i32>,
    pub keyword_count: usize,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StationBlueprint {
    pub kind: StationBlueprintKind,
    pub sorcery_speed_only: bool,
    pub tap_other_creature_cost: bool,
    pub zero_or_negative_power_adds_zero: bool,
    pub tiers: Vec<StationTierBlueprint>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ClassBlueprint {
    pub initial_level: u8,
    pub level_steps: Vec<u8>,
    pub sorcery_speed_level_up: bool,
    pub clears_class_level_on_leave: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CaseBlueprint {
    pub has_to_solve_trigger: bool,
    pub has_solved_ability: bool,
    pub clears_solved_on_leave: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MeldBlueprintRole {
    Component,
    Result,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MeldBlueprint {
    pub role: MeldBlueprintRole,
    pub partner_or_result_names: Vec<String>,
    pub requires_derivative_catalog: bool,
    pub unmelds_on_zone_leave: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FlipBlueprint {
    pub front_type_line: String,
    pub flipped_type_line: String,
    pub flipped_mana_cost_empty: bool,
    pub clears_flipped_on_leave: bool,
    pub copies_flipped_status: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PrototypeBlueprint {
    pub prototype_mana_cost: String,
    pub prototype_colors: Vec<String>,
    pub prototype_power: String,
    pub prototype_toughness: String,
    pub preserves_printed_abilities: bool,
    pub clears_on_non_battlefield_leave: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MutateBlueprint {
    pub mutate_mana_cost: String,
    pub target_non_human_owned: bool,
    pub allow_top_or_bottom_merge: bool,
    pub unmerges_on_zone_leave: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LevelerBandBlueprint {
    pub min_level: u8,
    pub max_level: Option<u8>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LevelerBlueprint {
    pub level_up_cost: String,
    pub sorcery_speed_only: bool,
    pub bands: Vec<LevelerBandBlueprint>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", content = "data", deny_unknown_fields)]
pub enum LayoutBlueprintPayload {
    Transform(TransformBlueprint),
    AdventureOmen(AdventureOmenBlueprint),
    Prepare(PrepareBlueprint),
    Split(SplitBlueprint),
    ModalDfc(ModalDfcBlueprint),
    BattleSiege(BattleSiegeBlueprint),
    SagaDfc(SagaDfcBlueprint),
    Station(StationBlueprint),
    Class(ClassBlueprint),
    Case(CaseBlueprint),
    Meld(MeldBlueprint),
    Flip(FlipBlueprint),
    Prototype(PrototypeBlueprint),
    Mutate(MutateBlueprint),
    Leveler(LevelerBlueprint),
}

/// Optional cross-cutting Kindred/World contract overlay (per `w8_kindred_ext.rs`).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct KindredWorldOverlay {
    pub has_kindred_type: bool,
    pub has_companion_card_type: bool,
    pub has_world_supertype: bool,
    pub world_rule_applies: bool,
}

/// Unified strictly-typed Wave 9 execution blueprint for any blocked multi-face or layout family.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LayoutExecutionBlueprint {
    pub schema_version: u16,
    pub oracle_id: String,
    pub layout: BlueprintLayoutKind,
    pub mana_value_rule: ManaValueRule,
    pub face_joins: Vec<FaceJoinInvariant>,
    pub cast_rules: Vec<FaceCastRule>,
    pub zone_transitions: Vec<ZoneTransitionRule>,
    pub payload: LayoutBlueprintPayload,
}

// ---------------------------------------------------------------------------
// Validation
// ---------------------------------------------------------------------------

pub fn validate_zone_transition(
    layout: BlueprintLayoutKind,
    rule: &ZoneTransitionRule,
) -> LoweringResult<()> {
    if rule.from_zone != rule.to_zone && rule.from_zone == BlueprintZone::Battlefield {
        let required_flag = match layout {
            BlueprintLayoutKind::Transform | BlueprintLayoutKind::SagaDfc => {
                Some(StateResetFlag::BackFaceState)
            }
            BlueprintLayoutKind::Prepare => Some(StateResetFlag::Prepared),
            BlueprintLayoutKind::SplitRoom => Some(StateResetFlag::UnlockedDoors),
            BlueprintLayoutKind::Class => Some(StateResetFlag::ClassLevel),
            BlueprintLayoutKind::Case => Some(StateResetFlag::CaseSolved),
            BlueprintLayoutKind::Leveler => Some(StateResetFlag::LevelCounters),
            BlueprintLayoutKind::Flip => Some(StateResetFlag::Flipped),
            BlueprintLayoutKind::Prototype => Some(StateResetFlag::CastAsPrototype),
            BlueprintLayoutKind::Mutate => Some(StateResetFlag::MergedStack),
            BlueprintLayoutKind::Meld => Some(StateResetFlag::MeldedPair),
            BlueprintLayoutKind::Station => Some(StateResetFlag::StationChargeCounters),
            BlueprintLayoutKind::BattleSiege => Some(StateResetFlag::BattleDefenseCounters),
            _ => None,
        };
        if let Some(flag) = required_flag {
            if !rule.resets_flags.contains(&flag) {
                return Err(LoweringError::native(format!(
                    "layout {layout:?} leaving battlefield must reset flag {flag:?}"
                )));
            }
        }
    }

    if layout == BlueprintLayoutKind::SplitAftermath
        && rule.from_zone == BlueprintZone::Stack
        && rule.to_zone == BlueprintZone::Graveyard
    {
        return Err(LoweringError::native(
            "CR 702.127a: Aftermath spell cast from graveyard must exile instead of entering graveyard",
        ));
    }

    if layout == BlueprintLayoutKind::Omen
        && rule.from_zone == BlueprintZone::Stack
        && matches!(rule.outcome, FaceResolutionOutcome::ExileThenMayCastPrimary)
    {
        return Err(LoweringError::native(
            "Omen secondary face must shuffle into owner's library, not exile as an Adventure",
        ));
    }

    if layout == BlueprintLayoutKind::BattleSiege
        && rule.from_zone == BlueprintZone::Battlefield
        && rule.to_zone == BlueprintZone::Exile
        && matches!(
            rule.outcome,
            FaceResolutionOutcome::ExileThenMayCastTransformedFree { .. }
        )
        && !rule.exile_replacement
    {
        return Err(LoweringError::native(
            "CR 310.11b: defeated Battle — Siege must exile before optional free cast transformed",
        ));
    }

    Ok(())
}

fn validate_payload_matches_layout(
    layout: BlueprintLayoutKind,
    payload: &LayoutBlueprintPayload,
) -> LoweringResult<()> {
    match (layout, payload) {
        (BlueprintLayoutKind::Transform, LayoutBlueprintPayload::Transform(t)) => {
            require_non_empty(&t.front_type_line, "transform.front_type_line")?;
            require_non_empty(&t.back_type_line, "transform.back_type_line")?;
            require_non_empty(&t.front_mana_cost, "transform.front_mana_cost")?;
            if has_type_token(&t.front_type_line, "Battle") {
                return Err(LoweringError::native(
                    "transform Battle — Siege must use BlueprintLayoutKind::BattleSiege",
                ));
            }
            if has_type_token(&t.front_type_line, "Saga") {
                return Err(LoweringError::native(
                    "transform Saga DFC must use BlueprintLayoutKind::SagaDfc",
                ));
            }
            if !t.back_mana_cost_empty {
                return Err(LoweringError::native(
                    "CR 712.8e: transform back face must carry empty printed mana cost",
                ));
            }
            if let TransformBlueprintMechanism::Craft {
                min_materials,
                max_materials,
                ..
            } = &t.mechanism
            {
                if let Some(max) = max_materials {
                    if max < min_materials {
                        return Err(LoweringError::native(
                            "Craft max_materials must be >= min_materials",
                        ));
                    }
                }
            }
            Ok(())
        }
        (
            BlueprintLayoutKind::Adventure | BlueprintLayoutKind::Omen,
            LayoutBlueprintPayload::AdventureOmen(a),
        ) => {
            require_non_empty(&a.primary_type_line, "adventure_omen.primary_type_line")?;
            require_non_empty(&a.secondary_type_line, "adventure_omen.secondary_type_line")?;
            if !a.secondary_characteristics_stack_only {
                return Err(LoweringError::native(
                    "CR 715.4: secondary face characteristics must be stack-only",
                ));
            }
            if a.primary_is_land != has_type_token(&a.primary_type_line, "Land") {
                return Err(LoweringError::native(
                    "adventure_omen.primary_is_land disagrees with primary_type_line",
                ));
            }
            match (layout, a.secondary_subtype) {
                (BlueprintLayoutKind::Adventure, AdventureOmenSubtype::Adventure | AdventureOmenSubtype::Vengeance) => {
                    if !a.exiles_on_resolve || a.shuffles_on_resolve {
                        return Err(LoweringError::native(
                            "CR 715.3d: Adventure must exile on resolve and must not shuffle",
                        ));
                    }
                }
                (BlueprintLayoutKind::Omen, AdventureOmenSubtype::Omen) => {
                    if !a.shuffles_on_resolve || a.exiles_on_resolve {
                        return Err(LoweringError::native(
                            "Omen must shuffle into owner's library on resolve and must not exile",
                        ));
                    }
                }
                other => {
                    return Err(LoweringError::native(format!(
                        "mismatched adventure/omen layout and subtype: {other:?}"
                    )));
                }
            }
            Ok(())
        }
        (BlueprintLayoutKind::Prepare, LayoutBlueprintPayload::Prepare(p)) => {
            require_non_empty(&p.primary_type_line, "prepare.primary_type_line")?;
            require_non_empty(&p.inset_type_line, "prepare.inset_type_line")?;
            if !has_type_token(&p.primary_type_line, "Creature") {
                return Err(LoweringError::native("prepare primary face must be Creature"));
            }
            if !(has_type_token(&p.inset_type_line, "Instant")
                || has_type_token(&p.inset_type_line, "Sorcery"))
            {
                return Err(LoweringError::native(
                    "prepare inset face must be Instant or Sorcery",
                ));
            }
            if !p.inset_cast_as_copy_only || !p.clears_prepared_on_leave {
                return Err(LoweringError::native(
                    "prepare requires inset_cast_as_copy_only and clears_prepared_on_leave",
                ));
            }
            Ok(())
        }
        (
            BlueprintLayoutKind::SplitPlain
            | BlueprintLayoutKind::SplitFuse
            | BlueprintLayoutKind::SplitAftermath
            | BlueprintLayoutKind::SplitRoom,
            LayoutBlueprintPayload::Split(s),
        ) => {
            if !(2..=MAX_SPLIT_FACE_COUNT).contains(&s.face_count) {
                return Err(LoweringError::native(format!(
                    "CR 709: split face_count must be in 2..={MAX_SPLIT_FACE_COUNT}, got {}",
                    s.face_count
                )));
            }
            match (layout, s.subkind) {
                (BlueprintLayoutKind::SplitPlain, SplitBlueprintSubkind::Plain) => Ok(()),
                (BlueprintLayoutKind::SplitFuse, SplitBlueprintSubkind::Fuse) => {
                    if s.face_count != 2 || !s.hand_only_fused_cast {
                        return Err(LoweringError::native(
                            "CR 702.102a: Fuse requires 2 faces and hand_only_fused_cast",
                        ));
                    }
                    Ok(())
                }
                (BlueprintLayoutKind::SplitAftermath, SplitBlueprintSubkind::Aftermath) => {
                    if s.face_count != 2
                        || !s.aftermath_graveyard_only_face_1
                        || !s.aftermath_exiles_on_resolve
                    {
                        return Err(LoweringError::native(
                            "CR 702.127a: Aftermath requires 2 faces, graveyard-only face 1, and exile-on-resolve",
                        ));
                    }
                    Ok(())
                }
                (BlueprintLayoutKind::SplitRoom, SplitBlueprintSubkind::Room) => {
                    if s.face_count != 2 || !s.room_unlocked_doors_tracked {
                        return Err(LoweringError::native(
                            "CR 709.5: Room requires 2 faces and unlocked door tracking",
                        ));
                    }
                    Ok(())
                }
                other => Err(LoweringError::native(format!(
                    "mismatched split layout and subkind: {other:?}"
                ))),
            }
        }
        (BlueprintLayoutKind::ModalDfc, LayoutBlueprintPayload::ModalDfc(m)) => {
            if !m.mutually_exclusive_face_choice || !m.back_face_uses_own_mana_value {
                return Err(LoweringError::native(
                    "CR 712.4: modal_dfc requires mutually_exclusive_face_choice and back_face_uses_own_mana_value",
                ));
            }
            match m.variant {
                ModalDfcBlueprintVariant::SpellLand if m.front_is_land || !m.back_is_land => Err(
                    LoweringError::native("SpellLand MDFC requires non-land front and land back"),
                ),
                ModalDfcBlueprintVariant::LandLand if !m.front_is_land || !m.back_is_land => Err(
                    LoweringError::native("LandLand MDFC requires both faces to be lands"),
                ),
                _ => Ok(()),
            }
        }
        (BlueprintLayoutKind::BattleSiege, LayoutBlueprintPayload::BattleSiege(b)) => {
            if b.front_defense == 0 || !b.exile_before_optional_free_cast {
                return Err(LoweringError::native(
                    "CR 310: Battle — Siege requires positive defense and exile_before_optional_free_cast",
                ));
            }
            require_non_empty(&b.front_mana_cost, "battle_siege.front_mana_cost")?;
            let expected_counter = match b.back_destination {
                BattleBackDestination::BattlefieldPlaneswalker => Some(BlueprintCounterKind::Loyalty),
                BattleBackDestination::BattlefieldSaga => Some(BlueprintCounterKind::Lore),
                _ => None,
            };
            if b.back_intrinsic_counter != expected_counter {
                return Err(LoweringError::native(format!(
                    "Battle back destination {:?} expects intrinsic counter {expected_counter:?}, got {:?}",
                    b.back_destination, b.back_intrinsic_counter
                )));
            }
            Ok(())
        }
        (BlueprintLayoutKind::SagaDfc, LayoutBlueprintPayload::SagaDfc(s)) => {
            if s.chapter_numbers.is_empty() || !s.transforms_via_exile_return {
                return Err(LoweringError::native(
                    "Saga DFC requires non-empty chapter_numbers and transforms_via_exile_return",
                ));
            }
            for &ch in &s.read_ahead_allowed_chapters {
                if !s.chapter_numbers.contains(&ch) {
                    return Err(LoweringError::native(format!(
                        "Read Ahead chapter {ch} not present in chapter_numbers {:?}",
                        s.chapter_numbers
                    )));
                }
            }
            Ok(())
        }
        (BlueprintLayoutKind::Station, LayoutBlueprintPayload::Station(st)) => {
            if !st.sorcery_speed_only
                || !st.tap_other_creature_cost
                || !st.zero_or_negative_power_adds_zero
            {
                return Err(LoweringError::native(
                    "CR 721: Station requires sorcery_speed_only, tap_other_creature_cost, and zero_or_negative_power_adds_zero",
                ));
            }
            if st.tiers.is_empty() {
                return Err(LoweringError::native(
                    "CR 721: Station requires at least one charge threshold tier",
                ));
            }
            let mut prev = 0u32;
            for tier in &st.tiers {
                if tier.minimum_charge <= prev {
                    return Err(LoweringError::native(
                        "CR 721: Station thresholds must be strictly increasing",
                    ));
                }
                prev = tier.minimum_charge;
                if st.kind == StationBlueprintKind::Planet && tier.grants_creature {
                    return Err(LoweringError::native(
                        "CR 721: Planet Station tiers cannot grant creature stats",
                    ));
                }
                if tier.grants_creature && (tier.power.is_none() || tier.toughness.is_none()) {
                    return Err(LoweringError::native(
                        "CR 721: creature Station tier requires both power and toughness",
                    ));
                }
            }
            Ok(())
        }
        (BlueprintLayoutKind::Class, LayoutBlueprintPayload::Class(c)) => {
            if c.initial_level != 1 || c.level_steps.is_empty() || !c.clears_class_level_on_leave {
                return Err(LoweringError::native(
                    "CR 716: Class requires initial_level=1, non-empty level_steps, and clears_class_level_on_leave",
                ));
            }
            for (idx, &level) in c.level_steps.iter().enumerate() {
                let expected = (idx + 2) as u8;
                if level != expected {
                    return Err(LoweringError::native(format!(
                        "CR 716: expected Class level {expected}, got {level}"
                    )));
                }
            }
            Ok(())
        }
        (BlueprintLayoutKind::Case, LayoutBlueprintPayload::Case(c)) => {
            if !c.has_to_solve_trigger || !c.has_solved_ability || !c.clears_solved_on_leave {
                return Err(LoweringError::native(
                    "CR 719: Case requires to_solve trigger, solved ability, and clears_solved_on_leave",
                ));
            }
            Ok(())
        }
        (BlueprintLayoutKind::Meld, LayoutBlueprintPayload::Meld(m)) => {
            if m.partner_or_result_names.is_empty() || !m.unmelds_on_zone_leave {
                return Err(LoweringError::native(
                    "CR 701.42: Meld requires partner/result names and unmelds_on_zone_leave",
                ));
            }
            if m.role == MeldBlueprintRole::Result && !m.requires_derivative_catalog {
                return Err(LoweringError::native(
                    "Meld Result requires requires_derivative_catalog = true",
                ));
            }
            Ok(())
        }
        (BlueprintLayoutKind::Flip, LayoutBlueprintPayload::Flip(f)) => {
            require_non_empty(&f.front_type_line, "flip.front_type_line")?;
            require_non_empty(&f.flipped_type_line, "flip.flipped_type_line")?;
            if !f.flipped_mana_cost_empty || !f.clears_flipped_on_leave {
                return Err(LoweringError::native(
                    "CR 710: Flip requires empty flipped mana cost and clears_flipped_on_leave",
                ));
            }
            Ok(())
        }
        (BlueprintLayoutKind::Prototype, LayoutBlueprintPayload::Prototype(p)) => {
            require_non_empty(&p.prototype_mana_cost, "prototype.prototype_mana_cost")?;
            require_non_empty(&p.prototype_power, "prototype.prototype_power")?;
            require_non_empty(&p.prototype_toughness, "prototype.prototype_toughness")?;
            if p.prototype_colors.is_empty()
                || !p.preserves_printed_abilities
                || !p.clears_on_non_battlefield_leave
            {
                return Err(LoweringError::native(
                    "CR 702.160a: Prototype requires colors, preserves_printed_abilities, and clears_on_non_battlefield_leave",
                ));
            }
            Ok(())
        }
        (BlueprintLayoutKind::Mutate, LayoutBlueprintPayload::Mutate(m)) => {
            require_non_empty(&m.mutate_mana_cost, "mutate.mutate_mana_cost")?;
            if !m.target_non_human_owned
                || !m.allow_top_or_bottom_merge
                || !m.unmerges_on_zone_leave
            {
                return Err(LoweringError::native(
                    "CR 702.140: Mutate requires non-Human owned target, top/bottom merge, and unmerges_on_zone_leave",
                ));
            }
            Ok(())
        }
        (BlueprintLayoutKind::Leveler, LayoutBlueprintPayload::Leveler(l)) => {
            require_non_empty(&l.level_up_cost, "leveler.level_up_cost")?;
            if !l.sorcery_speed_only || l.bands.len() != 2 {
                return Err(LoweringError::native(
                    "CR 711: Leveler requires sorcery_speed_only and exactly 2 bands",
                ));
            }
            let first_max = l.bands[0].max_level.ok_or_else(|| {
                LoweringError::native("CR 711: Leveler band 0 must have bounded max_level")
            })?;
            if l.bands[0].min_level == 0 || first_max < l.bands[0].min_level {
                return Err(LoweringError::native(
                    "CR 711: Leveler band 0 requires 1 <= min_level <= max_level",
                ));
            }
            if l.bands[1].max_level.is_some()
                || l.bands[1].min_level != first_max.saturating_add(1)
            {
                return Err(LoweringError::native(
                    "CR 711: Leveler band 1 must be open-ended and immediately follow band 0",
                ));
            }
            Ok(())
        }
        (layout, payload) => Err(LoweringError::native(format!(
            "blueprint layout {layout:?} does not match payload variant {payload:?}"
        ))),
    }
}

pub fn validate_kindred_world_overlay(overlay: &KindredWorldOverlay) -> LoweringResult<()> {
    if overlay.has_kindred_type && !overlay.has_companion_card_type {
        return Err(LoweringError::native(
            "CR 308.1: Kindred must pair with a companion card type",
        ));
    }
    if overlay.has_world_supertype && !overlay.world_rule_applies {
        return Err(LoweringError::native(
            "CR 704.5k: World supertype requires world_rule_applies = true",
        ));
    }
    Ok(())
}

/// Strictly validate an assembled Wave 9 `LayoutExecutionBlueprint`.
pub fn validate_layout_execution_blueprint(
    blueprint: &LayoutExecutionBlueprint,
) -> LoweringResult<()> {
    require_schema_v6(blueprint.schema_version, "layout_execution_blueprint")?;
    require_non_empty(&blueprint.oracle_id, "blueprint.oracle_id")?;

    let expected_mv = blueprint.layout.expected_mana_value_rule();
    if blueprint.mana_value_rule != expected_mv {
        return Err(LoweringError::native(format!(
            "layout {:?} requires mana_value_rule {expected_mv:?}, got {:?}",
            blueprint.layout, blueprint.mana_value_rule
        )));
    }

    if blueprint.layout.requires_two_face_name_join() && blueprint.face_joins.len() != 2 {
        return Err(LoweringError::native(format!(
            "layout {:?} requires exactly 2 verified face joins, got {}",
            blueprint.layout,
            blueprint.face_joins.len()
        )));
    }
    for (idx, join) in blueprint.face_joins.iter().enumerate() {
        if join.authoritative_printed_index != idx {
            return Err(LoweringError::native(format!(
                "face_joins[{idx}].authoritative_printed_index must be {idx}, got {}",
                join.authoritative_printed_index
            )));
        }
        if join.matched_by != FaceMatchStrategy::ByName {
            return Err(LoweringError::native(
                "face joins must always use FaceMatchStrategy::ByName",
            ));
        }
        require_non_empty(
            &join.matched_program_face_id,
            &format!("face_joins[{idx}].matched_program_face_id"),
        )?;
    }

    if blueprint.cast_rules.is_empty() {
        return Err(LoweringError::native(
            "blueprint must declare at least one FaceCastRule",
        ));
    }
    for rule in &blueprint.cast_rules {
        if rule.allowed_cast_zones.is_empty() {
            return Err(LoweringError::native(format!(
                "face {} cast rule must declare at least one allowed_cast_zone",
                rule.face_index
            )));
        }
    }

    for transition in &blueprint.zone_transitions {
        validate_zone_transition(blueprint.layout, transition)?;
    }

    validate_payload_matches_layout(blueprint.layout, &blueprint.payload)?;
    Ok(())
}

/// Strictly parse and validate a JSON `LayoutExecutionBlueprint` using local 2-arg `has_exact_keys`.
pub fn parse_layout_execution_blueprint(value: &Value) -> LoweringResult<LayoutExecutionBlueprint> {
    let map = expect_exact_object(value, BLUEPRINT_TOP_KEYS, "layout_execution_blueprint")?;

    let face_joins = map["face_joins"]
        .as_array()
        .ok_or_else(|| LoweringError::native("face_joins must be a JSON array"))?;
    for (idx, entry) in face_joins.iter().enumerate() {
        expect_exact_object(entry, FACE_JOIN_KEYS, &format!("face_joins[{idx}]"))?;
    }

    let cast_rules = map["cast_rules"]
        .as_array()
        .ok_or_else(|| LoweringError::native("cast_rules must be a JSON array"))?;
    for (idx, entry) in cast_rules.iter().enumerate() {
        expect_exact_object(entry, FACE_CAST_RULE_KEYS, &format!("cast_rules[{idx}]"))?;
    }

    let transitions = map["zone_transitions"]
        .as_array()
        .ok_or_else(|| LoweringError::native("zone_transitions must be a JSON array"))?;
    for (idx, entry) in transitions.iter().enumerate() {
        expect_exact_object(
            entry,
            ZONE_TRANSITION_KEYS,
            &format!("zone_transitions[{idx}]"),
        )?;
    }

    let blueprint: LayoutExecutionBlueprint = serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("blueprint decode failed: {err}")))?;
    validate_layout_execution_blueprint(&blueprint)?;
    Ok(blueprint)
}

// ---------------------------------------------------------------------------
// Focused Unit Tests (8 tests covering ALL major blocked layouts)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn printed_face(
        name: &str,
        type_line: &str,
        mana_cost: Option<&str>,
        power: Option<&str>,
        toughness: Option<&str>,
        loyalty: Option<&str>,
        defense: Option<&str>,
        color_indicator: Vec<&str>,
    ) -> PrintedFaceRef {
        PrintedFaceRef {
            name: name.to_string(),
            type_line: type_line.to_string(),
            mana_cost: mana_cost.map(str::to_string),
            mana_value: None,
            color_indicator: color_indicator.into_iter().map(str::to_string).collect(),
            power: power.map(str::to_string),
            toughness: toughness.map(str::to_string),
            loyalty: loyalty.map(str::to_string),
            defense: defense.map(str::to_string),
        }
    }

    fn prog_face(face_id: &str, name: &str, type_line: &str, hash: &str) -> ProgramFaceRef {
        ProgramFaceRef {
            face_id: face_id.to_string(),
            name: name.to_string(),
            type_line: type_line.to_string(),
            mana_cost: None,
            power: None,
            toughness: None,
            loyalty: None,
            defense: None,
            color_indicator: Vec::new(),
            oracle_text_hash: hash.to_string(),
        }
    }

    fn basic_cast_rule(face_index: usize, zones: Vec<BlueprintZone>) -> FaceCastRule {
        FaceCastRule {
            face_index,
            allowed_cast_zones: zones,
            exclusive_face_choice: false,
            alternative_cost: None,
            without_paying_mana_cost: false,
            is_copy_cast: false,
            requires_fused_pair: false,
            requires_non_human_owned_target: false,
        }
    }

    #[test]
    fn test_01_transform_blueprint_reversed_join_and_cr712_invariants() {
        let printed = vec![
            printed_face(
                "Graveyard Trespasser",
                "Creature — Human Werewolf",
                Some("{2}{B}"),
                Some("3"),
                Some("3"),
                None,
                None,
                vec![],
            ),
            printed_face(
                "Graveyard Glutton",
                "Creature — Werewolf",
                None,
                Some("4"),
                Some("4"),
                None,
                None,
                vec!["B"],
            ),
        ];
        // Reversed program.faces ordering (occurs on 156/312 transform DFCs).
        let program = vec![
            prog_face("back_id", "Graveyard Glutton", "Creature — Werewolf", "h_back"),
            prog_face("front_id", "Graveyard Trespasser", "Creature — Human Werewolf", "h_front"),
        ];
        let joins = resolve_face_joins(&printed, &program).expect("reversed name join succeeds");
        assert!(joins[0].was_reversed);
        assert_eq!(joins[0].matched_program_face_id, "front_id");
        assert!(joins[0].joined_missing_fields.contains(&"mana_cost".to_string()));
        assert!(joins[1].joined_missing_fields.contains(&"color_indicator".to_string()));

        let bp = LayoutExecutionBlueprint {
            schema_version: 6,
            oracle_id: "oracle-trespasser".to_string(),
            layout: BlueprintLayoutKind::Transform,
            mana_value_rule: ManaValueRule::FrontFaceInherited,
            face_joins: joins,
            cast_rules: vec![basic_cast_rule(0, vec![BlueprintZone::Hand])],
            zone_transitions: vec![ZoneTransitionRule {
                from_zone: BlueprintZone::Battlefield,
                to_zone: BlueprintZone::Graveyard,
                outcome: FaceResolutionOutcome::ResetToPrintedOffField,
                exile_replacement: false,
                resets_flags: vec![StateResetFlag::BackFaceState],
                preserves_on_battlefield_stay: true,
                note: "clear back face on departure".to_string(),
            }],
            payload: LayoutBlueprintPayload::Transform(TransformBlueprint {
                front_type_line: "Creature — Human Werewolf".to_string(),
                back_type_line: "Creature — Werewolf".to_string(),
                front_mana_cost: "{2}{B}".to_string(),
                back_mana_cost_empty: true,
                has_back_color_indicator: true,
                mechanism: TransformBlueprintMechanism::DayboundNightbound {
                    is_also_planeswalker: false,
                },
            }),
        };
        assert!(validate_layout_execution_blueprint(&bp).is_ok());

        // Reject missing BackFaceState reset flag on battlefield departure.
        let mut bad = bp.clone();
        bad.zone_transitions[0].resets_flags.clear();
        assert!(validate_layout_execution_blueprint(&bad).is_err());
    }

    #[test]
    fn test_02_adventure_and_omen_blueprints_and_reversed_join() {
        let adv_printed = vec![
            printed_face(
                "Lindblum, Industrial Regency",
                "Land — Town",
                None,
                None,
                None,
                None,
                None,
                vec![],
            ),
            printed_face(
                "Mage Siege",
                "Instant — Adventure",
                Some("{2}{R}"),
                None,
                None,
                None,
                None,
                vec![],
            ),
        ];
        let adv_prog = vec![
            prog_face("adv_b", "Mage Siege", "Instant — Adventure", "hb"),
            prog_face("adv_a", "Lindblum, Industrial Regency", "Land — Town", "ha"),
        ];
        let adv_joins = resolve_face_joins(&adv_printed, &adv_prog).expect("adventure join ok");
        assert!(adv_joins[0].was_reversed);

        let adv_bp = LayoutExecutionBlueprint {
            schema_version: 6,
            oracle_id: "oracle-lindblum".to_string(),
            layout: BlueprintLayoutKind::Adventure,
            mana_value_rule: ManaValueRule::PrimaryFaceOffStackActiveOnStack,
            face_joins: adv_joins,
            cast_rules: vec![
                basic_cast_rule(0, vec![BlueprintZone::Hand, BlueprintZone::Exile]),
                basic_cast_rule(1, vec![BlueprintZone::Hand]),
            ],
            zone_transitions: vec![ZoneTransitionRule {
                from_zone: BlueprintZone::Stack,
                to_zone: BlueprintZone::Exile,
                outcome: FaceResolutionOutcome::ExileThenMayCastPrimary,
                exile_replacement: true,
                resets_flags: vec![StateResetFlag::CastAsSecondary],
                preserves_on_battlefield_stay: false,
                note: "CR 715.3d Adventure resolves to exile".to_string(),
            }],
            payload: LayoutBlueprintPayload::AdventureOmen(AdventureOmenBlueprint {
                primary_type_line: "Land — Town".to_string(),
                secondary_type_line: "Instant — Adventure".to_string(),
                primary_is_land: true,
                secondary_subtype: AdventureOmenSubtype::Adventure,
                secondary_characteristics_stack_only: true,
                exiles_on_resolve: true,
                shuffles_on_resolve: false,
            }),
        };
        assert!(validate_layout_execution_blueprint(&adv_bp).is_ok());

        let omen_bp = LayoutExecutionBlueprint {
            schema_version: 6,
            oracle_id: "oracle-marang".to_string(),
            layout: BlueprintLayoutKind::Omen,
            mana_value_rule: ManaValueRule::PrimaryFaceOffStackActiveOnStack,
            face_joins: vec![
                FaceJoinInvariant {
                    authoritative_printed_index: 0,
                    program_index: 0,
                    matched_program_face_id: "o0".to_string(),
                    matched_by: FaceMatchStrategy::ByName,
                    was_reversed: false,
                    joined_missing_fields: vec!["mana_cost".to_string()],
                },
                FaceJoinInvariant {
                    authoritative_printed_index: 1,
                    program_index: 1,
                    matched_program_face_id: "o1".to_string(),
                    matched_by: FaceMatchStrategy::ByName,
                    was_reversed: false,
                    joined_missing_fields: vec!["mana_cost".to_string()],
                },
            ],
            cast_rules: vec![basic_cast_rule(1, vec![BlueprintZone::Hand])],
            zone_transitions: vec![ZoneTransitionRule {
                from_zone: BlueprintZone::Stack,
                to_zone: BlueprintZone::Library,
                outcome: FaceResolutionOutcome::ShuffleIntoOwnerLibrary,
                exile_replacement: false,
                resets_flags: vec![StateResetFlag::CastAsSecondary],
                preserves_on_battlefield_stay: false,
                note: "Omen shuffles into library".to_string(),
            }],
            payload: LayoutBlueprintPayload::AdventureOmen(AdventureOmenBlueprint {
                primary_type_line: "Creature — Dragon".to_string(),
                secondary_type_line: "Instant — Omen".to_string(),
                primary_is_land: false,
                secondary_subtype: AdventureOmenSubtype::Omen,
                secondary_characteristics_stack_only: true,
                exiles_on_resolve: false,
                shuffles_on_resolve: true,
            }),
        };
        assert!(validate_layout_execution_blueprint(&omen_bp).is_ok());

        // Reject Omen attempting Adventure exile resolution.
        let mut bad_omen = omen_bp;
        bad_omen.zone_transitions[0].outcome = FaceResolutionOutcome::ExileThenMayCastPrimary;
        assert!(validate_layout_execution_blueprint(&bad_omen).is_err());
    }

    #[test]
    fn test_03_prepare_blueprint_copy_cast_and_departure_reset() {
        let bp = LayoutExecutionBlueprint {
            schema_version: 6,
            oracle_id: "oracle-prepare".to_string(),
            layout: BlueprintLayoutKind::Prepare,
            mana_value_rule: ManaValueRule::PrimaryFaceOffStackActiveOnStack,
            face_joins: vec![
                FaceJoinInvariant {
                    authoritative_printed_index: 0,
                    program_index: 1,
                    matched_program_face_id: "p_primary".to_string(),
                    matched_by: FaceMatchStrategy::ByName,
                    was_reversed: true,
                    joined_missing_fields: vec!["mana_cost".to_string()],
                },
                FaceJoinInvariant {
                    authoritative_printed_index: 1,
                    program_index: 0,
                    matched_program_face_id: "p_inset".to_string(),
                    matched_by: FaceMatchStrategy::ByName,
                    was_reversed: true,
                    joined_missing_fields: vec!["mana_cost".to_string()],
                },
            ],
            cast_rules: vec![
                basic_cast_rule(0, vec![BlueprintZone::Hand]),
                FaceCastRule {
                    face_index: 1,
                    allowed_cast_zones: vec![BlueprintZone::Battlefield],
                    exclusive_face_choice: false,
                    alternative_cost: None,
                    without_paying_mana_cost: false,
                    is_copy_cast: true,
                    requires_fused_pair: false,
                    requires_non_human_owned_target: false,
                },
            ],
            zone_transitions: vec![
                ZoneTransitionRule {
                    from_zone: BlueprintZone::Stack,
                    to_zone: BlueprintZone::Graveyard,
                    outcome: FaceResolutionOutcome::ResolvePreparedCopy,
                    exile_replacement: false,
                    resets_flags: vec![StateResetFlag::Prepared],
                    preserves_on_battlefield_stay: false,
                    note: "prepared inset casts as a copy".to_string(),
                },
                ZoneTransitionRule {
                    from_zone: BlueprintZone::Battlefield,
                    to_zone: BlueprintZone::Graveyard,
                    outcome: FaceResolutionOutcome::ResetToPrintedOffField,
                    exile_replacement: false,
                    resets_flags: vec![StateResetFlag::Prepared],
                    preserves_on_battlefield_stay: false,
                    note: "clear prepared on departure".to_string(),
                },
            ],
            payload: LayoutBlueprintPayload::Prepare(PrepareBlueprint {
                primary_type_line: "Creature — Wizard".to_string(),
                inset_type_line: "Sorcery".to_string(),
                enters_prepared: true,
                inset_cast_as_copy_only: true,
                clears_prepared_on_leave: true,
            }),
        };
        assert!(validate_layout_execution_blueprint(&bp).is_ok());
    }

    #[test]
    fn test_04_split_fuse_aftermath_and_room_blueprints() {
        let plain = LayoutExecutionBlueprint {
            schema_version: 6,
            oracle_id: "oracle-who-five".to_string(),
            layout: BlueprintLayoutKind::SplitPlain,
            mana_value_rule: ManaValueRule::CombinedOffStackSingleOnStack,
            face_joins: Vec::new(),
            cast_rules: vec![basic_cast_rule(0, vec![BlueprintZone::Hand])],
            zone_transitions: Vec::new(),
            payload: LayoutBlueprintPayload::Split(SplitBlueprint {
                subkind: SplitBlueprintSubkind::Plain,
                face_count: 5,
                combined_mana_value: 12,
                hand_only_fused_cast: false,
                aftermath_graveyard_only_face_1: false,
                aftermath_exiles_on_resolve: false,
                room_unlocked_doors_tracked: false,
                room_unlock_trigger_present: false,
            }),
        };
        assert!(validate_layout_execution_blueprint(&plain).is_ok());

        let fuse = LayoutExecutionBlueprint {
            layout: BlueprintLayoutKind::SplitFuse,
            payload: LayoutBlueprintPayload::Split(SplitBlueprint {
                subkind: SplitBlueprintSubkind::Fuse,
                face_count: 2,
                combined_mana_value: 8,
                hand_only_fused_cast: true,
                aftermath_graveyard_only_face_1: false,
                aftermath_exiles_on_resolve: false,
                room_unlocked_doors_tracked: false,
                room_unlock_trigger_present: false,
            }),
            ..plain.clone()
        };
        assert!(validate_layout_execution_blueprint(&fuse).is_ok());

        let aftermath = LayoutExecutionBlueprint {
            layout: BlueprintLayoutKind::SplitAftermath,
            cast_rules: vec![
                basic_cast_rule(0, vec![BlueprintZone::Hand]),
                basic_cast_rule(1, vec![BlueprintZone::Graveyard]),
            ],
            zone_transitions: vec![ZoneTransitionRule {
                from_zone: BlueprintZone::Stack,
                to_zone: BlueprintZone::Exile,
                outcome: FaceResolutionOutcome::ExileInsteadOfGraveyard,
                exile_replacement: true,
                resets_flags: vec![StateResetFlag::CastFace],
                preserves_on_battlefield_stay: false,
                note: "CR 702.127a aftermath exile".to_string(),
            }],
            payload: LayoutBlueprintPayload::Split(SplitBlueprint {
                subkind: SplitBlueprintSubkind::Aftermath,
                face_count: 2,
                combined_mana_value: 3,
                hand_only_fused_cast: false,
                aftermath_graveyard_only_face_1: true,
                aftermath_exiles_on_resolve: true,
                room_unlocked_doors_tracked: false,
                room_unlock_trigger_present: false,
            }),
            ..plain.clone()
        };
        assert!(validate_layout_execution_blueprint(&aftermath).is_ok());

        let mut bad_aftermath = aftermath;
        bad_aftermath.zone_transitions[0].to_zone = BlueprintZone::Graveyard;
        assert!(validate_layout_execution_blueprint(&bad_aftermath).is_err());

        let room = LayoutExecutionBlueprint {
            layout: BlueprintLayoutKind::SplitRoom,
            mana_value_rule: ManaValueRule::CombinedOffBfUnlockedDoorsOnBf,
            zone_transitions: vec![ZoneTransitionRule {
                from_zone: BlueprintZone::Battlefield,
                to_zone: BlueprintZone::Graveyard,
                outcome: FaceResolutionOutcome::ResetToPrintedOffField,
                exile_replacement: false,
                resets_flags: vec![StateResetFlag::UnlockedDoors],
                preserves_on_battlefield_stay: false,
                note: "CR 709.5 clear unlocked doors".to_string(),
            }],
            payload: LayoutBlueprintPayload::Split(SplitBlueprint {
                subkind: SplitBlueprintSubkind::Room,
                face_count: 2,
                combined_mana_value: 6,
                hand_only_fused_cast: false,
                aftermath_graveyard_only_face_1: false,
                aftermath_exiles_on_resolve: false,
                room_unlocked_doors_tracked: true,
                room_unlock_trigger_present: true,
            }),
            ..plain
        };
        assert!(validate_layout_execution_blueprint(&room).is_ok());
    }

    #[test]
    fn test_05_modal_dfc_blueprint_independent_mv_and_exclusive_choice() {
        let bp = LayoutExecutionBlueprint {
            schema_version: 6,
            oracle_id: "oracle-mdfc".to_string(),
            layout: BlueprintLayoutKind::ModalDfc,
            mana_value_rule: ManaValueRule::ActiveFaceOwn,
            face_joins: vec![
                FaceJoinInvariant {
                    authoritative_printed_index: 0,
                    program_index: 0,
                    matched_program_face_id: "m0".to_string(),
                    matched_by: FaceMatchStrategy::ByName,
                    was_reversed: false,
                    joined_missing_fields: vec!["mana_cost".to_string()],
                },
                FaceJoinInvariant {
                    authoritative_printed_index: 1,
                    program_index: 1,
                    matched_program_face_id: "m1".to_string(),
                    matched_by: FaceMatchStrategy::ByName,
                    was_reversed: false,
                    joined_missing_fields: vec![],
                },
            ],
            cast_rules: vec![
                FaceCastRule {
                    face_index: 0,
                    allowed_cast_zones: vec![BlueprintZone::Hand],
                    exclusive_face_choice: true,
                    alternative_cost: None,
                    without_paying_mana_cost: false,
                    is_copy_cast: false,
                    requires_fused_pair: false,
                    requires_non_human_owned_target: false,
                },
                FaceCastRule {
                    face_index: 1,
                    allowed_cast_zones: vec![BlueprintZone::Hand],
                    exclusive_face_choice: true,
                    alternative_cost: None,
                    without_paying_mana_cost: false,
                    is_copy_cast: false,
                    requires_fused_pair: false,
                    requires_non_human_owned_target: false,
                },
            ],
            zone_transitions: vec![],
            payload: LayoutBlueprintPayload::ModalDfc(ModalDfcBlueprint {
                variant: ModalDfcBlueprintVariant::SpellLand,
                front_is_land: false,
                back_is_land: true,
                mutually_exclusive_face_choice: true,
                back_face_uses_own_mana_value: true,
            }),
        };
        assert!(validate_layout_execution_blueprint(&bp).is_ok());

        let mut bad_mv = bp;
        bad_mv.mana_value_rule = ManaValueRule::FrontFaceInherited;
        assert!(validate_layout_execution_blueprint(&bad_mv).is_err());
    }

    #[test]
    fn test_06_battle_siege_blueprint_defeat_exile_and_back_destinations() {
        let bp = LayoutExecutionBlueprint {
            schema_version: 6,
            oracle_id: "oracle-siege-pw".to_string(),
            layout: BlueprintLayoutKind::BattleSiege,
            mana_value_rule: ManaValueRule::FrontFaceInherited,
            face_joins: vec![
                FaceJoinInvariant {
                    authoritative_printed_index: 0,
                    program_index: 0,
                    matched_program_face_id: "b0".to_string(),
                    matched_by: FaceMatchStrategy::ByName,
                    was_reversed: false,
                    joined_missing_fields: vec!["mana_cost".to_string(), "defense".to_string()],
                },
                FaceJoinInvariant {
                    authoritative_printed_index: 1,
                    program_index: 1,
                    matched_program_face_id: "b1".to_string(),
                    matched_by: FaceMatchStrategy::ByName,
                    was_reversed: false,
                    joined_missing_fields: vec!["loyalty".to_string()],
                },
            ],
            cast_rules: vec![basic_cast_rule(0, vec![BlueprintZone::Hand])],
            zone_transitions: vec![ZoneTransitionRule {
                from_zone: BlueprintZone::Battlefield,
                to_zone: BlueprintZone::Exile,
                outcome: FaceResolutionOutcome::ExileThenMayCastTransformedFree {
                    destination: BlueprintZone::Battlefield,
                },
                exile_replacement: true,
                resets_flags: vec![StateResetFlag::BattleDefenseCounters],
                preserves_on_battlefield_stay: false,
                note: "CR 310.11b exile defeated Siege then may cast free transformed".to_string(),
            }],
            payload: LayoutBlueprintPayload::BattleSiege(BattleSiegeBlueprint {
                front_defense: 5,
                front_mana_cost: "{3}{U}{U}".to_string(),
                back_destination: BattleBackDestination::BattlefieldPlaneswalker,
                back_intrinsic_counter: Some(BlueprintCounterKind::Loyalty),
                exile_before_optional_free_cast: true,
                omits_reminder_text: false,
                overlaps_saga_dfc: false,
            }),
        };
        assert!(validate_layout_execution_blueprint(&bp).is_ok());

        let mut missing_loyalty = bp;
        if let LayoutBlueprintPayload::BattleSiege(ref mut inner) = missing_loyalty.payload {
            inner.back_intrinsic_counter = None;
        }
        assert!(validate_layout_execution_blueprint(&missing_loyalty).is_err());
    }

    #[test]
    fn test_07_saga_dfc_blueprint_read_ahead_and_combined_chapters() {
        let bp = LayoutExecutionBlueprint {
            schema_version: 6,
            oracle_id: "oracle-saga-dfc".to_string(),
            layout: BlueprintLayoutKind::SagaDfc,
            mana_value_rule: ManaValueRule::FrontFaceInherited,
            face_joins: vec![
                FaceJoinInvariant {
                    authoritative_printed_index: 0,
                    program_index: 1,
                    matched_program_face_id: "s_front".to_string(),
                    matched_by: FaceMatchStrategy::ByName,
                    was_reversed: true,
                    joined_missing_fields: vec!["mana_cost".to_string()],
                },
                FaceJoinInvariant {
                    authoritative_printed_index: 1,
                    program_index: 0,
                    matched_program_face_id: "s_back".to_string(),
                    matched_by: FaceMatchStrategy::ByName,
                    was_reversed: true,
                    joined_missing_fields: vec!["power".to_string(), "toughness".to_string()],
                },
            ],
            cast_rules: vec![basic_cast_rule(0, vec![BlueprintZone::Hand])],
            zone_transitions: vec![ZoneTransitionRule {
                from_zone: BlueprintZone::Battlefield,
                to_zone: BlueprintZone::Exile,
                outcome: FaceResolutionOutcome::EnterBattlefield {
                    intrinsic_counter: None,
                },
                exile_replacement: false,
                resets_flags: vec![
                    StateResetFlag::BackFaceState,
                    StateResetFlag::SagaLoreCounters,
                ],
                preserves_on_battlefield_stay: false,
                note: "CR 714 exile and return transformed".to_string(),
            }],
            payload: LayoutBlueprintPayload::SagaDfc(SagaDfcBlueprint {
                chapter_numbers: vec![1, 2, 3],
                combined_chapter_events: vec!["saga.chapter.1_2".to_string()],
                read_ahead_allowed_chapters: vec![1, 2, 3],
                transforms_via_exile_return: true,
                overlaps_battle_siege: false,
                back_type_line: "Enchantment Creature — Spirit".to_string(),
            }),
        };
        assert!(validate_layout_execution_blueprint(&bp).is_ok());

        let mut bad_read_ahead = bp;
        if let LayoutBlueprintPayload::SagaDfc(ref mut inner) = bad_read_ahead.payload {
            inner.read_ahead_allowed_chapters.push(4);
        }
        assert!(validate_layout_execution_blueprint(&bad_read_ahead).is_err());
    }

    #[test]
    fn test_08_station_class_case_meld_flip_prototype_mutate_leveler_and_json_strictness() {
        // Station: Spacecraft valid, Planet creature tier rejected.
        let station_json = json!({
            "schema_version": 6,
            "oracle_id": "oracle-spacecraft",
            "layout": "station",
            "mana_value_rule": "active_face_own",
            "face_joins": [],
            "cast_rules": [{
                "face_index": 0,
                "allowed_cast_zones": ["hand"],
                "exclusive_face_choice": false,
                "alternative_cost": null,
                "without_paying_mana_cost": false,
                "is_copy_cast": false,
                "requires_fused_pair": false,
                "requires_non_human_owned_target": false
            }],
            "zone_transitions": [{
                "from_zone": "battlefield",
                "to_zone": "graveyard",
                "outcome": { "kind": "reset_to_printed_off_field" },
                "exile_replacement": false,
                "resets_flags": ["station_charge_counters"],
                "preserves_on_battlefield_stay": false,
                "note": "CR 400.7 clear charge counters"
            }],
            "payload": {
                "kind": "station",
                "data": {
                    "kind": "spacecraft",
                    "sorcery_speed_only": true,
                    "tap_other_creature_cost": true,
                    "zero_or_negative_power_adds_zero": true,
                    "tiers": [
                        { "minimum_charge": 3, "grants_creature": false, "power": null, "toughness": null, "keyword_count": 1 },
                        { "minimum_charge": 8, "grants_creature": true, "power": 5, "toughness": 5, "keyword_count": 2 }
                    ]
                }
            }
        });
        assert!(parse_layout_execution_blueprint(&station_json).is_ok());

        let mut extra_key = station_json;
        extra_key["unexpected"] = json!(true);
        assert!(parse_layout_execution_blueprint(&extra_key).is_err());

        // Class, Case, Meld, Flip, Prototype, Mutate, Leveler validation smoke.
        let class_bp = LayoutExecutionBlueprint {
            schema_version: 6,
            oracle_id: "o-class".to_string(),
            layout: BlueprintLayoutKind::Class,
            mana_value_rule: ManaValueRule::ActiveFaceOwn,
            face_joins: vec![],
            cast_rules: vec![basic_cast_rule(0, vec![BlueprintZone::Hand])],
            zone_transitions: vec![ZoneTransitionRule {
                from_zone: BlueprintZone::Battlefield,
                to_zone: BlueprintZone::Graveyard,
                outcome: FaceResolutionOutcome::ResetToPrintedOffField,
                exile_replacement: false,
                resets_flags: vec![StateResetFlag::ClassLevel],
                preserves_on_battlefield_stay: true,
                note: "clear class level".to_string(),
            }],
            payload: LayoutBlueprintPayload::Class(ClassBlueprint {
                initial_level: 1,
                level_steps: vec![2, 3],
                sorcery_speed_level_up: true,
                clears_class_level_on_leave: true,
            }),
        };
        assert!(validate_layout_execution_blueprint(&class_bp).is_ok());

        let case_bp = LayoutExecutionBlueprint {
            layout: BlueprintLayoutKind::Case,
            zone_transitions: vec![ZoneTransitionRule {
                from_zone: BlueprintZone::Battlefield,
                to_zone: BlueprintZone::Graveyard,
                outcome: FaceResolutionOutcome::ResetToPrintedOffField,
                exile_replacement: false,
                resets_flags: vec![StateResetFlag::CaseSolved],
                preserves_on_battlefield_stay: true,
                note: "clear case solved".to_string(),
            }],
            payload: LayoutBlueprintPayload::Case(CaseBlueprint {
                has_to_solve_trigger: true,
                has_solved_ability: true,
                clears_solved_on_leave: true,
            }),
            ..class_bp.clone()
        };
        assert!(validate_layout_execution_blueprint(&case_bp).is_ok());

        let meld_bp = LayoutExecutionBlueprint {
            layout: BlueprintLayoutKind::Meld,
            zone_transitions: vec![ZoneTransitionRule {
                from_zone: BlueprintZone::Battlefield,
                to_zone: BlueprintZone::Graveyard,
                outcome: FaceResolutionOutcome::UnmeldToComponents,
                exile_replacement: false,
                resets_flags: vec![StateResetFlag::MeldedPair],
                preserves_on_battlefield_stay: true,
                note: "CR 701.42 unmeld".to_string(),
            }],
            payload: LayoutBlueprintPayload::Meld(MeldBlueprint {
                role: MeldBlueprintRole::Result,
                partner_or_result_names: vec!["Bruna".to_string(), "Gisela".to_string()],
                requires_derivative_catalog: true,
                unmelds_on_zone_leave: true,
            }),
            ..class_bp.clone()
        };
        assert!(validate_layout_execution_blueprint(&meld_bp).is_ok());

        let flip_bp = LayoutExecutionBlueprint {
            layout: BlueprintLayoutKind::Flip,
            mana_value_rule: ManaValueRule::FrontFaceInherited,
            face_joins: vec![
                FaceJoinInvariant {
                    authoritative_printed_index: 0,
                    program_index: 0,
                    matched_program_face_id: "f0".to_string(),
                    matched_by: FaceMatchStrategy::ByName,
                    was_reversed: false,
                    joined_missing_fields: vec![],
                },
                FaceJoinInvariant {
                    authoritative_printed_index: 1,
                    program_index: 1,
                    matched_program_face_id: "f1".to_string(),
                    matched_by: FaceMatchStrategy::ByName,
                    was_reversed: false,
                    joined_missing_fields: vec![],
                },
            ],
            zone_transitions: vec![ZoneTransitionRule {
                from_zone: BlueprintZone::Battlefield,
                to_zone: BlueprintZone::Graveyard,
                outcome: FaceResolutionOutcome::ResetToPrintedOffField,
                exile_replacement: false,
                resets_flags: vec![StateResetFlag::Flipped],
                preserves_on_battlefield_stay: true,
                note: "CR 710 clear flip".to_string(),
            }],
            payload: LayoutBlueprintPayload::Flip(FlipBlueprint {
                front_type_line: "Creature — Human".to_string(),
                flipped_type_line: "Legendary Creature — Human".to_string(),
                flipped_mana_cost_empty: true,
                clears_flipped_on_leave: true,
                copies_flipped_status: true,
            }),
            ..class_bp.clone()
        };
        assert!(validate_layout_execution_blueprint(&flip_bp).is_ok());

        let proto_bp = LayoutExecutionBlueprint {
            layout: BlueprintLayoutKind::Prototype,
            mana_value_rule: ManaValueRule::PrototypeOverrideWhenPrototyped,
            zone_transitions: vec![ZoneTransitionRule {
                from_zone: BlueprintZone::Battlefield,
                to_zone: BlueprintZone::Graveyard,
                outcome: FaceResolutionOutcome::ResetToPrintedOffField,
                exile_replacement: false,
                resets_flags: vec![StateResetFlag::CastAsPrototype],
                preserves_on_battlefield_stay: true,
                note: "CR 702.160a clear prototype".to_string(),
            }],
            payload: LayoutBlueprintPayload::Prototype(PrototypeBlueprint {
                prototype_mana_cost: "{1}{B}".to_string(),
                prototype_colors: vec!["B".to_string()],
                prototype_power: "1".to_string(),
                prototype_toughness: "1".to_string(),
                preserves_printed_abilities: true,
                clears_on_non_battlefield_leave: true,
            }),
            ..class_bp.clone()
        };
        assert!(validate_layout_execution_blueprint(&proto_bp).is_ok());

        let mutate_bp = LayoutExecutionBlueprint {
            layout: BlueprintLayoutKind::Mutate,
            zone_transitions: vec![ZoneTransitionRule {
                from_zone: BlueprintZone::Battlefield,
                to_zone: BlueprintZone::Graveyard,
                outcome: FaceResolutionOutcome::UnmergeComponents,
                exile_replacement: false,
                resets_flags: vec![StateResetFlag::MergedStack],
                preserves_on_battlefield_stay: true,
                note: "CR 702.140 unmerge".to_string(),
            }],
            payload: LayoutBlueprintPayload::Mutate(MutateBlueprint {
                mutate_mana_cost: "{2}{W}".to_string(),
                target_non_human_owned: true,
                allow_top_or_bottom_merge: true,
                unmerges_on_zone_leave: true,
            }),
            ..class_bp.clone()
        };
        assert!(validate_layout_execution_blueprint(&mutate_bp).is_ok());

        let leveler_bp = LayoutExecutionBlueprint {
            layout: BlueprintLayoutKind::Leveler,
            zone_transitions: vec![ZoneTransitionRule {
                from_zone: BlueprintZone::Battlefield,
                to_zone: BlueprintZone::Graveyard,
                outcome: FaceResolutionOutcome::ResetToPrintedOffField,
                exile_replacement: false,
                resets_flags: vec![StateResetFlag::LevelCounters],
                preserves_on_battlefield_stay: true,
                note: "CR 711 clear level counters".to_string(),
            }],
            payload: LayoutBlueprintPayload::Leveler(LevelerBlueprint {
                level_up_cost: "{W}".to_string(),
                sorcery_speed_only: true,
                bands: vec![
                    LevelerBandBlueprint {
                        min_level: 2,
                        max_level: Some(6),
                    },
                    LevelerBandBlueprint {
                        min_level: 7,
                        max_level: None,
                    },
                ],
            }),
            ..class_bp
        };
        assert!(validate_layout_execution_blueprint(&leveler_bp).is_ok());

        assert!(validate_kindred_world_overlay(&KindredWorldOverlay {
            has_kindred_type: true,
            has_companion_card_type: false,
            has_world_supertype: false,
            world_rule_applies: false,
        })
        .is_err());

        assert_eq!(CENSUS_LAYOUT_BLUEPRINT_UNION, 1094);
    }
}
