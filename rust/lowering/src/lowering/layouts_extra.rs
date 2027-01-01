//! Pure closed lowering helpers for `split`, `prepare`, `class`, `prototype`, `mutate`, `case`,
//! and `flip`.
//!
//! This module lowers shapes that map losslessly onto existing V6 `_np_rules_native::game::artifacts::*`
//! types:
//! - `CastPermission::Aftermath` (`split` Aftermath right face)
//! - `EntryRule::EntersPrepared` (`prepare` `replacement.zone.prepared-entry.v1`)
//! - `Operation::PrepareSource` (`prepare` `op: "prepare_source"` via `lower_prepare_source_operation`)
//! - `ActivationSpec` with `requirements.class_level_equals = Some(level - 1)` and
//!   `Operation::GainClassLevel { level }` (`class` `ability.activated.class-level.v1` via
//!   `lower_class_level_activation`)
//! - `CastPermission::Prototype { mana, power, toughness, colors }` (`prototype`
//!   `ability.static.prototype.v1`)
//! - `CastPermission::Mutate { mana, extended_mana }` (`mutate` `ability.static.mutate.v1`)
//!
//! Every descriptor that requires a missing artifact variant (`CastPermission::Fuse`,
//! `ClassLevelScope`, `Operation::MutateMerge`, `Operation::SolveCase`, `Operation::FlipSource`,
//! Room doors/triggers, Case/Flip state) or executable instruction / runtime dispatch not yet
//! wired through `lower_extra_layout_ability` is strictly validated and **fails closed** with an
//! actionable native error naming the exact remaining artifact, dispatch, or runtime gap.
//!
//! ## Phase 6 Wave 6 Mega-3 Final Audit (`phase6_wave6_mega_3_final/full/results.jsonl` + `corpus_enriched_jsonl`)
//!
//! - `mutate`: 34 cards (1 lowered, 10 `blocked_upstream`, 23 `blocked_native` — 23/23 CL,
//!   0 `card_level_only`). **21/23** fail solely on `TriggerEvent::SelfMutated` (variant already
//!   exists in `artifacts::trigger`, lowered by `lower_mutate_trigger_event`, but
//!   `events/occurrences.rs` explicitly returns `false` until `Card.merged_cards` /
//!   `Operation::MutateMerge` exist); 1 fails on `unsupported native keyword qualifier \`mutate\``;
//!   1 fails on `unsupported scalar amount origin or authority`.
//! - `case`: 15 cards (0 lowered, 0 `blocked_upstream`, 15 `blocked_native` — **13 CL**,
//!   15/15 `card_level_only` at `mod.rs` `&& record.layout != "case"`).
//!   Card-level IR shows 2 cards with 3 abilities (`Case of the Shifting Visage`,
//!   `Case of the Crimson Pulse`) carrying card-specific `p2_b1_19_*` solve/solved ops, 3 cards
//!   with 1 ability, and 10 with 0 compiled abilities.
//! - `class`: 35 cards (0 lowered, 13 `blocked_upstream`, 22 `blocked_native` — 22/22 CL,
//!   0 `card_level_only`). 22/22 hit `class-level activation cannot carry target_schema or
//!   cost_schema` (44 findings) because `ability.costs` is populated while `runtime.cost_schema`
//!   is `null`; 8 findings hit `TriggerEvent::SelfClassLevelChanged` (`events/occurrences.rs` stub).
//! - `prototype`: 21 cards (11 lowered, 4 `blocked_upstream`, 6 `blocked_native` — 6 CL,
//!   1 `card_level_only`).
//! - `split`: 137 cards (37 lowered, 22 `blocked_upstream`, 78 `blocked_native` — 70 CL,
//!   **24 `card_level_only`**: 20 Room, 2 3-face non-CL, plus secondary-face oracle text).
//! - `prepare`: 73 cards (0 lowered, 9 `blocked_upstream`, 64 `blocked_native` — 60 CL,
//!   **40 `card_level_only`**: mostly `printed keywords {"prepared"...}` closure mismatches).
//! - `transform`: 394 cards (33 lowered, 186 `blocked_upstream`, 175 `blocked_native` — 175 CL,
//!   **39 `card_level_only`**).
//! - `adventure`: 167 cards (89 lowered, 13 `blocked_upstream`, 65 `blocked_native` — 54 CL,
//!   **28 `card_level_only`**).
//! - `modal_dfc`: 99 cards (42 lowered, 23 `blocked_upstream`, 34 `blocked_native` — 34 CL,
//!   **7 `card_level_only`**).
//! - `flip`: 26 cards (0 lowered, 13 `blocked_upstream`, 13 `blocked_native` — 8 CL,
//!   **8 `card_level_only`**: 5 `token` type, 5 `Operation::FlipSource` / `Card.flipped`,
//!   3 secondary-face oracle text).
//!
//! ## Exact Minimal Artifact Gaps (Fail-Closed Until Added)
//!
//! - **`split` — plain (CR 709):**
//!   - `CardDefinition.faces: Vec<CardFaceDefinition>` (mirrored primary face kept at top level)
//!   - `Card.cast_face: Option<String>` (stack-only; cleared on departure)
//!   - CR 709.3 off-stack characteristic rollup in `layers/facts.rs` (helper provided below)
//! - **`split` — Aftermath (CR 702.127):**
//!   - `CastPermission::Aftermath` and `GraveyardCastKind::Aftermath` already exist.
//!   - Needs `CardDefinition.faces` (to attach `Aftermath` to the second face) and wiring of
//!     `cast_paths.rs` (removing `RequiresExternalHook("aftermath_split_exile_return")`).
//! - **`split` — Fuse (CR 702.102):**
//!   - `CastPermission::Fuse { left_face, right_face, fused_ability_id }` (or equivalent)
//!   - Hand-only fused cast path in `actions/cast_paths.rs` + `Card.cast_face` / `fused: bool`
//! - **`split` — Room (CR 709.5):**
//!   - `Card.unlocked_doors: Option<SharedTypeDoors>`
//!   - `TriggerEvent::RoomDoorUnlocked { door: String }` and `TriggerEvent::RoomFullyUnlocked`
//!   - Sorcery-speed unlock special action + per-door ability gating in `layers/` & `events/`
//! - **`prepare` (CR 722/723):**
//!   - Wired: `CardLayout::Prepare`, `EntryRule::EntersPrepared`, `Operation::PrepareSource`,
//!     `mod.rs` header dispatch (`validate_prepare_faces` / `secondary_face`), and
//!     `instructions.rs::lower_instruction` dispatch to `lower_prepare_source_operation`.
//!   - Remaining gaps: `Card.prepared` (battlefield-only; cleared on leaving battlefield),
//!     runtime `EntersPrepared` / `PrepareSource` execution, prepared spell-copy cast path in
//!     `actions/cast_paths.rs`, and `"prepared"` printed keyword closure handling.
//! - **`class` (CR 716):**
//!   - Wired: `PermanentStatuses.class_level`, `PermanentStatusChange::SetClassLevel`,
//!     `Operation::GainClassLevel { level: u8 }`, `ActivationRequirements.class_level_equals`,
//!     `TriggerEvent::SelfClassLevelChanged { level: u8 }`, and `mod.rs` dispatch to
//!     `lower_class_level_activation` via `AbilityOutcome::executable`.
//!   - Remaining gaps: `ability.costs` vs `runtime.cost_schema` check in
//!     `validate_class_level_activation`, runtime `GainClassLevel`, `class_level_equals`
//!     enforcement in `actions/activation.rs`, `SelfClassLevelChanged` matching in
//!     `events/occurrences.rs`, `ClassLevelScope` ability gating in `layers/`/`actions/`/`events/`,
//!     and entry init `class_level = Some(1)`.
//! - **`prototype` (CR 702.160):**
//!   - Wired: `CastPermission::Prototype { mana, power, toughness, colors }` and `mod.rs`
//!     single-face layout admission for `"prototype"`.
//!   - Remaining gaps: `Card.prototyped` (stack + battlefield only), runtime alt-cast path
//!     (`actions/cast_paths.rs`), and Layer 1a override.
//! - **`mutate` (CR 702.140):**
//!   - Wired: `CastPermission::Mutate { mana, extended_mana }`, `TriggerEvent::SelfMutated`,
//!     `lower_mutate_trigger_event`, and `mod.rs` single-face layout admission for `"mutate"`.
//!   - Missing AST/state (see `MUTATE_MISSING_AST`): `Operation::MutateMerge`,
//!     `Card.merged_cards`, `Card.mutation_count`, runtime `SelfMutated` matching in
//!     `events/occurrences.rs`, runtime alt-cast path (`actions/cast_paths.rs`), departure unmerge,
//!     and Layer 1 merged characteristics.
//! - **`case` (CR 719):**
//!   - Missing AST/state (see `CASE_MISSING_AST`): `Card.case_solved: bool` (battlefield-only;
//!     cleared on leaving battlefield), `Operation::SolveCase` (for end-step "to solve" trigger
//!     resolution), `TriggerEvent::CaseSolved`, solved-gated continuous/activated ability scope in
//!     `layers/`, and replacing card-specific `p2_b1_19_*` ops/conditions with closed generic Case IR.
//! - **`flip` (CR 710):**
//!   - `CardDefinition.faces: Vec<CardFaceDefinition>` (normal top + flipped bottom face)
//!   - `Card.flipped: bool` (battlefield-only; cleared on leaving battlefield; copied per CR 707.2)
//!   - `Operation::FlipSource` + Layer 1a flipped-face characteristic swap in `layers/facts.rs`

pub(crate) mod preparation;
pub(crate) mod type_lines;
use super::context::{
    LoweringContext, LoweringError, LoweringResult, allow_keys, exact_bool, exact_i32,
    exact_nonempty_str, exact_str, exact_str_list, exact_u64, has_exact_keys,
    mana_color_from_symbol, require_keys, require_version_one,
};
use super::costs::{checked_mana_vector, parse_printed_mana_cost};
use super::input::{AbilityIR, CardProgram, CardRecord, FaceIR, parse_type_line};
use _np_rules_native::game::artifacts::cost::{ExtendedManaCost, SpecialManaSymbol};
use _np_rules_native::game::artifacts::{
    AbilityKind, ActivationAccess, ActivationCost, ActivationRequirements, ActivationResult,
    ActivationSpec, ActivationTiming, CardType, CastPermission, EntryRule, ManaColor, ManaCost,
    Operation, TriggerEvent,
};
use serde_json::{Map, Value};
use std::collections::BTreeSet;

/// Single-face layouts handled by this module (all require schema-v6).
pub const EXTRA_SINGLE_FACE_LAYOUTS: &[&str] = &["class", "prototype", "mutate", "case"];

/// Multi-face layouts handled by this module in addition to `"split"` (already in `MULTI_FACE_LAYOUTS`).
pub const EXTRA_MULTI_FACE_LAYOUTS: &[&str] = &["prepare", "flip"];

/// Canonical handler IDs recognized by this module.
pub const HANDLER_FIXED_CAST_LIFECYCLE: &str = "casting.lifecycle.fixed-public.v1";
pub const HANDLER_FUSE: &str = "ability.static.fuse.v1";
pub const HANDLER_PREPARED_ENTRY: &str = "replacement.zone.prepared-entry.v1";
pub const HANDLER_CLASS_LEVEL_ACTIVATION: &str = "ability.activated.class-level.v1";
const HANDLER_ACTIVATION_CATALOG: &str = "activation.catalog.pinned.v1";
pub const HANDLER_COMPONENT_SCOPE: &str = "ability.static.component-scope.v1";
pub const HANDLER_PROTOTYPE: &str = "ability.static.prototype.v1";
pub const HANDLER_MUTATE: &str = "ability.static.mutate.v1";

/// Canonical event names recognized by this module.
pub const EVENT_CAST_COST: &str = "cast.cost";
pub const EVENT_ZONE_CHANGE: &str = "zone.change";
pub const EVENT_CHARACTERISTICS_EVALUATE: &str = "characteristics.evaluate";
pub const EVENT_CLASS_LEVEL_CHANGED_SELF: &str = "permanent.class_level_changed.self";
pub const EVENT_ROOM_DOOR_UNLOCKED: &str = "room.door_unlocked";
pub const EVENT_ROOM_FULLY_UNLOCKED: &str = "room.fully_unlocked";
pub const EVENT_MUTATED_SELF: &str = "permanent.mutated.self";

/// Canonical capability IDs required by closed envelopes.
const CAP_FIXED_CAST_LIFECYCLE: &str = "casting.lifecycle.fixed_public";
const CAP_FIXED_ZONE_CAST_LIFECYCLE: &str = "casting.lifecycle.fixed_zone_cast";
const CAP_FUSE: &str = "casting.method.fuse";
const CAP_SHARED_TYPE_DOORS: &str = "permanent.shared_type_doors.lifecycle";
const CAP_ROOM_UNLOCK_EVENT: &str = "trigger.event.room_unlock";
const CAP_PREPARED_ENTRY: &str = "card.preparation.fixed_entry_spell";
const CAP_CLASS_LIFECYCLE: &str = "permanent.class.fixed_lifecycle";
const CAP_PROTOTYPE: &str = "casting.prototype.characteristics";
const CAP_MUTATE: &str = "casting.mutate.fixed_mana";

const FIELD_REQUIRES_COMPLETE_PROGRAM: &str = "requires_complete_card_program";
const OP_GAIN_CLASS_LEVEL: &str = "gain_class_level";
const OP_PREPARE_SOURCE: &str = "prepare_source";
const OP_MUTATE_MERGE: &str = "mutate_merge";
const SHARED_TYPE_FORM_NAME: &str = "shared_type_split_permanent";

/// Exact minimal missing AST/runtime gaps for `mutate` (CR 702.140; 21 solo `SelfMutated` blockers).
///
/// Existing AST already provides `CastPermission::Mutate { mana, extended_mana }` and
/// `TriggerEvent::SelfMutated` (lowered by `lower_mutate_trigger_event`).
pub const MUTATE_MISSING_AST: &[&str] = &[
    "Operation::MutateMerge",
    "Card.merged_cards",
    "Card.mutation_count",
    "events/occurrences.rs matching for TriggerEvent::SelfMutated",
    "actions/cast_paths.rs mutate merged-permanent cast path",
    "Layer 1 merged characteristics and departure unmerge",
];

/// Exact minimal missing AST/runtime gaps for `case` (CR 719; 15 total / 13 CL card-level blockers).
pub const CASE_MISSING_AST: &[&str] = &[
    "Card.case_solved: bool",
    "Operation::SolveCase",
    "TriggerEvent::CaseSolved",
    "solved-gated continuous/activated ability scope in layers/actions/events",
    "generic Case to-solve/solved IR (replacing card-specific p2_b1_19_* ops)",
];

/// Single-line summary of the exact missing AST/runtime gaps for `mutate` (CR 702.140).
pub fn mutate_missing_ast_summary() -> &'static str {
    "Operation::MutateMerge, Card.merged_cards, Card.mutation_count, events/occurrences.rs matching for TriggerEvent::SelfMutated, actions/cast_paths.rs mutate merged-permanent cast path, and Layer 1 merged characteristics/departure unmerge"
}

/// Single-line summary of the exact missing AST/runtime gaps for `case` (CR 719).
pub fn case_missing_ast_summary() -> &'static str {
    "Card.case_solved: bool, Operation::SolveCase, TriggerEvent::CaseSolved, solved-gated ability scope in layers/actions/events, and generic Case to-solve/solved IR"
}

/// True when `layout` is one of the seven layouts covered by this module.
pub fn is_extra_layout(layout: &str) -> bool {
    matches!(
        layout,
        "split" | "prepare" | "class" | "prototype" | "mutate" | "case" | "flip"
    )
}

/// True when `layout` is a single-face extra layout (`class`, `prototype`, `mutate`, `case`).
pub fn is_extra_single_face_layout(layout: &str) -> bool {
    EXTRA_SINGLE_FACE_LAYOUTS.contains(&layout)
}

/// Classification of the 4 Commander-legal `split` sub-families (CR 709).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SplitSubfamily {
    Plain,
    Aftermath,
    Fuse,
    Room,
}

/// Transient validated face characteristics (never serialized or stored as a mirror artifact).
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ValidatedFaceHeader<'a> {
    pub face: &'a FaceIR,
    pub card_types: Vec<CardType>,
    pub subtypes: Vec<String>,
    pub is_land: bool,
    pub is_spell_form: bool,
    pub is_creature: bool,
    pub mana_cost: Option<ManaCost>,
    pub extended_mana: Option<ExtendedManaCost>,
    pub complex_symbols: Vec<String>,
    pub colors: Vec<ManaColor>,
    pub power: Option<i32>,
    pub toughness: Option<i32>,
}

/// Transient validated two-face `split` header.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ValidatedSplitCard<'a> {
    pub subfamily: SplitSubfamily,
    pub left: ValidatedFaceHeader<'a>,
    pub right: ValidatedFaceHeader<'a>,
}

/// Transient validated two-face `prepare` header.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ValidatedPrepareCard<'a> {
    pub primary: ValidatedFaceHeader<'a>,
    pub spell_face: ValidatedFaceHeader<'a>,
}

/// Transient validated two-face `flip` header (CR 710).
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ValidatedFlipCard<'a> {
    pub unflipped: ValidatedFaceHeader<'a>,
    pub flipped: ValidatedFaceHeader<'a>,
}

/// Validated Prototype alternate characteristics mapped to `CastPermission::Prototype`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ValidatedPrototypeSpec {
    pub mana: ManaCost,
    pub mana_value: u32,
    pub colors: Vec<ManaColor>,
    pub power: i32,
    pub toughness: i32,
}

/// Validated Mutate alternate cost mapped to `CastPermission::Mutate`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ValidatedMutateSpec {
    pub mana_cost_text: String,
    pub mana: ManaCost,
    pub extended_mana: Option<ExtendedManaCost>,
}

/// Validated Class level activation payload including `class_level_equals` and `GainClassLevel`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ValidatedClassLevelActivation {
    pub level: u8,
    pub mana: ManaCost,
    pub activation_spec: ActivationSpec,
    pub instruction: Operation,
}

/// Transient validated Class cumulative scope descriptor.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ValidatedClassScope {
    pub minimum_level: u8,
    pub parent_semantic_key: String,
    pub child_semantic_keys: Vec<String>,
    pub keywords: Vec<String>,
}

/// Transient validated Fuse declaration halves.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ValidatedFuseHalf {
    pub face_id: String,
    pub name: String,
    pub mana: ManaCost,
    pub card_type: CardType,
    pub colors: Vec<ManaColor>,
}

/// Validated per-door unlock cost specification for a Room split card (CR 709.5d).
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ValidatedRoomUnlockSpec {
    pub door: String,
    pub mana_cost: ManaCost,
    pub extended_mana: Option<ExtendedManaCost>,
    pub is_left_face: bool,
}

// ---------------------------------------------------------------------------
// Top-level dispatch hook for `lower_single_ability`
// ---------------------------------------------------------------------------

/// Lower or strictly fail closed on abilities belonging to `split`, `prepare`, `class`,
/// `prototype`, or `mutate`.
///
/// Returns:
/// - `Ok(Some((kind, pseudo_keywords)))` for static shapes that map losslessly onto existing V6
///   artifact structs:
///   - `split` Aftermath -> `CastPermission::Aftermath`
///   - `prepare` entry -> `EntryRule::EntersPrepared`
///   - `prototype` -> `CastPermission::Prototype`
///   - `mutate` -> `CastPermission::Mutate`
/// - `Err(LoweringError::native(...))` for executable shapes that require `mod.rs` /
///   `instructions.rs` dispatch (`prepare_source` via `lower_prepare_source_operation`, Class
///   level activation via `lower_class_level_activation`), missing artifact variants
///   (`CastPermission::Fuse`, `ClassLevelScope`, `Operation::MutateMerge`, Room/Case/Flip), or
///   unimplemented runtime event matching (`SelfClassLevelChanged`, `SelfMutated`), after
///   validating their closed JSON schema so malformed descriptors are caught immediately.
/// - `Ok(None)` for unrelated abilities so ordinary lowering continues untouched.
pub fn lower_extra_layout_ability(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<(AbilityKind, Vec<String>)>> {
    if ctx.schema_version < 6 {
        return Ok(None);
    }

    match ctx.record.layout.as_str() {
        "split" => {
            if let Some(kind) = lower_split_aftermath_permission(ctx, ability)? {
                return Ok(Some((kind, vec!["aftermath".to_string()])));
            }
            if has_handler(ability, HANDLER_FUSE) {
                let (left, right) = validate_fuse_handler(ctx, ability)?;
                return Err(LoweringError::native(format!(
                    "split Fuse ({} // {}) requires CastPermission::Fuse and hand-only dual-target cast path",
                    left.name, right.name
                )));
            }
            Ok(None)
        }
        "prepare" => {
            if has_handler(ability, HANDLER_PREPARED_ENTRY) {
                let _spell_face_id = validate_prepared_entry_handler(ctx, ability)?;
                let rule = EntryRule::EntersPrepared;
                rule.validate()
                    .map_err(|err| LoweringError::native(err.detail))?;
                return Ok(Some((AbilityKind::Entry { rule }, Vec::new())));
            }
            // Validate the pinned descriptor here; the ordinary trigger or
            // activation dispatcher lowers the executable PrepareSource.
            validate_prepare_source_effect_if_present(ctx, ability)?;
            Ok(None)
        }
        "class" => {
            if has_handler(ability, HANDLER_CLASS_LEVEL_ACTIVATION) {
                let parsed = validate_class_level_activation(ctx, ability)?;
                return Err(LoweringError::native(format!(
                    "Class Level {} activation lowers via layouts_extra::lower_class_level_activation to ActivationSpec(class_level_equals={:?}) + Operation::GainClassLevel; requires mod.rs AbilityOutcome::executable dispatch and runtime execution",
                    parsed.level, parsed.activation_spec.requirements.class_level_equals
                )));
            }
            if has_class_component_scope_handler(ability) {
                let scope = validate_class_component_scope(ctx, ability)?;
                let kind = lower_class_component_scope(ctx, ability, &scope)?;
                return Ok(Some((kind, Vec::new())));
            }
            if ability.event == EVENT_CLASS_LEVEL_CHANGED_SELF {
                let _level = validate_class_level_change_trigger(ctx, ability)?;
                // Defer to `triggers::lower_trigger` so `mod.rs` packages the full
                // executable triggered ability (targets + effects + `TriggerEvent::SelfClassLevelChanged`).
                return Ok(None);
            }
            Ok(None)
        }
        "prototype" => {
            if has_handler(ability, HANDLER_PROTOTYPE) {
                let spec = validate_prototype_handler(ctx, ability)?;
                let permission = build_prototype_cast_permission(&spec)?;
                return Ok(Some((
                    AbilityKind::CastPermission { permission },
                    vec!["prototype".to_string()],
                )));
            }
            Ok(None)
        }
        "mutate" => {
            if has_handler(ability, HANDLER_MUTATE) {
                let spec = validate_mutate_handler(ctx, ability)?;
                let permission = build_mutate_cast_permission(&spec)?;
                return Ok(Some((
                    AbilityKind::CastPermission { permission },
                    vec!["mutate".to_string()],
                )));
            }
            if ability.event == EVENT_MUTATED_SELF {
                let _event = lower_mutate_trigger_event(ctx, ability)?;
                // Defer to `triggers::lower_trigger` so `mod.rs` packages the full
                // executable triggered ability (targets + effects + `TriggerEvent::SelfMutated`).
                return Ok(None);
            }
            if ability
                .effects
                .iter()
                .any(|eff| eff.get("op").and_then(Value::as_str) == Some(OP_MUTATE_MERGE))
            {
                return Err(LoweringError::native(format!(
                    "mutate_merge requires: {}",
                    mutate_missing_ast_summary()
                )));
            }
            Ok(None)
        }
        "case" => Err(LoweringError::native(format!(
            "case layout (CR 719) requires: {}",
            case_missing_ast_summary()
        ))),
        _ => Ok(None),
    }
}

// ---------------------------------------------------------------------------
// Shared closed helpers (reusing existing V6 artifact types)
// ---------------------------------------------------------------------------

/// Derive unique printed mana colors in canonical WUBRG order from a fixed `ManaCost`
/// and optional `ExtendedManaCost` (only `Hybrid` is consulted here; `Colorless` is omitted).
pub fn derive_mana_colors(cost: ManaCost, extended: Option<&ExtendedManaCost>) -> Vec<ManaColor> {
    let mut present = [false; 5];
    for idx in 0..5 {
        if cost.colored[idx] > 0 {
            present[idx] = true;
        }
    }
    if let Some(ext) = extended {
        for sym in &ext.symbols {
            match *sym {
                SpecialManaSymbol::Hybrid { left, right }
                | SpecialManaSymbol::HybridPhyrexian { left, right, .. } => {
                    for color in [left, right] {
                        let idx = color.index();
                        if idx < 5 {
                            present[idx] = true;
                        }
                    }
                }
                SpecialManaSymbol::Twobrid { color, .. }
                | SpecialManaSymbol::Phyrexian { color, .. } => {
                    let idx = color.index();
                    if idx < 5 {
                        present[idx] = true;
                    }
                }
                SpecialManaSymbol::Snow { .. } => {}
            }
        }
    }
    [
        ManaColor::White,
        ManaColor::Blue,
        ManaColor::Black,
        ManaColor::Red,
        ManaColor::Green,
    ]
    .into_iter()
    .enumerate()
    .filter_map(|(idx, color)| present[idx].then_some(color))
    .collect()
}

/// Exact mana value of an ordinary fixed `ManaCost` (saturating on overflow; checked elsewhere).
pub fn mana_cost_value(cost: ManaCost) -> LoweringResult<u32> {
    let mut total = u32::from(cost.generic);
    for pip in cost.colored {
        total = total
            .checked_add(u32::from(pip))
            .ok_or_else(|| LoweringError::native("mana value overflow"))?;
    }
    Ok(total)
}

/// Add two ordinary fixed `ManaCost` values (used for CR 709.3 split / Fuse combined costs).
pub fn add_mana_costs(left: ManaCost, right: ManaCost) -> LoweringResult<ManaCost> {
    let generic = left
        .generic
        .checked_add(right.generic)
        .ok_or_else(|| LoweringError::native("combined generic mana cost overflow"))?;
    let mut colored = [0u16; 6];
    for idx in 0..6 {
        colored[idx] = left.colored[idx]
            .checked_add(right.colored[idx])
            .ok_or_else(|| LoweringError::native("combined colored mana cost overflow"))?;
    }
    Ok(ManaCost { generic, colored })
}

/// Parse a non-empty fixed ordinary or two-color hybrid mana cost into existing
/// `(ManaCost, Option<ExtendedManaCost>)`, rejecting Phyrexian, twobrid, snow, and X/Y/Z.
pub fn parse_ordinary_or_hybrid_mana_cost(
    raw: &str,
    label: &str,
) -> LoweringResult<(ManaCost, Option<ExtendedManaCost>)> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return Err(LoweringError::native(format!(
            "{label} requires a non-empty mana cost"
        )));
    }
    let (cost, complex) = parse_printed_mana_cost(Some(trimmed))?;
    if complex.is_empty() {
        return Ok((cost, None));
    }
    let mut symbols = Vec::with_capacity(complex.len());
    for token in &complex {
        let Some((lhs, rhs)) = token.split_once('/') else {
            return Err(LoweringError::native(format!(
                "{label} does not support non-hybrid mana symbol {{{token}}}"
            )));
        };
        if rhs.contains('/') || rhs == "P" || lhs == "2" {
            return Err(LoweringError::native(format!(
                "{label} does not support complex mana symbol {{{token}}}"
            )));
        }
        let left = mana_color_from_symbol(lhs).ok_or_else(|| {
            LoweringError::native(format!("{label} has invalid hybrid symbol {{{token}}}"))
        })?;
        let right = mana_color_from_symbol(rhs).ok_or_else(|| {
            LoweringError::native(format!("{label} has invalid hybrid symbol {{{token}}}"))
        })?;
        if left == right {
            return Err(LoweringError::native(format!(
                "{label} has degenerate hybrid symbol {{{token}}}"
            )));
        }
        let sym = SpecialManaSymbol::Hybrid { left, right };
        sym.validate()
            .map_err(|err| LoweringError::native(format!("{label}: {}", err.detail)))?;
        symbols.push(sym);
    }
    Ok((
        cost,
        Some(ExtendedManaCost {
            symbols,
            x_count: 0,
        }),
    ))
}

/// Parse a non-empty strictly ordinary mana cost (no hybrid, Phyrexian, twobrid, snow, or X).
pub fn parse_ordinary_mana_cost(raw: &str, label: &str) -> LoweringResult<ManaCost> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return Err(LoweringError::native(format!(
            "{label} requires a non-empty ordinary mana cost"
        )));
    }
    let (cost, complex) = parse_printed_mana_cost(Some(trimmed))?;
    if !complex.is_empty() {
        return Err(LoweringError::native(format!(
            "{label} requires fixed ordinary mana symbols (got complex symbols {complex:?})"
        )));
    }
    Ok(cost)
}

/// CR 709.3 off-stack characteristic rollup for a two-face split card.
///
/// Returns `(combined_types, combined_colors, combined_mana_value)`.
/// `mana_value` uses `left` and `right` ordinary `ManaCost` plus any complex symbol counts
/// (only exact when neither face contains variable `X`/`Y`/`Z` or unmodeled symbols).
pub fn combine_split_characteristics(
    left: &ValidatedFaceHeader<'_>,
    right: &ValidatedFaceHeader<'_>,
) -> LoweringResult<(Vec<CardType>, Vec<ManaColor>, u32)> {
    let mut card_types = left.card_types.clone();
    for ct in &right.card_types {
        if !card_types.contains(ct) {
            card_types.push(*ct);
        }
    }
    card_types.sort();

    let mut colors = Vec::new();
    for canonical in [
        ManaColor::White,
        ManaColor::Blue,
        ManaColor::Black,
        ManaColor::Red,
        ManaColor::Green,
    ] {
        if left.colors.contains(&canonical) || right.colors.contains(&canonical) {
            colors.push(canonical);
        }
    }

    let mut mv = 0u32;
    for face in [left, right] {
        if let Some(cost) = face.mana_cost {
            mv = mv
                .checked_add(mana_cost_value(cost)?)
                .ok_or_else(|| LoweringError::native("split combined mana value overflow"))?;
        }
        for sym in &face.complex_symbols {
            match sym.as_str() {
                "X" | "Y" | "Z" => {}
                other if other.starts_with("2/") => {
                    mv = mv.checked_add(2).ok_or_else(|| {
                        LoweringError::native("split combined mana value overflow")
                    })?;
                }
                _ => {
                    mv = mv.checked_add(1).ok_or_else(|| {
                        LoweringError::native("split combined mana value overflow")
                    })?;
                }
            }
        }
    }

    Ok((card_types, colors, mv))
}

// ---------------------------------------------------------------------------
// Split (CR 709: plain, Aftermath, Fuse, Room)
// ---------------------------------------------------------------------------

/// Validate the exact two-face envelope of a `split` card (name-based `face_id`s matching
/// `record.faces[].name` and `record.name.split_once(" // ")`) and classify its sub-family.
pub fn validate_split_faces<'a>(
    record: &'a CardRecord,
    program: &'a CardProgram,
    schema_version: u16,
) -> LoweringResult<ValidatedSplitCard<'a>> {
    if schema_version < 6 {
        return Err(LoweringError::native("split layout requires schema-v6"));
    }
    if record.layout != "split" {
        return Err(LoweringError::native(format!(
            "expected split layout (got {:?})",
            record.layout
        )));
    }
    let (left_face, right_face) = validate_two_named_faces(record, program, "split")?;
    let ctx = LoweringContext::new(record, program, schema_version);
    let left = parse_face_header(&ctx, left_face, "split left face")?;
    let right = parse_face_header(&ctx, right_face, "split right face")?;

    let is_room = left.card_types == [CardType::Enchantment]
        && right.card_types == [CardType::Enchantment]
        && left.subtypes.iter().any(|s| s == "room")
        && right.subtypes.iter().any(|s| s == "room");
    let has_aftermath = record
        .keywords
        .iter()
        .any(|k| k.eq_ignore_ascii_case("aftermath"))
        || right_face
            .keywords
            .iter()
            .any(|k| k.eq_ignore_ascii_case("aftermath"))
        || program.abilities.iter().any(|ab| {
            ab.resolved_face_id() == Some(right_face.face_id.as_str())
                && is_aftermath_lifecycle_ability(ab)
        });
    let has_fuse = record
        .keywords
        .iter()
        .any(|k| k.eq_ignore_ascii_case("fuse"))
        || program
            .abilities
            .iter()
            .any(|ab| has_handler(ab, HANDLER_FUSE));

    let subfamily = if is_room {
        if has_aftermath || has_fuse {
            return Err(LoweringError::native(
                "Room split card cannot also declare Aftermath or Fuse",
            ));
        }
        SplitSubfamily::Room
    } else if has_aftermath {
        if has_fuse {
            return Err(LoweringError::native(
                "split card cannot combine Aftermath and Fuse",
            ));
        }
        if !left.is_spell_form || !right.is_spell_form {
            return Err(LoweringError::native(
                "Aftermath split faces must be Instant or Sorcery spells",
            ));
        }
        SplitSubfamily::Aftermath
    } else if has_fuse {
        if !left.is_spell_form || !right.is_spell_form {
            return Err(LoweringError::native(
                "Fuse split faces must be Instant or Sorcery spells",
            ));
        }
        SplitSubfamily::Fuse
    } else {
        if !left.is_spell_form || !right.is_spell_form {
            return Err(LoweringError::native(
                "plain split faces must be Instant or Sorcery spells",
            ));
        }
        SplitSubfamily::Plain
    };

    Ok(ValidatedSplitCard {
        subfamily,
        left,
        right,
    })
}

/// Lower the exact closed `casting.lifecycle.fixed-public.v1` `kind: "aftermath"` envelope on
/// the **second** face of a `split` card directly into existing `CastPermission::Aftermath`.
///
/// Unlike `cast_permissions::lower_fixed_cast_lifecycle` (whose `verify_front_source_line`
/// accepts only single-face `"normal"` cards), this helper authenticates the line index and
/// Oracle text against the split card's verified right face.
pub fn lower_split_aftermath_permission(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ctx.record.layout != "split"
        || ctx.schema_version < 6
        || ability.event != EVENT_CAST_COST
        || !has_handler(ability, HANDLER_FIXED_CAST_LIFECYCLE)
    {
        return Ok(None);
    }

    let handler = match single_matching_handler(ability, HANDLER_FIXED_CAST_LIFECYCLE) {
        Some(h) => h,
        None => {
            return Err(LoweringError::native(
                "Aftermath requires exactly one casting.lifecycle.fixed-public.v1 handler",
            ));
        }
    };
    let obj = has_exact_keys(
        handler,
        &[
            "handler_id",
            "schema_version",
            "event",
            FIELD_REQUIRES_COMPLETE_PROGRAM,
            "lifecycle",
        ],
        "split Aftermath handler",
    )?;
    if exact_str(&obj["event"], "split Aftermath event")? != EVENT_CAST_COST {
        return Err(LoweringError::native(
            "split Aftermath handler event must be cast.cost",
        ));
    }
    require_version_one(&obj["schema_version"], "split Aftermath handler")?;
    if !exact_bool(
        &obj[FIELD_REQUIRES_COMPLETE_PROGRAM],
        "split Aftermath requires_complete_card_program",
    )? {
        return Err(LoweringError::native(
            "split Aftermath requires requires_complete_card_program == true",
        ));
    }

    let lifecycle = has_exact_keys(
        &obj["lifecycle"],
        &[
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "kind",
            "cost_text",
            "mana_cost",
            "counter_count",
            "exile_count",
        ],
        "split Aftermath lifecycle",
    )?;
    if exact_str(&lifecycle["kind"], "split Aftermath kind")? != "aftermath" {
        return Ok(None);
    }
    if exact_u64(
        &lifecycle["schema_version"],
        "split Aftermath schema_version",
    )? != 3
    {
        return Err(LoweringError::native(
            "split Aftermath lifecycle requires schema_version 3",
        ));
    }
    if ability.active_zone != "all" {
        return Err(LoweringError::native(
            "split Aftermath ability must have active_zone \"all\"",
        ));
    }
    if !ability.effects.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
    {
        return Err(LoweringError::native(
            "split Aftermath lifecycle cannot carry effects, targets, or extra costs",
        ));
    }
    if !ability.has_capability(CAP_FIXED_CAST_LIFECYCLE)
        || !ability.has_capability(CAP_FIXED_ZONE_CAST_LIFECYCLE)
    {
        return Err(LoweringError::native(
            "split Aftermath requires fixed_public and fixed_zone_cast capabilities",
        ));
    }
    for null_field in ["cost_text", "mana_cost", "counter_count", "exile_count"] {
        if !lifecycle[null_field].is_null() {
            return Err(LoweringError::native(format!(
                "split Aftermath lifecycle field {null_field:?} must be null"
            )));
        }
    }

    let (line_index, oracle_line) = validate_ab_id_and_line(lifecycle, "split Aftermath")?;
    let (_left_face, right_face) =
        validate_two_named_faces(ctx.record, ctx.program, "split Aftermath")?;
    if ability.resolved_face_id() != Some(right_face.face_id.as_str()) {
        return Err(LoweringError::native(
            "split Aftermath must belong to the second (right) face",
        ));
    }
    verify_face_source_line(right_face, line_index, oracle_line, "split Aftermath")?;

    Ok(Some(AbilityKind::CastPermission {
        permission: CastPermission::Aftermath,
    }))
}

/// Fail-closed gate verifying whether a `split` card can be represented in the current
/// single-face `CardDefinition` struct. Always fails when the secondary face carries spell or
/// permanent rules text/abilities so no face rules are silently dropped.
pub fn ensure_split_fits_current_card_definition(
    split: &ValidatedSplitCard<'_>,
    program: &CardProgram,
) -> LoweringResult<()> {
    let right_id = split.right.face.face_id.as_str();
    let has_right_abilities = program
        .abilities
        .iter()
        .any(|ab| ab.resolved_face_id() == Some(right_id));
    let has_right_text = !split.right.face.oracle_text.trim().is_empty();
    if has_right_abilities || has_right_text || split.subfamily != SplitSubfamily::Plain {
        return Err(LoweringError::native(format!(
            "split ({:?}) requires CardDefinition.faces and Card.cast_face to preserve secondary face {right_id:?}",
            split.subfamily
        )));
    }
    Err(LoweringError::native(
        "split layout requires CardDefinition.faces and Card.cast_face even when secondary face text is empty",
    ))
}

/// Strictly validate `ability.static.fuse.v1` closed handler schema.
pub fn validate_fuse_handler(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<(ValidatedFuseHalf, ValidatedFuseHalf)> {
    if ctx.record.layout != "split" {
        return Err(LoweringError::native("Fuse requires split layout"));
    }
    if !ability.has_capability(CAP_FUSE) {
        return Err(LoweringError::native(
            "Fuse ability is missing casting.method.fuse capability",
        ));
    }
    let handler = single_matching_handler(ability, HANDLER_FUSE).ok_or_else(|| {
        LoweringError::native("Fuse requires exactly one ability.static.fuse.v1 handler")
    })?;
    let handler_obj = allow_keys(
        handler,
        &[
            "handler_id",
            "schema_version",
            "event",
            FIELD_REQUIRES_COMPLETE_PROGRAM,
            "fuse",
            "left",
            "right",
        ],
        "Fuse handler",
    )?;
    require_version_one(&handler_obj["schema_version"], "Fuse handler")?;
    let obj = if let Some(nested) = handler_obj.get("fuse") {
        let nested_obj = has_exact_keys(
            nested,
            &["schema_version", "left", "right"],
            "Fuse descriptor",
        )?;
        require_version_one(&nested_obj["schema_version"], "Fuse descriptor")?;
        nested_obj
    } else {
        require_keys(
            handler,
            &["handler_id", "schema_version", "left", "right"],
            "Fuse handler",
        )?
    };
    let left = parse_fuse_half(&obj["left"], "Fuse left half")?;
    let right = parse_fuse_half(&obj["right"], "Fuse right half")?;
    if left.face_id == right.face_id || left.name == right.name {
        return Err(LoweringError::native(
            "Fuse halves must have distinct face_id and name values",
        ));
    }
    let (printed_left, printed_right) = validate_two_named_faces(ctx.record, ctx.program, "Fuse")?;
    if left.face_id != printed_left.face_id || left.name != printed_left.name {
        return Err(LoweringError::native(
            "Fuse left half does not match split card's first printed face",
        ));
    }
    if right.face_id != printed_right.face_id || right.name != printed_right.name {
        return Err(LoweringError::native(
            "Fuse right half does not match split card's second printed face",
        ));
    }
    Ok((left, right))
}

fn parse_fuse_half(value: &Value, label: &str) -> LoweringResult<ValidatedFuseHalf> {
    let obj = has_exact_keys(
        value,
        &["face_id", "name", "mana_cost", "type_line", "colors"],
        label,
    )?;
    let face_id = exact_nonempty_str(&obj["face_id"], &format!("{label}.face_id"))?.to_string();
    let name = exact_nonempty_str(&obj["name"], &format!("{label}.name"))?.to_string();
    let mana_text = exact_nonempty_str(&obj["mana_cost"], &format!("{label}.mana_cost"))?;
    let mana = parse_ordinary_mana_cost(mana_text, label)?;
    let type_line = exact_str(&obj["type_line"], &format!("{label}.type_line"))?;
    let card_type = match type_line {
        "Instant" => CardType::Instant,
        "Sorcery" => CardType::Sorcery,
        other => {
            return Err(LoweringError::native(format!(
                "{label} type_line must be \"Instant\" or \"Sorcery\" (got {other:?})"
            )));
        }
    };
    let raw_colors = exact_str_list(&obj["colors"], &format!("{label}.colors"))?;
    let colors = parse_unique_wubrg(&raw_colors, &format!("{label}.colors"))?;
    Ok(ValidatedFuseHalf {
        face_id,
        name,
        mana,
        card_type,
        colors,
    })
}

pub(super) fn is_room_shared_type_marker(ability: &AbilityIR) -> bool {
    ability.event == SHARED_TYPE_FORM_NAME
        || ability.ability_id.ends_with(":shared-type-doors")
        || ability
            .handlers
            .iter()
            .any(|h| h.get("form").and_then(Value::as_str) == Some(SHARED_TYPE_FORM_NAME))
}

/// Extract each Room door's own printed unlock mana cost (CR 709.5d).
///
/// Ensures each door is priced strictly from its own face so front-face costs are
/// never applied to the opposite door.
pub fn extract_room_unlock_specs(
    ctx: &LoweringContext<'_>,
) -> LoweringResult<[ValidatedRoomUnlockSpec; 2]> {
    let split = validate_split_faces(ctx.record, ctx.program, ctx.schema_version)?;
    if split.subfamily != SplitSubfamily::Room {
        return Err(LoweringError::native(format!(
            "Room unlock specs require a Room split card (got {:?})",
            split.subfamily
        )));
    }
    let build_door = |face: &ValidatedFaceHeader<'_>, is_left_face: bool| -> LoweringResult<ValidatedRoomUnlockSpec> {
        let side = if is_left_face { "left" } else { "right" };
        let raw_cost = face.face.mana_cost.as_deref().ok_or_else(|| {
            LoweringError::native(format!(
                "Room {side} door {:?} requires a printed mana cost to unlock",
                face.face.name
            ))
        })?;
        let (mana_cost, extended_mana) = parse_ordinary_or_hybrid_mana_cost(
            raw_cost,
            &format!("Room {side} door {:?}", face.face.name),
        )?;
        Ok(ValidatedRoomUnlockSpec {
            door: face.face.name.clone(),
            mana_cost,
            extended_mana,
            is_left_face,
        })
    };
    Ok([build_door(&split.left, true)?, build_door(&split.right, false)?])
}

pub(super) fn validate_room_shared_type_marker(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<()> {
    let split = validate_split_faces(ctx.record, ctx.program, ctx.schema_version)?;
    let faces = [split.left.face.face_id.as_str(), split.right.face.face_id.as_str()];
    let local_id = format!("static:{}:shared-type-doors", faces[0]);
    let descriptor = serde_json::json!({
        "kind": SHARED_TYPE_FORM_NAME, "schema_version": 1, "faces": faces
    });
    if ctx.schema_version != 6 || split.subfamily != SplitSubfamily::Room
        || split.left.mana_cost.is_none() || split.right.mana_cost.is_none()
        || !split.left.complex_symbols.is_empty() || !split.right.complex_symbols.is_empty()
        || ability.event != "intrinsic_ability" || ability.active_zone != "all"
        || ability.resolved_face_id() != Some(faces[0]) || ability.source_line() != Some(1)
        || ability.ability_id != local_id || ability.key != format!("{}:{local_id}", ctx.record.oracle_id)
        || ability.template_id() != Some(SHARED_TYPE_FORM_NAME)
        || ability.provenance.get("source_kind").and_then(Value::as_str) != Some("type_line")
        || ability.provenance.get("card_form_descriptor") != Some(&descriptor)
        || ability.event_condition.as_ref() != Some(&serde_json::json!({"card_form_rule": descriptor}))
        || ability.requires_arbiter || ability.trust_level != "trusted"
        || ability.capability_dependencies != [CAP_SHARED_TYPE_DOORS]
        || !ability.handlers.is_empty() || !ability.effects.is_empty() || !ability.modes.is_empty()
        || ability.target_schema.is_some() || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some() || ability.destination.is_some()
    {
        return Err(LoweringError::native("Room requires the exact checked shared-type descriptor and two fixed door costs"));
    }
    Ok(())
}

/// Authenticate the Room occurrence before a controller-scoped instruction
/// uses the trigger as its resolving source.
pub(super) fn has_checked_room_unlock(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability.is_some_and(|ability| {
        matches!(ability.event.as_str(), EVENT_ROOM_DOOR_UNLOCKED | EVENT_ROOM_FULLY_UNLOCKED)
            && matches!(lower_room_unlock_trigger(ctx, ability), Ok(Some(_)))
    })
}

pub(super) fn lower_room_unlock_trigger(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    use _np_rules_native::game::state::RoomDoor;
    let split = validate_split_faces(ctx.record, ctx.program, ctx.schema_version)?;
    let fail = || LoweringError::native("Room unlock trigger lacks the exact self, controller and printed door binding");
    let face = ability.resolved_face_id().ok_or_else(fail)?;
    let line = ability.source_line().filter(|line| *line > 0).ok_or_else(fail)?;
    let local_id = format!("trigger:{face}:n{line}");
    let counter_effect = ability.has_capability("counter.producer.fixed_event_trigger")
        && ability.has_capability("counter.producer.fixed_permanent_target_set_effect")
        && ability.has_capability("target.revalidate_resolution")
        && matches!(ability.effects.as_slice(), [effect]
            if effect.get("op").and_then(Value::as_str) == Some("place_counters_on_targets"));
    if ctx.schema_version != 6 || split.subfamily != SplitSubfamily::Room
        || ability.active_zone != "battlefield"
        || ability.ability_id != local_id || ability.key != format!("{}:{local_id}", ctx.record.oracle_id)
        || !ability.has_capability(CAP_SHARED_TYPE_DOORS) || !ability.has_capability(CAP_ROOM_UNLOCK_EVENT)
        || !(ability.has_capability("trigger.effect.fixed_event") || counter_effect)
        || ability.requires_arbiter || ability.trust_level != "trusted"
        || !ability.handlers.is_empty() || !ability.modes.is_empty() || ability.effects.is_empty()
        || ability.cost_schema.is_some() || ability.trigger_limit.is_some() || ability.destination.is_some()
    {
        return Err(fail());
    }
    let named_door = if face == split.left.face.face_id {
        RoomDoor::Left
    } else if face == split.right.face.face_id {
        RoomDoor::Right
    } else {
        return Err(fail());
    };
    let condition = match ability.event.as_str() {
        EVENT_ROOM_DOOR_UNLOCKED => serde_json::json!({"all":[
            {"field":"card", "op":"eq", "value":"$source.ref"},
            {"field":"actor", "op":"eq", "value":"$source.controller"},
            {"field":"door", "op":"eq", "value":face}
        ]}),
        EVENT_ROOM_FULLY_UNLOCKED => serde_json::json!({"all":[
            {"field":"card", "op":"eq", "value":"$source.ref"},
            {"field":"actor", "op":"eq", "value":"$source.controller"}
        ]}),
        _ => return Err(fail()),
    };
    if ability.event_condition.as_ref() != Some(&condition) {
        return Err(fail());
    }
    let door = (ability.event == EVENT_ROOM_DOOR_UNLOCKED).then_some(named_door);
    Ok(Some(AbilityKind::Triggered { event: TriggerEvent::SelfRoomUnlocked { door } }))
}

// ---------------------------------------------------------------------------
// Prepare (CR 722/723)
// ---------------------------------------------------------------------------

/// Validate the exact two-face envelope of a `prepare` card (`faces[0]` creature primary face,
/// `faces[1]` Instant/Sorcery inset face).
pub fn validate_prepare_faces<'a>(
    record: &'a CardRecord,
    program: &'a CardProgram,
    schema_version: u16,
) -> LoweringResult<ValidatedPrepareCard<'a>> {
    if schema_version < 6 {
        return Err(LoweringError::native("prepare layout requires schema-v6"));
    }
    if record.layout != "prepare" {
        return Err(LoweringError::native(format!(
            "expected prepare layout (got {:?})",
            record.layout
        )));
    }
    let (primary_face, inset_face) = validate_two_named_faces(record, program, "prepare")?;
    let ctx = LoweringContext::new(record, program, schema_version);
    let primary = parse_face_header(&ctx, primary_face, "prepare primary face")?;
    let spell_face = parse_face_header(&ctx, inset_face, "prepare spell face")?;
    if !primary.is_creature {
        return Err(LoweringError::native(
            "prepare primary face must be a Creature",
        ));
    }
    if !spell_face.is_spell_form || spell_face.card_types.len() != 1 {
        return Err(LoweringError::native(
            "prepare inset face must be an Instant or Sorcery",
        ));
    }
    Ok(ValidatedPrepareCard {
        primary,
        spell_face,
    })
}

/// Strictly validate the closed `spell` descriptor carried by `replacement.zone.prepared-entry.v1`
/// and `op: "prepare_source"` against the card's `oracle_id` and second face.
pub fn validate_prepare_spell_descriptor(
    value: &Value,
    record: &CardRecord,
    inset_face: &FaceIR,
    label: &str,
) -> LoweringResult<String> {
    let obj = has_exact_keys(
        value,
        &[
            "schema_version",
            "oracle_id",
            "face_id",
            "mana_cost",
            "mana_value",
            "type_line",
            "colors",
        ],
        label,
    )?;
    require_version_one(&obj["schema_version"], label)?;
    let oracle_id = exact_nonempty_str(&obj["oracle_id"], &format!("{label}.oracle_id"))?;
    if oracle_id != record.oracle_id {
        return Err(LoweringError::native(format!(
            "{label}.oracle_id {oracle_id:?} does not match card oracle_id {:?}",
            record.oracle_id
        )));
    }
    let face_id = exact_nonempty_str(&obj["face_id"], &format!("{label}.face_id"))?;
    if face_id != inset_face.face_id && face_id != inset_face.name {
        return Err(LoweringError::native(format!(
            "{label}.face_id {face_id:?} does not match prepare inset face {:?}",
            inset_face.name
        )));
    }
    let type_line = exact_nonempty_str(&obj["type_line"], &format!("{label}.type_line"))?;
    let base_type = type_line.split(" — ").next().unwrap_or(type_line);
    if !matches!(base_type, "Instant" | "Sorcery") {
        return Err(LoweringError::native(format!(
            "{label}.type_line must be Instant or Sorcery (got {type_line:?})"
        )));
    }
    let printed = record.faces.iter().find(|face| face.face_id == inset_face.face_id)
        .ok_or_else(|| LoweringError::native(format!("{label} has no matching printed inset")))?;
    let mana_cost = exact_nonempty_str(&obj["mana_cost"], &format!("{label}.mana_cost"))?;
    if printed.mana_cost.as_deref() != Some(mana_cost)
        || inset_face.mana_cost.as_deref().is_some_and(|cost| cost != mana_cost)
        || printed.type_line != type_line || inset_face.type_line != type_line
    {
        return Err(LoweringError::native(format!("{label} differs from the printed inset cost or type")));
    }
    let (cost, complex) = super::input::parse_printed_mana_cost(Some(mana_cost))
        .map_err(LoweringError::native)?;
    let mana_value = complex.iter().try_fold(mana_cost_value(cost)?, |total, symbol| {
        let value = match symbol.as_str() {
            "X" | "Y" | "Z" => 0,
            symbol if symbol.starts_with("2/") => 2,
            _ => 1,
        };
        total.checked_add(value).ok_or_else(|| LoweringError::native("prepared inset mana value overflow"))
    })?;
    if obj["mana_value"].as_f64() != Some(f64::from(mana_value)) {
        return Err(LoweringError::native(format!("{label}.mana_value differs from the printed inset")));
    }
    let raw_colors = exact_str_list(&obj["colors"], &format!("{label}.colors"))?;
    let mut colors = parse_unique_wubrg(&raw_colors, &format!("{label}.colors"))?;
    let known_colors = [printed, inset_face].into_iter().find_map(|face|
        face.color_indicator.as_deref().or_else(|| (!face.colors.is_empty()).then_some(face.colors.as_slice())));
    let mut expected = if let Some(known) = known_colors {
        let known: Vec<_> = known.iter().map(String::as_str).collect();
        parse_unique_wubrg(&known, &format!("{label} printed colors"))?
    } else {
        let symbols = complex.iter().filter(|symbol| !matches!(symbol.as_str(), "X" | "Y" | "Z"))
            .map(|symbol| _np_rules_native::game::artifacts::cost::parse_special_mana_symbol(symbol)
                .map_err(|error| LoweringError::native(error.detail)))
            .collect::<LoweringResult<Vec<_>>>()?;
        derive_mana_colors(cost, Some(&ExtendedManaCost { symbols, x_count: 0 }))
    };
    colors.sort();
    expected.sort();
    if colors != expected {
        return Err(LoweringError::native(format!("{label}.colors differ from the printed inset")));
    }
    Ok(inset_face.face_id.clone())
}

fn validate_prepared_entry_handler(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<String> {
    if ctx.record.layout != "prepare" {
        return Err(LoweringError::native(
            "prepared-entry handler requires prepare layout",
        ));
    }
    if !ability.has_capability(CAP_PREPARED_ENTRY) {
        return Err(LoweringError::native(
            "prepared-entry handler requires card.preparation.fixed_entry_spell capability",
        ));
    }
    let (_primary, inset) = validate_two_named_faces(ctx.record, ctx.program, "prepare entry")?;
    if ability.event != EVENT_ZONE_CHANGE || ability.active_zone != "all" {
        return Err(LoweringError::native(
            "prepared-entry ability must have event \"zone.change\" and active_zone \"all\"",
        ));
    }
    if !ability.effects.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
    {
        return Err(LoweringError::native(
            "prepared-entry ability cannot carry effects, targets, or extra costs",
        ));
    }
    let handler = single_matching_handler(ability, HANDLER_PREPARED_ENTRY).ok_or_else(|| {
        LoweringError::native(
            "prepared-entry requires exactly one replacement.zone.prepared-entry.v1 handler",
        )
    })?;
    let obj = has_exact_keys(
        handler,
        &[
            "handler_id",
            "schema_version",
            "event",
            FIELD_REQUIRES_COMPLETE_PROGRAM,
            "spell",
        ],
        "prepared-entry handler",
    )?;
    require_version_one(&obj["schema_version"], "prepared-entry handler")?;
    if exact_str(&obj["event"], "prepared-entry event")? != EVENT_ZONE_CHANGE {
        return Err(LoweringError::native(
            "prepared-entry handler event must be zone.change",
        ));
    }
    if !exact_bool(
        &obj[FIELD_REQUIRES_COMPLETE_PROGRAM],
        "prepared-entry requires_complete_card_program",
    )? {
        return Err(LoweringError::native(
            "prepared-entry requires requires_complete_card_program == true",
        ));
    }
    validate_prepare_spell_descriptor(&obj["spell"], ctx.record, inset, "prepared-entry.spell")
}

fn validate_prepare_source_effect(
    ctx: &LoweringContext<'_>,
    effect: &Value,
) -> LoweringResult<String> {
    if ctx.record.layout != "prepare" {
        return Err(LoweringError::native(
            "prepare_source effect requires prepare layout",
        ));
    }
    let (_primary, inset) = validate_two_named_faces(ctx.record, ctx.program, "prepare_source")?;
    let obj = has_exact_keys(
        effect,
        &["op", "schema_version", "spell"],
        "prepare_source effect",
    )?;
    if exact_str(&obj["op"], "prepare_source.op")? != OP_PREPARE_SOURCE {
        return Err(LoweringError::native(
            "prepare_source effect op must be \"prepare_source\"",
        ));
    }
    require_version_one(&obj["schema_version"], "prepare_source effect")?;
    validate_prepare_spell_descriptor(
        &obj["spell"],
        ctx.record,
        inset,
        "prepare_source.spell",
    )
}

/// Lower a single closed `op: "prepare_source"` effect node into `Operation::PrepareSource`.
///
/// Intended for dispatch from `instructions.rs::lower_instruction` (schema-v6+ only).
/// Returns `Ok(None)` when `schema_version < 6` or `effect.op != "prepare_source"`.
pub fn lower_prepare_source_operation(
    ctx: &LoweringContext<'_>,
    effect: &Value,
) -> LoweringResult<Option<Operation>> {
    if ctx.schema_version < 6
        || effect.get("op").and_then(Value::as_str) != Some(OP_PREPARE_SOURCE)
    {
        return Ok(None);
    }
    let _spell_face_id = validate_prepare_source_effect(ctx, effect)?;
    let op = Operation::PrepareSource;
    op.validate()
        .map_err(|err| LoweringError::native(err.detail))?;
    Ok(Some(op))
}

fn validate_prepare_source_effect_if_present(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<String>> {
    let matching: Vec<&Value> = ability
        .effects
        .iter()
        .filter(|eff| eff.get("op").and_then(Value::as_str) == Some(OP_PREPARE_SOURCE))
        .collect();
    if matching.is_empty() {
        return Ok(None);
    }
    if matching.len() != 1 {
        return Err(LoweringError::native(
            "prepare_source expects at most one prepare_source effect node",
        ));
    }
    validate_prepare_source_effect(ctx, matching[0]).map(Some)
}

// ---------------------------------------------------------------------------
// Class (CR 716)
// ---------------------------------------------------------------------------

/// Validate the single-face header of a `class` enchantment (CR 716).
pub fn validate_class_header<'a>(
    record: &'a CardRecord,
    program: &'a CardProgram,
    schema_version: u16,
) -> LoweringResult<ValidatedFaceHeader<'a>> {
    let face = validate_single_front_face(record, program, schema_version, "class")?;
    let ctx = LoweringContext::new(record, program, schema_version);
    let parsed = parse_face_header(&ctx, face, "class")?;
    if !parsed.card_types.contains(&CardType::Enchantment)
        || !parsed.subtypes.iter().any(|s| s == "class")
    {
        return Err(LoweringError::native(
            "class layout requires an Enchantment — Class header",
        ));
    }
    if parsed.mana_cost.is_none() || !parsed.complex_symbols.is_empty() {
        return Err(LoweringError::native(
            "class layout requires a fixed ordinary non-empty mana cost",
        ));
    }
    Ok(parsed)
}

/// Build the V6 `ActivationSpec` for a Class level-bar activation (`level` 2 or 3) with
/// `requirements.class_level_equals = Some(level - 1)`.
pub fn build_class_level_activation_spec(
    mana: ManaCost,
    level: u8,
) -> LoweringResult<ActivationSpec> {
    if level != 2 && level != 3 {
        return Err(LoweringError::native(format!(
            "class-level activation level must be 2 or 3 (got {level})"
        )));
    }
    let requirements = ActivationRequirements {
        class_level_equals: Some(level - 1),
        ..ActivationRequirements::default()
    };
    requirements
        .validate()
        .map_err(|err| LoweringError::native(err.detail))?;
    Ok(ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Sorcery,
        cost: ActivationCost {
            mana,
            tap_source: false,
            untap_source: false,
            sacrifice_source: false,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        },
        result: ActivationResult::Stack,
        spend_restriction: None,
        requirements,
    })
}

/// Lower a Class level-bar activated ability (`ability.activated.class-level.v1`) into
/// `(AbilityKind::Activated { activation }, vec![Operation::GainClassLevel { level }])`.
///
/// Intended for dispatch from `mod.rs::lower_single_ability` via `AbilityOutcome::executable`
/// (schema-v6+ only). Returns `Ok(None)` for unrelated abilities.
pub fn lower_class_level_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<(AbilityKind, Vec<Operation>)>> {
    if ctx.schema_version < 6
        || ctx.record.layout != "class"
        || !has_handler(ability, HANDLER_CLASS_LEVEL_ACTIVATION)
    {
        return Ok(None);
    }
    let parsed = validate_class_level_activation(ctx, ability)?;
    Ok(Some((
        AbilityKind::Activated {
            activation: parsed.activation_spec,
        },
        vec![parsed.instruction],
    )))
}

/// Strictly validate `ability.activated.class-level.v1` and its `gain_class_level` effect node.
pub fn validate_class_level_activation(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<ValidatedClassLevelActivation> {
    if ctx.record.layout != "class" {
        return Err(LoweringError::native(
            "class-level activation requires class layout",
        ));
    }
    if ability.event != "activate" || ability.active_zone != "battlefield" {
        return Err(LoweringError::native(
            "class-level activation must have event \"activate\" and active_zone \"battlefield\"",
        ));
    }
    if matches!(ability.target_schema.as_ref(), Some(v) if !v.is_null()) {
        return Err(LoweringError::native(
            "class-level activation cannot carry target_schema",
        ));
    }
    if !ability.has_capability(CAP_CLASS_LIFECYCLE) {
        return Err(LoweringError::native(
            "class-level activation requires permanent.class.fixed_lifecycle capability",
        ));
    }
    let handler =
        single_matching_handler(ability, HANDLER_CLASS_LEVEL_ACTIVATION).ok_or_else(|| {
            LoweringError::native(
                "class-level activation requires exactly one ability.activated.class-level.v1 handler",
            )
        })?;
    let handler_obj = allow_keys(
        handler,
        &[
            "handler_id",
            "schema_version",
            "event",
            "ability",
            "ability_id",
            "line_index",
            "oracle_line",
            "cost_text",
            "mana_cost",
            "level",
        ],
        "class-level activation handler",
    )?;
    require_version_one(
        &handler_obj["schema_version"],
        "class-level activation handler",
    )?;
    let obj = if let Some(nested) = handler_obj.get("ability") {
        let nested_obj = has_exact_keys(
            nested,
            &[
                "schema_version",
                "ability_id",
                "line_index",
                "oracle_line",
                "cost_text",
                "mana_cost",
                "level",
            ],
            "class-level activation ability",
        )?;
        require_version_one(
            &nested_obj["schema_version"],
            "class-level activation ability",
        )?;
        nested_obj
    } else {
        has_exact_keys(
            handler,
            &[
                "handler_id",
                "schema_version",
                "ability_id",
                "line_index",
                "oracle_line",
                "cost_text",
                "mana_cost",
                "level",
            ],
            "class-level activation handler",
        )?
    };
    let (line_index, oracle_line) = validate_ab_id_and_line(obj, "class-level activation")?;
    let ability_id = exact_str(&obj["ability_id"], "class-level activation.ability_id")?;
    let level_u64 = exact_u64(&obj["level"], "class-level activation.level")?;
    if level_u64 != 2 && level_u64 != 3 {
        return Err(LoweringError::native(format!(
            "class-level activation level must be 2 or 3 (got {level_u64})"
        )));
    }
    let level = level_u64 as u8;
    let cost_text = exact_nonempty_str(&obj["cost_text"], "class-level activation.cost_text")?;
    let mana = checked_mana_vector(&obj["mana_cost"], true, "class-level activation.mana_cost")?;
    let parsed_text = parse_ordinary_mana_cost(cost_text, "class-level activation.cost_text")?;
    if parsed_text != mana {
        return Err(LoweringError::native(format!(
            "class-level activation cost_text {cost_text:?} does not match mana_cost vector"
        )));
    }
    if let Some(cost_schema) = ability.cost_schema.as_ref().filter(|v| !v.is_null()) {
        validate_class_level_cost_schema(cost_schema, cost_text, mana)?;
    }
    let mut catalog_handler: Option<&Value> = None;
    for candidate in &ability.handlers {
        match candidate.get("handler_id").and_then(Value::as_str) {
            Some(HANDLER_CLASS_LEVEL_ACTIVATION) => {}
            Some(HANDLER_ACTIVATION_CATALOG) => {
                if catalog_handler.replace(candidate).is_some() {
                    return Err(LoweringError::native(
                        "class-level activation accepts at most one activation.catalog.pinned.v1 handler",
                    ));
                }
            }
            other => {
                return Err(LoweringError::native(format!(
                    "class-level activation cannot carry unexpected handler {other:?}"
                )));
            }
        }
    }
    if let Some(catalog) = catalog_handler {
        validate_class_level_catalog_handler(
            catalog,
            ability_id,
            line_index,
            oracle_line,
            level,
            cost_text,
            mana,
        )?;
    }
    if ability.effects.len() != 1 {
        return Err(LoweringError::native(
            "class-level activation must have exactly one effect node",
        ));
    }
    let eff = has_exact_keys(
        &ability.effects[0],
        &["op", "card", "level"],
        "class-level activation effect",
    )?;
    if exact_str(&eff["op"], "class-level effect.op")? != OP_GAIN_CLASS_LEVEL {
        return Err(LoweringError::native(
            "class-level activation effect op must be gain_class_level",
        ));
    }
    if exact_str(&eff["card"], "class-level effect.card")? != "$source.zone_object" {
        return Err(LoweringError::native(
            "class-level activation effect card must be $source.zone_object",
        ));
    }
    if exact_u64(&eff["level"], "class-level effect.level")? != level_u64 {
        return Err(LoweringError::native(
            "class-level activation effect level does not match handler level",
        ));
    }

    let activation_spec = build_class_level_activation_spec(mana, level)?;
    let instruction = Operation::GainClassLevel { level };
    instruction
        .validate()
        .map_err(|err| LoweringError::native(err.detail))?;
    Ok(ValidatedClassLevelActivation {
        level,
        mana,
        activation_spec,
        instruction,
    })
}


fn require_empty_array(value: &Value, label: &str) -> LoweringResult<()> {
    match value.as_array() {
        Some(items) if items.is_empty() => Ok(()),
        _ => Err(LoweringError::native(format!("{label} must be empty"))),
    }
}

fn validate_class_level_cost_schema(
    schema: &Value,
    cost_text: &str,
    mana: ManaCost,
) -> LoweringResult<()> {
    let obj = has_exact_keys(
        schema,
        &[
            "choices",
            "complex_symbols",
            "discard_source",
            "energy_payment",
            "exile_source",
            "life_payment",
            "loyalty_delta",
            "mana",
            "sacrifice_source",
            "source_counter_removal_cost",
            "tap_source",
            "text",
            "uncompiled_costs",
            "untap_source",
        ],
        "class-level activation.cost_schema",
    )?;
    for key in ["choices", "complex_symbols", "uncompiled_costs"] {
        require_empty_array(&obj[key], &format!("class-level activation.cost_schema.{key}"))?;
    }
    for key in [
        "discard_source",
        "exile_source",
        "sacrifice_source",
        "tap_source",
        "untap_source",
    ] {
        if exact_bool(&obj[key], &format!("class-level activation.cost_schema.{key}"))? {
            return Err(LoweringError::native(format!(
                "class-level activation.cost_schema.{key} must be false"
            )));
        }
    }
    for key in ["energy_payment", "life_payment"] {
        if exact_u64(&obj[key], &format!("class-level activation.cost_schema.{key}"))? != 0 {
            return Err(LoweringError::native(format!(
                "class-level activation.cost_schema.{key} must be 0"
            )));
        }
    }
    for key in ["loyalty_delta", "source_counter_removal_cost"] {
        if !obj[key].is_null() {
            return Err(LoweringError::native(format!(
                "class-level activation.cost_schema.{key} must be null"
            )));
        }
    }
    let schema_text = exact_nonempty_str(&obj["text"], "class-level activation.cost_schema.text")?;
    if schema_text != cost_text {
        return Err(LoweringError::native(format!(
            "class-level activation cost_schema.text {schema_text:?} does not match handler cost_text {cost_text:?}"
        )));
    }
    let schema_mana =
        checked_mana_vector(&obj["mana"], true, "class-level activation.cost_schema.mana")?;
    if schema_mana != mana {
        return Err(LoweringError::native(
            "class-level activation cost_schema.mana does not match handler mana_cost",
        ));
    }
    Ok(())
}

fn validate_class_level_catalog_handler(
    handler: &Value,
    ability_id: &str,
    line_index: usize,
    oracle_line: &str,
    level: u8,
    cost_text: &str,
    mana: ManaCost,
) -> LoweringResult<()> {
    let env = has_exact_keys(
        handler,
        &["handler_id", "schema_version", "event", "ability"],
        "class-level activation catalog handler",
    )?;
    require_version_one(&env["schema_version"], "class-level activation catalog handler")?;
    if exact_str(&env["event"], "class-level activation catalog event")? != "activate" {
        return Err(LoweringError::native(
            "class-level activation catalog handler event must be activate",
        ));
    }
    let obj = has_exact_keys(
        &env["ability"],
        &[
            "ability_id",
            "activation_conditions",
            "activation_limit",
            "builtin_semantic_key",
            "choices",
            "color_set_mana_output",
            "complex_symbols",
            "cost_text",
            "crew_threshold",
            "discard_source",
            "dynamic_mana_output",
            "effect_text",
            "energy_payment",
            "exile_source",
            "fixed_mana_outputs",
            "generic_reduction_per_legendary_creature",
            "library_search_types",
            "life_payment",
            "line_index",
            "loyalty_delta",
            "mana",
            "mana_ability",
            "mana_spend_restriction",
            "oracle_line",
            "sacrifice_source",
            "schema_version",
            "sorcery_speed",
            "tap_source",
            "target_schema",
            "uncompiled_costs",
            "untap_source",
            "zones",
        ],
        "class-level activation catalog ability",
    )?;
    require_version_one(&obj["schema_version"], "class-level activation catalog ability")?;
    if exact_str(&obj["ability_id"], "class-level catalog.ability_id")? != ability_id {
        return Err(LoweringError::native(
            "class-level activation catalog ability_id does not match handler",
        ));
    }
    if exact_u64(&obj["line_index"], "class-level catalog.line_index")? != line_index as u64 {
        return Err(LoweringError::native(
            "class-level activation catalog line_index does not match handler",
        ));
    }
    if exact_str(&obj["oracle_line"], "class-level catalog.oracle_line")? != oracle_line {
        return Err(LoweringError::native(
            "class-level activation catalog oracle_line does not match handler",
        ));
    }
    if exact_str(&obj["cost_text"], "class-level catalog.cost_text")? != cost_text {
        return Err(LoweringError::native(
            "class-level activation catalog cost_text does not match handler",
        ));
    }
    if checked_mana_vector(&obj["mana"], true, "class-level catalog.mana")? != mana {
        return Err(LoweringError::native(
            "class-level activation catalog mana does not match handler",
        ));
    }
    let _builtin = exact_nonempty_str(
        &obj["builtin_semantic_key"],
        "class-level catalog.builtin_semantic_key",
    )?;
    if exact_str(&obj["effect_text"], "class-level catalog.effect_text")?
        != format!("Level {level}")
    {
        return Err(LoweringError::native(
            "class-level activation catalog effect_text does not match level",
        ));
    }
    if !exact_bool(&obj["sorcery_speed"], "class-level catalog.sorcery_speed")? {
        return Err(LoweringError::native(
            "class-level activation catalog must require sorcery speed (CR 716.2a)",
        ));
    }
    if exact_bool(&obj["mana_ability"], "class-level catalog.mana_ability")? {
        return Err(LoweringError::native(
            "class-level activation catalog cannot be a mana ability",
        ));
    }
    let zones = exact_str_list(&obj["zones"], "class-level catalog.zones")?;
    if zones != ["battlefield"] {
        return Err(LoweringError::native(
            "class-level activation catalog zones must be [\"battlefield\"]",
        ));
    }
    for key in [
        "activation_limit",
        "color_set_mana_output",
        "crew_threshold",
        "dynamic_mana_output",
        "loyalty_delta",
        "mana_spend_restriction",
        "target_schema",
    ] {
        if !obj[key].is_null() {
            return Err(LoweringError::native(format!(
                "class-level activation catalog.{key} must be null"
            )));
        }
    }
    for key in [
        "choices",
        "complex_symbols",
        "fixed_mana_outputs",
        "library_search_types",
        "uncompiled_costs",
    ] {
        require_empty_array(&obj[key], &format!("class-level activation catalog.{key}"))?;
    }
    for key in [
        "discard_source",
        "exile_source",
        "sacrifice_source",
        "tap_source",
        "untap_source",
    ] {
        if exact_bool(&obj[key], &format!("class-level activation catalog.{key}"))? {
            return Err(LoweringError::native(format!(
                "class-level activation catalog.{key} must be false"
            )));
        }
    }
    for key in [
        "energy_payment",
        "life_payment",
        "generic_reduction_per_legendary_creature",
    ] {
        if exact_u64(&obj[key], &format!("class-level activation catalog.{key}"))? != 0 {
            return Err(LoweringError::native(format!(
                "class-level activation catalog.{key} must be 0"
            )));
        }
    }
    let conds = obj["activation_conditions"].as_array().ok_or_else(|| {
        LoweringError::native("class-level activation catalog.activation_conditions must be array")
    })?;
    if conds.len() != 1 {
        return Err(LoweringError::native(
            "class-level activation catalog must carry exactly one class_level_equals condition",
        ));
    }
    let cond = has_exact_keys(
        &conds[0],
        &["card_type", "kind", "minimum"],
        "class-level activation catalog condition",
    )?;
    if !cond["card_type"].is_null()
        || exact_str(&cond["kind"], "class-level catalog condition.kind")? != "class_level_equals"
        || exact_u64(&cond["minimum"], "class-level catalog condition.minimum")?
            != u64::from(level - 1)
    {
        return Err(LoweringError::native(
            "class-level activation catalog condition must match class_level_equals == level - 1",
        ));
    }
    Ok(())
}

fn has_class_component_scope_handler(ability: &AbilityIR) -> bool {
    ability.handlers.iter().any(|h| {
        if h.get("handler_id").and_then(Value::as_str) != Some(HANDLER_COMPONENT_SCOPE) {
            return false;
        }
        let designation = h
            .get("applicability")
            .and_then(|a| a.get("designation"))
            .and_then(Value::as_str)
            .or_else(|| {
                h.get("fragment")
                    .and_then(|f| f.get("value"))
                    .and_then(|v| v.get("applicability"))
                    .and_then(|a| a.get("designation"))
                    .and_then(Value::as_str)
            });
        designation == Some("class_level")
    })
}

/// Strictly validate `ability.static.component-scope.v1` for Class level gating.
pub fn validate_class_component_scope(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<ValidatedClassScope> {
    if ctx.record.layout != "class" {
        return Err(LoweringError::native(
            "class component scope requires class layout",
        ));
    }
    let handler = single_matching_handler(ability, HANDLER_COMPONENT_SCOPE).ok_or_else(|| {
        LoweringError::native(
            "class component scope requires exactly one ability.static.component-scope.v1 handler",
        )
    })?;
    if ability.handlers.len() != 1 {
        return Err(LoweringError::native("class scope must be the only handler"));
    }
    require_version_one(&handler["schema_version"], "class component scope")?;
    let obj = if let Some(fragment) = handler.get("fragment") {
        let envelope = has_exact_keys(
            handler,
            &["handler_id", "schema_version", "event", "fragment"],
            "class component scope",
        )?;
        if ability.event != EVENT_CHARACTERISTICS_EVALUATE
            || envelope["event"].as_str() != Some(EVENT_CHARACTERISTICS_EVALUATE)
        {
            return Err(LoweringError::native("class scope event mismatch"));
        }
        let frag_obj = has_exact_keys(fragment, &["kind", "value"], "class scope.fragment")?;
        if exact_str(&frag_obj["kind"], "class scope.fragment.kind")? != "static_component_scope" {
            return Err(LoweringError::native(
                "class scope fragment kind must be static_component_scope",
            ));
        }
        let inner = has_exact_keys(
            &frag_obj["value"],
            &[
                "schema_version",
                "parent_semantic_key",
                "child_semantic_keys",
                "keywords",
                "applicability",
            ],
            "class scope.fragment.value",
        )?;
        require_version_one(&inner["schema_version"], "class scope.fragment.value")?;
        inner
    } else {
        if ability.event != "continuous" {
            return Err(LoweringError::native("flat class scope requires continuous event"));
        }
        has_exact_keys(
            handler,
            &[
                "handler_id",
                "schema_version",
                "parent_semantic_key",
                "child_semantic_keys",
                "keywords",
                "applicability",
            ],
            "class component scope",
        )?
    };
    let parent_semantic_key = exact_nonempty_str(
        &obj["parent_semantic_key"],
        "class scope.parent_semantic_key",
    )?
    .to_string();
    let raw_children = exact_str_list(
        &obj["child_semantic_keys"],
        "class scope.child_semantic_keys",
    )?;
    let mut seen = BTreeSet::new();
    let mut child_semantic_keys = Vec::with_capacity(raw_children.len());
    for key in raw_children {
        if key.trim().is_empty() || !seen.insert(key) {
            return Err(LoweringError::native(
                "class scope.child_semantic_keys must be non-empty and unique",
            ));
        }
        child_semantic_keys.push(key.to_string());
    }
    let raw_keywords = exact_str_list(&obj["keywords"], "class scope.keywords")?;
    let keywords = raw_keywords.into_iter().map(str::to_string).collect();
    if child_semantic_keys.is_empty() {
        return Err(LoweringError::native(
            "class scope.child_semantic_keys cannot be empty",
        ));
    }

    let app = has_exact_keys(
        &obj["applicability"],
        &["kind", "designation", "minimum"],
        "class scope.applicability",
    )?;
    if exact_str(&app["kind"], "class scope.applicability.kind")?
        != "source_numeric_designation_at_least"
    {
        return Err(LoweringError::native(
            "class scope applicability kind must be source_numeric_designation_at_least",
        ));
    }
    if exact_str(&app["designation"], "class scope.applicability.designation")? != "class_level" {
        return Err(LoweringError::native(
            "class scope applicability designation must be class_level",
        ));
    }
    let min_u64 = exact_u64(&app["minimum"], "class scope.applicability.minimum")?;
    if min_u64 != 2 && min_u64 != 3 {
        return Err(LoweringError::native(format!(
            "class scope minimum level must be 2 or 3 (got {min_u64})"
        )));
    }
    Ok(ValidatedClassScope {
        minimum_level: min_u64 as u8,
        parent_semantic_key,
        child_semantic_keys,
        keywords,
    })
}

/// Strictly lower `ability.static.component-scope.v1` onto
/// `AbilityKind::ClassLevelScope { minimum_level, child_ability_ids }` (CR 716.2; schema-v6+).
pub fn lower_class_component_scope(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    scope: &ValidatedClassScope,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native("ClassLevelScope requires schema-v6"));
    }
    if ability.active_zone != "battlefield" {
        return Err(LoweringError::native(format!(
            "class component scope requires active_zone \"battlefield\" (got {:?})",
            ability.active_zone
        )));
    }
    if !ability.effects.is_empty()
        || !ability.modes.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.event_condition.is_some()
        || ability.destination.is_some()
        || ability.trigger_limit.is_some()
    {
        return Err(LoweringError::native(
            "class component scope must be an empty static shell without effects, modes, targets, costs, or trigger limits",
        ));
    }
    if !scope.keywords.is_empty() {
        return Err(LoweringError::native(format!(
            "class component scope does not support granted keywords ({:?}) yet",
            scope.keywords
        )));
    }
    if scope.parent_semantic_key != ability.key {
        return Err(LoweringError::native(format!(
            "class component scope parent_semantic_key ({:?}) must match ability key ({:?})",
            scope.parent_semantic_key, ability.key
        )));
    }
    for child_key in &scope.child_semantic_keys {
        if child_key == &ability.key {
            return Err(LoweringError::native(format!(
                "class component scope cannot reference itself ({child_key:?})"
            )));
        }
        let Some(child) = ctx.program.abilities.iter().find(|ab| ab.key == *child_key) else {
            return Err(LoweringError::native(format!(
                "class component scope references missing sibling ability {child_key:?}"
            )));
        };
        if child.resolved_face_id() != ability.resolved_face_id() {
            return Err(LoweringError::native(format!(
                "class component scope references another face {child_key:?}"
            )));
        }
        // EntryRule::ModifiesEntryCounters only runs at entry precommit.
        // Class replacements for ordinary placements (including player
        // counters) must not be projected as entry-only effects.
        if child.event == "counter.place" {
            return Err(LoweringError::native(
                "Class counter placement requires a level-aware non-entry replacement owner",
            ));
        }
        if has_class_component_scope_handler(child) {
            return Err(LoweringError::native(format!(
                "class component scope cannot gate another class component scope ({child_key:?})"
            )));
        }
    }
    Ok(AbilityKind::ClassLevelScope {
        minimum_level: scope.minimum_level,
        child_ability_ids: scope.child_semantic_keys.clone(),
    })
}

/// Strictly validate `permanent.class_level_changed.self` trigger condition (`level == 2 | 3`).
pub fn validate_class_level_change_trigger(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<u8> {
    if ctx.record.layout != "class" {
        return Err(LoweringError::native(
            "class level change trigger requires class layout",
        ));
    }
    let cond = ability.event_condition.as_ref().ok_or_else(|| {
        LoweringError::native("permanent.class_level_changed.self requires event_condition")
    })?;
    let obj = has_exact_keys(
        cond,
        &["field", "op", "value"],
        "class level change event_condition",
    )?;
    if exact_str(&obj["field"], "class trigger field")? != "level"
        || exact_str(&obj["op"], "class trigger op")? != "eq"
    {
        return Err(LoweringError::native(
            "class level change trigger requires field == \"level\" and op == \"eq\"",
        ));
    }
    let level = exact_u64(&obj["value"], "class trigger value")?;
    if level != 2 && level != 3 {
        return Err(LoweringError::native(format!(
            "class level change trigger value must be 2 or 3 (got {level})"
        )));
    }
    Ok(level as u8)
}

/// Strictly lower `permanent.class_level_changed.self` onto existing
/// `TriggerEvent::SelfClassLevelChanged { level }` (CR 716.2a; schema-v6+ only).
///
/// Returns `Ok(None)` when `ability.event != EVENT_CLASS_LEVEL_CHANGED_SELF`.
pub fn lower_class_level_change_trigger(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != EVENT_CLASS_LEVEL_CHANGED_SELF {
        return Ok(None);
    }
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "permanent.class_level_changed.self trigger (TriggerEvent::SelfClassLevelChanged) requires schema-v6",
        ));
    }
    let level = validate_class_level_change_trigger(ctx, ability)?;
    if ability.active_zone != "battlefield" {
        return Err(LoweringError::native(
            "permanent.class_level_changed.self trigger requires active_zone \"battlefield\"",
        ));
    }
    if ability.trigger_limit.is_some() {
        return Err(LoweringError::native(
            "permanent.class_level_changed.self trigger does not accept trigger_limit",
        ));
    }
    if !ability.handlers.is_empty() {
        return Err(LoweringError::native(
            "permanent.class_level_changed.self trigger cannot carry handlers",
        ));
    }
    Ok(Some(AbilityKind::Triggered {
        event: TriggerEvent::SelfClassLevelChanged { level },
    }))
}

// ---------------------------------------------------------------------------
// Prototype (CR 702.160)
// ---------------------------------------------------------------------------

/// Validate the single-face header of a `prototype` artifact creature.
pub fn validate_prototype_header<'a>(
    record: &'a CardRecord,
    program: &'a CardProgram,
    schema_version: u16,
) -> LoweringResult<ValidatedFaceHeader<'a>> {
    let face = validate_single_front_face(record, program, schema_version, "prototype")?;
    let ctx = LoweringContext::new(record, program, schema_version);
    let parsed = parse_face_header(&ctx, face, "prototype")?;
    if !parsed.is_creature {
        return Err(LoweringError::native(
            "prototype layout requires a Creature card header",
        ));
    }
    if parsed.mana_cost.is_none() || !parsed.complex_symbols.is_empty() {
        return Err(LoweringError::native(
            "prototype layout requires a fixed ordinary non-empty mana cost",
        ));
    }
    Ok(parsed)
}

/// Strictly validate `ability.static.prototype.v1` closed handler schema.
pub fn validate_prototype_handler(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<ValidatedPrototypeSpec> {
    if ctx.record.layout != "prototype" && ctx.record.layout != "normal" {
        return Err(LoweringError::native(
            "prototype handler requires prototype or normal layout",
        ));
    }
    if !ability.has_capability(CAP_PROTOTYPE) {
        return Err(LoweringError::native(
            "prototype handler requires casting.prototype.characteristics capability",
        ));
    }
    if ability.event != EVENT_CHARACTERISTICS_EVALUATE || ability.active_zone != "all" {
        return Err(LoweringError::native(
            "prototype ability must have event \"characteristics.evaluate\" and active_zone \"all\"",
        ));
    }
    if !ability.effects.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
    {
        return Err(LoweringError::native(
            "prototype static ability cannot carry effects, target_schema, or cost_schema",
        ));
    }
    let handler = single_matching_handler(ability, HANDLER_PROTOTYPE).ok_or_else(|| {
        LoweringError::native("prototype requires exactly one ability.static.prototype.v1 handler")
    })?;
    let obj = has_exact_keys(
        handler,
        &[
            "handler_id",
            "schema_version",
            "event",
            FIELD_REQUIRES_COMPLETE_PROGRAM,
            "prototype",
        ],
        "prototype handler",
    )?;
    require_version_one(&obj["schema_version"], "prototype handler")?;
    if exact_str(&obj["event"], "prototype handler.event")? != EVENT_CHARACTERISTICS_EVALUATE {
        return Err(LoweringError::native(
            "prototype handler event must be characteristics.evaluate",
        ));
    }
    if !exact_bool(
        &obj[FIELD_REQUIRES_COMPLETE_PROGRAM],
        "prototype requires_complete_card_program",
    )? {
        return Err(LoweringError::native(
            "prototype requires requires_complete_card_program == true",
        ));
    }

    let proto = has_exact_keys(
        &obj["prototype"],
        &["schema_version", "mana_cost", "power", "toughness"],
        "prototype descriptor",
    )?;
    require_version_one(&proto["schema_version"], "prototype descriptor")?;
    let mana_text = exact_nonempty_str(&proto["mana_cost"], "prototype.mana_cost")?;
    let mana = parse_ordinary_mana_cost(mana_text, "prototype.mana_cost")?;
    let power = exact_i32(&proto["power"], "prototype.power")?;
    let toughness = exact_i32(&proto["toughness"], "prototype.toughness")?;
    if power < 0 || toughness < 0 {
        return Err(LoweringError::native(
            "prototype requires nonnegative exact power and toughness",
        ));
    }
    let mana_value = mana_cost_value(mana)?;
    let colors = derive_mana_colors(mana, None);
    Ok(ValidatedPrototypeSpec {
        mana,
        mana_value,
        colors,
        power,
        toughness,
    })
}

/// Build and validate `CastPermission::Prototype` losslessly from a `ValidatedPrototypeSpec`.
pub fn build_prototype_cast_permission(
    spec: &ValidatedPrototypeSpec,
) -> LoweringResult<CastPermission> {
    let permission = CastPermission::Prototype {
        mana: spec.mana,
        power: spec.power,
        toughness: spec.toughness,
        colors: spec.colors.clone(),
    };
    permission.validate().map_err(LoweringError::native)?;
    Ok(permission)
}

// ---------------------------------------------------------------------------
// Mutate (CR 702.140)
// ---------------------------------------------------------------------------

/// Validate the single-face header of a `mutate` creature (CR 702.140).
pub fn validate_mutate_header<'a>(
    record: &'a CardRecord,
    program: &'a CardProgram,
    schema_version: u16,
) -> LoweringResult<ValidatedFaceHeader<'a>> {
    let face = validate_single_front_face(record, program, schema_version, "mutate")?;
    let ctx = LoweringContext::new(record, program, schema_version);
    let parsed = parse_face_header(&ctx, face, "mutate")?;
    if !parsed.is_creature {
        return Err(LoweringError::native(
            "mutate layout requires a Creature card header",
        ));
    }
    if parsed.mana_cost.is_none() || !parsed.complex_symbols.is_empty() {
        return Err(LoweringError::native(
            "mutate layout requires a fixed ordinary non-empty printed mana cost",
        ));
    }
    Ok(parsed)
}

/// Strictly validate `ability.static.mutate.v1`, preserving both ordinary and two-color hybrid
/// costs using existing `ManaCost` + `ExtendedManaCost` (`SpecialManaSymbol::Hybrid`).
pub fn validate_mutate_handler(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<ValidatedMutateSpec> {
    if ctx.record.layout != "mutate" {
        return Err(LoweringError::native(
            "mutate handler requires mutate layout",
        ));
    }
    if !ability.has_capability(CAP_MUTATE) {
        return Err(LoweringError::native(
            "mutate handler requires casting.mutate.fixed_mana capability",
        ));
    }
    if !ability.effects.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
    {
        return Err(LoweringError::native(
            "mutate static handler cannot carry effects, target_schema, or cost_schema",
        ));
    }
    let handler = single_matching_handler(ability, HANDLER_MUTATE).ok_or_else(|| {
        LoweringError::native("mutate requires exactly one ability.static.mutate.v1 handler")
    })?;
    let obj = allow_keys(
        handler,
        &[
            "handler_id",
            "schema_version",
            "mana_cost",
            "event",
            FIELD_REQUIRES_COMPLETE_PROGRAM,
            "mutate",
            "fragment",
        ],
        "mutate handler",
    )?;
    let spec_obj = if let Some(fragment) = obj.get("fragment") {
        let frag_obj = has_exact_keys(fragment, &["kind", "value"], "mutate.fragment")?;
        if exact_str(&frag_obj["kind"], "mutate.fragment.kind")? != "mutate" {
            return Err(LoweringError::native(
                "mutate fragment kind must be \"mutate\"",
            ));
        }
        has_exact_keys(
            &frag_obj["value"],
            &["schema_version", "mana_cost"],
            "mutate.fragment.value",
        )?
    } else if let Some(nested) = obj.get("mutate") {
        has_exact_keys(
            nested,
            &["schema_version", "mana_cost"],
            "mutate descriptor",
        )?
    } else {
        require_keys(handler, &["schema_version", "mana_cost"], "mutate handler")?
    };
    require_version_one(&spec_obj["schema_version"], "mutate descriptor")?;
    let mana_cost_text =
        exact_nonempty_str(&spec_obj["mana_cost"], "mutate.mana_cost")?.to_string();
    let (mana, extended_mana) = parse_ordinary_or_hybrid_mana_cost(&mana_cost_text, "mutate")?;
    Ok(ValidatedMutateSpec {
        mana_cost_text,
        mana,
        extended_mana,
    })
}

/// Build and validate `CastPermission::Mutate` losslessly from a `ValidatedMutateSpec`.
pub fn build_mutate_cast_permission(
    spec: &ValidatedMutateSpec,
) -> LoweringResult<CastPermission> {
    let permission = CastPermission::Mutate {
        mana: spec.mana,
        extended_mana: spec.extended_mana.clone(),
    };
    permission.validate().map_err(LoweringError::native)?;
    Ok(permission)
}

/// Strictly validate `permanent.mutated.self` trigger envelope.
pub fn validate_mutate_trigger(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<()> {
    // CR 702.140: the permanent being mutated need not have its own
    // mutate cost. Only the separate cast-permission owner accepts that cost.
    let ordinary_observer = ctx.schema_version >= 6 && ctx.record.layout == "normal"
        && crate::lowering::input::parse_type_line(&ctx.record.type_line).1.iter().any(|ty| ty == "creature")
        && ability.event == EVENT_MUTATED_SELF && ability.handlers.is_empty()
        && ability.cost_schema.is_none() && ability.destination.is_none() && ability.modes.is_empty()
        && ability.trigger_limit.is_none() && ability.has_coverage("current_ability_fragment_required")
        && ability.has_coverage("trigger-event-normalized-public-action")
        && ability.has_capability("trigger.event.normalized_public_action")
        && ability.has_capability("trigger.placement.apnap")
        && matches!(ability.effects.as_slice(), [effect] if
            (ability.target_schema.is_none() && ability.has_capability("counter.producer.fixed_event_trigger")
                && effect == &serde_json::json!({"op":"place_counters","source":"$source",
                    "card":"$source.zone_object","counter":"+1/+1","amount":1}))
            || (ability.has_capability("trigger.effect.fixed_event")
                && ability.has_capability("target.revalidate_resolution")
                && ability.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn")
                && ability.target_schema.as_ref() == Some(&serde_json::json!({
                    "categories":["permanent"],"controller_relation":"opponent","count":1,
                    "types_any":["creature"],"zones":["battlefield"]}))
                && effect == &serde_json::json!({"op":"modify_stats_until_end_of_turn","card":"$target.0",
                    "power":-2,"toughness":-2})));
    if ctx.record.layout != "mutate" && !ordinary_observer {
        return Err(LoweringError::native(
            "permanent.mutated.self trigger requires a mutate layout or a closed creature observer",
        ));
    }
    if ability.active_zone != "battlefield" {
        return Err(LoweringError::native(
            "permanent.mutated.self trigger must have active_zone \"battlefield\"",
        ));
    }
    if ability.event_condition.is_some() {
        return Err(LoweringError::native(
            "permanent.mutated.self trigger does not accept event_condition",
        ));
    }
    Ok(())
}

/// Strictly lower `permanent.mutated.self` onto existing `TriggerEvent::SelfMutated`.
///
/// Intended for trigger-lowering dispatch once `events/occurrences.rs` matches
/// `TriggerEvent::SelfMutated` (and `Card.merged_cards` / `Operation::MutateMerge` exist).
/// Returns `Ok(None)` when `schema_version < 6` or `ability.event != EVENT_MUTATED_SELF`.
pub fn lower_mutate_trigger_event(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<TriggerEvent>> {
    if ctx.schema_version < 6 || ability.event != EVENT_MUTATED_SELF {
        return Ok(None);
    }
    validate_mutate_trigger(ctx, ability)?;
    Ok(Some(TriggerEvent::SelfMutated))
}

// ---------------------------------------------------------------------------
// Case (CR 719)
// ---------------------------------------------------------------------------

/// Validate the single-face header of a `case` enchantment (CR 719).
pub fn validate_case_header<'a>(
    record: &'a CardRecord,
    program: &'a CardProgram,
    schema_version: u16,
) -> LoweringResult<ValidatedFaceHeader<'a>> {
    let face = validate_single_front_face(record, program, schema_version, "case")?;
    let ctx = LoweringContext::new(record, program, schema_version);
    let parsed = parse_face_header(&ctx, face, "case")?;
    if !parsed.card_types.contains(&CardType::Enchantment)
        || !parsed.subtypes.iter().any(|s| s == "case")
    {
        return Err(LoweringError::native(
            "case layout requires an Enchantment — Case header",
        ));
    }
    if parsed.mana_cost.is_none() || !parsed.complex_symbols.is_empty() {
        return Err(LoweringError::native(
            "case layout requires a fixed ordinary non-empty mana cost",
        ));
    }
    Ok(parsed)
}

/// Fail-closed gate documenting the minimal V6 artifact additions required for `case` (CR 719).
pub fn ensure_case_fits_current_card_definition(
    _header: &ValidatedFaceHeader<'_>,
) -> LoweringResult<()> {
    Err(LoweringError::native(format!(
        "case layout (CR 719) requires: {}",
        case_missing_ast_summary()
    )))
}

// ---------------------------------------------------------------------------
// Flip (CR 710)
// ---------------------------------------------------------------------------

/// Validate the exact two-face envelope of a `flip` card (CR 710).
///
/// The unflipped face carries printed mana cost; the flipped bottom face carries no mana cost.
pub fn validate_flip_faces<'a>(
    record: &'a CardRecord,
    program: &'a CardProgram,
    schema_version: u16,
) -> LoweringResult<ValidatedFlipCard<'a>> {
    if schema_version < 6 {
        return Err(LoweringError::native("flip layout requires schema-v6"));
    }
    if record.layout != "flip" {
        return Err(LoweringError::native(format!(
            "expected flip layout (got {:?})",
            record.layout
        )));
    }
    let (top_face, bottom_face) = validate_two_named_faces(record, program, "flip")?;
    let ctx = LoweringContext::new(record, program, schema_version);
    let unflipped = parse_face_header(&ctx, top_face, "flip unflipped face")?;
    let (_bs, bottom_raw_types, mut bottom_subtypes) = parse_type_line(&bottom_face.type_line);
    let bottom_card_types = ctx.parse_card_types(&bottom_raw_types)?;
    if bottom_card_types.is_empty() {
        return Err(LoweringError::native(
            "flip bottom face has empty card types",
        ));
    }
    bottom_subtypes.sort();
    bottom_subtypes.dedup();
    let is_creature = bottom_card_types.contains(&CardType::Creature);
    let power = parse_optional_stat(bottom_face.power.as_deref(), "flip bottom face.power")?;
    let toughness = parse_optional_stat(
        bottom_face.toughness.as_deref(),
        "flip bottom face.toughness",
    )?;
    if is_creature && (power.is_none() || toughness.is_none()) {
        return Err(LoweringError::native(
            "flip bottom creature face requires exact integer power and toughness",
        ));
    }
    let flipped = ValidatedFaceHeader {
        face: bottom_face,
        is_land: bottom_card_types.contains(&CardType::Land),
        is_spell_form: bottom_card_types.contains(&CardType::Instant)
            || bottom_card_types.contains(&CardType::Sorcery),
        card_types: bottom_card_types,
        subtypes: bottom_subtypes,
        is_creature,
        mana_cost: None,
        extended_mana: None,
        complex_symbols: Vec::new(),
        colors: unflipped.colors.clone(),
        power,
        toughness,
    };
    Ok(ValidatedFlipCard { unflipped, flipped })
}

/// Fail-closed gate documenting the minimal V6 artifact additions required for `flip` (CR 710).
pub fn ensure_flip_fits_current_card_definition(
    flip: &ValidatedFlipCard<'_>,
) -> LoweringResult<()> {
    Err(LoweringError::native(format!(
        "flip layout (CR 710, secondary face {:?}) requires CardDefinition.faces, Card.flipped, and Operation::FlipSource",
        flip.flipped.face.name
    )))
}

// ---------------------------------------------------------------------------
// Ordering-independent two-face identity & readiness helpers
// ---------------------------------------------------------------------------

/// Verified ordering-independent pairing of a two-face card's printed primary and
/// secondary faces with the matching compiled `program.faces` entries.
///
/// Corpus captures sort `program.faces` alphabetically (~50% reversed relative to
/// `record.faces`), so callers must never assume `program.faces[0]` is primary.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct NamedTwoFacePair<'a> {
    pub primary: &'a FaceIR,
    pub secondary: &'a FaceIR,
}

/// Pure face-level readiness classification distinguishing cards whose only blocker is
/// primary-face identity resolution from cards carrying unlowered secondary-face
/// abilities, unlowered secondary-face oracle text (matching `mod.rs`'s check on
/// `program.faces[].oracle_text`), or residuals.
#[derive(Clone, Debug, PartialEq)]
pub struct TwoFaceReadinessAudit<'a> {
    pub primary_face_id: &'a str,
    pub secondary_face_id: &'a str,
    pub primary_abilities: Vec<&'a AbilityIR>,
    pub secondary_abilities: Vec<&'a AbilityIR>,
    pub ambiguous_abilities: Vec<&'a AbilityIR>,
    pub secondary_has_oracle_text: bool,
    pub secondary_residual_count: usize,
    pub primary_residual_count: usize,
}

impl<'a> TwoFaceReadinessAudit<'a> {
    /// True iff no ability lacks a verified face and the secondary face has zero
    /// compiled abilities, zero unlowered oracle text, and zero residuals.
    pub fn is_face_identity_only(&self) -> bool {
        self.ambiguous_abilities.is_empty()
            && self.secondary_abilities.is_empty()
            && !self.secondary_has_oracle_text
            && self.secondary_residual_count == 0
    }

    /// True iff both faces have zero residuals, no ability is ambiguous, and the
    /// secondary face carries compiled ability IR ready for dual-face lowering.
    pub fn has_clean_secondary_abilities(&self) -> bool {
        self.ambiguous_abilities.is_empty()
            && !self.secondary_abilities.is_empty()
            && self.secondary_residual_count == 0
            && self.primary_residual_count == 0
    }
}

/// Resolve a two-face card's verified `(primary, secondary)` program faces independent
/// of `program.faces` ordering.
pub fn resolve_two_face_pair<'a>(
    record: &'a CardRecord,
    program: &'a CardProgram,
) -> LoweringResult<NamedTwoFacePair<'a>> {
    let (primary, secondary) = validate_two_named_faces(record, program, &record.layout)?;
    Ok(NamedTwoFacePair { primary, secondary })
}

/// Resolve only the verified primary program face for a named two-face layout
/// (suitable for `mod.rs::validate_multi_face_header` on `"split"` and `"prepare"`).
pub fn resolve_named_primary_face<'a>(
    record: &'a CardRecord,
    program: &'a CardProgram,
) -> LoweringResult<&'a FaceIR> {
    resolve_two_face_pair(record, program).map(|pair| pair.primary)
}

/// Partition abilities and residuals across a verified two-face pair without mutating
/// state or silently dropping secondary-face rules.
pub fn audit_two_face_readiness<'a>(
    pair: NamedTwoFacePair<'a>,
    program: &'a CardProgram,
) -> TwoFaceReadinessAudit<'a> {
    let primary_face_id = pair.primary.face_id.trim();
    let secondary_face_id = pair.secondary.face_id.trim();
    let mut primary_abilities = Vec::new();
    let mut secondary_abilities = Vec::new();
    let mut ambiguous_abilities = Vec::new();

    for ability in &program.abilities {
        match ability.resolved_face_id() {
            Some(fid) if fid == primary_face_id => primary_abilities.push(ability),
            Some(fid) if fid == secondary_face_id => secondary_abilities.push(ability),
            _ => ambiguous_abilities.push(ability),
        }
    }

    let mut primary_residual_count = 0usize;
    let mut secondary_residual_count = 0usize;
    for residual in &program.residuals {
        if let Some(fid) = residual
            .get("face_id")
            .and_then(Value::as_str)
            .map(str::trim)
        {
            if fid == primary_face_id {
                primary_residual_count += 1;
            } else if fid == secondary_face_id {
                secondary_residual_count += 1;
            }
        }
    }

    TwoFaceReadinessAudit {
        primary_face_id,
        secondary_face_id,
        primary_abilities,
        secondary_abilities,
        ambiguous_abilities,
        secondary_has_oracle_text: !pair.secondary.oracle_text.trim().is_empty(),
        secondary_residual_count,
        primary_residual_count,
    }
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

fn validate_single_front_face<'a>(
    record: &'a CardRecord,
    program: &'a CardProgram,
    schema_version: u16,
    expected_layout: &str,
) -> LoweringResult<&'a FaceIR> {
    if schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{expected_layout} layout requires schema-v6"
        )));
    }
    if record.layout != expected_layout {
        return Err(LoweringError::native(format!(
            "expected {expected_layout} layout (got {:?})",
            record.layout
        )));
    }
    if !record.faces.is_empty() || program.faces.len() != 1 || program.faces[0].face_id != "front" {
        return Err(LoweringError::native(format!(
            "{expected_layout} layout requires a single front face with empty printed faces"
        )));
    }
    Ok(&program.faces[0])
}

fn validate_two_named_faces<'a>(
    record: &'a CardRecord,
    program: &'a CardProgram,
    label: &str,
) -> LoweringResult<(&'a FaceIR, &'a FaceIR)> {
    if record.faces.len() != 2 || program.faces.len() != 2 {
        return Err(LoweringError::native(format!(
            "{label} requires exactly 2 printed faces and 2 program faces (got {}, {})",
            record.faces.len(),
            program.faces.len()
        )));
    }
    let (left_name, right_name) = record.name.split_once(" // ").ok_or_else(|| {
        LoweringError::native(format!(
            "{label} card name {:?} must contain \" // \"",
            record.name
        ))
    })?;
    let left_name = left_name.trim();
    let right_name = right_name.trim();
    if left_name.is_empty() || right_name.is_empty() || left_name == right_name {
        return Err(LoweringError::native(format!(
            "{label} card name {:?} must have two distinct face names",
            record.name
        )));
    }

    let r0 = &record.faces[0];
    let r1 = &record.faces[1];
    if r0.name.trim() != left_name || r1.name.trim() != right_name {
        return Err(LoweringError::native(format!(
            "{label} printed faces ({:?}, {:?}) do not match card name ({left_name:?}, {right_name:?})",
            r0.name, r1.name
        )));
    }

    let mut rec_ids = BTreeSet::new();
    let mut prog_ids = BTreeSet::new();
    for face in &record.faces {
        let fid = face.face_id.trim();
        if fid.is_empty() || !rec_ids.insert(fid) {
            return Err(LoweringError::native(format!(
                "{label} has empty or duplicate printed face_id {:?}",
                face.face_id
            )));
        }
    }
    for face in &program.faces {
        let fid = face.face_id.trim();
        if fid.is_empty() || !prog_ids.insert(fid) {
            return Err(LoweringError::native(format!(
                "{label} has empty or duplicate program face_id {:?}",
                face.face_id
            )));
        }
    }
    if rec_ids != prog_ids {
        return Err(LoweringError::native(format!(
            "{label} printed face_ids {rec_ids:?} do not match program face_ids {prog_ids:?}"
        )));
    }

    let p0 = program
        .faces
        .iter()
        .find(|f| f.face_id == r0.face_id && f.name.trim() == left_name)
        .ok_or_else(|| {
            LoweringError::native(format!(
                "{label} program is missing matching first face {left_name:?}"
            ))
        })?;
    let p1 = program
        .faces
        .iter()
        .find(|f| f.face_id == r1.face_id && f.name.trim() == right_name)
        .ok_or_else(|| {
            LoweringError::native(format!(
                "{label} program is missing matching second face {right_name:?}"
            ))
        })?;
    Ok((p0, p1))
}

fn parse_face_header<'a>(
    ctx: &LoweringContext<'_>,
    face: &'a FaceIR,
    label: &str,
) -> LoweringResult<ValidatedFaceHeader<'a>> {
    if face.name.trim().is_empty() || face.type_line.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{label} is missing name or type_line"
        )));
    }
    let (supertypes, raw_types, mut subtypes) = parse_type_line(&face.type_line);
    if !supertypes
        .iter()
        .all(|s| matches!(s.as_str(), "basic" | "legendary" | "snow" | "world"))
    {
        return Err(LoweringError::native(format!(
            "{label} carries unsupported supertype(s) {supertypes:?}"
        )));
    }
    let card_types = ctx.parse_card_types(&raw_types)?;
    if card_types.is_empty() {
        return Err(LoweringError::native(format!(
            "{label} has empty card types"
        )));
    }
    subtypes.sort();
    subtypes.dedup();

    let is_land = card_types.contains(&CardType::Land);
    let is_creature = card_types.contains(&CardType::Creature);
    let is_spell_form =
        card_types.contains(&CardType::Instant) || card_types.contains(&CardType::Sorcery);

    let printed_face = ctx
        .record
        .faces
        .iter()
        .find(|rf| rf.face_id == face.face_id);
    let raw_mana = face
        .mana_cost
        .as_deref()
        .filter(|s| !s.trim().is_empty())
        .or_else(|| {
            printed_face
                .and_then(|rf| rf.mana_cost.as_deref())
                .filter(|s| !s.trim().is_empty())
        })
        .unwrap_or("")
        .trim();
    if is_land && !raw_mana.is_empty() {
        return Err(LoweringError::native(format!(
            "{label} land cannot carry a mana cost"
        )));
    }
    if !is_land && raw_mana.is_empty() {
        return Err(LoweringError::native(format!(
            "{label} nonland requires a non-empty mana cost"
        )));
    }

    let (parsed_cost, complex_symbols) =
        parse_printed_mana_cost((!raw_mana.is_empty()).then_some(raw_mana))?;
    let mana_cost = (!is_land).then_some(parsed_cost);
    let extended_mana = if !complex_symbols.is_empty()
        && complex_symbols.iter().all(|s| {
            let mut parts = s.split('/');
            matches!((parts.next(), parts.next(), parts.next()), (Some(l), Some(r), None)
                if l != "2" && r != "P" && mana_color_from_symbol(l).is_some() && mana_color_from_symbol(r).is_some())
        }) {
        parse_ordinary_or_hybrid_mana_cost(raw_mana, label)?.1
    } else {
        None
    };

    let colors = if !face.colors.is_empty() {
        LoweringContext::parse_colors(&face.colors, false)?
    } else if let Some(rf) = printed_face.filter(|rf| !rf.colors.is_empty()) {
        LoweringContext::parse_colors(&rf.colors, false)?
    } else {
        derive_mana_colors(parsed_cost, extended_mana.as_ref())
    };

    let raw_power = face
        .power
        .as_deref()
        .filter(|s| !s.trim().is_empty())
        .or_else(|| {
            printed_face
                .and_then(|rf| rf.power.as_deref())
                .filter(|s| !s.trim().is_empty())
        });
    let raw_toughness = face
        .toughness
        .as_deref()
        .filter(|s| !s.trim().is_empty())
        .or_else(|| {
            printed_face
                .and_then(|rf| rf.toughness.as_deref())
                .filter(|s| !s.trim().is_empty())
        });
    let power = parse_optional_stat(raw_power, &format!("{label}.power"))?;
    let toughness = parse_optional_stat(raw_toughness, &format!("{label}.toughness"))?;
    if is_creature && (power.is_none() || toughness.is_none()) {
        return Err(LoweringError::native(format!(
            "{label} creature requires exact integer power and toughness"
        )));
    }

    Ok(ValidatedFaceHeader {
        face,
        card_types,
        subtypes,
        is_land,
        is_spell_form,
        is_creature,
        mana_cost,
        extended_mana,
        complex_symbols,
        colors,
        power,
        toughness,
    })
}

fn parse_optional_stat(raw: Option<&str>, label: &str) -> LoweringResult<Option<i32>> {
    match raw.map(str::trim).filter(|s| !s.is_empty()) {
        None => Ok(None),
        Some(text) => text.parse::<i32>().map(Some).map_err(|_| {
            LoweringError::native(format!(
                "{label} requires a fixed integer value (got {text:?})"
            ))
        }),
    }
}

fn parse_unique_wubrg(raw_colors: &[&str], label: &str) -> LoweringResult<Vec<ManaColor>> {
    let mut out = Vec::with_capacity(raw_colors.len());
    let mut seen = BTreeSet::new();
    for sym in raw_colors {
        let color = match *sym {
            "W" => ManaColor::White,
            "U" => ManaColor::Blue,
            "B" => ManaColor::Black,
            "R" => ManaColor::Red,
            "G" => ManaColor::Green,
            other => {
                return Err(LoweringError::native(format!(
                    "{label} expects unique W/U/B/R/G color symbol (got {other:?})"
                )));
            }
        };
        if !seen.insert(color) {
            return Err(LoweringError::native(format!(
                "{label} contains duplicate color {sym:?}"
            )));
        }
        out.push(color);
    }
    Ok(out)
}

fn has_handler(ability: &AbilityIR, handler_id: &str) -> bool {
    ability
        .handlers
        .iter()
        .any(|h| h.get("handler_id").and_then(Value::as_str) == Some(handler_id))
}

fn single_matching_handler<'a>(ability: &'a AbilityIR, handler_id: &str) -> Option<&'a Value> {
    let mut matches = ability
        .handlers
        .iter()
        .filter(|h| h.get("handler_id").and_then(Value::as_str) == Some(handler_id));
    let first = matches.next()?;
    if matches.next().is_some() {
        return None;
    }
    Some(first)
}

fn is_aftermath_lifecycle_ability(ability: &AbilityIR) -> bool {
    ability.event == EVENT_CAST_COST
        && ability.handlers.iter().any(|h| {
            h.get("handler_id").and_then(Value::as_str) == Some(HANDLER_FIXED_CAST_LIFECYCLE)
                && h.get("lifecycle")
                    .and_then(|l| l.get("kind"))
                    .and_then(Value::as_str)
                    == Some("aftermath")
        })
}

fn validate_ab_id_and_line<'a>(
    spec: &'a Map<String, Value>,
    label: &str,
) -> LoweringResult<(usize, &'a str)> {
    let line_index = exact_u64(&spec["line_index"], label)?;
    let ability_id = exact_str(&spec["ability_id"], label)?;
    let line = line_index
        .checked_add(1)
        .ok_or_else(|| LoweringError::native(format!("{label} line_index overflow")))?;
    if ability_id != format!("ab{line}") {
        return Err(LoweringError::native(format!(
            "{label} ability_id {ability_id:?} does not match line_index {line_index}"
        )));
    }
    let oracle_line = exact_nonempty_str(&spec["oracle_line"], label)?;
    let idx = usize::try_from(line_index)
        .map_err(|_| LoweringError::native(format!("{label} line_index exceeds usize")))?;
    Ok((idx, oracle_line))
}

fn verify_face_source_line(
    face: &FaceIR,
    line_index: usize,
    oracle_line: &str,
    label: &str,
) -> LoweringResult<()> {
    let actual = face.oracle_text.lines().nth(line_index).ok_or_else(|| {
        LoweringError::native(format!(
            "{label} line_index {line_index} out of bounds for face {:?}",
            face.face_id
        ))
    })?;
    if actual.trim() != oracle_line.trim() {
        return Err(LoweringError::native(format!(
            "{label} oracle_line {oracle_line:?} does not match face {:?} line {line_index} ({actual:?})",
            face.face_id
        )));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn mana(generic: u16, colored: [u16; 6]) -> ManaCost {
        ManaCost { generic, colored }
    }

    fn single_face_record(
        layout: &str,
        name: &str,
        type_line: &str,
        mana_cost: &str,
        power: Option<&str>,
        toughness: Option<&str>,
    ) -> (CardRecord, CardProgram) {
        let record = CardRecord {
            oracle_id: "oracle-1".to_string(),
            name: name.to_string(),
            layout: layout.to_string(),
            type_line: type_line.to_string(),
            mana_cost: Some(mana_cost.to_string()),
            power: power.map(str::to_string),
            toughness: toughness.map(str::to_string),
            ..CardRecord::default()
        };
        let program = CardProgram {
            oracle_id: "oracle-1".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                name: name.to_string(),
                type_line: type_line.to_string(),
                mana_cost: Some(mana_cost.to_string()),
                power: power.map(str::to_string),
                toughness: toughness.map(str::to_string),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        (record, program)
    }

    fn two_face_record(
        layout: &str,
        left: FaceIR,
        right: FaceIR,
        keywords: Vec<&str>,
    ) -> (CardRecord, CardProgram) {
        let full_name = format!("{} // {}", left.name, right.name);
        let record = CardRecord {
            oracle_id: "oracle-2".to_string(),
            name: full_name,
            layout: layout.to_string(),
            keywords: keywords.into_iter().map(str::to_string).collect(),
            faces: vec![left.clone(), right.clone()],
            ..CardRecord::default()
        };
        let program = CardProgram {
            oracle_id: "oracle-2".to_string(),
            faces: vec![left, right],
            ..CardProgram::default()
        };
        (record, program)
    }

    #[test]
    fn layout_predicates_match_expected_sets() {
        for layout in [
            "split",
            "prepare",
            "class",
            "prototype",
            "mutate",
            "case",
            "flip",
        ] {
            assert!(is_extra_layout(layout));
        }
        assert!(!is_extra_layout("normal"));
        assert!(!is_extra_layout("leveler"));
        assert!(!is_extra_layout("meld"));
        assert!(is_extra_single_face_layout("class"));
        assert!(is_extra_single_face_layout("prototype"));
        assert!(is_extra_single_face_layout("mutate"));
        assert!(is_extra_single_face_layout("case"));
        assert!(!is_extra_single_face_layout("split"));
        assert!(!is_extra_single_face_layout("prepare"));
        assert!(!is_extra_single_face_layout("flip"));
    }

    #[test]
    fn split_plain_validates_and_rolls_up_cr709_characteristics() {
        let left = FaceIR {
            face_id: "Assure".to_string(),
            name: "Assure".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{G/W}{G/W}".to_string()),
            colors: vec!["G".to_string(), "W".to_string()],
            ..FaceIR::default()
        };
        let right = FaceIR {
            face_id: "Assemble".to_string(),
            name: "Assemble".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{4}{G}{W}".to_string()),
            colors: vec!["G".to_string(), "W".to_string()],
            oracle_text: "Create three 2/2 green and white Elf Knight creature tokens.".to_string(),
            ..FaceIR::default()
        };
        let (record, program) = two_face_record("split", left, right, vec![]);
        let parsed = validate_split_faces(&record, &program, 6).unwrap();
        assert_eq!(parsed.subfamily, SplitSubfamily::Plain);
        let (types, colors, mv) =
            combine_split_characteristics(&parsed.left, &parsed.right).unwrap();
        assert_eq!(types, vec![CardType::Instant]);
        assert_eq!(colors, vec![ManaColor::White, ManaColor::Green]);
        assert_eq!(mv, 8);
        assert!(ensure_split_fits_current_card_definition(&parsed, &program).is_err());
    }

    #[test]
    fn split_aftermath_lowers_to_existing_cast_permission() {
        let left = FaceIR {
            face_id: "Heaven".to_string(),
            name: "Heaven".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{X}{G}".to_string()),
            ..FaceIR::default()
        };
        let right = FaceIR {
            face_id: "Earth".to_string(),
            name: "Earth".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{X}{R}{R}".to_string()),
            oracle_text: "Aftermath\nEarth deals X damage to each creature without flying."
                .to_string(),
            keywords: vec!["Aftermath".to_string()],
            ..FaceIR::default()
        };
        let (record, mut program) = two_face_record("split", left, right, vec!["Aftermath"]);
        let ability = AbilityIR {
            key: "static:Earth:n1".to_string(),
            ability_id: "ab1".to_string(),
            face_id: Some("Earth".to_string()),
            event: EVENT_CAST_COST.to_string(),
            active_zone: "all".to_string(),
            capability_dependencies: vec![
                CAP_FIXED_CAST_LIFECYCLE.to_string(),
                CAP_FIXED_ZONE_CAST_LIFECYCLE.to_string(),
            ],
            handlers: vec![json!({
                "handler_id": HANDLER_FIXED_CAST_LIFECYCLE,
                "schema_version": 1,
                "event": EVENT_CAST_COST,
                "requires_complete_card_program": true,
                "lifecycle": {
                    "schema_version": 3,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": "Aftermath",
                    "kind": "aftermath",
                    "cost_text": null,
                    "mana_cost": null,
                    "counter_count": null,
                    "exile_count": null
                }
            })],
            ..AbilityIR::default()
        };
        program.abilities.push(ability.clone());

        let parsed = validate_split_faces(&record, &program, 6).unwrap();
        assert_eq!(parsed.subfamily, SplitSubfamily::Aftermath);

        let ctx = LoweringContext::new(&record, &program, 6);
        let lowered = lower_extra_layout_ability(&ctx, &ability).unwrap().unwrap();
        assert_eq!(
            lowered.0,
            AbilityKind::CastPermission {
                permission: CastPermission::Aftermath
            }
        );
        assert_eq!(lowered.1, vec!["aftermath".to_string()]);

        // Wrong face must fail closed.
        let mut wrong_face = ability;
        wrong_face.face_id = Some("Heaven".to_string());
        assert!(lower_extra_layout_ability(&ctx, &wrong_face).is_err());
    }

    #[test]
    fn split_fuse_and_room_validate_then_fail_closed_with_gap_error() {
        let left = FaceIR {
            face_id: "Protect".to_string(),
            name: "Protect".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{2}{W}".to_string()),
            ..FaceIR::default()
        };
        let right = FaceIR {
            face_id: "Serve".to_string(),
            name: "Serve".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{1}{U}".to_string()),
            ..FaceIR::default()
        };
        let (record, program) = two_face_record("split", left, right, vec!["Fuse"]);
        let ability = AbilityIR {
            key: "static:Protect:n2".to_string(),
            ability_id: "ab2".to_string(),
            face_id: Some("Protect".to_string()),
            event: "continuous".to_string(),
            active_zone: "all".to_string(),
            capability_dependencies: vec![CAP_FUSE.to_string()],
            handlers: vec![json!({
                "handler_id": HANDLER_FUSE,
                "schema_version": 1,
                "left": {
                    "face_id": "Protect",
                    "name": "Protect",
                    "mana_cost": "{2}{W}",
                    "type_line": "Instant",
                    "colors": ["W"]
                },
                "right": {
                    "face_id": "Serve",
                    "name": "Serve",
                    "mana_cost": "{1}{U}",
                    "type_line": "Instant",
                    "colors": ["U"]
                }
            })],
            ..AbilityIR::default()
        };
        let ctx = LoweringContext::new(&record, &program, 6);
        let err = lower_extra_layout_ability(&ctx, &ability).unwrap_err();
        assert!(err.message.contains("CastPermission::Fuse"));

        let room_left = FaceIR {
            face_id: "Cramped Vents".to_string(),
            name: "Cramped Vents".to_string(),
            type_line: "Enchantment — Room".to_string(),
            mana_cost: Some("{3}{B}".to_string()),
            ..FaceIR::default()
        };
        let room_right = FaceIR {
            face_id: "Access Maze".to_string(),
            name: "Access Maze".to_string(),
            type_line: "Enchantment — Room".to_string(),
            mana_cost: Some("{5}{B}{B}".to_string()),
            ..FaceIR::default()
        };
        let (r_rec, r_prog) = two_face_record("split", room_left, room_right, vec![]);
        assert_eq!(
            validate_split_faces(&r_rec, &r_prog, 6).unwrap().subfamily,
            SplitSubfamily::Room
        );
        let trigger = AbilityIR {
            key: format!("{}:trigger:Cramped Vents:n1", r_rec.oracle_id),
            ability_id: "trigger:Cramped Vents:n1".into(),
            face_id: Some("Cramped Vents".into()),
            event: EVENT_ROOM_DOOR_UNLOCKED.into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            effects: vec![json!({"op":"damage"})],
            capability_dependencies: vec![CAP_SHARED_TYPE_DOORS.into(), CAP_ROOM_UNLOCK_EVENT.into(),
                "trigger.effect.fixed_event".into()],
            provenance: json!({"source_span":{"line":1}}),
            event_condition: Some(json!({"field": "door", "op": "eq", "value": "Cramped Vents"})),
            ..AbilityIR::default()
        };
        let r_ctx = LoweringContext::new(&r_rec, &r_prog, 6);
        assert!(lower_room_unlock_trigger(&r_ctx, &trigger).is_err());
    }

    #[test]
    fn prepare_lowers_entry_rule_and_prepare_source_operation() {
        let primary = FaceIR {
            face_id: "Adventurous Eater".to_string(),
            name: "Adventurous Eater".to_string(),
            type_line: "Creature — Human".to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            power: Some("2".to_string()),
            toughness: Some("1".to_string()),
            ..FaceIR::default()
        };
        let inset = FaceIR {
            face_id: "Have a Bite".to_string(),
            name: "Have a Bite".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{B}".to_string()),
            colors: vec!["B".to_string()],
            ..FaceIR::default()
        };
        let (record, program) = two_face_record("prepare", primary, inset, vec!["Prepared"]);
        let validated = validate_prepare_faces(&record, &program, 6).unwrap();
        assert_eq!(validated.spell_face.card_types, vec![CardType::Sorcery]);

        let spell = json!({
            "schema_version": 1,
            "oracle_id": "oracle-2",
            "face_id": "Have a Bite",
            "mana_cost": "{B}",
            "mana_value": 1.0,
            "type_line": "Sorcery",
            "colors": ["B"]
        });
        let ability = AbilityIR {
            key: "static:Adventurous Eater:n1".to_string(),
            ability_id: "ab1".to_string(),
            face_id: Some("Adventurous Eater".to_string()),
            event: EVENT_ZONE_CHANGE.to_string(),
            active_zone: "all".to_string(),
            capability_dependencies: vec![CAP_PREPARED_ENTRY.to_string()],
            handlers: vec![json!({
                "handler_id": HANDLER_PREPARED_ENTRY,
                "schema_version": 1,
                "event": EVENT_ZONE_CHANGE,
                "requires_complete_card_program": true,
                "spell": spell.clone()
            })],
            ..AbilityIR::default()
        };
        let ctx = LoweringContext::new(&record, &program, 6);
        let lowered = lower_extra_layout_ability(&ctx, &ability).unwrap().unwrap();
        assert_eq!(
            lowered.0,
            AbilityKind::Entry {
                rule: EntryRule::EntersPrepared
            }
        );
        assert!(lowered.1.is_empty());

        // Non-empty effects/targets/costs on prepared entry must fail closed.
        let mut with_cost = ability.clone();
        with_cost.cost_schema = Some(json!({"mana": "{1}"}));
        assert!(lower_extra_layout_ability(&ctx, &with_cost).is_err());

        // Mismatched oracle_id is rejected as malformed.
        let mut bad = ability;
        bad.handlers[0]["spell"]["oracle_id"] = json!("wrong-oracle");
        let bad_err = lower_extra_layout_ability(&ctx, &bad).unwrap_err();
        assert!(bad_err.message.contains("does not match card oracle_id"));

        // `prepare_source` effect lowers cleanly via `lower_prepare_source_operation`.
        let effect = json!({
            "op": OP_PREPARE_SOURCE,
            "schema_version": 1,
            "spell": spell
        });
        assert_eq!(
            lower_prepare_source_operation(&ctx, &effect).unwrap(),
            Some(Operation::PrepareSource)
        );
        for (field, value) in [
            ("face_id", json!("Wrong Face")),
            ("mana_cost", json!("{U}")),
            ("mana_value", json!(2)),
            ("type_line", json!("Instant")),
            ("colors", json!(["U"])),
        ] {
            let mut bad_eff = effect.clone();
            bad_eff["spell"][field] = value;
            assert!(lower_prepare_source_operation(&ctx, &bad_eff).is_err(), "{field}");
        }

        // Corpus program faces can omit price and colors. Derive the
        // descriptor exclusively from the matched printed face in that case.
        for (price, mv, colors) in [
            ("{B}", 1, json!(["B"])),
            ("{2}{W/U}", 3, json!(["W","U"])),
            ("{X}{G}", 1, json!(["G"])),
        ] {
            let mut raw_record = record.clone();
            raw_record.faces[1].mana_cost = Some(price.into());
            raw_record.faces[1].colors.clear();
            let mut raw_inset = program.faces[1].clone();
            raw_inset.mana_cost = None;
            raw_inset.colors.clear();
            let mut node = effect["spell"].clone();
            node["mana_cost"] = json!(price);
            node["mana_value"] = json!(mv);
            node["colors"] = colors;
            assert!(validate_prepare_spell_descriptor(&node, &raw_record, &raw_inset, "fixture").is_ok());
            raw_inset.mana_cost = Some("{9}".into());
            assert!(validate_prepare_spell_descriptor(&node, &raw_record, &raw_inset, "fixture").is_err());
        }

        let prep_ab = AbilityIR {
            key: "trigger:Adventurous Eater:n2".to_string(),
            ability_id: "ab2".to_string(),
            face_id: Some("Adventurous Eater".to_string()),
            event: "enters".to_string(),
            active_zone: "battlefield".to_string(),
            effects: vec![json!({
                "op": OP_PREPARE_SOURCE,
                "schema_version": 1,
                "spell": {
                    "schema_version": 1,
                    "oracle_id": "oracle-2",
                    "face_id": "Have a Bite",
                    "mana_cost": "{B}",
                    "mana_value": 1.0,
                    "type_line": "Sorcery",
                    "colors": ["B"]
                }
            })],
            ..AbilityIR::default()
        };
        assert!(lower_extra_layout_ability(&ctx, &prep_ab).unwrap().is_none());
    }

    #[test]
    fn class_validates_activation_scope_and_trigger() {
        let (record, program) = single_face_record(
            "class",
            "Stormchaser's Talent",
            "Enchantment — Class",
            "{U}",
            None,
            None,
        );
        validate_class_header(&record, &program, 6).unwrap();
        let ctx = LoweringContext::new(&record, &program, 6);

        let activation = AbilityIR {
            key: "ability:ab3".to_string(),
            ability_id: "ab3".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: vec![CAP_CLASS_LIFECYCLE.to_string()],
            handlers: vec![json!({
                "handler_id": HANDLER_CLASS_LEVEL_ACTIVATION,
                "schema_version": 1,
                "ability_id": "ab3",
                "line_index": 2,
                "oracle_line": "{3}{U}: Level 2",
                "cost_text": "{3}{U}",
                "mana_cost": {"GENERIC": 3, "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0},
                "level": 2
            })],
            effects: vec![json!({
                "op": OP_GAIN_CLASS_LEVEL,
                "card": "$source.zone_object",
                "level": 2
            })],
            ..AbilityIR::default()
        };
        let parsed = validate_class_level_activation(&ctx, &activation).unwrap();
        assert_eq!(parsed.level, 2);
        assert_eq!(parsed.mana, mana(3, [0, 1, 0, 0, 0, 0]));
        assert_eq!(parsed.activation_spec.timing, ActivationTiming::Sorcery);
        assert_eq!(
            parsed.activation_spec.requirements.class_level_equals,
            Some(1)
        );
        assert_eq!(parsed.instruction, Operation::GainClassLevel { level: 2 });

        let (kind, ops) = lower_class_level_activation(&ctx, &activation)
            .unwrap()
            .unwrap();
        assert_eq!(
            kind,
            AbilityKind::Activated {
                activation: parsed.activation_spec.clone()
            }
        );
        assert_eq!(ops, vec![Operation::GainClassLevel { level: 2 }]);
        assert!(
            lower_extra_layout_ability(&ctx, &activation)
                .unwrap_err()
                .message
                .contains("lower_class_level_activation")
        );
        assert!(build_class_level_activation_spec(mana(1, [0; 6]), 1).is_err());
        assert_eq!(
            build_class_level_activation_spec(mana(2, [0, 1, 0, 0, 0, 0]), 3)
                .unwrap()
                .requirements
                .class_level_equals,
            Some(2)
        );

        let mut scope_prog = program.clone();
        scope_prog.abilities.push(AbilityIR {
            key: "trigger:front:n4".to_string(),
            ability_id: "ab4".to_string(),
            face_id: Some("front".to_string()),
            event: EVENT_CLASS_LEVEL_CHANGED_SELF.to_string(),
            active_zone: "battlefield".to_string(),
            event_condition: Some(json!({"field": "level", "op": "eq", "value": 2})),
            ..AbilityIR::default()
        });
        let scope_ctx = LoweringContext::new(&record, &scope_prog, 6);
        let scope = AbilityIR {
            key: "static:front:n3".to_string(),
            ability_id: "ab3".to_string(),
            face_id: Some("front".to_string()),
            event: "continuous".to_string(),
            active_zone: "battlefield".to_string(),
            handlers: vec![json!({
                "handler_id": HANDLER_COMPONENT_SCOPE,
                "schema_version": 1,
                "parent_semantic_key": "static:front:n3",
                "child_semantic_keys": ["trigger:front:n4"],
                "keywords": [],
                "applicability": {
                    "kind": "source_numeric_designation_at_least",
                    "designation": "class_level",
                    "minimum": 2
                }
            })],
            ..AbilityIR::default()
        };
        assert_eq!(
            validate_class_component_scope(&scope_ctx, &scope)
                .unwrap()
                .minimum_level,
            2
        );
        assert_eq!(
            lower_extra_layout_ability(&scope_ctx, &scope).unwrap(),
            Some((
                AbilityKind::ClassLevelScope {
                    minimum_level: 2,
                    child_ability_ids: vec!["trigger:front:n4".to_string()],
                },
                Vec::new(),
            ))
        );
        let mut placements = scope_prog.clone();
        let placement = placements.abilities.last_mut().unwrap();
        placement.event = "counter.place".into();
        placement.event_condition = None;
        let placement_ctx = LoweringContext::new(&record, &placements, 6);
        let denied = lower_extra_layout_ability(&placement_ctx, &scope).unwrap_err();
        assert!(denied.to_string().contains("non-entry replacement owner"));
        let mut other_face = scope_prog.clone();
        other_face.abilities.last_mut().unwrap().face_id = Some("back".to_owned());
        let other_ctx = LoweringContext::new(&record, &other_face, 6);
        assert!(lower_extra_layout_ability(&other_ctx, &scope).is_err());
        let mut mixed_scope = scope.clone();
        mixed_scope.handlers.push(json!({"handler_id": "unexpected"}));
        assert!(lower_extra_layout_ability(&scope_ctx, &mixed_scope).is_err());
        // Empty child_semantic_keys stays strictly fail-closed.
        let mut empty_scope = scope.clone();
        empty_scope.handlers[0]["child_semantic_keys"] = json!([]);
        assert!(lower_extra_layout_ability(&scope_ctx, &empty_scope).is_err());
        // Missing sibling fails closed.
        let missing_ctx = LoweringContext::new(&record, &program, 6);
        assert!(lower_extra_layout_ability(&missing_ctx, &scope).is_err());

        let trigger = AbilityIR {
            key: "trigger:front:n4".to_string(),
            ability_id: "ab4".to_string(),
            face_id: Some("front".to_string()),
            event: EVENT_CLASS_LEVEL_CHANGED_SELF.to_string(),
            active_zone: "battlefield".to_string(),
            event_condition: Some(json!({"field": "level", "op": "eq", "value": 2})),
            ..AbilityIR::default()
        };
        assert_eq!(
            validate_class_level_change_trigger(&ctx, &trigger).unwrap(),
            2
        );
        assert_eq!(lower_extra_layout_ability(&ctx, &trigger).unwrap(), None);
        assert_eq!(
            lower_class_level_change_trigger(&ctx, &trigger).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::SelfClassLevelChanged { level: 2 },
            })
        );
    }

    #[test]
    fn class_level_activation_validates_mana_cost_schema_and_pinned_catalog() {
        let (record, program) = single_face_record(
            "class",
            "Stormchaser's Talent",
            "Enchantment — Class",
            "{U}",
            None,
            None,
        );
        let ctx = LoweringContext::new(&record, &program, 6);
        let mana_json = json!({"GENERIC": 3, "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0});
        let cost_schema = json!({
            "choices": [],
            "complex_symbols": [],
            "discard_source": false,
            "energy_payment": 0,
            "exile_source": false,
            "life_payment": 0,
            "loyalty_delta": null,
            "mana": mana_json.clone(),
            "sacrifice_source": false,
            "source_counter_removal_cost": null,
            "tap_source": false,
            "text": "{3}{U}",
            "uncompiled_costs": [],
            "untap_source": false
        });
        let catalog_handler = json!({
            "handler_id": HANDLER_ACTIVATION_CATALOG,
            "schema_version": 1,
            "event": "activate",
            "ability": {
                "ability_id": "ab3",
                "activation_conditions": [
                    {"card_type": null, "kind": "class_level_equals", "minimum": 1}
                ],
                "activation_limit": null,
                "builtin_semantic_key": "00c1788d-c52f-4839-9cd8-11fb86c418b6:ability:ab3",
                "choices": [],
                "color_set_mana_output": null,
                "complex_symbols": [],
                "cost_text": "{3}{U}",
                "crew_threshold": null,
                "discard_source": false,
                "dynamic_mana_output": null,
                "effect_text": "Level 2",
                "energy_payment": 0,
                "exile_source": false,
                "fixed_mana_outputs": [],
                "generic_reduction_per_legendary_creature": 0,
                "library_search_types": [],
                "life_payment": 0,
                "line_index": 2,
                "loyalty_delta": null,
                "mana": mana_json.clone(),
                "mana_ability": false,
                "mana_spend_restriction": null,
                "oracle_line": "{3}{U}: Level 2",
                "sacrifice_source": false,
                "schema_version": 1,
                "sorcery_speed": true,
                "tap_source": false,
                "target_schema": null,
                "uncompiled_costs": [],
                "untap_source": false,
                "zones": ["battlefield"]
            }
        });
        let valid = AbilityIR {
            key: "ability:ab3".to_string(),
            ability_id: "ab3".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: vec![CAP_CLASS_LIFECYCLE.to_string()],
            target_schema: Some(Value::Null),
            cost_schema: Some(cost_schema.clone()),
            handlers: vec![
                json!({
                    "handler_id": HANDLER_CLASS_LEVEL_ACTIVATION,
                    "schema_version": 1,
                    "event": "activate",
                    "ability": {
                        "schema_version": 1,
                        "ability_id": "ab3",
                        "line_index": 2,
                        "oracle_line": "{3}{U}: Level 2",
                        "cost_text": "{3}{U}",
                        "mana_cost": mana_json,
                        "level": 2
                    }
                }),
                catalog_handler,
            ],
            effects: vec![json!({
                "op": OP_GAIN_CLASS_LEVEL,
                "card": "$source.zone_object",
                "level": 2
            })],
            ..AbilityIR::default()
        };
        let (kind, ops) = lower_class_level_activation(&ctx, &valid).unwrap().unwrap();
        assert_eq!(ops, vec![Operation::GainClassLevel { level: 2 }]);
        assert!(matches!(kind, AbilityKind::Activated { .. }));

        // Non-null target_schema rejected.
        let mut with_target = valid.clone();
        with_target.target_schema = Some(json!({"kind": "creature"}));
        assert!(validate_class_level_activation(&ctx, &with_target).is_err());

        // Mismatched cost_schema.mana / text / non-mana cost rejected.
        let mut bad_mana = valid.clone();
        bad_mana.cost_schema.as_mut().unwrap()["mana"]["GENERIC"] = json!(4);
        assert!(validate_class_level_activation(&ctx, &bad_mana).is_err());

        let mut bad_text = valid.clone();
        bad_text.cost_schema.as_mut().unwrap()["text"] = json!("{4}{U}");
        assert!(validate_class_level_activation(&ctx, &bad_text).is_err());

        let mut with_tap = valid.clone();
        with_tap.cost_schema.as_mut().unwrap()["tap_source"] = json!(true);
        assert!(validate_class_level_activation(&ctx, &with_tap).is_err());

        let mut with_uncompiled = valid.clone();
        with_uncompiled.cost_schema.as_mut().unwrap()["uncompiled_costs"] = json!(["discard"]);
        assert!(validate_class_level_activation(&ctx, &with_uncompiled).is_err());

        // Instant-speed catalog handler rejected (CR 716.2a requires sorcery speed).
        let mut instant_cat = valid.clone();
        instant_cat.handlers[1]["ability"]["sorcery_speed"] = json!(false);
        assert!(validate_class_level_activation(&ctx, &instant_cat).is_err());

        // Wrong class_level_equals minimum rejected.
        let mut bad_min = valid.clone();
        bad_min.handlers[1]["ability"]["activation_conditions"][0]["minimum"] = json!(2);
        assert!(validate_class_level_activation(&ctx, &bad_min).is_err());

        // Unexpected companion handler rejected.
        let mut extra_handler = valid;
        extra_handler.handlers.push(json!({"handler_id": "unknown.v1"}));
        assert!(validate_class_level_activation(&ctx, &extra_handler).is_err());
    }

    #[test]
    fn class_level_change_trigger_enforces_schema_zone_condition_and_handlers() {
        let (record, program) = single_face_record(
            "class",
            "Stormchaser's Talent",
            "Enchantment — Class",
            "{U}",
            None,
            None,
        );
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let valid_l3 = AbilityIR {
            key: "trigger:front:n6".to_string(),
            ability_id: "ab6".to_string(),
            face_id: Some("front".to_string()),
            event: EVENT_CLASS_LEVEL_CHANGED_SELF.to_string(),
            active_zone: "battlefield".to_string(),
            event_condition: Some(json!({"field": "level", "op": "eq", "value": 3})),
            ..AbilityIR::default()
        };
        assert_eq!(
            lower_class_level_change_trigger(&ctx_v6, &valid_l3).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::SelfClassLevelChanged { level: 3 },
            })
        );
        assert!(lower_class_level_change_trigger(&ctx_v5, &valid_l3).is_err());

        let mut bad_zone = valid_l3.clone();
        bad_zone.active_zone = "hand".to_string();
        assert!(lower_class_level_change_trigger(&ctx_v6, &bad_zone).is_err());

        let mut with_limit = valid_l3.clone();
        with_limit.trigger_limit = Some(json!({"max_per_turn": 1}));
        assert!(lower_class_level_change_trigger(&ctx_v6, &with_limit).is_err());

        let mut with_handler = valid_l3;
        with_handler.handlers.push(json!({"handler_id": "extra.v1"}));
        assert!(lower_class_level_change_trigger(&ctx_v6, &with_handler).is_err());
    }

    #[test]
    fn prototype_lowers_cast_permission_and_rejects_invalid_shapes() {
        let (record, program) = single_face_record(
            "prototype",
            "Goring Warplow",
            "Artifact Creature — Construct",
            "{6}",
            Some("5"),
            Some("4"),
        );
        validate_prototype_header(&record, &program, 6).unwrap();
        let ctx = LoweringContext::new(&record, &program, 6);

        let proto = AbilityIR {
            key: "static:front:n1".to_string(),
            ability_id: "ab1".to_string(),
            face_id: Some("front".to_string()),
            event: EVENT_CHARACTERISTICS_EVALUATE.to_string(),
            active_zone: "all".to_string(),
            capability_dependencies: vec![CAP_PROTOTYPE.to_string()],
            handlers: vec![json!({
                "handler_id": HANDLER_PROTOTYPE,
                "schema_version": 1,
                "event": EVENT_CHARACTERISTICS_EVALUATE,
                "requires_complete_card_program": true,
                "prototype": {
                    "schema_version": 1,
                    "mana_cost": "{1}{B}",
                    "power": 1,
                    "toughness": 1
                }
            })],
            ..AbilityIR::default()
        };
        let parsed = validate_prototype_handler(&ctx, &proto).unwrap();
        assert_eq!(parsed.mana, mana(1, [0, 0, 1, 0, 0, 0]));
        assert_eq!(parsed.mana_value, 2);
        assert_eq!(parsed.colors, vec![ManaColor::Black]);
        assert_eq!((parsed.power, parsed.toughness), (1, 1));
        let lowered = lower_extra_layout_ability(&ctx, &proto).unwrap().unwrap();
        assert_eq!(
            lowered.0,
            AbilityKind::CastPermission {
                permission: CastPermission::Prototype {
                    mana: mana(1, [0, 0, 1, 0, 0, 0]),
                    power: 1,
                    toughness: 1,
                    colors: vec![ManaColor::Black],
                }
            }
        );
        assert_eq!(lowered.1, vec!["prototype".to_string()]);

        let mut neg = proto.clone();
        neg.handlers[0]["prototype"]["power"] = json!(-1);
        assert!(validate_prototype_handler(&ctx, &neg).is_err());

        // Colorless-only prototype cost fails `CastPermission::Prototype::validate()`.
        let mut colorless = proto.clone();
        colorless.handlers[0]["prototype"]["mana_cost"] = json!("{2}");
        assert!(lower_extra_layout_ability(&ctx, &colorless).is_err());

        // Non-empty cost_schema must fail closed.
        let mut with_cost = proto;
        with_cost.cost_schema = Some(json!({"mana": "{1}"}));
        assert!(validate_prototype_handler(&ctx, &with_cost).is_err());
    }

    #[test]
    fn mutate_lowers_cast_permission_and_rejects_phyrexian() {
        let (record, program) = single_face_record(
            "mutate",
            "Illuna, Apex of Wishes",
            "Legendary Creature — Beast Dinosaur Elemental",
            "{2}{G}{U}{R}",
            Some("6"),
            Some("6"),
        );
        validate_mutate_header(&record, &program, 6).unwrap();
        let ctx = LoweringContext::new(&record, &program, 6);

        let hybrid = AbilityIR {
            key: "static:front:n1".to_string(),
            ability_id: "ab1".to_string(),
            face_id: Some("front".to_string()),
            event: "cast.cost".to_string(),
            active_zone: "all".to_string(),
            capability_dependencies: vec![CAP_MUTATE.to_string()],
            handlers: vec![json!({
                "handler_id": HANDLER_MUTATE,
                "schema_version": 1,
                "mana_cost": "{3}{R/G}{U}{U}"
            })],
            ..AbilityIR::default()
        };
        let parsed = validate_mutate_handler(&ctx, &hybrid).unwrap();
        let expected_ext = Some(ExtendedManaCost {
            symbols: vec![SpecialManaSymbol::Hybrid {
                left: ManaColor::Red,
                right: ManaColor::Green,
            }],
            x_count: 0,
        });
        assert_eq!(parsed.mana, mana(3, [0, 2, 0, 0, 0, 0]));
        assert_eq!(parsed.extended_mana, expected_ext);
        let lowered = lower_extra_layout_ability(&ctx, &hybrid).unwrap().unwrap();
        assert_eq!(
            lowered.0,
            AbilityKind::CastPermission {
                permission: CastPermission::Mutate {
                    mana: mana(3, [0, 2, 0, 0, 0, 0]),
                    extended_mana: expected_ext,
                }
            }
        );
        assert_eq!(lowered.1, vec!["mutate".to_string()]);

        // Zero mana mutate cost must fail `CastPermission::Mutate::validate()`.
        let mut zero_cost = hybrid.clone();
        zero_cost.handlers[0]["mana_cost"] = json!("{0}");
        assert!(lower_extra_layout_ability(&ctx, &zero_cost).is_err());

        // Non-empty cost_schema must fail closed.
        let mut with_cost = hybrid;
        with_cost.cost_schema = Some(json!({"mana": "{1}"}));
        assert!(validate_mutate_handler(&ctx, &with_cost).is_err());

        let (plain_cost, plain_ext) =
            parse_ordinary_or_hybrid_mana_cost("{3}{U}", "mutate").unwrap();
        assert_eq!(plain_cost, mana(3, [0, 1, 0, 0, 0, 0]));
        assert!(plain_ext.is_none());

        assert!(parse_ordinary_or_hybrid_mana_cost("{U/P}", "mutate").is_err());
        assert!(parse_ordinary_or_hybrid_mana_cost("{2/W}", "mutate").is_err());
        assert!(parse_ordinary_or_hybrid_mana_cost("{X}{G}", "mutate").is_err());
    }

    #[test]
    fn canonical_nested_corpus_shapes_validate_cleanly() {
        // Split Fuse nested `fuse` object
        let left = FaceIR {
            face_id: "Protect".to_string(),
            name: "Protect".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{2}{W}".to_string()),
            ..FaceIR::default()
        };
        let right = FaceIR {
            face_id: "Serve".to_string(),
            name: "Serve".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{1}{U}".to_string()),
            ..FaceIR::default()
        };
        let (s_rec, s_prog) = two_face_record("split", left, right, vec!["Fuse"]);
        let fuse_ab = AbilityIR {
            key: "static:Protect:n1".to_string(),
            ability_id: "ab1".to_string(),
            face_id: Some("Protect".to_string()),
            event: EVENT_CHARACTERISTICS_EVALUATE.to_string(),
            active_zone: "all".to_string(),
            capability_dependencies: vec![CAP_FUSE.to_string()],
            handlers: vec![json!({
                "handler_id": HANDLER_FUSE,
                "schema_version": 1,
                "event": EVENT_CHARACTERISTICS_EVALUATE,
                "requires_complete_card_program": true,
                "fuse": {
                    "schema_version": 1,
                    "left": {"face_id": "Protect", "name": "Protect", "mana_cost": "{2}{W}", "type_line": "Instant", "colors": ["W"]},
                    "right": {"face_id": "Serve", "name": "Serve", "mana_cost": "{1}{U}", "type_line": "Instant", "colors": ["U"]}
                }
            })],
            ..AbilityIR::default()
        };
        let s_ctx = LoweringContext::new(&s_rec, &s_prog, 6);
        assert!(validate_fuse_handler(&s_ctx, &fuse_ab).is_ok());

        // Room trigger with `{"all": [...]}` condition
        let r_left = FaceIR {
            face_id: "Cramped Vents".to_string(),
            name: "Cramped Vents".to_string(),
            type_line: "Enchantment — Room".to_string(),
            mana_cost: Some("{3}{B}".to_string()),
            ..FaceIR::default()
        };
        let r_right = FaceIR {
            face_id: "Access Maze".to_string(),
            name: "Access Maze".to_string(),
            type_line: "Enchantment — Room".to_string(),
            mana_cost: Some("{5}{B}{B}".to_string()),
            ..FaceIR::default()
        };
        let (r_rec, r_prog) = two_face_record("split", r_left, r_right, vec![]);
        let r_trigger = AbilityIR {
            key: format!("{}:trigger:Cramped Vents:n1", r_rec.oracle_id),
            ability_id: "trigger:Cramped Vents:n1".into(),
            face_id: Some("Cramped Vents".into()),
            event: EVENT_ROOM_DOOR_UNLOCKED.into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            effects: vec![json!({"op":"damage"})],
            capability_dependencies: vec![CAP_SHARED_TYPE_DOORS.into(), CAP_ROOM_UNLOCK_EVENT.into(),
                "trigger.effect.fixed_event".into()],
            provenance: json!({"source_span":{"line":1}}),
            event_condition: Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "actor", "op": "eq", "value": "$source.controller"},
                    {"field": "door", "op": "eq", "value": "Cramped Vents"}
                ]
            })),
            ..AbilityIR::default()
        };
        let r_ctx = LoweringContext::new(&r_rec, &r_prog, 6);
        assert_eq!(
            lower_room_unlock_trigger(&r_ctx, &r_trigger).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::SelfRoomUnlocked {
                door: Some(_np_rules_native::game::state::RoomDoor::Left),
            } })
        );

        // Room per-door unlock specs keep each face's own printed mana cost.
        let [left_spec, right_spec] = extract_room_unlock_specs(&r_ctx).unwrap();
        assert_eq!(left_spec.door, "Cramped Vents");
        assert!(left_spec.is_left_face);
        assert_eq!(left_spec.mana_cost.generic, 3);
        assert_eq!(left_spec.mana_cost.colored, [0, 0, 1, 0, 0, 0]);
        assert_eq!(right_spec.door, "Access Maze");
        assert!(!right_spec.is_left_face);
        assert_eq!(right_spec.mana_cost.generic, 5);
        assert_eq!(right_spec.mana_cost.colored, [0, 0, 2, 0, 0, 0]);

        // Room trigger with a bogus face_id fails closed.
        let mut bad_face_trigger = r_trigger.clone();
        bad_face_trigger.face_id = Some("Nonexistent Door".to_string());
        assert!(lower_room_unlock_trigger(&r_ctx, &bad_face_trigger).is_err());

        // Non-Room split card is rejected by extract_room_unlock_specs.
        assert!(extract_room_unlock_specs(&s_ctx).is_err());

        // Class nested `ability` and `fragment.value`
        let (c_rec, c_prog) = single_face_record(
            "class",
            "Stormchaser's Talent",
            "Enchantment — Class",
            "{U}",
            None,
            None,
        );
        let c_ctx = LoweringContext::new(&c_rec, &c_prog, 6);
        let c_act = AbilityIR {
            key: "ability:ab3".to_string(),
            ability_id: "ab3".to_string(),
            face_id: Some("front".to_string()),
            event: "activate".to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: vec![CAP_CLASS_LIFECYCLE.to_string()],
            handlers: vec![json!({
                "handler_id": HANDLER_CLASS_LEVEL_ACTIVATION,
                "schema_version": 1,
                "event": "activate",
                "ability": {
                    "schema_version": 1,
                    "ability_id": "ab3",
                    "line_index": 2,
                    "oracle_line": "{3}{U}: Level 2",
                    "cost_text": "{3}{U}",
                    "mana_cost": {"GENERIC": 3, "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0},
                    "level": 2
                }
            })],
            effects: vec![json!({
                "op": OP_GAIN_CLASS_LEVEL,
                "card": "$source.zone_object",
                "level": 2
            })],
            ..AbilityIR::default()
        };
        assert_eq!(
            validate_class_level_activation(&c_ctx, &c_act)
                .unwrap()
                .level,
            2
        );

        let c_scope = AbilityIR {
            key: "static:front:n3".to_string(),
            ability_id: "ab3".to_string(),
            face_id: Some("front".to_string()),
            event: EVENT_CHARACTERISTICS_EVALUATE.to_string(),
            active_zone: "all".to_string(),
            handlers: vec![json!({
                "handler_id": HANDLER_COMPONENT_SCOPE,
                "schema_version": 1,
                "event": EVENT_CHARACTERISTICS_EVALUATE,
                "fragment": {
                    "kind": "static_component_scope",
                    "value": {
                        "schema_version": 1,
                        "parent_semantic_key": "static:front:n3",
                        "child_semantic_keys": ["trigger:front:n4"],
                        "keywords": [],
                        "applicability": {
                            "kind": "source_numeric_designation_at_least",
                            "designation": "class_level",
                            "minimum": 2
                        }
                    }
                }
            })],
            ..AbilityIR::default()
        };
        assert!(has_class_component_scope_handler(&c_scope));
        assert_eq!(
            validate_class_component_scope(&c_ctx, &c_scope)
                .unwrap()
                .minimum_level,
            2
        );

        // Mutate nested `fragment.value`
        let (m_rec, m_prog) = single_face_record(
            "mutate",
            "Illuna, Apex of Wishes",
            "Legendary Creature — Beast Dinosaur Elemental",
            "{2}{G}{U}{R}",
            Some("6"),
            Some("6"),
        );
        let m_ctx = LoweringContext::new(&m_rec, &m_prog, 6);
        let m_ab = AbilityIR {
            key: "static:front:n1".to_string(),
            ability_id: "ab1".to_string(),
            face_id: Some("front".to_string()),
            event: EVENT_CHARACTERISTICS_EVALUATE.to_string(),
            active_zone: "all".to_string(),
            capability_dependencies: vec![CAP_MUTATE.to_string()],
            handlers: vec![json!({
                "handler_id": HANDLER_MUTATE,
                "schema_version": 1,
                "event": EVENT_CHARACTERISTICS_EVALUATE,
                "requires_complete_card_program": true,
                "fragment": {
                    "kind": "mutate",
                    "value": {"schema_version": 1, "mana_cost": "{3}{R/G}{U}{U}"}
                }
            })],
            ..AbilityIR::default()
        };
        assert!(
            validate_mutate_handler(&m_ctx, &m_ab)
                .unwrap()
                .extended_mana
                .is_some()
        );
    }

    #[test]
    fn room_manifest_keyword_requires_matching_door_source_and_counter_count() {
        for (line, count) in [
            ("When you unlock this door, manifest dread.", None),
            ("When you unlock this door, manifest dread, then put a +1/+1 counter on that creature.", Some(1)),
            ("When you unlock this door, manifest dread, then put three +1/+1 counters on that creature.", Some(3)),
        ] {
            let face = |name: &str, text: &str| FaceIR {
                face_id: name.into(), name: name.into(), oracle_text: text.into(),
                type_line: "Enchantment — Room".into(), mana_cost: Some("{2}{U}".into()),
                ..Default::default()
            };
            let (record, mut program) =
                two_face_record("split", face("Left Door", ""), face("Right Door", line), vec![]);
            let mut effect = json!({"op":"manifest_card","mode":"dread","player":"$controller"});
            let operation = if let Some(count) = count {
                effect["manifest_result_counters"] = json!({"schema_version":1,"count":count});
                Operation::ManifestDreadWithCounters { count }
            } else {
                Operation::ManifestDread
            };
            let source = AbilityIR {
                key: format!("{}:trigger:Right Door:n1", record.oracle_id),
                ability_id: "trigger:Right Door:n1".into(),
                face_id: Some("Right Door".into()),
                active_zone: "battlefield".into(), event: EVENT_ROOM_DOOR_UNLOCKED.into(),
                trust_level: "trusted".into(),
                provenance: json!({"source_span":{"line":1}}),
                event_condition: Some(json!({"all":[
                    {"field":"card","op":"eq","value":"$source.ref"},
                    {"field":"actor","op":"eq","value":"$source.controller"},
                    {"field":"door","op":"eq","value":"Right Door"}
                ]})),
                effects: vec![effect],
                capability_dependencies: [
                    CAP_SHARED_TYPE_DOORS, CAP_ROOM_UNLOCK_EVENT, "trigger.effect.fixed_event",
                    "keyword_action.manifest.card", "keyword_action.manifest_dread",
                    "keyword_action.manifest.result_counters",
                ].into_iter().map(str::to_owned).collect(),
                ..Default::default()
            };
            let lowered = crate::lowering::make_ability(
                source.key.clone(),
                AbilityKind::Triggered { event: TriggerEvent::SelfRoomUnlocked {
                    door: Some(_np_rules_native::game::state::RoomDoor::Right),
                }},
                vec![], vec![operation], None, vec![], None,
            );
            program.abilities = vec![source];
            let expected = BTreeSet::from(["manifest".into(), "manifest dread".into()]);
            let check = |program: &CardProgram, rule: &_, face: &str, expected: &BTreeSet<String>| {
                let mut actual = BTreeSet::new();
                crate::lowering::keyword_dispatch::reconcile(
                    &record, program, "Left Door", face, std::slice::from_ref(rule),
                    &[], expected, &mut actual,
                );
                actual
            };
            assert_eq!(check(&program, &lowered, "Right Door", &expected), expected);
            assert!(check(&program, &lowered, "Left Door", &expected).is_empty());
            assert!(check(&program, &lowered, "Right Door", &BTreeSet::from(["manifest".into()])).is_empty());

            let mut wrong_count = lowered.clone();
            wrong_count.instructions = vec![Operation::ManifestDreadWithCounters { count: 2 }];
            assert!(check(&program, &wrong_count, "Right Door", &expected).is_empty());
            program.abilities[0].event_condition.as_mut().unwrap()["all"][2]["value"] = json!("Left Door");
            assert!(check(&program, &lowered, "Right Door", &expected).is_empty());
        }
    }

    fn room_test_face(name: &str) -> FaceIR {
        FaceIR {
            face_id: name.into(), name: name.into(), colors: vec!["R".into()],
            type_line: "Enchantment — Room".into(), mana_cost: Some("{2}{R}".into()),
            ..Default::default()
        }
    }

    fn room_test_discount(record: &CardRecord) -> AbilityIR {
        AbilityIR {
            key: format!("{}:static:Second Door:n1", record.oracle_id),
            ability_id: "static:Second Door:n1".into(),
            face_id: Some("Second Door".into()), active_zone: "battlefield".into(),
            event: "cast.cost".into(), trust_level: "trusted".into(),
            capability_dependencies: vec!["casting.alternative_cost.turn_limited_battlefield_grant".into()],
            handlers: vec![json!({
                "handler_id":"casting.alternative-cost.fixed-battlefield-grant.v1",
                "event":"cast.cost","schema_version":1,"requires_complete_card_program":true,
                "grant":{
                    "mana":{"W":0,"U":0,"B":0,"R":0,"G":0,"C":0,"GENERIC":0},
                    "origin":"exile","without_mana_cost":true,"schema_version":2,
                    "turn_limited_scope":"exiled_spell",
                    "predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                        "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                        "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
                        "types_all":[],"types_any":[],"zones":[]}
                }
            })],
            ..Default::default()
        }
    }

    #[test]
    fn room_exile_discount_requires_an_executable_cast_carrier() {
        let (record, program) = two_face_record("split",
            room_test_face("First Door"), room_test_face("Second Door"), vec![]);
        let mut ability = room_test_discount(&record);
        let ctx = LoweringContext::new(&record, &program, 6);
        let lower = |source: &crate::lowering::AbilityIR| crate::lowering::cast_permissions::lower_cast_permission(&ctx, source);
        assert!(lower(&ability).unwrap_err().message.contains("committed per-source turn use"));
        ability.handlers[0]["grant"]["schema_version"] = json!(9);
        assert!(lower(&ability).unwrap_err().message.contains("outside 1/2"));
    }

    #[test]
    fn blocked_room_discount_preserves_marker_and_independent_door_finding() {
        use crate::lowering::context::CardStatus;

        for (origin, scope, diagnostic, event, operation) in [
            ("exile", "exiled_spell", "zero-mana exile casting", "step.begin", "library"),
            ("hand", "own_turn_hand_life", "own-turn hand casting for life equal to mana value",
                EVENT_ROOM_DOOR_UNLOCKED, "targeted_damage_with_excess_life_gain"),
        ] {
            let (mut record, mut program) = two_face_record("split",
                room_test_face("First Door"), room_test_face("Second Door"), vec![]);
            record.color_identity = vec!["R".into()];
            record.commander_legal = true;
            program.trust_level = "trusted".into();

            let mut discount = room_test_discount(&record);
            discount.handlers[0]["grant"]["origin"] = json!(origin);
            discount.handlers[0]["grant"]["turn_limited_scope"] = json!(scope);
            let descriptor = json!({
                "kind":SHARED_TYPE_FORM_NAME, "schema_version":1, "faces":["First Door","Second Door"]
            });
            let marker = AbilityIR {
                key: format!("{}:static:First Door:shared-type-doors", record.oracle_id),
                ability_id: "static:First Door:shared-type-doors".into(),
                face_id: Some("First Door".into()), event: "intrinsic_ability".into(),
                active_zone: "all".into(), trust_level: "trusted".into(),
                capability_dependencies: vec![CAP_SHARED_TYPE_DOORS.into()],
                event_condition: Some(json!({"card_form_rule":descriptor})),
                provenance: json!({
                    "template_id":SHARED_TYPE_FORM_NAME,"source_kind":"type_line",
                    "source_span":{"line":1},"card_form_descriptor":descriptor
                }),
                ..Default::default()
            };
            let mut independent = AbilityIR {
                key: format!("{}:trigger:First Door:n1", record.oracle_id),
                ability_id: "trigger:First Door:n1".into(), face_id: Some("First Door".into()),
                event: event.into(), active_zone: "battlefield".into(), trust_level: "trusted".into(),
                provenance: json!({"source_span":{"line":1}}),
                capability_dependencies: vec!["trigger.effect.fixed_event".into(), "trigger.placement.apnap".into()],
                coverage: vec!["generated_oracle_ir".into(), "triggered_ability".into(),
                    "current_ability_fragment_required".into(), "fixed-typed-event-effect-trigger".into()],
                ..Default::default()
            };
            if event == EVENT_ROOM_DOOR_UNLOCKED {
                independent.event_condition = Some(json!({"all":[
                    {"field":"card","op":"eq","value":"$source.ref"},
                    {"field":"actor","op":"eq","value":"$source.controller"},
                    {"field":"door","op":"eq","value":"First Door"}
                ]}));
                independent.provenance["template_id"] = json!("fixed-typed-effect-public-room-door-trigger-v1");
                independent.capability_dependencies.extend([
                    CAP_ROOM_UNLOCK_EVENT, CAP_SHARED_TYPE_DOORS, "damage.amount.positive",
                    "damage.result.committed_excess_life", "damage.result.multitype_permanent",
                    "damage.source.stack_current_or_lki", "life.change.effect", "target.revalidate_resolution",
                ].into_iter().map(str::to_owned));
                independent.target_schema = Some(json!({
                    "categories":["permanent"],"controller_relation":"opponent","count":1,
                    "types_any":["creature"],"zones":["battlefield"]
                }));
                independent.effects = vec![json!({"op":"damage","source":"$source","target":"$target.0",
                    "amount":6,"committed_excess_life_version":1})];
            } else {
                independent.event_condition = Some(json!({"all":[
                    {"field":"player","op":"eq","value":"$source.controller"},
                    {"field":"step","op":"eq","value":"upkeep"}
                ]}));
                independent.provenance["template_id"] = json!("fixed-typed-effect-step-trigger-v1");
                independent.capability_dependencies.push("zone.impulse_access.fixed".into());
                independent.effects = vec![json!({"op":"fixed_impulse_access","player":"$controller",
                    "count":1,"duration":"until_end_of_turn"})];
            }
            // Process the unsupported component first to catch premature termination.
            program.abilities = vec![discount, marker, independent];
            let output = crate::lowering::lower_card_record(&record, &program, 6);
            assert_eq!(output.status, CardStatus::BlockedNative);
            assert!(output.card.is_none() && output.derivatives.is_empty());
            assert!(output.card_issue.as_deref().is_some_and(|reason| reason.contains(diagnostic)));
            let [bad, shared, supported] = output.findings.as_slice() else {
                panic!("expected all three source findings: {:?}", output.findings);
            };
            assert_eq!(bad.status, CardStatus::BlockedNative);
            assert!(bad.native_kind.is_none() && bad.native_ops.is_empty());
            assert_eq!(shared.status, CardStatus::Lowered);
            assert_eq!(supported.status, CardStatus::Lowered);
            assert_eq!(supported.native_ops, [operation]);
        }
    }

    #[test]
    fn checked_room_sources_authorize_private_effects_on_the_printed_door() {
        use _np_rules_native::game::artifacts::LibraryInstruction;
        let door = |name: &str, cost: &str| FaceIR {
            face_id: name.into(),
            name: name.into(),
            type_line: "Enchantment — Room".into(),
            mana_cost: Some(cost.into()),
            ..Default::default()
        };
        let (record, program) =
            two_face_record("split", door("First Door", "{1}{U}"), door("Second Door", "{3}{U}"), vec![]);
        let mut ability = AbilityIR {
            key: format!("{}:trigger:Second Door:n1", record.oracle_id),
            ability_id: "trigger:Second Door:n1".into(),
            face_id: Some("Second Door".into()),
            event: EVENT_ROOM_DOOR_UNLOCKED.into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            provenance: json!({"source_span":{"line":1}}),
            event_condition: Some(json!({"all":[
                {"field":"card","op":"eq","value":"$source.ref"},
                {"field":"actor","op":"eq","value":"$source.controller"},
                {"field":"door","op":"eq","value":"Second Door"}
            ]})),
            capability_dependencies: [
                CAP_SHARED_TYPE_DOORS, CAP_ROOM_UNLOCK_EVENT, "trigger.effect.fixed_event",
                "library.surveil.fixed_controller", "keyword_action.manifest.card",
                "keyword_action.manifest_dread", "keyword_action.manifest.result_counters",
                "library.search.fixed_to_battlefield",
            ].into_iter().map(str::to_owned).collect(),
            ..Default::default()
        };
        let run = |current: &AbilityIR, effect: &Value| {
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(current).unwrap().for_instruction(0);
            crate::lowering::instructions::lower_instruction(&ctx, effect, &[])
        };
        let surveil = json!({"op":"surveil","player":"$controller","count":2});
        ability.effects = vec![surveil.clone()];
        assert_eq!(run(&ability, &surveil).unwrap(), Operation::Library {
            instruction: LibraryInstruction::Surveil {count:2},
        });
        let search = json!({"op":"search","zone":"library","count":{"minimum":1,"maximum":1},
            "selector":{"types":["land"],"supertypes":["basic"]},"destination":"battlefield",
            "enters_tapped_override":true,"shuffle_after":true});
        ability.effects = vec![search.clone()];
        assert!(matches!(run(&ability, &search).unwrap(), Operation::Library { .. }));
        let manifest = json!({"op":"manifest_card","player":"$controller","mode":"dread",
            "manifest_result_counters":{"schema_version":1,"count":3}});
        ability.effects = vec![manifest.clone()];
        assert_eq!(run(&ability, &manifest).unwrap(), Operation::ManifestDreadWithCounters {count:3});
        let mut zero = manifest.clone();
        zero["manifest_result_counters"]["count"] = json!(0);
        assert!(run(&ability, &zero).is_err());

        let target = json!({"categories":["permanent"],"zones":["battlefield"],
            "types_any":["creature"],"up_to":2});
        let counters = json!({"op":"place_counters_on_targets","source":"$source","cards":"$targets",
            "amount":1,"maximum_targets":2,"counter":"+1/+1"});
        let mut counter_ability = ability.clone();
        counter_ability.effects = vec![counters.clone()];
        counter_ability.target_schema = Some(target.clone());
        counter_ability.capability_dependencies = [
            CAP_SHARED_TYPE_DOORS, CAP_ROOM_UNLOCK_EVENT, "target.revalidate_resolution",
            "counter.producer.fixed_event_trigger", "counter.producer.fixed_permanent_target_set_effect",
        ].into_iter().map(str::to_owned).collect();
        let counter_ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&counter_ability).unwrap().for_instruction(0);
        let groups = crate::lowering::targets::lower_target_groups(&counter_ctx, &target).unwrap();
        assert!(matches!(crate::lowering::instructions::lower_instruction_with_groups(
            &counter_ctx, &counters, &[], &groups, &mut vec![]).unwrap(),
            Operation::AddCountersToTargets { up_to: Some(2), .. }));
        assert!(crate::lowering::instructions::lower_instruction_with_groups(
            &counter_ctx, &counters, &[], &[], &mut vec![]).is_err());
        ability.event_condition.as_mut().unwrap()["all"][2]["value"] = json!("First Door");
        assert!(run(&ability, &manifest).is_err());
        ability.effects = vec![surveil.clone()];
        assert!(run(&ability, &surveil).is_err());
    }

    #[test]
    fn case_and_flip_validate_headers_and_fail_closed() {
        let (case_rec, case_prog) = single_face_record(
            "case",
            "Case of the Shifting Visage",
            "Enchantment — Case",
            "{1}{U}{U}",
            None,
            None,
        );
        let header = validate_case_header(&case_rec, &case_prog, 6).unwrap();
        assert!(ensure_case_fits_current_card_definition(&header).is_err());

        let top = FaceIR {
            face_id: "Nezumi Graverobber".to_string(),
            name: "Nezumi Graverobber".to_string(),
            type_line: "Creature — Rat Rogue".to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            power: Some("2".to_string()),
            toughness: Some("1".to_string()),
            ..FaceIR::default()
        };
        let bottom = FaceIR {
            face_id: "Nighteyes the Desecrator".to_string(),
            name: "Nighteyes the Desecrator".to_string(),
            type_line: "Legendary Creature — Rat Wizard".to_string(),
            mana_cost: Some("".to_string()),
            power: Some("4".to_string()),
            toughness: Some("2".to_string()),
            ..FaceIR::default()
        };
        let (flip_rec, flip_prog) = two_face_record("flip", top, bottom, vec![]);
        let flip = validate_flip_faces(&flip_rec, &flip_prog, 6).unwrap();
        assert_eq!(flip.flipped.power, Some(4));
        assert_eq!(flip.flipped.toughness, Some(2));
        assert!(flip.flipped.mana_cost.is_none());
        assert!(ensure_flip_fits_current_card_definition(&flip).is_err());
    }

    #[test]
    fn resolve_two_face_pair_handles_reversed_program_faces() {
        let heaven = FaceIR {
            face_id: "Heaven".to_string(),
            name: "Heaven".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{X}{G}".to_string()),
            ..FaceIR::default()
        };
        let earth = FaceIR {
            face_id: "Earth".to_string(),
            name: "Earth".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{X}{R}{R}".to_string()),
            ..FaceIR::default()
        };
        let (record, mut program) = two_face_record("split", heaven, earth, vec!["Aftermath"]);
        // Simulate alphabetically sorted `program.faces` (`Earth` before `Heaven`).
        program.faces.reverse();

        let pair = resolve_two_face_pair(&record, &program).unwrap();
        assert_eq!(pair.primary.face_id, "Heaven");
        assert_eq!(pair.secondary.face_id, "Earth");
        assert_eq!(
            resolve_named_primary_face(&record, &program)
                .unwrap()
                .face_id,
            "Heaven"
        );
    }

    #[test]
    fn resolve_two_face_pair_rejects_mismatched_and_missing_faces() {
        let left = FaceIR {
            face_id: "Left".to_string(),
            name: "Left".to_string(),
            type_line: "Instant".to_string(),
            ..FaceIR::default()
        };
        let right = FaceIR {
            face_id: "Right".to_string(),
            name: "Right".to_string(),
            type_line: "Sorcery".to_string(),
            ..FaceIR::default()
        };
        let (mut no_sep, prog) = two_face_record("split", left.clone(), right.clone(), vec![]);
        no_sep.name = "Left and Right".to_string();
        assert!(resolve_two_face_pair(&no_sep, &prog).is_err());

        let (mut mismatch_name, prog2) =
            two_face_record("split", left.clone(), right.clone(), vec![]);
        mismatch_name.faces[0].name = "Other".to_string();
        assert!(resolve_two_face_pair(&mismatch_name, &prog2).is_err());

        let (rec3, mut mismatch_id) = two_face_record("split", left, right, vec![]);
        mismatch_id.faces[1].face_id = "WrongId".to_string();
        assert!(resolve_two_face_pair(&rec3, &mismatch_id).is_err());
    }

    #[test]
    fn audit_two_face_readiness_distinguishes_face_id_only_vs_secondary_work() {
        let left = FaceIR {
            face_id: "Front".to_string(),
            name: "Front".to_string(),
            type_line: "Creature — Human".to_string(),
            mana_cost: Some("{1}{W}".to_string()),
            ..FaceIR::default()
        };
        let right = FaceIR {
            face_id: "Back".to_string(),
            name: "Back".to_string(),
            type_line: "Creature — Angel".to_string(),
            ..FaceIR::default()
        };
        let (record, mut program) = two_face_record("transform", left, right, vec![]);
        let pair = resolve_two_face_pair(&record, &program).unwrap();

        // Pure face-identity blocker: no ambiguous abilities, no secondary abilities/text/residuals.
        let face_only = audit_two_face_readiness(pair, &program);
        assert!(face_only.is_face_identity_only());
        assert!(!face_only.has_clean_secondary_abilities());

        // Compiled secondary ability with zero residuals on either face.
        program.abilities.push(AbilityIR {
            key: "trigger:Back:n1".to_string(),
            ability_id: "ab1".to_string(),
            face_id: Some("Back".to_string()),
            ..AbilityIR::default()
        });
        let clean_sec = {
            let pair = resolve_two_face_pair(&record, &program).unwrap();
            audit_two_face_readiness(pair, &program)
        };
        assert!(!clean_sec.is_face_identity_only());
        assert!(clean_sec.has_clean_secondary_abilities());
        assert_eq!(clean_sec.secondary_abilities.len(), 1);

        // Secondary residual disqualifies clean secondary readiness.
        program.residuals.push(json!({"face_id": "Back"}));
        let with_res = {
            let pair = resolve_two_face_pair(&record, &program).unwrap();
            audit_two_face_readiness(pair, &program)
        };
        assert!(!with_res.is_face_identity_only());
        assert!(!with_res.has_clean_secondary_abilities());
        assert_eq!(with_res.secondary_residual_count, 1);

        // Missing/unknown ability face_id counts as ambiguous.
        program.abilities.push(AbilityIR {
            key: "static:unknown:n2".to_string(),
            ability_id: "ab2".to_string(),
            face_id: None,
            ..AbilityIR::default()
        });
        let ambig = {
            let pair = resolve_two_face_pair(&record, &program).unwrap();
            audit_two_face_readiness(pair, &program)
        };
        assert_eq!(ambig.ambiguous_abilities.len(), 1);
        assert!(!ambig.is_face_identity_only());
        assert!(!ambig.has_clean_secondary_abilities());
    }

    #[test]
    fn mutate_trigger_lowers_to_existing_self_mutated_event_and_documents_gaps() {
        let (record, program) = single_face_record(
            "mutate",
            "Vulpikeet",
            "Creature — Bird Beast",
            "{3}{W}",
            Some("2"),
            Some("3"),
        );
        let ctx = LoweringContext::new(&record, &program, 6);
        let trigger = AbilityIR {
            key: "trigger:front:n3".to_string(),
            ability_id: "ab3".to_string(),
            face_id: Some("front".to_string()),
            event: EVENT_MUTATED_SELF.to_string(),
            active_zone: "battlefield".to_string(),
            ..AbilityIR::default()
        };

        assert_eq!(
            lower_mutate_trigger_event(&ctx, &trigger).unwrap(),
            Some(TriggerEvent::SelfMutated)
        );
        let v5_ctx = LoweringContext::new(&record, &program, 5);
        assert_eq!(lower_mutate_trigger_event(&v5_ctx, &trigger).unwrap(), None);

        let mut other_event = trigger.clone();
        other_event.event = "damage.dealt.self".to_string();
        assert_eq!(
            lower_mutate_trigger_event(&ctx, &other_event).unwrap(),
            None
        );

        let mut bad_zone = trigger.clone();
        bad_zone.active_zone = "graveyard".to_string();
        assert!(lower_mutate_trigger_event(&ctx, &bad_zone).is_err());

        let mut with_cond = trigger.clone();
        with_cond.event_condition = Some(json!({"field": "source", "op": "eq", "value": "self"}));
        assert!(lower_mutate_trigger_event(&ctx, &with_cond).is_err());

        assert_eq!(lower_extra_layout_ability(&ctx, &trigger).unwrap(), None);
    }

    #[test]
    fn mutate_and_case_missing_ast_summaries_are_exact_and_fail_closed() {
        assert!(MUTATE_MISSING_AST.contains(&"Operation::MutateMerge"));
        assert!(MUTATE_MISSING_AST.contains(&"Card.merged_cards"));
        assert!(MUTATE_MISSING_AST.contains(&"Card.mutation_count"));
        assert!(mutate_missing_ast_summary().contains("Operation::MutateMerge"));
        assert!(mutate_missing_ast_summary().contains("events/occurrences.rs"));

        assert!(CASE_MISSING_AST.contains(&"Card.case_solved: bool"));
        assert!(CASE_MISSING_AST.contains(&"Operation::SolveCase"));
        assert!(CASE_MISSING_AST.contains(&"TriggerEvent::CaseSolved"));
        assert!(case_missing_ast_summary().contains("Card.case_solved: bool"));
        assert!(case_missing_ast_summary().contains("Operation::SolveCase"));
        assert!(case_missing_ast_summary().contains("TriggerEvent::CaseSolved"));

        let (case_rec, case_prog) = single_face_record(
            "case",
            "Case of the Shifting Visage",
            "Enchantment — Case",
            "{1}{U}{U}",
            None,
            None,
        );
        let header = validate_case_header(&case_rec, &case_prog, 6).unwrap();
        let header_err = ensure_case_fits_current_card_definition(&header).unwrap_err();
        assert!(header_err.message.contains("Card.case_solved: bool"));
        assert!(header_err.message.contains("Operation::SolveCase"));
        assert!(header_err.message.contains("TriggerEvent::CaseSolved"));

        let ctx = LoweringContext::new(&case_rec, &case_prog, 6);
        let ab = AbilityIR {
            key: "trigger:front:n2".to_string(),
            ability_id: "ab2".to_string(),
            face_id: Some("front".to_string()),
            event: "step.begin".to_string(),
            active_zone: "battlefield".to_string(),
            ..AbilityIR::default()
        };
        let ab_err = lower_extra_layout_ability(&ctx, &ab).unwrap_err();
        assert!(ab_err.message.contains("Card.case_solved: bool"));
        assert!(ab_err.message.contains("Operation::SolveCase"));
        assert!(ab_err.message.contains("TriggerEvent::CaseSolved"));
    }
}
