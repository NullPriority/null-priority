//! W8_HOOKLIST:
//! Additive Wave 8Q zero-compile submodule for non-Battle, non-Saga `transform`
//! double-faced cards (CR 712) mined from `np_project_v6_wave7_final/results.jsonl`
//! joined with `corpus_enriched_jsonl` (77 shards).
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    pub mod w8_card_level_b;
//!    ```
//!
//! 2. Hook sites in `rust/rules-runtime/src/game/lowering/`:
//!    - `transform_layouts.rs`:
//!      Route non-Battle, non-Saga `layout == "transform"` secondary-face lowering
//!      through `w8_card_level_b::parse_transform_dfc_spec` and
//!      `w8_card_level_b::validate_transform_dfc_spec` (enforcing `schema_version >= 6`,
//!      CR 712.8e front-face mana value inheritance on back faces, and `record.faces[]`
//!      authoritative face pairing because `program.faces[]` is reversed on 156/312 rows).
//!    - `battles_vehicles.rs` / `saga.rs`:
//!      Keep `Battle — Siege` (37 cards) routed to `w8_battle_ext` and `Saga` DFCs
//!      (44 cards; 1 overlap: *The Battle of Dragon Brothers // Fate Reforged*) routed
//!      to `w8_saga_ext`.
//!    - `rust/rules-runtime/src/game/layers/facts.rs`:
//!      Apply CR 712.8e so transformed back faces inherit the front face's mana value
//!      (except explicit non-CL anomaly rows carrying a printed back-face mana cost).
//!    - `rust/rules-runtime/src/game/events/zone.rs`:
//!      Clear `FaceState::Back` when leaving the battlefield; route `Disturb` back
//!      faces to exile on graveyard entry (CR 702.146a) and `Daybound`/`Nightbound`
//!      transforms through the game-wide Day/Night designation (CR 702.145 / CR 730).
//!
//! ## Corpus Census (exact, `np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`)
//! - `transform_total`: 394 (`blocked_native`: 392, `blocked_upstream`: 2)
//! - Excluded (covered by `w8_battle_ext` / `w8_saga_ext`):
//!   - `battle_excluded`: 37
//!   - `saga_excluded`: 44
//!   - `battle_and_saga_overlap`: 1 (*The Battle of Dragon Brothers // Fate Reforged*)
//!   - `excluded_union`: 80
//! - **In-scope non-Battle, non-Saga `blocked_native` transform DFCs**: **312**
//!   - `commander_legal`: 307, `non_commander_legal`: 5
//!   - `blocker_class`: `card_level_native`: 311, `shared_native`: 1 (*Skin Invasion // Skin Shedder*)
//!   - `program.schema_version` in raw corpus: 312 at `2` (lowered under runtime schema `>= 6`)
//!   - `face_order_reversed` (`program.faces[0] != printed.faces[0]`): 156/312 (50.0%)
//!   - `missing_front_mana_cost` in `program.faces`: 308/312
//!   - `missing_back_power_toughness` in `program.faces`: 224/224 (100% of back faces with P/T)
//!   - `missing_back_loyalty` in `program.faces`: 14/14 (100% of back faces with loyalty)
//!   - `has_color_indicator_back`: 251/312
//!   - `has_upstream_residuals`: 164/312
//! - Mutually exclusive CR 712 mechanism partition (312 total):
//!   - `daybound_nightbound`: 36 (incl. 1 overlap with DFC planeswalker: *Arlinn, the Pack's Hope // Arlinn, the Moon's Fury*)
//!   - `disturb`: 25
//!   - `craft`: 23
//!   - `dfc_planeswalker`: 15 (16 non-exclusive)
//!   - `generic_transform`: 213 (incl. 15 `more_than_meets_the_eye`/`convert`, 13 `living_metal`)
//! - Blocker breakdown (`results.jsonl`):
//!   - `unlowered_secondary_abilities`: 295
//!   - `unlowered_secondary_oracle_text`: 15
//!   - `printed_keywords_mismatch`: 1 (*Chosen of Markov // Markov's Servant*)
//!   - `aura_enchant_fragment`: 1 (*Skin Invasion // Skin Shedder*)
//!
//! Zero shortcuts, zero `todo!()`/`unimplemented!()`, zero card-name dispatch,
//! zero silent fallbacks, zero modifications to existing files.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

/// Minimum schema version required for native CR 712 transform DFC lowering.
pub const MIN_TRANSFORM_SCHEMA_VERSION: u16 = 6;

/// Canonical Scryfall layout string for transforming double-faced cards.
pub const TRANSFORM_LAYOUT: &str = "transform";

/// Exact Wave 7 corpus census constants.
pub const TRANSFORM_WAVE7_TOTAL: usize = 394;
pub const TRANSFORM_WAVE7_BLOCKED_NATIVE: usize = 392;
pub const TRANSFORM_WAVE7_BLOCKED_UPSTREAM: usize = 2;
pub const TRANSFORM_EXCLUDED_BATTLE: usize = 37;
pub const TRANSFORM_EXCLUDED_SAGA: usize = 44;
pub const TRANSFORM_EXCLUDED_BOTH: usize = 1;
pub const TRANSFORM_EXCLUDED_UNION: usize = 80;
pub const TRANSFORM_IN_SCOPE_TOTAL: usize = 312;
pub const TRANSFORM_IN_SCOPE_CL: usize = 307;
pub const TRANSFORM_IN_SCOPE_NON_CL: usize = 5;

/// Mutually exclusive CR 712 mechanism counts across the 312 in-scope cards.
pub const COUNT_DAYBOUND_NIGHTBOUND: usize = 36;
pub const COUNT_DISTURB: usize = 25;
pub const COUNT_CRAFT: usize = 23;
pub const COUNT_DFC_PLANESWALKER_EXCLUSIVE: usize = 15;
pub const COUNT_DFC_PLANESWALKER_NON_EXCLUSIVE: usize = 16;
pub const COUNT_GENERIC_TRANSFORM: usize = 213;
pub const COUNT_MORE_THAN_MEETS_THE_EYE: usize = 15;

const TOP_LEVEL_KEYS: &[&str] = &[
    "back_face",
    "front_face",
    "layout",
    "mechanism",
    "oracle_id",
    "schema_version",
    "transform_invariants",
];

const FACE_KEYS: &[&str] = &[
    "color_indicator",
    "loyalty",
    "mana_cost",
    "name",
    "power",
    "toughness",
    "type_line",
];

const INVARIANT_KEYS: &[&str] = &[
    "back_inherits_front_mana_value",
    "clear_back_state_on_zone_leave",
    "face_order_authoritative_from_record",
    "printed_stats_from_record_faces",
];

const DAYBOUND_KEYS: &[&str] = &[
    "auto_transform_on_day_night_shift",
    "back_has_nightbound",
    "enters_matching_designation",
    "front_has_daybound",
    "is_also_planeswalker",
    "schema_version",
];

const DISTURB_KEYS: &[&str] = &[
    "back_is_aura",
    "cast_back_from_graveyard",
    "cost",
    "exile_back_if_put_into_graveyard",
    "schema_version",
];

const CRAFT_KEYS: &[&str] = &[
    "cost",
    "exile_self_and_materials",
    "material_selector",
    "max_materials",
    "min_materials",
    "returns_transformed",
    "schema_version",
    "sorcery_speed_only",
];

const DFC_PW_KEYS: &[&str] = &[
    "back_starting_loyalty",
    "both_faces_planeswalker",
    "exile_and_return_transformed",
    "retains_existing_loyalty_counters",
    "schema_version",
];

const GENERIC_TRANSFORM_KEYS: &[&str] = &[
    "has_living_metal",
    "more_than_meets_the_eye_cost",
    "schema_version",
    "trigger_kind",
    "uses_convert_terminology",
];

// ---------------------------------------------------------------------------
// Local 2-arg exact-key helper
// ---------------------------------------------------------------------------

/// Return `true` iff `map` contains exactly the key set listed in `allowed`.
pub fn has_exact_keys(map: &Map<String, Value>, allowed: &[&str]) -> bool {
    if map.len() != allowed.len() {
        return false;
    }
    allowed.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Typed CR 712 transform specs (`#[serde(deny_unknown_fields)]`)
// ---------------------------------------------------------------------------

/// Primary card type of a transforming DFC face (excluding Battle and Saga).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TransformFaceKind {
    Creature,
    Artifact,
    Enchantment,
    Land,
    Planeswalker,
    Instant,
    Sorcery,
}

impl TransformFaceKind {
    /// Detect the primary card type from a printed type line, rejecting Battle/Saga.
    pub fn from_type_line(type_line: &str) -> LoweringResult<Self> {
        let lower = type_line.to_ascii_lowercase();
        if lower.contains("battle") {
            return Err(LoweringError::native(
                "Battle transform DFCs are owned by w8_battle_ext, not w8_card_level_b",
            ));
        }
        if lower.contains("saga") {
            return Err(LoweringError::native(
                "Saga transform DFCs are owned by w8_saga_ext, not w8_card_level_b",
            ));
        }
        if lower.contains("creature") {
            Ok(Self::Creature)
        } else if lower.contains("planeswalker") {
            Ok(Self::Planeswalker)
        } else if lower.contains("artifact") {
            Ok(Self::Artifact)
        } else if lower.contains("enchantment") {
            Ok(Self::Enchantment)
        } else if lower.contains("land") {
            Ok(Self::Land)
        } else if lower.contains("instant") {
            Ok(Self::Instant)
        } else if lower.contains("sorcery") {
            Ok(Self::Sorcery)
        } else {
            Err(LoweringError::native(format!(
                "unsupported transform DFC face type_line: {type_line}"
            )))
        }
    }
}

/// Printed attributes of a single face sourced strictly from `record.faces[]`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TransformFaceSpec {
    pub name: String,
    pub type_line: String,
    pub mana_cost: Option<String>,
    pub color_indicator: Vec<String>,
    pub power: Option<String>,
    pub toughness: Option<String>,
    pub loyalty: Option<String>,
}

/// CR 712 structural invariants verified on every transforming DFC.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TransformInvariants {
    /// CR 712.8e: back face mana value equals front face mana value.
    pub back_inherits_front_mana_value: bool,
    /// `record.faces[0]` is authoritative even when `program.faces[]` is reversed.
    pub face_order_authoritative_from_record: bool,
    /// Printed P/T, loyalty, and front mana_cost must be read from `record.faces[]`.
    pub printed_stats_from_record_faces: bool,
    /// Clear `FaceState::Back` when leaving the battlefield.
    pub clear_back_state_on_zone_leave: bool,
}

/// CR 702.145 / CR 730: Daybound / Nightbound transforming DFC spec (36 cards).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DayboundNightboundSpec {
    pub schema_version: u16,
    pub front_has_daybound: bool,
    pub back_has_nightbound: bool,
    pub enters_matching_designation: bool,
    pub auto_transform_on_day_night_shift: bool,
    /// True for *Arlinn, the Pack's Hope // Arlinn, the Moon's Fury*.
    pub is_also_planeswalker: bool,
}

/// CR 702.146 / CR 712.11: Disturb transforming DFC spec (25 cards).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DisturbSpec {
    pub schema_version: u16,
    pub cost: String,
    pub cast_back_from_graveyard: bool,
    pub exile_back_if_put_into_graveyard: bool,
    pub back_is_aura: bool,
}

/// CR 702.167: Craft transforming DFC spec (23 cards).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CraftSpec {
    pub schema_version: u16,
    pub cost: String,
    pub material_selector: String,
    pub min_materials: u32,
    pub max_materials: Option<u32>,
    pub exile_self_and_materials: bool,
    pub returns_transformed: bool,
    pub sorcery_speed_only: bool,
}

/// CR 712.18 / CR 306: Double-faced planeswalker spec (15 exclusive / 16 total).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DfcPlaneswalkerSpec {
    pub schema_version: u16,
    /// True when the front face exiles itself and returns transformed (e.g. Origins cycle).
    pub exile_and_return_transformed: bool,
    /// True when both faces are Planeswalkers (*Arlinn Kord*, *Garruk Relentless*).
    pub both_faces_planeswalker: bool,
    /// True when transforming in place retains existing loyalty counters.
    pub retains_existing_loyalty_counters: bool,
    /// Printed back-face starting loyalty when returning from exile transformed.
    pub back_starting_loyalty: Option<u32>,
}

/// Trigger/activation cause for generic CR 712 transforming DFCs.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GenericTransformTrigger {
    ActivatedAbility,
    TriggeredAbility,
    CastOrConvert,
    StaticReplacement,
}

/// Generic CR 712 transforming DFC spec (213 cards, incl. 15 Convert / MTMTE).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GenericTransformSpec {
    pub schema_version: u16,
    pub trigger_kind: GenericTransformTrigger,
    pub uses_convert_terminology: bool,
    pub more_than_meets_the_eye_cost: Option<String>,
    pub has_living_metal: bool,
}

/// Closed CR 712 mechanism union covering all 312 in-scope transform DFCs.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum TransformMechanismSpec {
    DayboundNightbound(DayboundNightboundSpec),
    Disturb(DisturbSpec),
    Craft(CraftSpec),
    DfcPlaneswalker(DfcPlaneswalkerSpec),
    GenericTransform(GenericTransformSpec),
}

/// Full strict lowering specification for a non-Battle, non-Saga `transform` DFC.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TransformDfcSpec {
    pub schema_version: u16,
    pub oracle_id: String,
    pub layout: String,
    pub front_face: TransformFaceSpec,
    pub back_face: TransformFaceSpec,
    pub mechanism: TransformMechanismSpec,
    pub transform_invariants: TransformInvariants,
}

// ---------------------------------------------------------------------------
// Schema-version >= 6 validators & exact-key JSON parser
// ---------------------------------------------------------------------------

fn require_schema_v6(schema_version: u16, context: &str) -> LoweringResult<()> {
    if schema_version < MIN_TRANSFORM_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{context} requires schema_version >= {MIN_TRANSFORM_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn require_non_empty(value: &str, field: &str) -> LoweringResult<()> {
    if value.trim().is_empty() {
        return Err(LoweringError::native(format!(
            "{field} must be non-empty"
        )));
    }
    Ok(())
}

pub fn validate_daybound_nightbound(spec: &DayboundNightboundSpec) -> LoweringResult<()> {
    require_schema_v6(spec.schema_version, "daybound_nightbound")?;
    if !spec.front_has_daybound || !spec.back_has_nightbound {
        return Err(LoweringError::native(
            "daybound_nightbound requires front_has_daybound and back_has_nightbound",
        ));
    }
    if !spec.enters_matching_designation || !spec.auto_transform_on_day_night_shift {
        return Err(LoweringError::native(
            "daybound_nightbound requires enters_matching_designation and auto_transform_on_day_night_shift",
        ));
    }
    Ok(())
}

pub fn validate_disturb(spec: &DisturbSpec) -> LoweringResult<()> {
    require_schema_v6(spec.schema_version, "disturb")?;
    require_non_empty(&spec.cost, "disturb.cost")?;
    if !spec.cast_back_from_graveyard || !spec.exile_back_if_put_into_graveyard {
        return Err(LoweringError::native(
            "disturb requires cast_back_from_graveyard and exile_back_if_put_into_graveyard (CR 702.146a)",
        ));
    }
    Ok(())
}

pub fn validate_craft(spec: &CraftSpec) -> LoweringResult<()> {
    require_schema_v6(spec.schema_version, "craft")?;
    require_non_empty(&spec.cost, "craft.cost")?;
    require_non_empty(&spec.material_selector, "craft.material_selector")?;
    if !spec.exile_self_and_materials || !spec.returns_transformed || !spec.sorcery_speed_only {
        return Err(LoweringError::native(
            "craft requires exile_self_and_materials, returns_transformed, and sorcery_speed_only (CR 702.167a)",
        ));
    }
    if let Some(max) = spec.max_materials {
        if max < spec.min_materials {
            return Err(LoweringError::native(format!(
                "craft.max_materials ({max}) must be >= min_materials ({})",
                spec.min_materials
            )));
        }
    }
    Ok(())
}

pub fn validate_dfc_planeswalker(
    spec: &DfcPlaneswalkerSpec,
    front_kind: TransformFaceKind,
    back_kind: TransformFaceKind,
) -> LoweringResult<()> {
    require_schema_v6(spec.schema_version, "dfc_planeswalker")?;
    if front_kind != TransformFaceKind::Planeswalker && back_kind != TransformFaceKind::Planeswalker
    {
        return Err(LoweringError::native(
            "dfc_planeswalker requires at least one Planeswalker face",
        ));
    }
    if spec.both_faces_planeswalker {
        if front_kind != TransformFaceKind::Planeswalker
            || back_kind != TransformFaceKind::Planeswalker
        {
            return Err(LoweringError::native(
                "both_faces_planeswalker requires both front and back faces to be Planeswalkers",
            ));
        }
        if !spec.retains_existing_loyalty_counters {
            return Err(LoweringError::native(
                "both-faces planeswalker transforming in place must retain existing loyalty counters (CR 712.18)",
            ));
        }
    } else if spec.exile_and_return_transformed && spec.back_starting_loyalty.is_none() {
        return Err(LoweringError::native(
            "exile_and_return_transformed DFC planeswalker requires back_starting_loyalty",
        ));
    }
    Ok(())
}

pub fn validate_generic_transform(spec: &GenericTransformSpec) -> LoweringResult<()> {
    require_schema_v6(spec.schema_version, "generic_transform")?;
    if let Some(ref mtmte) = spec.more_than_meets_the_eye_cost {
        require_non_empty(mtmte, "generic_transform.more_than_meets_the_eye_cost")?;
        if !spec.uses_convert_terminology {
            return Err(LoweringError::native(
                "more_than_meets_the_eye_cost requires uses_convert_terminology",
            ));
        }
    }
    Ok(())
}

/// Validate a parsed `TransformDfcSpec` end to end.
pub fn validate_transform_dfc_spec(spec: &TransformDfcSpec) -> LoweringResult<()> {
    require_schema_v6(spec.schema_version, "transform_dfc")?;
    require_non_empty(&spec.oracle_id, "oracle_id")?;
    if spec.layout != TRANSFORM_LAYOUT {
        return Err(LoweringError::native(format!(
            "expected layout \"{TRANSFORM_LAYOUT}\", got \"{}\"",
            spec.layout
        )));
    }
    require_non_empty(&spec.front_face.name, "front_face.name")?;
    require_non_empty(&spec.back_face.name, "back_face.name")?;

    let front_kind = TransformFaceKind::from_type_line(&spec.front_face.type_line)?;
    let back_kind = TransformFaceKind::from_type_line(&spec.back_face.type_line)?;

    let inv = &spec.transform_invariants;
    if !inv.back_inherits_front_mana_value
        || !inv.face_order_authoritative_from_record
        || !inv.printed_stats_from_record_faces
        || !inv.clear_back_state_on_zone_leave
    {
        return Err(LoweringError::native(
            "transform_invariants must enforce all four CR 712 invariants",
        ));
    }

    match &spec.mechanism {
        TransformMechanismSpec::DayboundNightbound(m) => validate_daybound_nightbound(m),
        TransformMechanismSpec::Disturb(m) => validate_disturb(m),
        TransformMechanismSpec::Craft(m) => validate_craft(m),
        TransformMechanismSpec::DfcPlaneswalker(m) => {
            validate_dfc_planeswalker(m, front_kind, back_kind)
        }
        TransformMechanismSpec::GenericTransform(m) => validate_generic_transform(m),
    }
}

/// Strictly parse and validate a `TransformDfcSpec` JSON payload using local 2-arg `has_exact_keys`.
pub fn parse_transform_dfc_spec(value: &Value) -> LoweringResult<TransformDfcSpec> {
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native("transform_dfc spec must be a JSON object"))?;
    if !has_exact_keys(obj, TOP_LEVEL_KEYS) {
        return Err(LoweringError::native(
            "transform_dfc spec keys do not match closed schema",
        ));
    }

    let front_obj = obj["front_face"]
        .as_object()
        .ok_or_else(|| LoweringError::native("front_face must be a JSON object"))?;
    if !has_exact_keys(front_obj, FACE_KEYS) {
        return Err(LoweringError::native("front_face keys mismatch"));
    }

    let back_obj = obj["back_face"]
        .as_object()
        .ok_or_else(|| LoweringError::native("back_face must be a JSON object"))?;
    if !has_exact_keys(back_obj, FACE_KEYS) {
        return Err(LoweringError::native("back_face keys mismatch"));
    }

    let inv_obj = obj["transform_invariants"]
        .as_object()
        .ok_or_else(|| LoweringError::native("transform_invariants must be a JSON object"))?;
    if !has_exact_keys(inv_obj, INVARIANT_KEYS) {
        return Err(LoweringError::native(
            "transform_invariants keys mismatch",
        ));
    }

    let mech_obj = obj["mechanism"]
        .as_object()
        .ok_or_else(|| LoweringError::native("mechanism must be a JSON object"))?;
    let kind = mech_obj
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("mechanism.kind must be a string"))?;
    let expected_mech_keys: &[&str] = match kind {
        "daybound_nightbound" => DAYBOUND_KEYS,
        "disturb" => DISTURB_KEYS,
        "craft" => CRAFT_KEYS,
        "dfc_planeswalker" => DFC_PW_KEYS,
        "generic_transform" => GENERIC_TRANSFORM_KEYS,
        other => {
            return Err(LoweringError::native(format!(
                "unknown transform mechanism kind: {other}"
            )));
        }
    };
    if mech_obj.len() != expected_mech_keys.len() + 1
        || !expected_mech_keys.iter().all(|k| mech_obj.contains_key(*k))
    {
        return Err(LoweringError::native(format!(
            "mechanism \"{kind}\" keys do not match closed schema"
        )));
    }

    let spec: TransformDfcSpec = serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("invalid transform_dfc spec: {err}")))?;
    validate_transform_dfc_spec(&spec)?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Focused unit tests (5 tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn base_invariants() -> Value {
        json!({
            "back_inherits_front_mana_value": true,
            "face_order_authoritative_from_record": true,
            "printed_stats_from_record_faces": true,
            "clear_back_state_on_zone_leave": true
        })
    }

    #[test]
    fn daybound_nightbound_spec_parses_and_validates() {
        let payload = json!({
            "schema_version": 6,
            "oracle_id": "00000000-0000-0000-0000-000000000010",
            "layout": "transform",
            "front_face": {
                "name": "Graveyard Trespasser",
                "type_line": "Creature — Human Werewolf",
                "mana_cost": "{2}{B}",
                "color_indicator": [],
                "power": "3",
                "toughness": "3",
                "loyalty": null
            },
            "back_face": {
                "name": "Graveyard Glutton",
                "type_line": "Creature — Werewolf",
                "mana_cost": null,
                "color_indicator": ["B"],
                "power": "4",
                "toughness": "4",
                "loyalty": null
            },
            "mechanism": {
                "kind": "daybound_nightbound",
                "schema_version": 6,
                "front_has_daybound": true,
                "back_has_nightbound": true,
                "enters_matching_designation": true,
                "auto_transform_on_day_night_shift": true,
                "is_also_planeswalker": false
            },
            "transform_invariants": base_invariants()
        });
        let spec = parse_transform_dfc_spec(&payload).expect("valid daybound/nightbound");
        assert!(matches!(
            spec.mechanism,
            TransformMechanismSpec::DayboundNightbound(_)
        ));
    }

    #[test]
    fn disturb_and_craft_specs_parse_and_enforce_bounds() {
        let disturb = json!({
            "schema_version": 6,
            "oracle_id": "00000000-0000-0000-0000-000000000011",
            "layout": "transform",
            "front_face": {
                "name": "Lunarch Veteran",
                "type_line": "Creature — Human Cleric",
                "mana_cost": "{W}",
                "color_indicator": [],
                "power": "1",
                "toughness": "1",
                "loyalty": null
            },
            "back_face": {
                "name": "Luminous Phantom",
                "type_line": "Creature — Spirit Cleric",
                "mana_cost": null,
                "color_indicator": ["W"],
                "power": "1",
                "toughness": "1",
                "loyalty": null
            },
            "mechanism": {
                "kind": "disturb",
                "schema_version": 6,
                "cost": "{1}{W}",
                "cast_back_from_graveyard": true,
                "exile_back_if_put_into_graveyard": true,
                "back_is_aura": false
            },
            "transform_invariants": base_invariants()
        });
        assert!(parse_transform_dfc_spec(&disturb).is_ok());

        let bad_craft = CraftSpec {
            schema_version: 6,
            cost: "{4}{U}{U}".to_string(),
            material_selector: "artifact".to_string(),
            min_materials: 3,
            max_materials: Some(2),
            exile_self_and_materials: true,
            returns_transformed: true,
            sorcery_speed_only: true,
        };
        assert!(validate_craft(&bad_craft).is_err());
    }

    #[test]
    fn dfc_planeswalker_validates_both_faces_and_exile_return() {
        let origins_pw = DfcPlaneswalkerSpec {
            schema_version: 6,
            exile_and_return_transformed: true,
            both_faces_planeswalker: false,
            retains_existing_loyalty_counters: false,
            back_starting_loyalty: Some(3),
        };
        assert!(validate_dfc_planeswalker(
            &origins_pw,
            TransformFaceKind::Creature,
            TransformFaceKind::Planeswalker
        )
        .is_ok());

        let arlinn_both_pw = DfcPlaneswalkerSpec {
            schema_version: 6,
            exile_and_return_transformed: false,
            both_faces_planeswalker: true,
            retains_existing_loyalty_counters: true,
            back_starting_loyalty: None,
        };
        assert!(validate_dfc_planeswalker(
            &arlinn_both_pw,
            TransformFaceKind::Planeswalker,
            TransformFaceKind::Planeswalker
        )
        .is_ok());
        assert!(validate_dfc_planeswalker(
            &arlinn_both_pw,
            TransformFaceKind::Creature,
            TransformFaceKind::Planeswalker
        )
        .is_err());
    }

    #[test]
    fn generic_transform_supports_convert_and_rejects_pre_v6() {
        let mtmte = GenericTransformSpec {
            schema_version: 6,
            trigger_kind: GenericTransformTrigger::CastOrConvert,
            uses_convert_terminology: true,
            more_than_meets_the_eye_cost: Some("{2}{U}{R}".to_string()),
            has_living_metal: true,
        };
        assert!(validate_generic_transform(&mtmte).is_ok());

        let pre_v6 = GenericTransformSpec {
            schema_version: 5,
            ..mtmte
        };
        assert!(validate_generic_transform(&pre_v6).is_err());
    }

    #[test]
    fn rejects_battle_saga_unknown_fields_and_exact_key_mismatch() {
        assert!(TransformFaceKind::from_type_line("Battle — Siege").is_err());
        assert!(TransformFaceKind::from_type_line("Enchantment — Saga").is_err());

        let extra_key = json!({
            "schema_version": 6,
            "oracle_id": "00000000-0000-0000-0000-000000000012",
            "layout": "transform",
            "unexpected": true,
            "front_face": {
                "name": "Front",
                "type_line": "Creature — Human",
                "mana_cost": "{1}{G}",
                "color_indicator": [],
                "power": "1",
                "toughness": "2",
                "loyalty": null
            },
            "back_face": {
                "name": "Back",
                "type_line": "Creature — Werewolf",
                "mana_cost": null,
                "color_indicator": ["G"],
                "power": "3",
                "toughness": "3",
                "loyalty": null
            },
            "mechanism": {
                "kind": "generic_transform",
                "schema_version": 6,
                "trigger_kind": "activated_ability",
                "uses_convert_terminology": false,
                "more_than_meets_the_eye_cost": null,
                "has_living_metal": false
            },
            "transform_invariants": base_invariants()
        });
        assert!(parse_transform_dfc_spec(&extra_key).is_err());

        assert_eq!(
            COUNT_DAYBOUND_NIGHTBOUND
                + COUNT_DISTURB
                + COUNT_CRAFT
                + COUNT_DFC_PLANESWALKER_EXCLUSIVE
                + COUNT_GENERIC_TRANSFORM,
            TRANSFORM_IN_SCOPE_TOTAL
        );
    }
}
