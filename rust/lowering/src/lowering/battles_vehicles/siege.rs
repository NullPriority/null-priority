//! W8_HOOKLIST:
//! - `rust/rules-runtime/src/game/lowering/mod.rs`:
//!   - Add `pub mod w8_battle_ext;` alongside `battles_vehicles` and `transform_layouts`.
//! - `rust/rules-runtime/src/game/lowering/battles_vehicles.rs`:
//!   - Reuse `w8_battle_ext::parse_siege_card_spec(record, program, schema_version)` and
//!     `w8_battle_ext::validate_siege_spec(&spec)` inside `Battle — Siege` lowering once
//!     secondary-face `transform` lowering exits fail-closed gating.
//!   - Delegate front-face intrinsic defense (`EntryRule::IntrinsicCounter`) and defeat
//!     trigger timing (`TriggerEvent::CounterRemoved { kind: Defense, last_only: true }`)
//!     via `w8_battle_ext::siege_front_defense_entry_rule` and
//!     `w8_battle_ext::siege_defeat_trigger_event_contract`.
//! - `rust/rules-runtime/src/game/lowering/transform_layouts.rs`:
//!   - For `layout == "transform"` where `record.faces[0]` is `Battle — Siege`:
//!     join missing front `mana_cost` / `defense` (37/37 corpus rows) and missing back
//!     `power`/`toughness` (24/37) or `loyalty` (1/37) strictly from `record.faces[]`.
//!   - Permit `Sorcery` back faces (`BackFaceExecutionKind::CastSpellResolveOnly`, 2/37 rows)
//!     to resolve onto the stack and move to graveyard rather than entering the battlefield.
//! - `rust/rules-runtime/src/game/artifacts/`:
//!   - Add `Operation::ExileAndMayCastTransformedFree` (CR 310.11b: exile defeated Siege,
//!     optionally cast its back face transformed without paying its mana cost).
//!   - Support transformed-spell resolution routing for non-permanent back faces (`Sorcery`).
//!   - Support transformed-permanent entry intrinsic counters (`Planeswalker` loyalty, `Saga` lore).
//!   - Support transformed-creature optional graveyard-copy replacement (`enter_as_copy`).
//! - `rust/rules-runtime/src/game/layers/facts.rs`:
//!   - Apply CR 712.8e: transformed back faces inherit the front face's printed mana value.
//! - `rust/rules-runtime/src/game/events/zone.rs`:
//!   - Trigger CR 310.11b defeat when the last `CounterKind::Defense` counter is removed from
//!     a `Battle — Siege` on the battlefield (and clear `FaceState::Back` on zone departure).
//!
//! Wave 8F additive zero-compile submodule for `Battle — Siege` (CR 310) and
//! secondary-face `transform` execution requirements mined from
//! `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`.
//!
//! ## Corpus Census (exact)
//! - `battle_total`: 39
//!   - `Battle — Control Point` (non-commander-legal): 2 (*Occupation of Kulrath*, *Occupation of Llanowar*)
//!   - `Battle — Siege` (all blocked_native / card_level_native, 0 findings, 0 strict_issues): 37
//!     - Commander-legal: 36
//!     - Non-commander-legal: 1 (*The Battle of Dragon Brothers // Fate Reforged*)
//! - Blocker breakdown across all 37 `Battle — Siege` cards:
//!   - `multi-face layout "transform" carries N unlowered secondary-face ability/abilities`: 33
//!   - `secondary face "..." in layout "transform" carries unlowered oracle text`: 4
//!     (*Lazotep Convert*, *Valor's Reach Tag Team*, *Primordial Plasm*, *Guildpact Paragon*)
//! - `program.faces` missing printed fields (must join from `record.faces[]`):
//!   - Front face (`faces[0]`): `mana_cost` and `defense` missing on 37/37.
//!   - Back face (`faces[1]`): `power`/`toughness` missing on 24/37, `loyalty` missing on 1/37.
//! - Back-face execution categories (all 37):
//!   - `PermanentCreature`: 23 (21 fixed P/T, 2 CDA `*/*`: *Winnowing Forces*, *Vertex Paladin*)
//!   - `PermanentEnchantment`: 7
//!   - `CastSpellResolveOnly` (Sorcery): 2 (*Awaken the Maelstrom*, *Valor's Reach Tag Team*)
//!   - `PermanentVehicle`: 1 (*Aetherwing, Golden-Scale Flagship*, CDA `*/4`, Crew 1)
//!   - `PermanentEquipment`: 1 (*Holy Frazzle-Cannon*)
//!   - `PermanentPlaneswalker`: 1 (*Teferi Akosa of Zhalfir*, loyalty 4)
//!   - `PermanentArtifact`: 1 (*Overloaded Mage-Ring*)
//!   - `PermanentSaga`: 1 (*Fate Reforged*, non-CL)
//! - Cards carrying upstream `program.residuals`: 19/37.
//!
//! Zero shortcuts, zero `todo!()`/`unimplemented!()`, zero card-name dispatch,
//! zero silent fallbacks, zero modifications to existing files.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;
use std::fmt;

use super::{is_siege_battle, parse_battle_defense};
use crate::lowering::context::{LoweringError, LoweringResult, card_type_from_name, mana_color_from_symbol};
use crate::lowering::input::{CardProgram, CardRecord, FaceIR, parse_type_line};
use _np_rules_native::game::artifacts::entry::{EntryRule, IntrinsicCounterType};
use _np_rules_native::game::artifacts::instruction::CounterKind;
use _np_rules_native::game::artifacts::{CardType, ManaColor, TriggerEvent};

/// Total `Battle` cards present in `corpus_enriched_jsonl`.
pub(crate) const BATTLE_TOTAL: usize = 39;
/// Total blocked `Battle — Siege` cards in `np_project_v6_wave7_final/results.jsonl`.
pub(crate) const BATTLE_SIEGE_BLOCKED_TOTAL: usize = 37;
/// Commander-legal blocked `Battle — Siege` cards.
pub(crate) const BATTLE_SIEGE_CL_BLOCKED: usize = 36;
/// Non-commander-legal blocked `Battle — Siege` cards (*The Battle of Dragon Brothers // Fate Reforged*).
pub(crate) const BATTLE_SIEGE_NON_CL_BLOCKED: usize = 1;
/// Non-Siege `Battle — Control Point` cards (both non-commander-legal).
pub(crate) const BATTLE_CONTROL_POINT_NON_CL: usize = 2;
/// Sieges blocked by unlowered secondary-face abilities on `layout == "transform"`.
pub(crate) const SIEGE_BLOCKED_UNLOWERED_SECONDARY_ABILITIES: usize = 33;
/// Sieges blocked by unlowered secondary-face oracle text on `layout == "transform"`.
pub(crate) const SIEGE_BLOCKED_UNLOWERED_ORACLE_TEXT: usize = 4;
/// Minimum schema version required for native `Battle — Siege` lowering.
pub(crate) const MIN_SIEGE_SCHEMA_VERSION: u16 = 6;
/// Canonical Scryfall layout string required for all Siege Battles.
pub(crate) const SIEGE_TRANSFORM_LAYOUT: &str = "transform";

/// Closed set of printed `Battle` subtypes observed in the corpus.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum BattleSubtype {
    /// CR 310.11 Siege (37/39 corpus Battles).
    Siege,
    /// Non-commander-legal Control Point (2/39 corpus Battles).
    ControlPoint,
}

impl BattleSubtype {
    pub(crate) fn from_subtypes(subtypes: &[String]) -> Option<Self> {
        if subtypes.iter().any(|s| s.eq_ignore_ascii_case("siege")) {
            Some(Self::Siege)
        } else if subtypes
            .iter()
            .any(|s| s.eq_ignore_ascii_case("control point"))
        {
            Some(Self::ControlPoint)
        } else {
            None
        }
    }
}

/// Classification of the blocker recorded in `np_project_v6_wave7_final/results.jsonl`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum SiegeBlockerKind {
    UnloweredSecondaryFaceAbilities { unlowered_count: u16 },
    UnloweredSecondaryOracleText,
}

/// Closed set of secondary-face execution models for transformed `Battle — Siege` back faces.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum BackFaceExecutionKind {
    /// `Sorcery` (or `Instant`) back face: cast transformed onto the stack, resolves to graveyard.
    CastSpellResolveOnly,
    /// Non-Vehicle `Creature` back face (may also be Legendary or Enchantment Creature).
    PermanentCreature,
    /// `Artifact — Vehicle` back face (requires printed P/T and Crew ability lowering).
    PermanentVehicle,
    /// `Artifact — Equipment` back face.
    PermanentEquipment,
    /// `Planeswalker` back face (enters with printed loyalty counters).
    PermanentPlaneswalker,
    /// Non-Saga, non-Creature `Enchantment` back face.
    PermanentEnchantment,
    /// Non-Vehicle, non-Equipment, non-Creature `Artifact` back face.
    PermanentArtifact,
    /// `Enchantment — Saga` back face (enters with 1 lore counter; chapter trigger timing).
    PermanentSaga,
}

impl BackFaceExecutionKind {
    /// True when casting the transformed back face creates a permanent on the battlefield.
    pub(crate) const fn enters_battlefield(self) -> bool {
        !matches!(self, Self::CastSpellResolveOnly)
    }

    /// True when the back face requires printed power/toughness metadata.
    pub(crate) const fn requires_pt(self) -> bool {
        matches!(self, Self::PermanentCreature | Self::PermanentVehicle)
    }

    /// True when the back face requires printed starting loyalty metadata.
    pub(crate) const fn requires_loyalty(self) -> bool {
        matches!(self, Self::PermanentPlaneswalker)
    }

    /// Returns the intrinsic counter kind placed on entry for this transformed back face, if any.
    pub(crate) const fn entry_intrinsic_counter(self) -> Option<CounterKind> {
        match self {
            Self::PermanentPlaneswalker => Some(CounterKind::Loyalty),
            Self::PermanentSaga => Some(CounterKind::Lore),
            _ => None,
        }
    }
}

/// Printed stat specification for the transformed back face (sourced from `record.faces[1]`).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum BackFaceStatSpec {
    None,
    FixedPT {
        power: i32,
        toughness: i32,
    },
    CdaPT {
        power_raw: String,
        toughness_raw: String,
    },
    PlaneswalkerLoyalty {
        loyalty: u32,
    },
}

/// Printed color characteristic policy for a transformed back face (CR 202.2 / CR 204).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum BackFaceColorPolicy {
    ColorIndicator(Vec<ManaColor>),
    Colorless,
}

/// Destination zone when the cast transformed back face resolves (CR 310.11b / CR 608.3).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum TransformedResolutionDestination {
    Battlefield,
    Graveyard,
}

/// Which printed attributes had to be joined from `record.faces[]` because `program.faces[]`
/// omitted them.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
pub(crate) struct PrintedFaceJoinAudit {
    pub(crate) front_joined_fields: BTreeSet<String>,
    pub(crate) back_joined_fields: BTreeSet<String>,
}

/// Strict CR 310.11b defeat-and-transform execution specification.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub(crate) struct SiegeDefeatTransformSpec {
    /// Must be `true`: defeated Siege is exiled before casting the back face (CR 310.11b).
    pub(crate) exile_source: bool,
    /// Must be `true`: casting the transformed back face is optional (CR 310.11b "may").
    pub(crate) optional_cast: bool,
    /// Must be `true`: back face is cast without paying its mana cost (CR 310.11b).
    pub(crate) without_paying_mana_cost: bool,
    /// Must be `true`: back face derives its mana value from the front face (CR 712.8e).
    pub(crate) uses_front_mana_value: bool,
    /// Target zone on resolution of the transformed back face.
    pub(crate) resolution_destination: TransformedResolutionDestination,
    /// True when the front oracle text omits the reminder text line (e.g., dense rules text).
    pub(crate) omits_reminder_text: bool,
    /// Intrinsic entry counter placed if the transformed permanent is a Planeswalker or Saga.
    pub(crate) back_entry_intrinsic_counter: Option<CounterKind>,
    /// True when the back face defines an optional graveyard-copy entry replacement.
    pub(crate) back_enters_as_copy_optional: bool,
}

/// Complete strict specification for one `Battle — Siege` card.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub(crate) struct SiegeCardSpec {
    pub(crate) oracle_id: String,
    pub(crate) schema_version: u16,
    pub(crate) commander_legal: bool,
    pub(crate) layout: String,
    pub(crate) front_face_name: String,
    pub(crate) back_face_name: String,
    pub(crate) front_mana_cost: String,
    pub(crate) front_defense: u32,
    pub(crate) back_type_line: String,
    pub(crate) back_execution_kind: BackFaceExecutionKind,
    pub(crate) back_stats: BackFaceStatSpec,
    pub(crate) back_colors: BackFaceColorPolicy,
    pub(crate) back_ability_count: u16,
    pub(crate) residual_count: u16,
    pub(crate) face_join_audit: PrintedFaceJoinAudit,
    pub(crate) defeat_transform: SiegeDefeatTransformSpec,
}

/// Structured validation error for `SiegeCardSpec` and `SiegeDefeatTransformSpec`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct SiegeValidationError {
    pub(crate) field: &'static str,
    pub(crate) message: String,
}

impl SiegeValidationError {
    fn new(field: &'static str, message: impl Into<String>) -> Self {
        Self {
            field,
            message: message.into(),
        }
    }
}

impl fmt::Display for SiegeValidationError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(out, "siege.{}: {}", self.field, self.message)
    }
}

impl std::error::Error for SiegeValidationError {}

/// Classify a transformed back face's execution kind from its printed type line.
pub(crate) fn classify_back_face_execution(type_line: &str) -> LoweringResult<BackFaceExecutionKind> {
    let (_supertypes, raw_types, subtypes) = parse_type_line(type_line);
    let mut card_types = Vec::with_capacity(raw_types.len());
    for raw in &raw_types {
        let ct = card_type_from_name(raw).ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported card type {raw:?} in transformed Siege back-face type line {type_line:?}"
            ))
        })?;
        card_types.push(ct);
    }
    let has_type = |t: CardType| card_types.contains(&t);
    let has_subtype = |sub: &str| subtypes.iter().any(|s| s.eq_ignore_ascii_case(sub));

    if has_type(CardType::Sorcery) || has_type(CardType::Instant) {
        return Ok(BackFaceExecutionKind::CastSpellResolveOnly);
    }
    if has_type(CardType::Planeswalker) {
        return Ok(BackFaceExecutionKind::PermanentPlaneswalker);
    }
    if has_subtype("saga") && has_type(CardType::Enchantment) {
        return Ok(BackFaceExecutionKind::PermanentSaga);
    }
    if has_subtype("vehicle") && has_type(CardType::Artifact) {
        return Ok(BackFaceExecutionKind::PermanentVehicle);
    }
    if has_subtype("equipment") && has_type(CardType::Artifact) {
        return Ok(BackFaceExecutionKind::PermanentEquipment);
    }
    if has_type(CardType::Creature) {
        return Ok(BackFaceExecutionKind::PermanentCreature);
    }
    if has_type(CardType::Enchantment) {
        return Ok(BackFaceExecutionKind::PermanentEnchantment);
    }
    if has_type(CardType::Artifact) {
        return Ok(BackFaceExecutionKind::PermanentArtifact);
    }

    Err(LoweringError::native(format!(
        "unsupported transformed Siege back-face type line: {type_line:?}"
    )))
}

/// Strictly parse printed back-face P/T or starting loyalty consistent with `kind`.
pub(crate) fn parse_back_face_stat_spec(
    kind: BackFaceExecutionKind,
    face: &FaceIR,
) -> LoweringResult<BackFaceStatSpec> {
    let power = face
        .power
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty());
    let toughness = face
        .toughness
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty());
    let loyalty = face
        .loyalty
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty());

    if kind.requires_pt() {
        let (p, t) = match (power, toughness) {
            (Some(p), Some(t)) => (p, t),
            _ => {
                return Err(LoweringError::native(format!(
                    "transformed back face {:?} requires both power and toughness",
                    face.name
                )));
            }
        };
        if loyalty.is_some() {
            return Err(LoweringError::native(format!(
                "transformed back face {:?} cannot declare loyalty alongside P/T",
                face.name
            )));
        }
        if p.contains('*') || t.contains('*') {
            return Ok(BackFaceStatSpec::CdaPT {
                power_raw: p.to_string(),
                toughness_raw: t.to_string(),
            });
        }
        let parsed_p = p.parse::<i32>().map_err(|_| {
            LoweringError::native(format!("invalid back-face power {p:?} on {:?}", face.name))
        })?;
        let parsed_t = t.parse::<i32>().map_err(|_| {
            LoweringError::native(format!(
                "invalid back-face toughness {t:?} on {:?}",
                face.name
            ))
        })?;
        return Ok(BackFaceStatSpec::FixedPT {
            power: parsed_p,
            toughness: parsed_t,
        });
    }

    if kind.requires_loyalty() {
        if power.is_some() || toughness.is_some() {
            return Err(LoweringError::native(format!(
                "transformed Planeswalker back face {:?} cannot declare P/T",
                face.name
            )));
        }
        let raw = loyalty.ok_or_else(|| {
            LoweringError::native(format!(
                "transformed Planeswalker back face {:?} requires printed loyalty",
                face.name
            ))
        })?;
        let parsed = raw.parse::<u32>().map_err(|_| {
            LoweringError::native(format!(
                "invalid back-face loyalty {raw:?} on {:?}",
                face.name
            ))
        })?;
        if parsed == 0 {
            return Err(LoweringError::native(format!(
                "transformed Planeswalker back face {:?} must have positive loyalty",
                face.name
            )));
        }
        return Ok(BackFaceStatSpec::PlaneswalkerLoyalty { loyalty: parsed });
    }

    if power.is_some() || toughness.is_some() || loyalty.is_some() {
        return Err(LoweringError::native(format!(
            "transformed non-creature/non-planeswalker back face {:?} must not carry P/T or loyalty",
            face.name
        )));
    }
    Ok(BackFaceStatSpec::None)
}

fn parse_back_face_colors(face: &FaceIR) -> LoweringResult<BackFaceColorPolicy> {
    let raw = face
        .color_indicator
        .as_deref()
        .unwrap_or(face.colors.as_slice());
    if raw.is_empty() {
        return Ok(BackFaceColorPolicy::Colorless);
    }
    let mut colors = Vec::with_capacity(raw.len());
    for sym in raw {
        let color = mana_color_from_symbol(sym.trim()).ok_or_else(|| {
            LoweringError::native(format!(
                "invalid back-face color symbol {sym:?} on {:?}",
                face.name
            ))
        })?;
        if color == ManaColor::Colorless {
            return Err(LoweringError::native(format!(
                "colorless symbol {sym:?} is not valid in back-face color indicator on {:?}",
                face.name
            )));
        }
        if !colors.contains(&color) {
            colors.push(color);
        }
    }
    Ok(BackFaceColorPolicy::ColorIndicator(colors))
}

fn compute_joined_fields(printed: &FaceIR, program: Option<&FaceIR>) -> BTreeSet<String> {
    let mut joined = BTreeSet::new();
    let is_missing = |opt: Option<&str>| opt.map(str::trim).filter(|s| !s.is_empty()).is_none();
    let check =
        |field: &str, p_val: Option<&str>, prog_val: Option<&str>, out: &mut BTreeSet<String>| {
            if !is_missing(p_val) && is_missing(prog_val) {
                out.insert(field.to_string());
            }
        };
    let prog_mc = program.and_then(|f| f.mana_cost.as_deref());
    let prog_def = program.and_then(|f| f.defense.as_deref());
    let prog_pow = program.and_then(|f| f.power.as_deref());
    let prog_tgh = program.and_then(|f| f.toughness.as_deref());
    let prog_loy = program.and_then(|f| f.loyalty.as_deref());

    check(
        "mana_cost",
        printed.mana_cost.as_deref(),
        prog_mc,
        &mut joined,
    );
    check("defense", printed.defense.as_deref(), prog_def, &mut joined);
    check("power", printed.power.as_deref(), prog_pow, &mut joined);
    check(
        "toughness",
        printed.toughness.as_deref(),
        prog_tgh,
        &mut joined,
    );
    check("loyalty", printed.loyalty.as_deref(), prog_loy, &mut joined);
    joined
}

fn find_program_face<'a>(program: &'a CardProgram, printed: &FaceIR) -> Option<&'a FaceIR> {
    program.faces.iter().find(|pf| {
        (!pf.face_id.trim().is_empty() && pf.face_id.trim() == printed.face_id.trim())
            || (!pf.name.trim().is_empty() && pf.name.trim() == printed.name.trim())
    })
}

/// Strictly parse a `Battle — Siege` card record + program into a typed `SiegeCardSpec`.
pub(crate) fn parse_siege_card_spec(
    record: &CardRecord,
    program: &CardProgram,
    schema_version: u16,
) -> LoweringResult<SiegeCardSpec> {
    if schema_version < MIN_SIEGE_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "Battle — Siege requires schema_version >= {MIN_SIEGE_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    if record.layout.trim() != SIEGE_TRANSFORM_LAYOUT {
        return Err(LoweringError::native(format!(
            "Battle — Siege requires layout {SIEGE_TRANSFORM_LAYOUT:?}, got {:?}",
            record.layout
        )));
    }
    if record.faces.len() != 2 {
        return Err(LoweringError::native(format!(
            "Battle — Siege requires exactly 2 printed faces, got {}",
            record.faces.len()
        )));
    }

    let front_printed = &record.faces[0];
    let back_printed = &record.faces[1];
    let (_front_supertypes, front_raw_types, front_subtypes) =
        parse_type_line(&front_printed.type_line);
    let mut front_card_types = Vec::with_capacity(front_raw_types.len());
    for raw in &front_raw_types {
        let ct = card_type_from_name(raw).ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported card type {raw:?} on front face {:?} ({:?})",
                front_printed.name, front_printed.type_line
            ))
        })?;
        front_card_types.push(ct);
    }
    if !is_siege_battle(&front_card_types, &front_subtypes) {
        return Err(LoweringError::native(format!(
            "front face {:?} is not a Battle — Siege ({:?})",
            front_printed.name, front_printed.type_line
        )));
    }

    let front_mana_cost = front_printed
        .mana_cost
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .ok_or_else(|| LoweringError::native("Siege front face missing printed mana_cost"))?
        .to_string();
    let raw_defense = front_printed
        .defense
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .ok_or_else(|| LoweringError::native("Siege front face missing printed defense"))?;
    let front_defense = parse_battle_defense(raw_defense)?;

    let back_execution_kind = classify_back_face_execution(&back_printed.type_line)?;
    let back_stats = parse_back_face_stat_spec(back_execution_kind, back_printed)?;
    let back_colors = parse_back_face_colors(back_printed)?;

    let front_prog = find_program_face(program, front_printed);
    let back_prog = find_program_face(program, back_printed);
    let back_prog_id = back_prog
        .map(|f| f.face_id.trim())
        .filter(|id| !id.is_empty())
        .unwrap_or(back_printed.name.trim());
    let back_ability_count = u16::try_from(
        program
            .abilities
            .iter()
            .filter(|ab| ab.resolved_face_id() == Some(back_prog_id))
            .count(),
    )
    .map_err(|_| LoweringError::native("back-face ability count overflows u16"))?;
    let residual_count = u16::try_from(program.residuals.len())
        .map_err(|_| LoweringError::native("program residual count overflows u16"))?;

    let front_lower = front_printed.oracle_text.to_ascii_lowercase();
    let omits_reminder_text =
        !(front_lower.contains("defeated") && front_lower.contains("transformed"));
    let back_lower = back_printed.oracle_text.to_ascii_lowercase();
    let back_enters_as_copy_optional = back_lower.contains("enter as a copy");

    let resolution_destination = if back_execution_kind.enters_battlefield() {
        TransformedResolutionDestination::Battlefield
    } else {
        TransformedResolutionDestination::Graveyard
    };

    let spec = SiegeCardSpec {
        oracle_id: record.oracle_id.clone(),
        schema_version,
        commander_legal: record.commander_legal,
        layout: record.layout.clone(),
        front_face_name: front_printed.name.clone(),
        back_face_name: back_printed.name.clone(),
        front_mana_cost,
        front_defense,
        back_type_line: back_printed.type_line.clone(),
        back_execution_kind,
        back_stats,
        back_colors,
        back_ability_count,
        residual_count,
        face_join_audit: PrintedFaceJoinAudit {
            front_joined_fields: compute_joined_fields(front_printed, front_prog),
            back_joined_fields: compute_joined_fields(back_printed, back_prog),
        },
        defeat_transform: SiegeDefeatTransformSpec {
            exile_source: true,
            optional_cast: true,
            without_paying_mana_cost: true,
            uses_front_mana_value: true,
            resolution_destination,
            omits_reminder_text,
            back_entry_intrinsic_counter: back_execution_kind.entry_intrinsic_counter(),
            back_enters_as_copy_optional,
        },
    };

    validate_siege_spec(&spec).map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(spec)
}

/// Strictly validate CR 310.11b defeat-and-transform invariants against the back face kind.
pub(crate) fn validate_siege_defeat_transform(
    kind: BackFaceExecutionKind,
    dt: &SiegeDefeatTransformSpec,
) -> Result<(), SiegeValidationError> {
    if !dt.exile_source {
        return Err(SiegeValidationError::new(
            "defeat_transform.exile_source",
            "CR 310.11b requires exiling the defeated Siege before casting transformed",
        ));
    }
    if !dt.optional_cast {
        return Err(SiegeValidationError::new(
            "defeat_transform.optional_cast",
            "CR 310.11b casting of the transformed back face must be optional",
        ));
    }
    if !dt.without_paying_mana_cost {
        return Err(SiegeValidationError::new(
            "defeat_transform.without_paying_mana_cost",
            "CR 310.11b casts the transformed back face without paying its mana cost",
        ));
    }
    if !dt.uses_front_mana_value {
        return Err(SiegeValidationError::new(
            "defeat_transform.uses_front_mana_value",
            "CR 712.8e requires transformed back face to use front face mana value",
        ));
    }
    let expected_dest = if kind.enters_battlefield() {
        TransformedResolutionDestination::Battlefield
    } else {
        TransformedResolutionDestination::Graveyard
    };
    if dt.resolution_destination != expected_dest {
        return Err(SiegeValidationError::new(
            "defeat_transform.resolution_destination",
            format!(
                "back-face kind {kind:?} requires destination {expected_dest:?}, got {:?}",
                dt.resolution_destination
            ),
        ));
    }
    if dt.back_entry_intrinsic_counter != kind.entry_intrinsic_counter() {
        return Err(SiegeValidationError::new(
            "defeat_transform.back_entry_intrinsic_counter",
            format!(
                "back-face kind {kind:?} requires intrinsic counter {:?}, got {:?}",
                kind.entry_intrinsic_counter(),
                dt.back_entry_intrinsic_counter
            ),
        ));
    }
    if dt.back_enters_as_copy_optional && !kind.enters_battlefield() {
        return Err(SiegeValidationError::new(
            "defeat_transform.back_enters_as_copy_optional",
            "non-permanent back face cannot enter as a copy",
        ));
    }
    Ok(())
}

/// Strictly validate all structural, stat, and CR 310.11b execution invariants on `SiegeCardSpec`.
pub(crate) fn validate_siege_spec(spec: &SiegeCardSpec) -> Result<(), SiegeValidationError> {
    if spec.schema_version < MIN_SIEGE_SCHEMA_VERSION {
        return Err(SiegeValidationError::new(
            "schema_version",
            format!(
                "expected >= {MIN_SIEGE_SCHEMA_VERSION}, got {}",
                spec.schema_version
            ),
        ));
    }
    if spec.layout != SIEGE_TRANSFORM_LAYOUT {
        return Err(SiegeValidationError::new(
            "layout",
            format!("expected {SIEGE_TRANSFORM_LAYOUT:?}, got {:?}", spec.layout),
        ));
    }
    if spec.front_face_name.trim().is_empty() || spec.back_face_name.trim().is_empty() {
        return Err(SiegeValidationError::new(
            "face_names",
            "both front and back face names must be non-empty",
        ));
    }
    if spec.front_mana_cost.trim().is_empty() {
        return Err(SiegeValidationError::new(
            "front_mana_cost",
            "front mana cost must be non-empty",
        ));
    }
    if spec.back_type_line.trim().is_empty() {
        return Err(SiegeValidationError::new(
            "back_type_line",
            "back type line must be non-empty",
        ));
    }
    if spec.front_defense == 0 || spec.front_defense > i32::MAX as u32 {
        return Err(SiegeValidationError::new(
            "front_defense",
            format!("front defense out of range: {}", spec.front_defense),
        ));
    }
    match (&spec.back_execution_kind, &spec.back_stats) {
        (k, BackFaceStatSpec::FixedPT { power, toughness }) if k.requires_pt() => {
            if *power < 0 || *toughness < 0 {
                return Err(SiegeValidationError::new(
                    "back_stats",
                    "fixed back-face P/T must be non-negative",
                ));
            }
        }
        (
            k,
            BackFaceStatSpec::CdaPT {
                power_raw,
                toughness_raw,
            },
        ) if k.requires_pt() => {
            if !power_raw.contains('*') && !toughness_raw.contains('*') {
                return Err(SiegeValidationError::new(
                    "back_stats",
                    "CdaPT must contain '*' in power or toughness",
                ));
            }
        }
        (k, BackFaceStatSpec::PlaneswalkerLoyalty { loyalty }) if k.requires_loyalty() => {
            if *loyalty == 0 {
                return Err(SiegeValidationError::new(
                    "back_stats",
                    "planeswalker loyalty must be positive",
                ));
            }
        }
        (k, BackFaceStatSpec::None) if !k.requires_pt() && !k.requires_loyalty() => {}
        (k, s) => {
            return Err(SiegeValidationError::new(
                "back_stats",
                format!("stat spec {s:?} is incompatible with back-face kind {k:?}"),
            ));
        }
    }
    if let BackFaceColorPolicy::ColorIndicator(colors) = &spec.back_colors {
        if colors.is_empty() {
            return Err(SiegeValidationError::new(
                "back_colors",
                "ColorIndicator must contain at least one color (use Colorless otherwise)",
            ));
        }
        if colors.contains(&ManaColor::Colorless) {
            return Err(SiegeValidationError::new(
                "back_colors",
                "ColorIndicator must not contain ManaColor::Colorless (CR 202.2 / CR 204)",
            ));
        }
    }
    validate_siege_defeat_transform(spec.back_execution_kind, &spec.defeat_transform)
}

/// Canonical CR 310.4b intrinsic defense entry rule derived from a validated `SiegeCardSpec`.
pub(crate) fn siege_front_defense_entry_rule(spec: &SiegeCardSpec) -> LoweringResult<EntryRule> {
    validate_siege_spec(spec).map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(EntryRule::IntrinsicCounter {
        counter: CounterKind::Defense,
        amount: spec.front_defense,
        required_type: Some(IntrinsicCounterType::Battle),
    })
}

/// Canonical CR 310.11b defeat trigger timing event derived from a validated `SiegeCardSpec`.
pub(crate) fn siege_defeat_trigger_event_contract(spec: &SiegeCardSpec) -> LoweringResult<TriggerEvent> {
    validate_siege_spec(spec).map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(TriggerEvent::CounterRemoved {
        kind: Some(CounterKind::Defense),
        predicate: None,
        last_only: true,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_siege_record(
        front_name: &str,
        front_mc: &str,
        front_def: &str,
        front_oracle: &str,
        back_name: &str,
        back_type: &str,
        back_power: Option<&str>,
        back_toughness: Option<&str>,
        back_loyalty: Option<&str>,
        back_colors: Vec<&str>,
        back_oracle: &str,
    ) -> CardRecord {
        CardRecord {
            oracle_id: "00000000-0000-0000-0000-000000000001".to_string(),
            name: format!("{front_name} // {back_name}"),
            layout: "transform".to_string(),
            type_line: format!("Battle — Siege // {back_type}"),
            commander_legal: true,
            faces: vec![
                FaceIR {
                    name: front_name.to_string(),
                    type_line: "Battle — Siege".to_string(),
                    mana_cost: Some(front_mc.to_string()),
                    defense: Some(front_def.to_string()),
                    oracle_text: front_oracle.to_string(),
                    ..FaceIR::default()
                },
                FaceIR {
                    name: back_name.to_string(),
                    type_line: back_type.to_string(),
                    power: back_power.map(str::to_string),
                    toughness: back_toughness.map(str::to_string),
                    loyalty: back_loyalty.map(str::to_string),
                    colors: back_colors.into_iter().map(str::to_string).collect(),
                    oracle_text: back_oracle.to_string(),
                    ..FaceIR::default()
                },
            ],
            ..CardRecord::default()
        }
    }

    fn sample_program_omitting_printed_stats(front_name: &str, back_name: &str) -> CardProgram {
        CardProgram {
            oracle_id: "00000000-0000-0000-0000-000000000001".to_string(),
            faces: vec![
                FaceIR {
                    face_id: front_name.to_string(),
                    name: front_name.to_string(),
                    type_line: "Battle — Siege".to_string(),
                    ..FaceIR::default()
                },
                FaceIR {
                    face_id: back_name.to_string(),
                    name: back_name.to_string(),
                    ..FaceIR::default()
                },
            ],
            ..CardProgram::default()
        }
    }

    #[test]
    fn permanent_creature_siege_spec_parses_and_joins_printed_fields() {
        let record = sample_siege_record(
            "Invasion of Azgol",
            "{B}{R}",
            "4",
            "(As a Siege enters, choose an opponent to protect it. When it's defeated, exile it, then cast it transformed.)",
            "Ashen Reaper",
            "Creature — Zombie Elemental",
            Some("2"),
            Some("1"),
            None,
            vec!["B", "R"],
            "Menace",
        );
        let program = sample_program_omitting_printed_stats("Invasion of Azgol", "Ashen Reaper");
        let spec = parse_siege_card_spec(&record, &program, 6).expect("valid siege");
        assert_eq!(
            spec.back_execution_kind,
            BackFaceExecutionKind::PermanentCreature
        );
        assert_eq!(
            spec.back_stats,
            BackFaceStatSpec::FixedPT {
                power: 2,
                toughness: 1
            }
        );
        assert!(
            spec.face_join_audit
                .front_joined_fields
                .contains("mana_cost")
        );
        assert!(spec.face_join_audit.front_joined_fields.contains("defense"));
        assert!(spec.face_join_audit.back_joined_fields.contains("power"));
        assert!(
            spec.face_join_audit
                .back_joined_fields
                .contains("toughness")
        );
        assert_eq!(
            siege_front_defense_entry_rule(&spec).unwrap(),
            EntryRule::IntrinsicCounter {
                counter: CounterKind::Defense,
                amount: 4,
                required_type: Some(IntrinsicCounterType::Battle),
            }
        );
        assert_eq!(
            siege_defeat_trigger_event_contract(&spec).unwrap(),
            TriggerEvent::CounterRemoved {
                kind: Some(CounterKind::Defense),
                predicate: None,
                last_only: true,
            }
        );
    }

    #[test]
    fn sorcery_back_face_siege_routes_to_graveyard_and_flags_omitted_reminder() {
        let record = sample_siege_record(
            "Invasion of Alara",
            "{W}{U}{B}{R}{G}",
            "7",
            "When this Siege enters, exile cards from the top of your library.",
            "Awaken the Maelstrom",
            "Sorcery",
            None,
            None,
            None,
            vec!["B", "G", "R", "U", "W"],
            "Awaken the Maelstrom is all colors.",
        );
        let program =
            sample_program_omitting_printed_stats("Invasion of Alara", "Awaken the Maelstrom");
        let spec = parse_siege_card_spec(&record, &program, 6).expect("valid sorcery siege");
        assert_eq!(
            spec.back_execution_kind,
            BackFaceExecutionKind::CastSpellResolveOnly
        );
        assert_eq!(
            spec.defeat_transform.resolution_destination,
            TransformedResolutionDestination::Graveyard
        );
        assert!(spec.defeat_transform.omits_reminder_text);
        assert_eq!(spec.back_stats, BackFaceStatSpec::None);
    }

    #[test]
    fn cda_vehicle_and_planeswalker_back_faces_enforce_stat_invariants() {
        let vehicle = sample_siege_record(
            "Invasion of Kaladesh",
            "{U}{R}",
            "4",
            "(When it's defeated, exile it, then cast it transformed.)",
            "Aetherwing, Golden-Scale Flagship",
            "Legendary Artifact — Vehicle",
            Some("*"),
            Some("4"),
            None,
            vec!["R", "U"],
            "Flying. Crew 1.",
        );
        let v_spec = parse_siege_card_spec(
            &vehicle,
            &sample_program_omitting_printed_stats(
                "Invasion of Kaladesh",
                "Aetherwing, Golden-Scale Flagship",
            ),
            6,
        )
        .expect("valid vehicle siege");
        assert_eq!(
            v_spec.back_execution_kind,
            BackFaceExecutionKind::PermanentVehicle
        );
        assert_eq!(
            v_spec.back_stats,
            BackFaceStatSpec::CdaPT {
                power_raw: "*".to_string(),
                toughness_raw: "4".to_string(),
            }
        );

        let pw = sample_siege_record(
            "Invasion of New Phyrexia",
            "{X}{W}{U}",
            "6",
            "(When it's defeated, exile it, then cast it transformed.)",
            "Teferi Akosa of Zhalfir",
            "Legendary Planeswalker — Teferi",
            None,
            None,
            Some("4"),
            vec!["U", "W"],
            "+1: Draw two cards.",
        );
        let pw_spec = parse_siege_card_spec(
            &pw,
            &sample_program_omitting_printed_stats(
                "Invasion of New Phyrexia",
                "Teferi Akosa of Zhalfir",
            ),
            6,
        )
        .expect("valid planeswalker siege");
        assert_eq!(
            pw_spec.back_execution_kind,
            BackFaceExecutionKind::PermanentPlaneswalker
        );
        assert_eq!(
            pw_spec.back_stats,
            BackFaceStatSpec::PlaneswalkerLoyalty { loyalty: 4 }
        );
        assert_eq!(
            pw_spec.defeat_transform.back_entry_intrinsic_counter,
            Some(CounterKind::Loyalty)
        );
    }

    #[test]
    fn validator_rejects_broken_defeat_transform_and_stat_mismatches() {
        let record = sample_siege_record(
            "Invasion of Azgol",
            "{B}{R}",
            "4",
            "(When it's defeated, exile it, then cast it transformed.)",
            "Ashen Reaper",
            "Creature — Zombie Elemental",
            Some("2"),
            Some("1"),
            None,
            vec!["B", "R"],
            "Menace",
        );
        let mut spec = parse_siege_card_spec(
            &record,
            &sample_program_omitting_printed_stats("Invasion of Azgol", "Ashen Reaper"),
            6,
        )
        .unwrap();

        spec.defeat_transform.without_paying_mana_cost = false;
        assert_eq!(
            validate_siege_spec(&spec).unwrap_err().field,
            "defeat_transform.without_paying_mana_cost"
        );
        spec.defeat_transform.without_paying_mana_cost = true;

        spec.defeat_transform.resolution_destination = TransformedResolutionDestination::Graveyard;
        assert_eq!(
            validate_siege_spec(&spec).unwrap_err().field,
            "defeat_transform.resolution_destination"
        );
        spec.defeat_transform.resolution_destination =
            TransformedResolutionDestination::Battlefield;

        spec.back_stats = BackFaceStatSpec::None;
        assert_eq!(validate_siege_spec(&spec).unwrap_err().field, "back_stats");
    }

    #[test]
    fn non_siege_control_point_and_pre_v6_fail_closed() {
        let cp = CardRecord {
            oracle_id: "00000000-0000-0000-0000-000000000002".to_string(),
            name: "Occupation of Kulrath".to_string(),
            layout: "transform".to_string(),
            type_line: "Battle — Control Point".to_string(),
            commander_legal: false,
            faces: vec![
                FaceIR {
                    name: "Occupation of Kulrath".to_string(),
                    type_line: "Battle — Control Point".to_string(),
                    mana_cost: Some("{2}{B}".to_string()),
                    defense: Some("4".to_string()),
                    ..FaceIR::default()
                },
                FaceIR {
                    name: "Back".to_string(),
                    type_line: "Enchantment".to_string(),
                    ..FaceIR::default()
                },
            ],
            ..CardRecord::default()
        };
        let prog = sample_program_omitting_printed_stats("Occupation of Kulrath", "Back");
        assert!(parse_siege_card_spec(&cp, &prog, 6).is_err());

        let siege = sample_siege_record(
            "Invasion of Belenon",
            "{2}{W}",
            "5",
            "(When it's defeated, exile it, then cast it transformed.)",
            "Belenon War Anthem",
            "Enchantment",
            None,
            None,
            None,
            vec!["W"],
            "Creatures you control get +1/+1.",
        );
        let s_prog =
            sample_program_omitting_printed_stats("Invasion of Belenon", "Belenon War Anthem");
        assert!(parse_siege_card_spec(&siege, &s_prog, 5).is_err());
    }
}
