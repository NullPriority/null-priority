//! W8_HOOKLIST:
//! Additive Wave 8I zero-compile submodule for seven fail-closed effect
//! instruction families mined from `np_project_v6_wave7_final/results.jsonl`
//! and `corpus_enriched_jsonl`:
//!   - `manifest_dread` (15 findings / 14 CL / 13 `blocked_native`; 28 corpus occ)
//!   - `offer_graft_counter_movement` (13 findings / 13 CL / 12 `blocked_native`; 13 corpus occ)
//!   - `move_fixed_counter` (11 findings / 10 CL / 10 `blocked_native`; 12 corpus occ)
//!   - `investigate_sequential` (13 findings / 13 CL / 11 `blocked_native`; 15 corpus occ)
//!   - `hand_library_redraw` (11 findings / 9 CL / 9 `blocked_native`; 13 corpus occ)
//!   - `discard_draw_up_to` (12 findings / 12 CL / 10 `blocked_native`; 20 corpus occ)
//!   - `put_graveyard_targets_in_library` (10 findings / 10 CL / 10 `blocked_native`; 14 corpus occ)
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_inst_manifest_graft;
//!    ```
//!
//! 2. Hook site in `rust/rules-runtime/src/game/lowering/w9_combat_extra.rs`:
//!    - `lower_manifest` (`Some("dread")` branch, ~line 447):
//!      Delegate `op == "manifest_card"` with `mode == "dread"` to
//!      `super::w8_inst_manifest_graft::parse_manifest_dread(map, ctx.schema_version)`
//!      before returning the fail-closed `Operation::ManifestTop` error.
//!    - `lower_manifest_dread` (~line 482):
//!      Validate bare `op == "manifest_dread"` via
//!      `super::w8_inst_manifest_graft::parse_manifest_dread_bare(map, ctx.schema_version)`.
//!
//! 3. Hook sites in `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!    - `OPCODE_TABLE`:
//!      * `("offer_graft_counter_movement", super::w8_inst_manifest_graft::parse_offer_graft_counter_movement)`
//!      * `("move_fixed_counter", super::w8_inst_manifest_graft::parse_move_fixed_counter)`
//!      * `("investigate_sequential", super::w8_inst_manifest_graft::parse_investigate_sequential)`
//!      * `("hand_library_redraw", super::w8_inst_manifest_graft::parse_hand_library_redraw)`
//!      * `("discard_draw_up_to", super::w8_inst_manifest_graft::parse_discard_draw_up_to)`
//!      * `("put_graveyard_targets_in_library", super::w8_inst_manifest_graft::parse_put_graveyard_targets_in_library)`
//!
//! 4. Minimal artifact / runtime deltas required to exit fail-closed gating:
//!    - `manifest_dread`: `Operation::ManifestDread { player, result_counters, attachment_version }` (CR 701.58).
//!    - `offer_graft_counter_movement`: `Operation::OfferGraftCounterMovement` (CR 702.58).
//!    - `move_fixed_counter`: `Operation::MoveFixedCounter { form, from, to }` covering all 11 closed `(schema_version, form, from_ref, to_ref)` variants.
//!    - `investigate_sequential`: `Operation::InvestigateSequential { count }` (CR 701.35).
//!    - `hand_library_redraw`: `Operation::HandLibraryRedraw { player, scope, selection, placement, draw_offset }`.
//!    - `discard_draw_up_to`: `Operation::DiscardDrawUpTo { maximum, draw_offset, retain_discard_mana }`.
//!    - `put_graveyard_targets_in_library`: `Operation::PutGraveyardTargetsInLibrary { position, scope }`.
//!
//! Zero card-name dispatch, zero silent fallbacks, zero `todo!()`, zero edits to existing files.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::game::artifacts::ManaColor;

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_nonempty_str, exact_str,
    exact_str_list, exact_u16, exact_u32, has_exact_keys, mana_color_from_symbol,
    require_version_one,
};

// ============================================================================
// Exact key sets (mined from corpus_enriched_jsonl)
// ============================================================================

const MANIFEST_DREAD_BASE_KEYS: &[&str] = &["mode", "op", "player"];
const MANIFEST_DREAD_COUNTERS_KEYS: &[&str] =
    &["manifest_result_counters", "mode", "op", "player"];
const MANIFEST_DREAD_ATTACHMENT_KEYS: &[&str] =
    &["manifest_attachment_version", "mode", "op", "player"];
const MANIFEST_PLAYER_INFO_KEYS: &[&str] = &["index", "kind", "schema_version"];
const MANIFEST_COUNTERS_KEYS: &[&str] = &["count", "schema_version"];
const MANIFEST_BARE_KEYS: &[&str] = &["op"];

const GRAFT_KEYS: &[&str] = &[
    "from_identity",
    "from_ref",
    "op",
    "player",
    "to_identity",
    "to_ref",
];

const MOVE_FIXED_COUNTER_KEYS: &[&str] = &[
    "form",
    "from_ref",
    "op",
    "player",
    "schema_version",
    "to_ref",
];

const INVESTIGATE_SEQ_KEYS: &[&str] = &["controller", "count", "op", "schema_version"];
const SCALAR_EFFECT_AMOUNT_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];
const CAST_X_AMOUNT_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];
const OPPONENTS_LARGER_HANDS_KEYS: &[&str] = &["kind", "schema_version"];
const PUBLIC_QUERY_AMOUNT_KEYS: &[&str] = &["binding_id", "coefficient", "kind", "quantity", "schema_version"];
const PUBLIC_QUERY_INNER_KEYS: &[&str] = &[
    "counter_name",
    "exclude_attached_object",
    "exclude_source",
    "mana_colors",
    "multiplier",
    "offset",
    "query",
    "reduction",
    "schema_version",
    "scope",
];

const HAND_LIBRARY_REDRAW_KEYS: &[&str] = &["actor", "op", "player", "redraw"];
const REDRAW_INNER_KEYS: &[&str] = &[
    "draw_offset",
    "placement",
    "schema_version",
    "scope",
    "selection",
];

const DISCARD_DRAW_V2_KEYS: &[&str] = &["maximum", "op", "schema_version"];
const DISCARD_DRAW_V3_KEYS: &[&str] = &["draw_offset", "maximum", "op", "schema_version"];
const DISCARD_DRAW_V3_MANA_KEYS: &[&str] = &[
    "draw_offset",
    "maximum",
    "op",
    "retain_discard_mana",
    "schema_version",
];

const PUT_GY_TARGETS_KEYS: &[&str] = &["cards", "op", "position", "scope"];

// ============================================================================
// Strict serde specs (`#[serde(deny_unknown_fields)]`)
// ============================================================================

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum ManifestDreadPlayer {
    Controller,
    TargetController { index: u32 },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum ManifestDreadRider {
    None,
    ResultCounters { count: u32 },
    Attachment { version: u16 },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManifestDreadSpec {
    pub player: ManifestDreadPlayer,
    pub rider: ManifestDreadRider,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferGraftCounterMovementSpec {
    pub player: String,
    pub from_ref: String,
    pub from_identity: String,
    pub to_ref: String,
    pub to_identity: String,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum CounterRef {
    Source,
    Target0,
    Target1,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum MoveFixedCounterForm {
    ControlledTargetToSource,
    OptionalTargetToSource,
    TwoDistinctTargets,
    ChosenPermanentTargets,
    OptionalChosenControlledCreatures,
    ChosenControlledPermanentQuantities,
    ChosenOpponentCreatureToControlled,
    OptionalAllSourceToCreature,
    SourceGivesCountersThenDraw,
    SourceReceivesMissingCounterKinds,
    SourceOneToCreature,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveFixedCounterSpec {
    pub schema_version: u16,
    pub form: MoveFixedCounterForm,
    pub from: CounterRef,
    pub to: CounterRef,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum InvestigateCount {
    Fixed(u32),
    CommittedEventAmount { coefficient: i32 },
    CastX { coefficient: i32 },
    OpponentsWithLargerHands,
    ControllerOpponentCount {
        binding_id: String,
        coefficient: i32,
        exclude_attached_object: bool,
        exclude_source: bool,
        multiplier: i32,
        offset: i32,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct InvestigateSequentialSpec {
    pub schema_version: u16,
    pub count: InvestigateCount,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum RedrawScope {
    Controller,
    AllPlayers,
    EventPlayer,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum RedrawSelection {
    All,
    Any,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum RedrawPlacement {
    Shuffle,
    Bottom,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HandLibraryRedrawSpec {
    pub scope: RedrawScope,
    pub selection: RedrawSelection,
    pub placement: RedrawPlacement,
    pub draw_offset: u32,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum DiscardDrawMaximum {
    Fixed(u32),
    HandSize,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardDrawUpToSpec {
    pub schema_version: u16,
    pub maximum: DiscardDrawMaximum,
    pub draw_offset: u32,
    pub retain_discard_mana: Option<ManaColor>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum LibraryPosition {
    Top,
    Bottom,
    Shuffle,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum GraveyardScope {
    Own,
    Opponent,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutGraveyardTargetsInLibrarySpec {
    pub position: LibraryPosition,
    pub scope: GraveyardScope,
}

// ============================================================================
// Internal helpers
// ============================================================================

fn require_schema_v6(schema_version: u16, op: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{op} requires schema_version >= 6 (got {schema_version})"
        )));
    }
    Ok(())
}

fn require_op(map: &Map<String, Value>, expected: &str) -> LoweringResult<()> {
    let op = map
        .get("op")
        .ok_or_else(|| LoweringError::native(format!("{expected}: missing required key \"op\"")))?;
    let actual = exact_str(op, &format!("{expected}.op"))?;
    if actual != expected {
        return Err(LoweringError::native(format!(
            "{expected}: expected op {expected:?}, got {actual:?}"
        )));
    }
    Ok(())
}

fn parse_counter_ref(raw: &str, label: &str) -> LoweringResult<CounterRef> {
    match raw {
        "$source" => Ok(CounterRef::Source),
        "$target.0" => Ok(CounterRef::Target0),
        "$target.1" => Ok(CounterRef::Target1),
        other => Err(LoweringError::native(format!(
            "{label}: unsupported counter ref {other:?}"
        ))),
    }
}

fn expect_null(value: &Value, label: &str) -> LoweringResult<()> {
    if value.is_null() {
        Ok(())
    } else {
        Err(LoweringError::native(format!("{label}: must be null")))
    }
}

// ============================================================================
// Public parsers
// ============================================================================

/// Validate `op: "manifest_card"` with `mode: "dread"` (CR 701.58).
pub fn parse_manifest_dread(
    value: &Value,
    schema_version: u16,
) -> LoweringResult<ManifestDreadSpec> {
    require_schema_v6(schema_version, "manifest_dread")?;
    let raw_map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("manifest_dread must be a JSON object"))?;
    let (keys, rider_kind) = if raw_map.contains_key("manifest_result_counters") {
        (MANIFEST_DREAD_COUNTERS_KEYS, 1u8)
    } else if raw_map.contains_key("manifest_attachment_version") {
        (MANIFEST_DREAD_ATTACHMENT_KEYS, 2u8)
    } else {
        (MANIFEST_DREAD_BASE_KEYS, 0u8)
    };
    let map = has_exact_keys(value, keys, "manifest_dread")?;
    require_op(map, "manifest_card")?;
    if exact_str(&map["mode"], "manifest_dread.mode")? != "dread" {
        return Err(LoweringError::native(
            "manifest_dread requires mode == \"dread\"",
        ));
    }

    let player = match &map["player"] {
        Value::String(s) if s == "$controller" => ManifestDreadPlayer::Controller,
        Value::Object(_) => {
            let pmap = has_exact_keys(
                &map["player"],
                MANIFEST_PLAYER_INFO_KEYS,
                "manifest_dread.player",
            )?;
            require_version_one(&pmap["schema_version"], "manifest_dread.player.schema_version")?;
            if exact_str(&pmap["kind"], "manifest_dread.player.kind")?
                != "target_controller_information"
            {
                return Err(LoweringError::native(
                    "manifest_dread.player.kind must be \"target_controller_information\"",
                ));
            }
            let index = exact_u32(&pmap["index"], "manifest_dread.player.index")?;
            if index != 0 {
                return Err(LoweringError::native(format!(
                    "manifest_dread.player.index must be 0, got {index}"
                )));
            }
            ManifestDreadPlayer::TargetController { index }
        }
        _ => {
            return Err(LoweringError::native(
                "manifest_dread.player must be \"$controller\" or target_controller_information",
            ));
        }
    };

    let rider = match rider_kind {
        0 => ManifestDreadRider::None,
        1 => {
            let cmap = has_exact_keys(
                &map["manifest_result_counters"],
                MANIFEST_COUNTERS_KEYS,
                "manifest_dread.manifest_result_counters",
            )?;
            require_version_one(
                &cmap["schema_version"],
                "manifest_dread.manifest_result_counters.schema_version",
            )?;
            let count = exact_u32(
                &cmap["count"],
                "manifest_dread.manifest_result_counters.count",
            )?;
            if count == 0 {
                return Err(LoweringError::native(
                    "manifest_dread.manifest_result_counters.count must be >= 1",
                ));
            }
            ManifestDreadRider::ResultCounters { count }
        }
        2 => {
            let version = exact_u16(
                &map["manifest_attachment_version"],
                "manifest_dread.manifest_attachment_version",
            )?;
            if version != 1 {
                return Err(LoweringError::native(format!(
                    "manifest_dread.manifest_attachment_version must be 1, got {version}"
                )));
            }
            ManifestDreadRider::Attachment { version }
        }
        _ => unreachable!(),
    };

    Ok(ManifestDreadSpec { player, rider })
}

/// Validate bare `op: "manifest_dread"` placeholder (exact key `["op"]`).
pub fn parse_manifest_dread_bare(value: &Value, schema_version: u16) -> LoweringResult<()> {
    require_schema_v6(schema_version, "manifest_dread")?;
    let map = has_exact_keys(value, MANIFEST_BARE_KEYS, "manifest_dread")?;
    require_op(map, "manifest_dread")
}

/// Validate `op: "offer_graft_counter_movement"` (CR 702.58).
pub fn parse_offer_graft_counter_movement(
    value: &Value,
    schema_version: u16,
) -> LoweringResult<OfferGraftCounterMovementSpec> {
    require_schema_v6(schema_version, "offer_graft_counter_movement")?;
    let map = has_exact_keys(value, GRAFT_KEYS, "offer_graft_counter_movement")?;
    require_op(map, "offer_graft_counter_movement")?;

    let player = exact_str(&map["player"], "offer_graft_counter_movement.player")?;
    let from_ref = exact_str(&map["from_ref"], "offer_graft_counter_movement.from_ref")?;
    let from_identity = exact_str(
        &map["from_identity"],
        "offer_graft_counter_movement.from_identity",
    )?;
    let to_ref = exact_str(&map["to_ref"], "offer_graft_counter_movement.to_ref")?;
    let to_identity = exact_str(
        &map["to_identity"],
        "offer_graft_counter_movement.to_identity",
    )?;

    if player != "$controller"
        || from_ref != "$source"
        || from_identity != "$context.source_logical_object_id"
        || to_ref != "$context.card"
        || to_identity != "$context.graft_recipient_identity"
    {
        return Err(LoweringError::native(
            "offer_graft_counter_movement violates closed graft binding contract",
        ));
    }

    Ok(OfferGraftCounterMovementSpec {
        player: player.to_owned(),
        from_ref: from_ref.to_owned(),
        from_identity: from_identity.to_owned(),
        to_ref: to_ref.to_owned(),
        to_identity: to_identity.to_owned(),
    })
}

/// Validate `op: "move_fixed_counter"` across all 11 closed
/// `(schema_version, form, from_ref, to_ref)` variants.
pub fn parse_move_fixed_counter(
    value: &Value,
    schema_version: u16,
) -> LoweringResult<MoveFixedCounterSpec> {
    require_schema_v6(schema_version, "move_fixed_counter")?;
    let map = has_exact_keys(value, MOVE_FIXED_COUNTER_KEYS, "move_fixed_counter")?;
    require_op(map, "move_fixed_counter")?;

    if exact_str(&map["player"], "move_fixed_counter.player")? != "$controller" {
        return Err(LoweringError::native(
            "move_fixed_counter.player must be \"$controller\"",
        ));
    }
    let ver = exact_u16(&map["schema_version"], "move_fixed_counter.schema_version")?;
    let form_raw = exact_str(&map["form"], "move_fixed_counter.form")?;
    let from = parse_counter_ref(
        exact_str(&map["from_ref"], "move_fixed_counter.from_ref")?,
        "move_fixed_counter.from_ref",
    )?;
    let to = parse_counter_ref(
        exact_str(&map["to_ref"], "move_fixed_counter.to_ref")?,
        "move_fixed_counter.to_ref",
    )?;

    let form = match (ver, form_raw, from, to) {
        (1, "controlled_target_to_source", CounterRef::Target0, CounterRef::Source) => {
            MoveFixedCounterForm::ControlledTargetToSource
        }
        (1, "optional_target_to_source", CounterRef::Target0, CounterRef::Source) => {
            MoveFixedCounterForm::OptionalTargetToSource
        }
        (1, "two_distinct_targets", CounterRef::Target0, CounterRef::Target1) => {
            MoveFixedCounterForm::TwoDistinctTargets
        }
        (2, "chosen_permanent_targets", CounterRef::Target0, CounterRef::Target1) => {
            MoveFixedCounterForm::ChosenPermanentTargets
        }
        (3, "optional_chosen_controlled_creatures", CounterRef::Target0, CounterRef::Target1) => {
            MoveFixedCounterForm::OptionalChosenControlledCreatures
        }
        (4, "chosen_controlled_permanent_quantities", CounterRef::Target0, CounterRef::Target1) => {
            MoveFixedCounterForm::ChosenControlledPermanentQuantities
        }
        (5, "chosen_opponent_creature_to_controlled", CounterRef::Target0, CounterRef::Target1) => {
            MoveFixedCounterForm::ChosenOpponentCreatureToControlled
        }
        (6, "optional_all_source_to_creature", CounterRef::Source, CounterRef::Target0) => {
            MoveFixedCounterForm::OptionalAllSourceToCreature
        }
        (6, "source_gives_counters_then_draw", CounterRef::Source, CounterRef::Target0) => {
            MoveFixedCounterForm::SourceGivesCountersThenDraw
        }
        (6, "source_receives_missing_counter_kinds", CounterRef::Target0, CounterRef::Source) => {
            MoveFixedCounterForm::SourceReceivesMissingCounterKinds
        }
        (7, "source_one_to_creature", CounterRef::Source, CounterRef::Target0) => {
            MoveFixedCounterForm::SourceOneToCreature
        }
        _ => {
            return Err(LoweringError::native(format!(
                "move_fixed_counter: unsupported (schema_version={ver}, form={form_raw:?}, from={from:?}, to={to:?})"
            )));
        }
    };

    Ok(MoveFixedCounterSpec {
        schema_version: ver,
        form,
        from,
        to,
    })
}

/// Validate `op: "investigate_sequential"` (CR 701.35).
pub fn parse_investigate_sequential(
    value: &Value,
    schema_version: u16,
) -> LoweringResult<InvestigateSequentialSpec> {
    require_schema_v6(schema_version, "investigate_sequential")?;
    let map = has_exact_keys(value, INVESTIGATE_SEQ_KEYS, "investigate_sequential")?;
    require_op(map, "investigate_sequential")?;
    require_version_one(
        &map["schema_version"],
        "investigate_sequential.schema_version",
    )?;
    if exact_str(&map["controller"], "investigate_sequential.controller")? != "$controller" {
        return Err(LoweringError::native(
            "investigate_sequential.controller must be \"$controller\"",
        ));
    }

    let count = match &map["count"] {
        Value::Number(_) => {
            let n = exact_u32(&map["count"], "investigate_sequential.count")?;
            if n == 0 {
                return Err(LoweringError::native(
                    "investigate_sequential.count must be >= 1",
                ));
            }
            InvestigateCount::Fixed(n)
        }
        Value::Object(obj) => {
            let kind = obj
                .get("kind")
                .ok_or_else(|| {
                    LoweringError::native("investigate_sequential.count missing \"kind\"")
                })?;
            match exact_str(kind, "investigate_sequential.count.kind")? {
                "scalar_effect_amount" => {
                    let cmap = has_exact_keys(
                        &map["count"],
                        SCALAR_EFFECT_AMOUNT_KEYS,
                        "investigate_sequential.count",
                    )?;
                    require_version_one(
                        &cmap["schema_version"],
                        "investigate_sequential.count.schema_version",
                    )?;
                    expect_null(&cmap["binding_id"], "investigate_sequential.count.binding_id")?;
                    expect_null(
                        &cmap["characteristic"],
                        "investigate_sequential.count.characteristic",
                    )?;
                    expect_null(
                        &cmap["history_fact"],
                        "investigate_sequential.count.history_fact",
                    )?;
                    if exact_str(&cmap["origin"], "investigate_sequential.count.origin")?
                        != "committed_event_amount"
                    {
                        return Err(LoweringError::native(
                            "investigate_sequential.count.origin must be \"committed_event_amount\"",
                        ));
                    }
                    let coefficient =
                        exact_i32(&cmap["coefficient"], "investigate_sequential.count.coefficient")?;
                    InvestigateCount::CommittedEventAmount { coefficient }
                }
                "cast_x_effect_amount" => {
                    let cmap = has_exact_keys(
                        &map["count"],
                        CAST_X_AMOUNT_KEYS,
                        "investigate_sequential.count",
                    )?;
                    require_version_one(
                        &cmap["schema_version"],
                        "investigate_sequential.count.schema_version",
                    )?;
                    let coefficient =
                        exact_i32(&cmap["coefficient"], "investigate_sequential.count.coefficient")?;
                    InvestigateCount::CastX { coefficient }
                }
                "opponents_with_larger_hands" => {
                    let cmap = has_exact_keys(
                        &map["count"],
                        OPPONENTS_LARGER_HANDS_KEYS,
                        "investigate_sequential.count",
                    )?;
                    require_version_one(
                        &cmap["schema_version"],
                        "investigate_sequential.count.schema_version",
                    )?;
                    InvestigateCount::OpponentsWithLargerHands
                }
                "public_query_effect_amount" => {
                    let cmap = has_exact_keys(
                        &map["count"],
                        PUBLIC_QUERY_AMOUNT_KEYS,
                        "investigate_sequential.count",
                    )?;
                    if exact_u16(
                        &cmap["schema_version"],
                        "investigate_sequential.count.schema_version",
                    )? != 2
                    {
                        return Err(LoweringError::native(
                            "investigate_sequential.count.schema_version must be 2",
                        ));
                    }
                    let binding_id = exact_nonempty_str(
                        &cmap["binding_id"],
                        "investigate_sequential.count.binding_id",
                    )?
                    .to_owned();
                    let coefficient =
                        exact_i32(&cmap["coefficient"], "investigate_sequential.count.coefficient")?;
                    let qmap = has_exact_keys(
                        &cmap["quantity"],
                        PUBLIC_QUERY_INNER_KEYS,
                        "investigate_sequential.count.quantity",
                    )?;
                    if exact_u16(
                        &qmap["schema_version"],
                        "investigate_sequential.count.quantity.schema_version",
                    )? != 2
                    {
                        return Err(LoweringError::native(
                            "investigate_sequential.count.quantity.schema_version must be 2",
                        ));
                    }
                    expect_null(
                        &qmap["counter_name"],
                        "investigate_sequential.count.quantity.counter_name",
                    )?;
                    expect_null(
                        &qmap["query"],
                        "investigate_sequential.count.quantity.query",
                    )?;
                    let mana_colors = exact_str_list(
                        &qmap["mana_colors"],
                        "investigate_sequential.count.quantity.mana_colors",
                    )?;
                    if !mana_colors.is_empty() {
                        return Err(LoweringError::native(
                            "investigate_sequential.count.quantity.mana_colors must be empty",
                        ));
                    }
                    if exact_str(
                        &qmap["reduction"],
                        "investigate_sequential.count.quantity.reduction",
                    )? != "object_count"
                        || exact_str(
                            &qmap["scope"],
                            "investigate_sequential.count.quantity.scope",
                        )? != "controller_opponent_count"
                    {
                        return Err(LoweringError::native(
                            "investigate_sequential.count.quantity must use object_count / controller_opponent_count",
                        ));
                    }
                    InvestigateCount::ControllerOpponentCount {
                        binding_id,
                        coefficient,
                        exclude_attached_object: exact_bool(
                            &qmap["exclude_attached_object"],
                            "investigate_sequential.count.quantity.exclude_attached_object",
                        )?,
                        exclude_source: exact_bool(
                            &qmap["exclude_source"],
                            "investigate_sequential.count.quantity.exclude_source",
                        )?,
                        multiplier: exact_i32(
                            &qmap["multiplier"],
                            "investigate_sequential.count.quantity.multiplier",
                        )?,
                        offset: exact_i32(
                            &qmap["offset"],
                            "investigate_sequential.count.quantity.offset",
                        )?,
                    }
                }
                other => {
                    return Err(LoweringError::native(format!(
                        "investigate_sequential.count: unsupported kind {other:?}"
                    )));
                }
            }
        }
        _ => {
            return Err(LoweringError::native(
                "investigate_sequential.count must be a positive integer or amount object",
            ));
        }
    };

    Ok(InvestigateSequentialSpec {
        schema_version: 1,
        count,
    })
}

/// Validate `op: "hand_library_redraw"`.
pub fn parse_hand_library_redraw(
    value: &Value,
    schema_version: u16,
) -> LoweringResult<HandLibraryRedrawSpec> {
    require_schema_v6(schema_version, "hand_library_redraw")?;
    let map = has_exact_keys(value, HAND_LIBRARY_REDRAW_KEYS, "hand_library_redraw")?;
    require_op(map, "hand_library_redraw")?;
    if exact_str(&map["actor"], "hand_library_redraw.actor")? != "$controller" {
        return Err(LoweringError::native(
            "hand_library_redraw.actor must be \"$controller\"",
        ));
    }
    let player = exact_str(&map["player"], "hand_library_redraw.player")?;
    let rmap = has_exact_keys(&map["redraw"], REDRAW_INNER_KEYS, "hand_library_redraw.redraw")?;
    require_version_one(
        &rmap["schema_version"],
        "hand_library_redraw.redraw.schema_version",
    )?;
    let scope_raw = exact_str(&rmap["scope"], "hand_library_redraw.redraw.scope")?;
    let sel_raw = exact_str(&rmap["selection"], "hand_library_redraw.redraw.selection")?;
    let place_raw = exact_str(&rmap["placement"], "hand_library_redraw.redraw.placement")?;
    let draw_offset = exact_u32(
        &rmap["draw_offset"],
        "hand_library_redraw.redraw.draw_offset",
    )?;

    let (scope, selection, placement) = match (player, scope_raw, sel_raw, place_raw) {
        ("$controller", "controller", "all", "shuffle") => (
            RedrawScope::Controller,
            RedrawSelection::All,
            RedrawPlacement::Shuffle,
        ),
        ("$controller", "controller", "all", "bottom") => (
            RedrawScope::Controller,
            RedrawSelection::All,
            RedrawPlacement::Bottom,
        ),
        ("$controller", "controller", "any", "shuffle") => (
            RedrawScope::Controller,
            RedrawSelection::Any,
            RedrawPlacement::Shuffle,
        ),
        ("$controller", "controller", "any", "bottom") => (
            RedrawScope::Controller,
            RedrawSelection::Any,
            RedrawPlacement::Bottom,
        ),
        ("$controller", "all_players", "all", "shuffle") => (
            RedrawScope::AllPlayers,
            RedrawSelection::All,
            RedrawPlacement::Shuffle,
        ),
        ("$context.player", "event_player", "all", "bottom") => (
            RedrawScope::EventPlayer,
            RedrawSelection::All,
            RedrawPlacement::Bottom,
        ),
        _ => {
            return Err(LoweringError::native(format!(
                "hand_library_redraw: invalid (player={player:?}, scope={scope_raw:?}, selection={sel_raw:?}, placement={place_raw:?})"
            )));
        }
    };

    Ok(HandLibraryRedrawSpec {
        scope,
        selection,
        placement,
        draw_offset,
    })
}

/// Validate `op: "discard_draw_up_to"`.
pub fn parse_discard_draw_up_to(
    value: &Value,
    schema_version: u16,
) -> LoweringResult<DiscardDrawUpToSpec> {
    require_schema_v6(schema_version, "discard_draw_up_to")?;
    let raw_map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("discard_draw_up_to must be a JSON object"))?;
    let op_ver = raw_map
        .get("schema_version")
        .ok_or_else(|| LoweringError::native("discard_draw_up_to missing \"schema_version\""))?;
    let ver = exact_u16(op_ver, "discard_draw_up_to.schema_version")?;

    match ver {
        2 => {
            let map = has_exact_keys(value, DISCARD_DRAW_V2_KEYS, "discard_draw_up_to")?;
            require_op(map, "discard_draw_up_to")?;
            let max = exact_u32(&map["maximum"], "discard_draw_up_to.maximum")?;
            if max == 0 {
                return Err(LoweringError::native(
                    "discard_draw_up_to.maximum must be >= 1",
                ));
            }
            Ok(DiscardDrawUpToSpec {
                schema_version: 2,
                maximum: DiscardDrawMaximum::Fixed(max),
                draw_offset: 0,
                retain_discard_mana: None,
            })
        }
        3 => {
            let keys = if raw_map.contains_key("retain_discard_mana") {
                DISCARD_DRAW_V3_MANA_KEYS
            } else {
                DISCARD_DRAW_V3_KEYS
            };
            let map = has_exact_keys(value, keys, "discard_draw_up_to")?;
            require_op(map, "discard_draw_up_to")?;
            if exact_str(&map["maximum"], "discard_draw_up_to.maximum")? != "hand_size" {
                return Err(LoweringError::native(
                    "discard_draw_up_to v3 maximum must be \"hand_size\"",
                ));
            }
            let draw_offset = exact_u32(&map["draw_offset"], "discard_draw_up_to.draw_offset")?;
            let retain_discard_mana = match map.get("retain_discard_mana") {
                None => None,
                Some(raw) => {
                    let sym = exact_str(raw, "discard_draw_up_to.retain_discard_mana")?;
                    let color = mana_color_from_symbol(sym).ok_or_else(|| {
                        LoweringError::native(format!(
                            "discard_draw_up_to.retain_discard_mana: unsupported color {sym:?}"
                        ))
                    })?;
                    if color == ManaColor::Colorless {
                        return Err(LoweringError::native(
                            "discard_draw_up_to.retain_discard_mana cannot be colorless",
                        ));
                    }
                    Some(color)
                }
            };
            Ok(DiscardDrawUpToSpec {
                schema_version: 3,
                maximum: DiscardDrawMaximum::HandSize,
                draw_offset,
                retain_discard_mana,
            })
        }
        other => Err(LoweringError::native(format!(
            "discard_draw_up_to: unsupported schema_version {other}"
        ))),
    }
}

/// Validate `op: "put_graveyard_targets_in_library"`.
pub fn parse_put_graveyard_targets_in_library(
    value: &Value,
    schema_version: u16,
) -> LoweringResult<PutGraveyardTargetsInLibrarySpec> {
    require_schema_v6(schema_version, "put_graveyard_targets_in_library")?;
    let map = has_exact_keys(
        value,
        PUT_GY_TARGETS_KEYS,
        "put_graveyard_targets_in_library",
    )?;
    require_op(map, "put_graveyard_targets_in_library")?;
    if exact_str(&map["cards"], "put_graveyard_targets_in_library.cards")? != "$targets" {
        return Err(LoweringError::native(
            "put_graveyard_targets_in_library.cards must be \"$targets\"",
        ));
    }
    let position = match exact_str(&map["position"], "put_graveyard_targets_in_library.position")? {
        "top" => LibraryPosition::Top,
        "bottom" => LibraryPosition::Bottom,
        "shuffle" => LibraryPosition::Shuffle,
        other => {
            return Err(LoweringError::native(format!(
                "put_graveyard_targets_in_library.position: unsupported value {other:?}"
            )));
        }
    };
    let scope = match exact_str(&map["scope"], "put_graveyard_targets_in_library.scope")? {
        "own" => GraveyardScope::Own,
        "opponent" => GraveyardScope::Opponent,
        other => {
            return Err(LoweringError::native(format!(
                "put_graveyard_targets_in_library.scope: unsupported value {other:?}"
            )));
        }
    };
    Ok(PutGraveyardTargetsInLibrarySpec { position, scope })
}

// ============================================================================
// Focused unit tests (5 tests)
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn schema_v6_gate_rejects_pre_v6_for_all_families() {
        assert!(
            parse_manifest_dread(
                &json!({"op": "manifest_card", "mode": "dread", "player": "$controller"}),
                5
            )
            .is_err()
        );
        assert!(parse_manifest_dread_bare(&json!({"op": "manifest_dread"}), 5).is_err());
        assert!(
            parse_offer_graft_counter_movement(
                &json!({
                    "op": "offer_graft_counter_movement",
                    "player": "$controller",
                    "from_ref": "$source",
                    "from_identity": "$context.source_logical_object_id",
                    "to_ref": "$context.card",
                    "to_identity": "$context.graft_recipient_identity"
                }),
                5
            )
            .is_err()
        );
        assert!(
            parse_move_fixed_counter(
                &json!({
                    "op": "move_fixed_counter",
                    "schema_version": 7,
                    "form": "source_one_to_creature",
                    "from_ref": "$source",
                    "to_ref": "$target.0",
                    "player": "$controller"
                }),
                5
            )
            .is_err()
        );
        assert!(
            parse_investigate_sequential(
                &json!({"op": "investigate_sequential", "schema_version": 1, "controller": "$controller", "count": 2}),
                5
            )
            .is_err()
        );
        assert!(
            parse_hand_library_redraw(
                &json!({
                    "op": "hand_library_redraw",
                    "actor": "$controller",
                    "player": "$controller",
                    "redraw": {"schema_version": 1, "scope": "controller", "selection": "all", "placement": "shuffle", "draw_offset": 0}
                }),
                5
            )
            .is_err()
        );
        assert!(
            parse_discard_draw_up_to(
                &json!({"op": "discard_draw_up_to", "schema_version": 2, "maximum": 2}),
                5
            )
            .is_err()
        );
        assert!(
            parse_put_graveyard_targets_in_library(
                &json!({"op": "put_graveyard_targets_in_library", "cards": "$targets", "position": "top", "scope": "own"}),
                5
            )
            .is_err()
        );
    }

    #[test]
    fn manifest_dread_validates_all_riders_and_rejects_extra_keys() {
        let base = parse_manifest_dread(
            &json!({"op": "manifest_card", "mode": "dread", "player": "$controller"}),
            6,
        )
        .unwrap();
        assert_eq!(base.player, ManifestDreadPlayer::Controller);
        assert_eq!(base.rider, ManifestDreadRider::None);

        let targeted = parse_manifest_dread(
            &json!({
                "op": "manifest_card",
                "mode": "dread",
                "player": {"index": 0, "kind": "target_controller_information", "schema_version": 1}
            }),
            6,
        )
        .unwrap();
        assert_eq!(
            targeted.player,
            ManifestDreadPlayer::TargetController { index: 0 }
        );

        let counters = parse_manifest_dread(
            &json!({
                "op": "manifest_card",
                "mode": "dread",
                "player": "$controller",
                "manifest_result_counters": {"count": 3, "schema_version": 1}
            }),
            6,
        )
        .unwrap();
        assert_eq!(
            counters.rider,
            ManifestDreadRider::ResultCounters { count: 3 }
        );

        let attach = parse_manifest_dread(
            &json!({
                "op": "manifest_card",
                "mode": "dread",
                "player": "$controller",
                "manifest_attachment_version": 1
            }),
            6,
        )
        .unwrap();
        assert_eq!(attach.rider, ManifestDreadRider::Attachment { version: 1 });

        assert!(
            parse_manifest_dread(
                &json!({"op": "manifest_card", "mode": "dread", "player": "$controller", "extra": true}),
                6
            )
            .is_err()
        );
    }

    #[test]
    fn graft_and_move_fixed_counter_enforce_closed_contracts() {
        let graft = parse_offer_graft_counter_movement(
            &json!({
                "op": "offer_graft_counter_movement",
                "player": "$controller",
                "from_ref": "$source",
                "from_identity": "$context.source_logical_object_id",
                "to_ref": "$context.card",
                "to_identity": "$context.graft_recipient_identity"
            }),
            6,
        )
        .unwrap();
        assert_eq!(graft.from_ref, "$source");

        let moved = parse_move_fixed_counter(
            &json!({
                "op": "move_fixed_counter",
                "schema_version": 6,
                "form": "source_receives_missing_counter_kinds",
                "from_ref": "$target.0",
                "to_ref": "$source",
                "player": "$controller"
            }),
            6,
        )
        .unwrap();
        assert_eq!(
            moved.form,
            MoveFixedCounterForm::SourceReceivesMissingCounterKinds
        );

        // Wrong schema_version / ref direction rejected.
        assert!(
            parse_move_fixed_counter(
                &json!({
                    "op": "move_fixed_counter",
                    "schema_version": 7,
                    "form": "source_one_to_creature",
                    "from_ref": "$target.0",
                    "to_ref": "$source",
                    "player": "$controller"
                }),
                6
            )
            .is_err()
        );
    }

    #[test]
    fn investigate_sequential_accepts_fixed_and_all_dynamic_amounts() {
        let fixed = parse_investigate_sequential(
            &json!({"op": "investigate_sequential", "schema_version": 1, "controller": "$controller", "count": 4}),
            6,
        )
        .unwrap();
        assert_eq!(fixed.count, InvestigateCount::Fixed(4));

        let cast_x = parse_investigate_sequential(
            &json!({
                "op": "investigate_sequential",
                "schema_version": 1,
                "controller": "$controller",
                "count": {"kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1}
            }),
            6,
        )
        .unwrap();
        assert_eq!(cast_x.count, InvestigateCount::CastX { coefficient: 1 });

        let pq = parse_investigate_sequential(
            &json!({
                "op": "investigate_sequential",
                "schema_version": 1,
                "controller": "$controller",
                "count": {
                    "binding_id": "front:front:n2:x:c6cda680468a3a5a3d9efdcd",
                    "coefficient": 1,
                    "kind": "public_query_effect_amount",
                    "quantity": {
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "mana_colors": [],
                        "multiplier": 1,
                        "offset": 0,
                        "query": null,
                        "reduction": "object_count",
                        "schema_version": 2,
                        "scope": "controller_opponent_count"
                    },
                    "schema_version": 2
                }
            }),
            6,
        )
        .unwrap();
        assert!(matches!(
            pq.count,
            InvestigateCount::ControllerOpponentCount { .. }
        ));

        assert!(
            parse_investigate_sequential(
                &json!({"op": "investigate_sequential", "schema_version": 1, "controller": "$controller", "count": 0}),
                6
            )
            .is_err()
        );
    }

    #[test]
    fn redraw_discard_draw_and_gy_to_library_enforce_exact_schemas() {
        let redraw = parse_hand_library_redraw(
            &json!({
                "op": "hand_library_redraw",
                "actor": "$controller",
                "player": "$context.player",
                "redraw": {"schema_version": 1, "scope": "event_player", "selection": "all", "placement": "bottom", "draw_offset": 0}
            }),
            6,
        )
        .unwrap();
        assert_eq!(redraw.scope, RedrawScope::EventPlayer);
        assert!(
            parse_hand_library_redraw(
                &json!({
                    "op": "hand_library_redraw",
                    "actor": "$controller",
                    "player": "$controller",
                    "redraw": {"schema_version": 1, "scope": "all_players", "selection": "any", "placement": "shuffle", "draw_offset": 0}
                }),
                6
            )
            .is_err()
        );

        let ddup_v3 = parse_discard_draw_up_to(
            &json!({
                "op": "discard_draw_up_to",
                "schema_version": 3,
                "maximum": "hand_size",
                "draw_offset": 0,
                "retain_discard_mana": "R"
            }),
            6,
        )
        .unwrap();
        assert_eq!(ddup_v3.retain_discard_mana, Some(ManaColor::Red));
        assert!(
            parse_discard_draw_up_to(
                &json!({
                    "op": "discard_draw_up_to",
                    "schema_version": 3,
                    "maximum": "hand_size",
                    "draw_offset": 0,
                    "retain_discard_mana": "C"
                }),
                6
            )
            .is_err()
        );

        let gy = parse_put_graveyard_targets_in_library(
            &json!({
                "op": "put_graveyard_targets_in_library",
                "cards": "$targets",
                "position": "shuffle",
                "scope": "own"
            }),
            6,
        )
        .unwrap();
        assert_eq!(gy.position, LibraryPosition::Shuffle);
        assert_eq!(gy.scope, GraveyardScope::Own);
    }
}
