//! Pure closed lowering helpers for `split`, `prepare`, `class`, `prototype`, `mutate`, `case`,
//! and `flip`.
//!
//! This module only lowers shapes that map cleanly onto existing V6 `crate::game::artifacts::*`
//! types (currently `CastPermission::Aftermath`, `ManaCost`, `ExtendedManaCost`,
//! `SpecialManaSymbol::Hybrid`, `CardType`, `ManaColor`, and `ActivationSpec`).
//! Every descriptor that requires a new `CardDefinition`, `Card`, `Operation`, `TriggerEvent`,
//! `CastPermission`, `EntryRule`, or `ActivationRequirements` field is strictly validated and
//! **fails closed** with an actionable native error naming the exact minimal artifact addition.
//!
//! ## Wave 6 Corpus Audit (`np_project_v6_wave6/results.jsonl` + `corpus_enriched_jsonl`)
//!
//! - `split`: 137 cards (`blocked_native`: 137) — 134 two-face + 3 non-Commander-legal 3/5-face
//!   (`Smelt // Herd // Saw`, `There // They're // Their`, `Who // What // When // Where // Why`).
//!   Handlers: `casting.lifecycle.fixed-public.v1` (27 Aftermath), `ability.static.fuse.v1` (12);
//!   triggers: `room.door_unlocked` (26).
//! - `prepare`: 73 cards (`blocked_native`: 73) — 73/73 two-face.
//!   Handlers: `replacement.zone.prepared-entry.v1` (41); ops: `prepare_source` (23).
//! - `class`: 35 cards (`blocked_native`: 35) — 35/35 single front face.
//!   Handlers: `ability.activated.class-level.v1` (68: 34 level-2, 34 level-3),
//!   `ability.static.component-scope.v1` (68); triggers: `permanent.class_level_changed.self` (10);
//!   ops: `gain_class_level` (68).
//! - `mutate`: 34 cards (`blocked_native`: 34) — 34/34 single front face.
//!   Handlers: `ability.static.mutate.v1` (34); triggers: `permanent.mutated.self` (21).
//! - `prototype`: 21 cards (`blocked_native`: 21) — 21/21 single front face.
//!   Handlers: `ability.static.prototype.v1` (21).
//! - `case`: 15 cards (`blocked_native`: 15) — 15/15 single front face (`Enchantment — Case`);
//!   2 exact/trusted (`Case of the Shifting Visage`, `Case of the Crimson Pulse`), 3 partial,
//!   10 unresolved.
//! - `flip`: 26 cards in corpus (`blocked_native`: 26; 20 Commander-legal, 6 non-CL) — 26/26
//!   two-face (19 creature/legendary pairs, 5 Role Aura token pairs, `Curse of the Fire Penguin`,
//!   `Erayo`).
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
//!   - `CardDefinition.faces` (creature primary + Instant/Sorcery inset face)
//!   - `Card.prepared: bool` (battlefield-only; cleared on leaving battlefield)
//!   - `EntryRule::EntersPrepared` (for `replacement.zone.prepared-entry.v1`)
//!   - `Operation::PrepareSource` (for `op: "prepare_source"`)
//!   - Prepared spell-copy cast path in `actions/cast_paths.rs`
//! - **`class` (CR 716):**
//!   - `PermanentStatuses.class_level` and `PermanentStatusChange::SetClassLevel` already exist.
//!   - `Operation::GainClassLevel { level: u8 }`
//!   - `ActivationRequirements.class_level_equals: Option<u8>`
//!   - `TriggerEvent::SelfClassLevelChanged { level: u8 }`
//!   - `ClassLevelScope { minimum_level: u8, child_ability_ids: Vec<AbilityId> }` (plus shared
//!     `ability_scope_active` gating in `layers/`, `actions/`, and `events/`)
//!   - Entry initialization `permanent_statuses.class_level = Some(1)` for subtype `"class"`
//! - **`prototype` (CR 702.160):**
//!   - `CastPermission::Prototype { mana: ManaCost, power: i32, toughness: i32, colors: Vec<ManaColor> }`
//!   - `Card.prototyped: bool` (stack + battlefield only; cleared on other departures; copied)
//!   - Alt-cast path in `actions/cast_paths.rs` + Layer 1a override in `layers/facts.rs`
//! - **`mutate` (CR 702.140):**
//!   - `CastPermission::Mutate { mana: ManaCost, extended_mana: Option<ExtendedManaCost> }`
//!   - `Operation::MutateMerge` (with over/under position choice + CR 702.140b fallback)
//!   - `TriggerEvent::SelfMutated`
//!   - `Card.merged_cards: Vec<MergedComponent>` and `Card.mutation_count: u32`
//!   - Departure unmerge in `events/zone.rs` + top-char / unioned-abilities in `layers/`
//! - **`case` (CR 719):**
//!   - `Card.case_solved: bool` (battlefield-only; cleared on leaving battlefield)
//!   - `Operation::SolveCase` (for end-step "to solve" trigger resolution)
//!   - `TriggerEvent::CaseSolved` + solved-gated continuous/activated ability scope in `layers/`
//! - **`flip` (CR 710):**
//!   - `CardDefinition.faces: Vec<CardFaceDefinition>` (normal top + flipped bottom face)
//!   - `Card.flipped: bool` (battlefield-only; cleared on leaving battlefield; copied per CR 707.2)
//!   - `Operation::FlipSource` + Layer 1a flipped-face characteristic swap in `layers/facts.rs`

use super::context::{
    LoweringContext, LoweringError, LoweringResult, allow_keys, exact_bool, exact_i32,
    exact_nonempty_str, exact_str, exact_str_list, exact_u64, has_exact_keys,
    mana_color_from_symbol, require_keys, require_version_one,
};
use super::costs::{checked_mana_vector, parse_printed_mana_cost};
use super::input::{AbilityIR, CardProgram, CardRecord, FaceIR, parse_type_line};
use crate::game::artifacts::cost::{ExtendedManaCost, SpecialManaSymbol};
use crate::game::artifacts::{
    AbilityKind, ActivationAccess, ActivationCost, ActivationRequirements, ActivationResult,
    ActivationSpec, ActivationTiming, CardType, CastPermission, ManaColor, ManaCost,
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

/// Transient validated Prototype alternate characteristics (for validation and gap reporting).
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ValidatedPrototypeSpec {
    pub mana: ManaCost,
    pub mana_value: u32,
    pub colors: Vec<ManaColor>,
    pub power: i32,
    pub toughness: i32,
}

/// Transient validated Mutate alternate cost using existing `ManaCost` + `ExtendedManaCost`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ValidatedMutateSpec {
    pub mana_cost_text: String,
    pub mana: ManaCost,
    pub extended_mana: Option<ExtendedManaCost>,
}

/// Transient validated Class level activation payload.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ValidatedClassLevelActivation {
    pub level: u8,
    pub mana: ManaCost,
    pub activation_spec: ActivationSpec,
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

// ---------------------------------------------------------------------------
// Top-level dispatch hook for `lower_single_ability`
// ---------------------------------------------------------------------------

/// Lower or strictly fail closed on abilities belonging to `split`, `prepare`, `class`,
/// `prototype`, or `mutate`.
///
/// Returns:
/// - `Ok(Some((kind, pseudo_keywords)))` only for shapes that map cleanly onto existing V6
///   artifact structs (currently `split` Aftermath `CastPermission::Aftermath`).
/// - `Err(LoweringError::native(...))` for recognized layout handlers/effects/triggers whose
///   runtime artifact representation is missing (after validating their closed JSON schema so
///   malformed descriptors are caught immediately rather than hidden behind gap messages).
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
            if is_room_shared_type_marker(ability) {
                validate_room_shared_type_marker(ctx, ability)?;
                return Err(LoweringError::native(
                    "split Room requires Card.unlocked_doors (SharedTypeDoors), sorcery unlock action, and per-door ability gating",
                ));
            }
            if matches!(
                ability.event.as_str(),
                EVENT_ROOM_DOOR_UNLOCKED | EVENT_ROOM_FULLY_UNLOCKED
            ) {
                let door = validate_room_door_trigger(ctx, ability)?;
                return Err(LoweringError::native(format!(
                    "Room trigger {:?} (door={door:?}) requires TriggerEvent::RoomDoorUnlocked/RoomFullyUnlocked and Card.unlocked_doors",
                    ability.event
                )));
            }
            Ok(None)
        }
        "prepare" => {
            if has_handler(ability, HANDLER_PREPARED_ENTRY) {
                let spell_face_id = validate_prepared_entry_handler(ctx, ability)?;
                return Err(LoweringError::native(format!(
                    "prepare entry ({spell_face_id:?}) requires EntryRule::EntersPrepared, CardDefinition.faces, and Card.prepared"
                )));
            }
            if let Some(spell_face_id) = validate_prepare_source_effect_if_present(ctx, ability)? {
                return Err(LoweringError::native(format!(
                    "prepare_source ({spell_face_id:?}) requires Operation::PrepareSource and Card.prepared"
                )));
            }
            Ok(None)
        }
        "class" => {
            if has_handler(ability, HANDLER_CLASS_LEVEL_ACTIVATION) {
                let parsed = validate_class_level_activation(ctx, ability)?;
                return Err(LoweringError::native(format!(
                    "Class Level {} activation requires Operation::GainClassLevel and ActivationRequirements.class_level_equals",
                    parsed.level
                )));
            }
            if has_class_component_scope_handler(ability) {
                let scope = validate_class_component_scope(ctx, ability)?;
                return Err(LoweringError::native(format!(
                    "Class level {} component scope ({:?}) requires ClassLevelScope ability gating in layers/actions/events",
                    scope.minimum_level, scope.child_semantic_keys
                )));
            }
            if ability.event == EVENT_CLASS_LEVEL_CHANGED_SELF {
                let level = validate_class_level_change_trigger(ctx, ability)?;
                return Err(LoweringError::native(format!(
                    "Class level {level} trigger requires TriggerEvent::SelfClassLevelChanged"
                )));
            }
            Ok(None)
        }
        "prototype" => {
            if has_handler(ability, HANDLER_PROTOTYPE) {
                let spec = validate_prototype_handler(ctx, ability)?;
                return Err(LoweringError::native(format!(
                    "Prototype ({}/{}, mv={}) requires CastPermission::Prototype and Card.prototyped",
                    spec.power, spec.toughness, spec.mana_value
                )));
            }
            Ok(None)
        }
        "mutate" => {
            if has_handler(ability, HANDLER_MUTATE) {
                let spec = validate_mutate_handler(ctx, ability)?;
                return Err(LoweringError::native(format!(
                    "Mutate ({}) requires CastPermission::Mutate, Operation::MutateMerge, Card.merged_cards, and Card.mutation_count",
                    spec.mana_cost_text
                )));
            }
            if ability.event == EVENT_MUTATED_SELF {
                validate_mutate_trigger(ctx, ability)?;
                return Err(LoweringError::native(
                    "Mutate trigger requires TriggerEvent::SelfMutated and Card.merged_cards",
                ));
            }
            if ability
                .effects
                .iter()
                .any(|eff| eff.get("op").and_then(Value::as_str) == Some(OP_MUTATE_MERGE))
            {
                return Err(LoweringError::native(
                    "mutate_merge requires Operation::MutateMerge and Card.merged_cards",
                ));
            }
            Ok(None)
        }
        "case" => Err(LoweringError::native(
            "case layout (CR 719) requires Card.case_solved, Operation::SolveCase, and TriggerEvent::CaseSolved",
        )),
        "flip" => Err(LoweringError::native(
            "flip layout (CR 710) requires CardDefinition.faces, Card.flipped, and Operation::FlipSource",
        )),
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
    if exact_u64(&lifecycle["schema_version"], "split Aftermath schema_version")? != 3 {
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
        let nested_obj = has_exact_keys(nested, &["schema_version", "left", "right"], "Fuse descriptor")?;
        require_version_one(&nested_obj["schema_version"], "Fuse descriptor")?;
        nested_obj
    } else {
        require_keys(handler, &["handler_id", "schema_version", "left", "right"], "Fuse handler")?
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

fn is_room_shared_type_marker(ability: &AbilityIR) -> bool {
    ability.event == SHARED_TYPE_FORM_NAME
        || ability
            .ability_id
            .ends_with(":shared-type-doors")
        || ability
            .handlers
            .iter()
            .any(|h| h.get("form").and_then(Value::as_str) == Some(SHARED_TYPE_FORM_NAME))
}

fn validate_room_shared_type_marker(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<()> {
    let (left, right) = validate_two_named_faces(ctx.record, ctx.program, "Room")?;
    let (_ls, lt, lsub) = parse_type_line(&left.type_line);
    let (_rs, rt, rsub) = parse_type_line(&right.type_line);
    if lt != ["enchantment"]
        || rt != ["enchantment"]
        || !lsub.iter().any(|s| s == "room")
        || !rsub.iter().any(|s| s == "room")
    {
        return Err(LoweringError::native(
            "Room shared-type marker requires two Enchantment — Room faces",
        ));
    }
    if !ability.has_capability(CAP_SHARED_TYPE_DOORS) {
        return Err(LoweringError::native(
            "Room shared-type marker requires permanent.shared_type_doors.lifecycle capability",
        ));
    }
    Ok(())
}

fn validate_room_door_trigger(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<String> {
    let (left, right) = validate_two_named_faces(ctx.record, ctx.program, "Room trigger")?;
    if !ability.has_capability(CAP_ROOM_UNLOCK_EVENT) {
        return Err(LoweringError::native(
            "Room trigger requires trigger.event.room_unlock capability",
        ));
    }
    if ability.event == EVENT_ROOM_FULLY_UNLOCKED {
        return Ok("both".to_string());
    }
    let cond = ability.event_condition.as_ref().ok_or_else(|| {
        LoweringError::native("room.door_unlocked trigger requires event_condition")
    })?;
    let obj = cond.as_object().ok_or_else(|| {
        LoweringError::native("room.door_unlocked event_condition must be an object")
    })?;
    let door = obj
        .get("value")
        .or_else(|| obj.get("door"))
        .and_then(Value::as_str)
        .or_else(|| {
            obj.get("all")
                .and_then(Value::as_array)
                .and_then(|clauses| {
                    clauses.iter().find_map(|clause| {
                        let c = clause.as_object()?;
                        if c.get("field").and_then(Value::as_str) == Some("door")
                            && c.get("op").and_then(Value::as_str) == Some("eq")
                        {
                            c.get("value").and_then(Value::as_str)
                        } else {
                            None
                        }
                    })
                })
        })
        .ok_or_else(|| {
            LoweringError::native("room.door_unlocked event_condition must name a door face")
        })?;
    if door != left.name && door != right.name {
        return Err(LoweringError::native(format!(
            "room.door_unlocked door {door:?} does not match either Room face ({:?}, {:?})",
            left.name, right.name
        )));
    }
    Ok(door.to_string())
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
    let _mana_cost = exact_str(&obj["mana_cost"], &format!("{label}.mana_cost"))?;
    let mv_valid = obj["mana_value"]
        .as_f64()
        .is_some_and(|v| v.is_finite() && v >= 0.0)
        && !obj["mana_value"].is_boolean();
    if !mv_valid {
        return Err(LoweringError::native(format!(
            "{label}.mana_value must be a nonnegative number"
        )));
    }
    let raw_colors = exact_str_list(&obj["colors"], &format!("{label}.colors"))?;
    let _colors = parse_unique_wubrg(&raw_colors, &format!("{label}.colors"))?;
    Ok(face_id.to_string())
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
    let (_primary, inset) = validate_two_named_faces(ctx.record, ctx.program, "prepare_source")?;
    let obj = has_exact_keys(
        matching[0],
        &["op", "schema_version", "spell"],
        "prepare_source effect",
    )?;
    require_version_one(&obj["schema_version"], "prepare_source effect")?;
    let face_id =
        validate_prepare_spell_descriptor(&obj["spell"], ctx.record, inset, "prepare_source.spell")?;
    Ok(Some(face_id))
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

/// Build the existing V6 `ActivationSpec` shell for a Class level-bar activation.
///
/// NOTE: callers must still attach `requirements.class_level_equals = Some(level - 1)` and
/// `Operation::GainClassLevel { level }` once those artifact additions exist.
pub fn build_class_level_activation_spec(mana: ManaCost) -> ActivationSpec {
    ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Sorcery,
        cost: ActivationCost {
            mana,
            tap_source: false,
            sacrifice_source: false,
            exile_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
        },
        result: ActivationResult::Stack,
        spend_restriction: None,
        requirements: ActivationRequirements::default(),
    }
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
    require_version_one(&handler_obj["schema_version"], "class-level activation handler")?;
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
        require_version_one(&nested_obj["schema_version"], "class-level activation ability")?;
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
    let (_line_index, _oracle_line) = validate_ab_id_and_line(obj, "class-level activation")?;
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

    Ok(ValidatedClassLevelActivation {
        level,
        mana,
        activation_spec: build_class_level_activation_spec(mana),
    })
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
    let handler_obj = allow_keys(
        handler,
        &[
            "handler_id",
            "schema_version",
            "event",
            "fragment",
            "parent_semantic_key",
            "child_semantic_keys",
            "keywords",
            "applicability",
        ],
        "class component scope",
    )?;
    require_version_one(&handler_obj["schema_version"], "class component scope")?;
    let obj = if let Some(fragment) = handler_obj.get("fragment") {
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
    let parent_semantic_key =
        exact_nonempty_str(&obj["parent_semantic_key"], "class scope.parent_semantic_key")?
            .to_string();
    let raw_children = exact_str_list(&obj["child_semantic_keys"], "class scope.child_semantic_keys")?;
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
    if exact_str(
        &app["designation"],
        "class scope.applicability.designation",
    )? != "class_level"
    {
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
    if !ability.effects.is_empty() || ability.target_schema.is_some() {
        return Err(LoweringError::native(
            "prototype static ability cannot carry effects or target_schema",
        ));
    }
    let handler = single_matching_handler(ability, HANDLER_PROTOTYPE).ok_or_else(|| {
        LoweringError::native(
            "prototype requires exactly one ability.static.prototype.v1 handler",
        )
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
    if !ability.effects.is_empty() || ability.target_schema.is_some() {
        return Err(LoweringError::native(
            "mutate static handler cannot carry effects or target_schema",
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
        has_exact_keys(nested, &["schema_version", "mana_cost"], "mutate descriptor")?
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

/// Strictly validate `permanent.mutated.self` trigger envelope.
pub fn validate_mutate_trigger(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<()> {
    if ctx.record.layout != "mutate" {
        return Err(LoweringError::native(
            "permanent.mutated.self trigger requires mutate layout",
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
pub fn ensure_case_fits_current_card_definition(_header: &ValidatedFaceHeader<'_>) -> LoweringResult<()> {
    Err(LoweringError::native(
        "case layout (CR 719) requires Card.case_solved, Operation::SolveCase, TriggerEvent::CaseSolved, and solved-gated ability scope",
    ))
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
    let toughness =
        parse_optional_stat(bottom_face.toughness.as_deref(), "flip bottom face.toughness")?;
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
pub fn ensure_flip_fits_current_card_definition(flip: &ValidatedFlipCard<'_>) -> LoweringResult<()> {
    Err(LoweringError::native(format!(
        "flip layout (CR 710, secondary face {:?}) requires CardDefinition.faces, Card.flipped, and Operation::FlipSource",
        flip.flipped.face.name
    )))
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
    if !record.faces.is_empty()
        || program.faces.len() != 1
        || program.faces[0].face_id != "front"
    {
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

    let raw_mana = face.mana_cost.as_deref().unwrap_or("").trim();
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
    } else {
        derive_mana_colors(parsed_cost, extended_mana.as_ref())
    };

    let power = parse_optional_stat(face.power.as_deref(), &format!("{label}.power"))?;
    let toughness = parse_optional_stat(face.toughness.as_deref(), &format!("{label}.toughness"))?;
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
            LoweringError::native(format!("{label} requires a fixed integer value (got {text:?})"))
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
        for layout in ["split", "prepare", "class", "prototype", "mutate", "case", "flip"] {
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
        let (types, colors, mv) = combine_split_characteristics(&parsed.left, &parsed.right).unwrap();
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
            key: "trigger:Cramped Vents:n1".to_string(),
            ability_id: "ab1".to_string(),
            face_id: Some("Cramped Vents".to_string()),
            event: EVENT_ROOM_DOOR_UNLOCKED.to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: vec![CAP_ROOM_UNLOCK_EVENT.to_string()],
            event_condition: Some(json!({"field": "door", "op": "eq", "value": "Cramped Vents"})),
            ..AbilityIR::default()
        };
        let r_ctx = LoweringContext::new(&r_rec, &r_prog, 6);
        let err = lower_extra_layout_ability(&r_ctx, &trigger).unwrap_err();
        assert!(err.message.contains("RoomDoorUnlocked"));
    }

    #[test]
    fn prepare_validates_faces_and_entry_handler_then_fails_closed() {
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
        let ctx = LoweringContext::new(&record, &program, 6);
        let err = lower_extra_layout_ability(&ctx, &ability).unwrap_err();
        assert!(err.message.contains("EntryRule::EntersPrepared"));

        // Mismatched oracle_id is rejected as malformed, not a gap.
        let mut bad = ability;
        bad.handlers[0]["spell"]["oracle_id"] = json!("wrong-oracle");
        let bad_err = lower_extra_layout_ability(&ctx, &bad).unwrap_err();
        assert!(bad_err.message.contains("does not match card oracle_id"));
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
        assert!(
            lower_extra_layout_ability(&ctx, &activation)
                .unwrap_err()
                .message
                .contains("Operation::GainClassLevel")
        );

        let scope = AbilityIR {
            key: "static:front:n3".to_string(),
            ability_id: "ab3".to_string(),
            face_id: Some("front".to_string()),
            event: "continuous".to_string(),
            active_zone: "all".to_string(),
            handlers: vec![json!({
                "handler_id": HANDLER_COMPONENT_SCOPE,
                "schema_version": 1,
                "parent_semantic_key": "ability:ab3",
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
            validate_class_component_scope(&ctx, &scope)
                .unwrap()
                .minimum_level,
            2
        );
        assert!(
            lower_extra_layout_ability(&ctx, &scope)
                .unwrap_err()
                .message
                .contains("ClassLevelScope")
        );

        let trigger = AbilityIR {
            key: "trigger:front:n4".to_string(),
            ability_id: "ab4".to_string(),
            face_id: Some("front".to_string()),
            event: EVENT_CLASS_LEVEL_CHANGED_SELF.to_string(),
            active_zone: "battlefield".to_string(),
            event_condition: Some(json!({"field": "level", "op": "eq", "value": 2})),
            ..AbilityIR::default()
        };
        assert_eq!(validate_class_level_change_trigger(&ctx, &trigger).unwrap(), 2);
        assert!(
            lower_extra_layout_ability(&ctx, &trigger)
                .unwrap_err()
                .message
                .contains("SelfClassLevelChanged")
        );
    }

    #[test]
    fn prototype_validates_closed_schema_and_rejects_negative_stats() {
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
        assert!(
            lower_extra_layout_ability(&ctx, &proto)
                .unwrap_err()
                .message
                .contains("CastPermission::Prototype")
        );

        let mut neg = proto;
        neg.handlers[0]["prototype"]["power"] = json!(-1);
        assert!(validate_prototype_handler(&ctx, &neg).is_err());
    }

    #[test]
    fn mutate_preserves_hybrid_symbols_and_rejects_phyrexian() {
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
        assert_eq!(parsed.mana, mana(3, [0, 2, 0, 0, 0, 0]));
        assert_eq!(
            parsed.extended_mana,
            Some(ExtendedManaCost {
                symbols: vec![SpecialManaSymbol::Hybrid {
                    left: ManaColor::Red,
                    right: ManaColor::Green,
                }],
                x_count: 0,
            })
        );
        assert!(
            lower_extra_layout_ability(&ctx, &hybrid)
                .unwrap_err()
                .message
                .contains("CastPermission::Mutate")
        );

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
            key: "trigger:Cramped Vents:n1".to_string(),
            ability_id: "ab1".to_string(),
            face_id: Some("Cramped Vents".to_string()),
            event: EVENT_ROOM_DOOR_UNLOCKED.to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: vec![CAP_ROOM_UNLOCK_EVENT.to_string()],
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
            validate_room_door_trigger(&r_ctx, &r_trigger).unwrap(),
            "Cramped Vents"
        );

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
        assert_eq!(validate_class_level_activation(&c_ctx, &c_act).unwrap().level, 2);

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
        assert_eq!(validate_class_component_scope(&c_ctx, &c_scope).unwrap().minimum_level, 2);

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
        assert!(validate_mutate_handler(&m_ctx, &m_ab).unwrap().extended_mana.is_some());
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
}
