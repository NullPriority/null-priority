//! W8_HOOKLIST:
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      `mod w8_inst_control_ext;`
//! 2. In `rust/rules-runtime/src/game/lowering/instructions.rs` (`OPCODE_TABLE`):
//!      a) Line 257: `("give_control", super::w7_inst_control_attach::lower_give_control),`
//!         When `ctx.schema_version >= 6`, route through:
//!         `super::w8_inst_control_ext::parse_give_control_v6(ctx.schema_version, map)`
//!         (14 results.jsonl cards; 6 strictly_only; 27 corpus nodes across 27 cards).
//!         Needs runtime `Operation::GiveControl(GiveControlSpec)` (or recipient slot on
//!         `Operation::GainControl`).
//!      b) Line 269: `("gain_control_set", super::w7_inst_life::lower_gain_control_set_gap_w7),`
//!         When `ctx.schema_version >= 6`, route through:
//!         `super::w8_inst_control_ext::parse_gain_control_set_v6(ctx.schema_version, map)`
//!         (14 results.jsonl cards; 5 strictly_only; 25 corpus nodes across 20 cards).
//!         Needs runtime `Operation::GainControlSet(GainControlSetSpec)`.
//!      c) Line 276: `("choose_target_basic_land_type", super::w7_inst_modal_choice::lower_unsupported_modal_choice_w7),`
//!         When `ctx.schema_version >= 6`, route through:
//!         `super::w8_inst_control_ext::parse_choose_target_basic_land_type_v6(ctx.schema_version, map)`
//!         (14 results.jsonl cards; 9 strictly_only; 14 corpus nodes across 14 cards).
//!         Needs runtime `Operation::ChooseBasicLandType(ChooseBasicLandTypeSpec)`.
//!      d) Line 268: `("set_life_total", super::w7_inst_life::lower_set_life_total_gap_w7),`
//!         When `ctx.schema_version >= 6`, route through:
//!         `super::w8_inst_control_ext::parse_set_life_total_v6(ctx.schema_version, map)`
//!         (13 results.jsonl cards; 5 strictly_only; 23 corpus nodes across 23 cards).
//!         Needs runtime `Operation::SetLifeTotal(SetLifeTotalSpec)`.
//!      e) Line 246: `("choose_champion_exile", super::w7_inst_exile_phase::lower_choose_champion_exile),`
//!         When `ctx.schema_version >= 6`, route through:
//!         `super::w8_inst_control_ext::parse_choose_champion_exile_v6(ctx.schema_version, map)`
//!         (11 results.jsonl cards; 12 corpus nodes across 12 cards).
//!         Needs runtime `Operation::ChooseChampionExile(ChooseChampionExileSpec)`.
//!      f) Line 247: `("return_champion_exile", super::w7_inst_exile_phase::lower_return_champion_exile),`
//!         When `ctx.schema_version >= 6`, route through:
//!         `super::w8_inst_control_ext::parse_return_champion_exile_v6(ctx.schema_version, map)`
//!         (11 results.jsonl cards; 12 corpus nodes across 12 cards).
//!         Needs runtime `Operation::ReturnChampionExile(ReturnChampionExileSpec)`.
//!      g) Alongside `w7_inst_misc_tail.rs:103` (add `"encode_cipher"` entry to `OPCODE_TABLE`):
//!         When `ctx.schema_version >= 6`, route through:
//!         `super::w8_inst_control_ext::parse_encode_cipher_v6(ctx.schema_version, map)`
//!         (11 results.jsonl cards; 14 corpus nodes across 14 cards).
//!         Needs runtime `Operation::EncodeCipher(EncodeCipherSpec)` (CR 702.99a).
//!
//! Wave 8I additive zero-compile submodule for 6 control/life/champion/cipher lowering families
//! mined from `np_project_v6_wave7_final/results.jsonl` joined with `corpus_enriched_jsonl`:
//!   1. `give_control` (14 cards / 27 corpus nodes)
//!   2. `gain_control_set` (14 cards / 25 corpus nodes)
//!   3. `choose_target_basic_land_type` (14 cards / 14 corpus nodes)
//!   4. `set_life_total` (13 cards / 23 corpus nodes)
//!   5. `choose_champion_exile` / `return_champion_exile` (11 cards / 12+12 corpus nodes)
//!   6. `encode_cipher` (11 cards / 14 corpus nodes)
//!
//! Strictness guarantees:
//! - Every typed spec carries `#[serde(deny_unknown_fields)]`.
//! - Every public parser entrypoint enforces `schema_version >= 6` (`MIN_W8_SCHEMA_VERSION`).
//! - Exact-key checks reject unknown or missing fields.
//! - Zero `todo!`, zero `unimplemented!`, zero card-name dispatch, zero no-op fallbacks.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_nonempty_str, exact_str, exact_str_list,
    exact_u16, exact_u32, require_version_one,
};

fn has_exact_keys(map: &serde_json::Map<String, serde_json::Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

// ---------------------------------------------------------------------------
// Constants & gating
// ---------------------------------------------------------------------------

pub const MIN_W8_SCHEMA_VERSION: u16 = 6;

pub const GIVE_CONTROL_OP: &str = "give_control";
pub const GAIN_CONTROL_SET_OP: &str = "gain_control_set";
pub const CHOOSE_TARGET_BASIC_LAND_TYPE_OP: &str = "choose_target_basic_land_type";
pub const SET_LIFE_TOTAL_OP: &str = "set_life_total";
pub const CHOOSE_CHAMPION_EXILE_OP: &str = "choose_champion_exile";
pub const RETURN_CHAMPION_EXILE_OP: &str = "return_champion_exile";
pub const ENCODE_CIPHER_OP: &str = "encode_cipher";

pub const SOURCE_SELF_TOKEN: &str = "$source";
pub const SOURCE_ZONE_OBJECT_TOKEN: &str = "$source.zone_object";
pub const CONTROLLER_TOKEN: &str = "$controller";
pub const TARGET_0_TOKEN: &str = "$target.0";
pub const TARGET_1_TOKEN: &str = "$target.1";
pub const TARGETS_TOKEN: &str = "$targets";
pub const CONTEXT_TARGET_TOKEN: &str = "$context.target";
pub const CONTEXT_DEFENDING_PLAYER_TOKEN: &str = "$context.defending_player";
pub const CONTEXT_ATTACKING_PLAYER_TOKEN: &str = "$context.attacking_player";

const GIVE_CONTROL_BASE_KEYS: &[&str] = &["card", "controller", "op", "schema_version", "source"];
const GIVE_CONTROL_REFLEXIVE_KEYS: &[&str] = &[
    "card",
    "controller",
    "op",
    "schema_version",
    "source",
    "source_control_reflexive",
];

const GAIN_CONTROL_SET_PREDICATE_KEYS: &[&str] = &[
    "controller",
    "duration",
    "op",
    "predicate",
    "source",
    "steps",
];
const GAIN_CONTROL_SET_TARGETED_KEYS: &[&str] = &[
    "announced_target_count",
    "cards",
    "controller",
    "duration",
    "maximum_targets",
    "op",
    "source",
    "steps",
    "targeted_control_set_version",
];
const GAIN_CONTROL_SET_DIRECTIONAL_KEYS: &[&str] =
    &["direction", "directional_control_version", "op"];
const GAIN_CONTROL_SET_TWO_CONTROLLER_KEYS: &[&str] = &[
    "op",
    "opponent",
    "source",
    "two_controller_creature_transfer_version",
];
const GAIN_CONTROL_SET_EMBLEM_CAST_KEYS: &[&str] = &[
    "controller",
    "duration",
    "emblem_cast_target_control_version",
    "op",
];
const GAIN_CONTROL_SET_ATTACHED_KEYS: &[&str] = &[
    "attached_temporary_control_version",
    "card",
    "controller",
    "duration",
    "op",
    "source",
    "steps",
];
const GAIN_CONTROL_SET_DAMAGED_PLAYER_ARTIFACTS_KEYS: &[&str] = &[
    "damaged_player_artifact_control_version",
    "op",
    "player",
    "source",
];

const BASIC_LAND_V1_KEYS: &[&str] = &["card", "op", "player", "schema_version"];
const BASIC_LAND_V2_KEYS: &[&str] = &["card", "controller", "op", "player", "schema_version"];
const BASIC_LAND_V3_KEYS: &[&str] = &["card", "choices", "op", "player", "schema_version"];
const BASIC_LAND_V4_KEYS: &[&str] = &["op", "player", "schema_version"];

const SET_LIFE_PLAYER_KEYS: &[&str] = &["op", "player", "schema_version", "value"];
const SET_LIFE_SCOPE_KEYS: &[&str] = &["op", "schema_version", "scope", "value"];

const CHOOSE_CHAMPION_EXILE_KEYS: &[&str] = &["ability_pair", "op", "spec"];
const CHAMPION_SPEC_KEYS: &[&str] = &["predicate", "schema_version"];
const RETURN_CHAMPION_EXILE_KEYS: &[&str] = &["ability_pair", "op"];
const ENCODE_CIPHER_KEYS: &[&str] = &["op"];

const VALID_BASIC_LAND_TYPES: [&str; 5] = ["Plains", "Island", "Swamp", "Mountain", "Forest"];

fn require_schema_v6(schema_version: u16, feature: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{feature} requires schema version {MIN_W8_SCHEMA_VERSION}+ (got {schema_version})"
        )));
    }
    Ok(())
}

fn require_op(map: &Map<String, Value>, expected: &str) -> LoweringResult<()> {
    let val = map
        .get("op")
        .ok_or_else(|| LoweringError::native(format!("missing `op` (expected `{expected}`)")))?;
    let actual = exact_str(val, "op")?;
    if actual != expected {
        return Err(LoweringError::native(format!(
            "expected op `{expected}`, got `{actual}`"
        )));
    }
    Ok(())
}

fn require_exact_key_set(
    map: &Map<String, Value>,
    expected: &[&str],
    feature: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        return Err(LoweringError::native(format!(
            "{feature} requires exact keys {expected:?}"
        )));
    }
    Ok(())
}

fn require_field<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    feature: &str,
) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| LoweringError::native(format!("{feature} missing required field `{key}`")))
}

fn require_object<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an object")))
}

fn require_source_self(map: &Map<String, Value>, feature: &str) -> LoweringResult<String> {
    let val = require_field(map, "source", feature)?;
    let src = exact_str(val, "source")?;
    if src != SOURCE_SELF_TOKEN {
        return Err(LoweringError::native(format!(
            "{feature} expected source `{SOURCE_SELF_TOKEN}`, got `{src}`"
        )));
    }
    Ok(src.to_owned())
}

// ---------------------------------------------------------------------------
// 1. `give_control` (14 results.jsonl cards / 27 corpus nodes)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub enum GiveControlCardRef {
    SourceZoneObject,
    Target1,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub enum GiveControlRecipient {
    Target0,
    ContextAttackingPlayer,
    TargetControllerInformation { index: u32 },
    UniquePlayerMaximum { metric: String },
    DamageDealerControllerInformation,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ReflexiveTriggerProgramSpec {
    pub schema_version: u16,
    pub kind: String,
    pub mechanic_ids: Vec<String>,
    pub effects: Vec<Value>,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GiveControlSpec {
    pub op_schema_version: u16,
    pub source: String,
    pub card: GiveControlCardRef,
    pub controller: GiveControlRecipient,
    pub source_control_reflexive: Option<ReflexiveTriggerProgramSpec>,
}

fn parse_give_control_recipient(value: &Value) -> LoweringResult<GiveControlRecipient> {
    if let Some(s) = value.as_str() {
        return match s {
            TARGET_0_TOKEN => Ok(GiveControlRecipient::Target0),
            CONTEXT_ATTACKING_PLAYER_TOKEN => Ok(GiveControlRecipient::ContextAttackingPlayer),
            other => Err(LoweringError::native(format!(
                "give_control unsupported controller token `{other}`"
            ))),
        };
    }

    let obj = require_object(value, "give_control.controller")?;
    let kind = exact_str(
        require_field(obj, "kind", "give_control.controller")?,
        "give_control.controller.kind",
    )?;
    require_version_one(
        require_field(obj, "schema_version", "give_control.controller")?,
        "give_control.controller.schema_version",
    )?;

    match kind {
        "target_controller_information" => {
            require_exact_key_set(
                obj,
                &["index", "kind", "schema_version"],
                "give_control.controller[target_controller_information]",
            )?;
            let index = exact_u32(
                require_field(obj, "index", "give_control.controller")?,
                "give_control.controller.index",
            )?;
            Ok(GiveControlRecipient::TargetControllerInformation { index })
        }
        "unique_player_maximum" => {
            require_exact_key_set(
                obj,
                &["kind", "metric", "schema_version"],
                "give_control.controller[unique_player_maximum]",
            )?;
            let metric = exact_nonempty_str(
                require_field(obj, "metric", "give_control.controller")?,
                "give_control.controller.metric",
            )?;
            match metric {
                "creature_count" | "hand_count" | "life" => {}
                m if m.starts_with("subtype:") && m.len() > "subtype:".len() => {}
                other => {
                    return Err(LoweringError::native(format!(
                        "give_control unsupported unique_player_maximum metric `{other}`"
                    )));
                }
            }
            Ok(GiveControlRecipient::UniquePlayerMaximum {
                metric: metric.to_owned(),
            })
        }
        "damage_dealer_controller_information" => {
            require_exact_key_set(
                obj,
                &["kind", "schema_version"],
                "give_control.controller[damage_dealer_controller_information]",
            )?;
            Ok(GiveControlRecipient::DamageDealerControllerInformation)
        }
        other => Err(LoweringError::native(format!(
            "give_control unsupported controller kind `{other}`"
        ))),
    }
}

fn parse_source_control_reflexive(value: &Value) -> LoweringResult<ReflexiveTriggerProgramSpec> {
    let obj = require_object(value, "give_control.source_control_reflexive")?;
    require_exact_key_set(
        obj,
        &[
            "effects",
            "kind",
            "mechanic_ids",
            "schema_version",
            "target_schema",
        ],
        "give_control.source_control_reflexive",
    )?;
    let schema_version = exact_u16(
        require_field(obj, "schema_version", "source_control_reflexive")?,
        "source_control_reflexive.schema_version",
    )?;
    if schema_version != 2 {
        return Err(LoweringError::native(format!(
            "give_control.source_control_reflexive requires schema_version=2, got {schema_version}"
        )));
    }
    let kind = exact_str(
        require_field(obj, "kind", "source_control_reflexive")?,
        "source_control_reflexive.kind",
    )?;
    if kind != "reflexive_trigger_program" {
        return Err(LoweringError::native(format!(
            "give_control.source_control_reflexive expected kind `reflexive_trigger_program`, got `{kind}`"
        )));
    }
    if !require_field(obj, "target_schema", "source_control_reflexive")?.is_null() {
        return Err(LoweringError::native(
            "give_control.source_control_reflexive requires null `target_schema`",
        ));
    }
    let mechanic_ids = exact_str_list(
        require_field(obj, "mechanic_ids", "source_control_reflexive")?,
        "source_control_reflexive.mechanic_ids",
    )?
    .into_iter()
    .map(str::to_owned)
    .collect::<Vec<_>>();
    let effects = require_field(obj, "effects", "source_control_reflexive")?
        .as_array()
        .ok_or_else(|| {
            LoweringError::native(
                "give_control.source_control_reflexive `effects` must be an array",
            )
        })?
        .clone();
    if effects.is_empty() {
        return Err(LoweringError::native(
            "give_control.source_control_reflexive requires non-empty `effects`",
        ));
    }
    for eff in &effects {
        let eff_obj = require_object(eff, "source_control_reflexive.effects[]")?;
        exact_nonempty_str(
            require_field(eff_obj, "op", "source_control_reflexive.effects[]")?,
            "source_control_reflexive.effects[].op",
        )?;
    }

    Ok(ReflexiveTriggerProgramSpec {
        schema_version,
        kind: kind.to_owned(),
        mechanic_ids,
        effects,
    })
}

pub fn parse_give_control_v6(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<GiveControlSpec> {
    require_schema_v6(schema_version, GIVE_CONTROL_OP)?;
    require_op(map, GIVE_CONTROL_OP)?;

    let has_reflexive = map.contains_key("source_control_reflexive");
    if has_reflexive {
        require_exact_key_set(map, GIVE_CONTROL_REFLEXIVE_KEYS, GIVE_CONTROL_OP)?;
    } else {
        require_exact_key_set(map, GIVE_CONTROL_BASE_KEYS, GIVE_CONTROL_OP)?;
    }

    let op_schema_version = exact_u16(
        require_field(map, "schema_version", GIVE_CONTROL_OP)?,
        "give_control.schema_version",
    )?;
    if !(1..=5).contains(&op_schema_version) {
        return Err(LoweringError::native(format!(
            "give_control unsupported schema_version {op_schema_version}"
        )));
    }

    let source = require_source_self(map, GIVE_CONTROL_OP)?;
    let card = match exact_str(
        require_field(map, "card", GIVE_CONTROL_OP)?,
        "give_control.card",
    )? {
        SOURCE_ZONE_OBJECT_TOKEN => GiveControlCardRef::SourceZoneObject,
        TARGET_1_TOKEN => GiveControlCardRef::Target1,
        other => {
            return Err(LoweringError::native(format!(
                "give_control unsupported card ref `{other}`"
            )));
        }
    };
    let controller = parse_give_control_recipient(require_field(map, "controller", GIVE_CONTROL_OP)?)?;
    let source_control_reflexive = if has_reflexive {
        Some(parse_source_control_reflexive(require_field(
            map,
            "source_control_reflexive",
            GIVE_CONTROL_OP,
        )?)?)
    } else {
        None
    };

    Ok(GiveControlSpec {
        op_schema_version,
        source,
        card,
        controller,
        source_control_reflexive,
    })
}

// ---------------------------------------------------------------------------
// 2. `gain_control_set` (14 results.jsonl cards / 25 corpus nodes)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub enum GainControlDuration {
    ZoneObject,
    UntilEndOfTurn,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub enum GainControlStep {
    GainControl,
    Untap,
    Haste,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub enum SeatDirection {
    Left,
    Right,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceAttachmentControlRef {
    pub schema_version: u16,
    pub kind: String,
    pub relation: String,
    pub required_card_type: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub enum GainControlSetSpec {
    Predicate {
        source: String,
        controller: String,
        duration: GainControlDuration,
        steps: Vec<GainControlStep>,
        predicate: Value,
    },
    TargetedSet {
        source: String,
        controller: String,
        cards: String,
        duration: GainControlDuration,
        steps: Vec<GainControlStep>,
        announced_target_count: bool,
        maximum_targets_kind: String,
    },
    Directional {
        direction: SeatDirection,
    },
    TwoControllerCreatureTransfer {
        source: String,
        opponent: String,
    },
    EmblemCastTargetControl {
        controller: String,
        duration: GainControlDuration,
    },
    AttachedTemporary {
        source: String,
        controller: String,
        card: SourceAttachmentControlRef,
        duration: GainControlDuration,
        steps: Vec<GainControlStep>,
    },
    DamagedPlayerArtifacts {
        source: String,
        player: String,
    },
}

fn parse_gain_control_duration(value: &Value, label: &str) -> LoweringResult<GainControlDuration> {
    match exact_str(value, label)? {
        "zone_object" => Ok(GainControlDuration::ZoneObject),
        "until_end_of_turn" => Ok(GainControlDuration::UntilEndOfTurn),
        other => Err(LoweringError::native(format!(
            "{label} unsupported duration `{other}`"
        ))),
    }
}

fn parse_gain_control_steps(value: &Value, label: &str) -> LoweringResult<Vec<GainControlStep>> {
    let raw = exact_str_list(value, label)?;
    if raw.is_empty() {
        return Err(LoweringError::native(format!("{label} must not be empty")));
    }
    let mut out = Vec::with_capacity(raw.len());
    for step in raw {
        let parsed = match step {
            "gain_control" => GainControlStep::GainControl,
            "untap" => GainControlStep::Untap,
            "haste" => GainControlStep::Haste,
            other => {
                return Err(LoweringError::native(format!(
                    "{label} unsupported step `{other}`"
                )));
            }
        };
        out.push(parsed);
    }
    Ok(out)
}

fn require_controller_token(map: &Map<String, Value>, feature: &str) -> LoweringResult<String> {
    let c = exact_str(require_field(map, "controller", feature)?, "controller")?;
    if c != CONTROLLER_TOKEN {
        return Err(LoweringError::native(format!(
            "{feature} expected controller `{CONTROLLER_TOKEN}`, got `{c}`"
        )));
    }
    Ok(c.to_owned())
}

pub fn parse_gain_control_set_v6(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<GainControlSetSpec> {
    require_schema_v6(schema_version, GAIN_CONTROL_SET_OP)?;
    require_op(map, GAIN_CONTROL_SET_OP)?;

    if map.contains_key("targeted_control_set_version") {
        require_exact_key_set(map, GAIN_CONTROL_SET_TARGETED_KEYS, GAIN_CONTROL_SET_OP)?;
        require_version_one(
            require_field(map, "targeted_control_set_version", GAIN_CONTROL_SET_OP)?,
            "gain_control_set.targeted_control_set_version",
        )?;
        let cards = exact_str(
            require_field(map, "cards", GAIN_CONTROL_SET_OP)?,
            "gain_control_set.cards",
        )?;
        if cards != TARGETS_TOKEN {
            return Err(LoweringError::native(format!(
                "gain_control_set.cards expected `{TARGETS_TOKEN}`, got `{cards}`"
            )));
        }
        let max_obj = require_object(
            require_field(map, "maximum_targets", GAIN_CONTROL_SET_OP)?,
            "gain_control_set.maximum_targets",
        )?;
        require_exact_key_set(
            max_obj,
            &["kind", "schema_version"],
            "gain_control_set.maximum_targets",
        )?;
        require_version_one(
            require_field(max_obj, "schema_version", "gain_control_set.maximum_targets")?,
            "gain_control_set.maximum_targets.schema_version",
        )?;
        let max_kind = exact_str(
            require_field(max_obj, "kind", "gain_control_set.maximum_targets")?,
            "gain_control_set.maximum_targets.kind",
        )?;
        if max_kind != "selected_target_count" {
            return Err(LoweringError::native(format!(
                "gain_control_set.maximum_targets unsupported kind `{max_kind}`"
            )));
        }
        let announced_target_count = exact_bool(
            require_field(map, "announced_target_count", GAIN_CONTROL_SET_OP)?,
            "gain_control_set.announced_target_count",
        )?;
        return Ok(GainControlSetSpec::TargetedSet {
            source: require_source_self(map, GAIN_CONTROL_SET_OP)?,
            controller: require_controller_token(map, GAIN_CONTROL_SET_OP)?,
            cards: cards.to_owned(),
            duration: parse_gain_control_duration(
                require_field(map, "duration", GAIN_CONTROL_SET_OP)?,
                "gain_control_set.duration",
            )?,
            steps: parse_gain_control_steps(
                require_field(map, "steps", GAIN_CONTROL_SET_OP)?,
                "gain_control_set.steps",
            )?,
            announced_target_count,
            maximum_targets_kind: max_kind.to_owned(),
        });
    }

    if map.contains_key("directional_control_version") {
        require_exact_key_set(map, GAIN_CONTROL_SET_DIRECTIONAL_KEYS, GAIN_CONTROL_SET_OP)?;
        require_version_one(
            require_field(map, "directional_control_version", GAIN_CONTROL_SET_OP)?,
            "gain_control_set.directional_control_version",
        )?;
        let direction = match exact_str(
            require_field(map, "direction", GAIN_CONTROL_SET_OP)?,
            "gain_control_set.direction",
        )? {
            "left" => SeatDirection::Left,
            "right" => SeatDirection::Right,
            other => {
                return Err(LoweringError::native(format!(
                    "gain_control_set unsupported direction `{other}`"
                )));
            }
        };
        return Ok(GainControlSetSpec::Directional { direction });
    }

    if map.contains_key("two_controller_creature_transfer_version") {
        require_exact_key_set(
            map,
            GAIN_CONTROL_SET_TWO_CONTROLLER_KEYS,
            GAIN_CONTROL_SET_OP,
        )?;
        require_version_one(
            require_field(
                map,
                "two_controller_creature_transfer_version",
                GAIN_CONTROL_SET_OP,
            )?,
            "gain_control_set.two_controller_creature_transfer_version",
        )?;
        let opponent = exact_str(
            require_field(map, "opponent", GAIN_CONTROL_SET_OP)?,
            "gain_control_set.opponent",
        )?;
        if opponent != TARGET_0_TOKEN {
            return Err(LoweringError::native(format!(
                "gain_control_set.opponent expected `{TARGET_0_TOKEN}`, got `{opponent}`"
            )));
        }
        return Ok(GainControlSetSpec::TwoControllerCreatureTransfer {
            source: require_source_self(map, GAIN_CONTROL_SET_OP)?,
            opponent: opponent.to_owned(),
        });
    }

    if map.contains_key("emblem_cast_target_control_version") {
        require_exact_key_set(map, GAIN_CONTROL_SET_EMBLEM_CAST_KEYS, GAIN_CONTROL_SET_OP)?;
        require_version_one(
            require_field(
                map,
                "emblem_cast_target_control_version",
                GAIN_CONTROL_SET_OP,
            )?,
            "gain_control_set.emblem_cast_target_control_version",
        )?;
        return Ok(GainControlSetSpec::EmblemCastTargetControl {
            controller: require_controller_token(map, GAIN_CONTROL_SET_OP)?,
            duration: parse_gain_control_duration(
                require_field(map, "duration", GAIN_CONTROL_SET_OP)?,
                "gain_control_set.duration",
            )?,
        });
    }

    if map.contains_key("attached_temporary_control_version") {
        require_exact_key_set(map, GAIN_CONTROL_SET_ATTACHED_KEYS, GAIN_CONTROL_SET_OP)?;
        require_version_one(
            require_field(
                map,
                "attached_temporary_control_version",
                GAIN_CONTROL_SET_OP,
            )?,
            "gain_control_set.attached_temporary_control_version",
        )?;
        let card_obj = require_object(
            require_field(map, "card", GAIN_CONTROL_SET_OP)?,
            "gain_control_set.card",
        )?;
        require_exact_key_set(
            card_obj,
            &["kind", "relation", "required_card_type", "schema_version"],
            "gain_control_set.card",
        )?;
        let card_sv = exact_u16(
            require_field(card_obj, "schema_version", "gain_control_set.card")?,
            "gain_control_set.card.schema_version",
        )?;
        if card_sv != 2 {
            return Err(LoweringError::native(format!(
                "gain_control_set.card requires schema_version=2, got {card_sv}"
            )));
        }
        let kind = exact_str(
            require_field(card_obj, "kind", "gain_control_set.card")?,
            "gain_control_set.card.kind",
        )?;
        if kind != "source_attachment" {
            return Err(LoweringError::native(format!(
                "gain_control_set.card expected kind `source_attachment`, got `{kind}`"
            )));
        }
        let relation = exact_nonempty_str(
            require_field(card_obj, "relation", "gain_control_set.card")?,
            "gain_control_set.card.relation",
        )?;
        let required_card_type = exact_nonempty_str(
            require_field(card_obj, "required_card_type", "gain_control_set.card")?,
            "gain_control_set.card.required_card_type",
        )?;
        return Ok(GainControlSetSpec::AttachedTemporary {
            source: require_source_self(map, GAIN_CONTROL_SET_OP)?,
            controller: require_controller_token(map, GAIN_CONTROL_SET_OP)?,
            card: SourceAttachmentControlRef {
                schema_version: card_sv,
                kind: kind.to_owned(),
                relation: relation.to_owned(),
                required_card_type: required_card_type.to_owned(),
            },
            duration: parse_gain_control_duration(
                require_field(map, "duration", GAIN_CONTROL_SET_OP)?,
                "gain_control_set.duration",
            )?,
            steps: parse_gain_control_steps(
                require_field(map, "steps", GAIN_CONTROL_SET_OP)?,
                "gain_control_set.steps",
            )?,
        });
    }

    if map.contains_key("damaged_player_artifact_control_version") {
        require_exact_key_set(
            map,
            GAIN_CONTROL_SET_DAMAGED_PLAYER_ARTIFACTS_KEYS,
            GAIN_CONTROL_SET_OP,
        )?;
        require_version_one(
            require_field(
                map,
                "damaged_player_artifact_control_version",
                GAIN_CONTROL_SET_OP,
            )?,
            "gain_control_set.damaged_player_artifact_control_version",
        )?;
        let player = exact_str(
            require_field(map, "player", GAIN_CONTROL_SET_OP)?,
            "gain_control_set.player",
        )?;
        if player != CONTEXT_TARGET_TOKEN {
            return Err(LoweringError::native(format!(
                "gain_control_set.player expected `{CONTEXT_TARGET_TOKEN}`, got `{player}`"
            )));
        }
        return Ok(GainControlSetSpec::DamagedPlayerArtifacts {
            source: require_source_self(map, GAIN_CONTROL_SET_OP)?,
            player: player.to_owned(),
        });
    }

    require_exact_key_set(map, GAIN_CONTROL_SET_PREDICATE_KEYS, GAIN_CONTROL_SET_OP)?;
    let predicate = require_field(map, "predicate", GAIN_CONTROL_SET_OP)?;
    if !predicate.is_object() {
        return Err(LoweringError::native(
            "gain_control_set.predicate must be an object",
        ));
    }
    Ok(GainControlSetSpec::Predicate {
        source: require_source_self(map, GAIN_CONTROL_SET_OP)?,
        controller: require_controller_token(map, GAIN_CONTROL_SET_OP)?,
        duration: parse_gain_control_duration(
            require_field(map, "duration", GAIN_CONTROL_SET_OP)?,
            "gain_control_set.duration",
        )?,
        steps: parse_gain_control_steps(
            require_field(map, "steps", GAIN_CONTROL_SET_OP)?,
            "gain_control_set.steps",
        )?,
        predicate: predicate.clone(),
    })
}

// ---------------------------------------------------------------------------
// 3. `choose_target_basic_land_type` (14 results.jsonl cards / 14 corpus nodes)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseBasicLandTypeSpec {
    pub op_schema_version: u16,
    pub player: String,
    pub card: Option<String>,
    pub controller: Option<String>,
    pub choices: Option<Vec<String>>,
}

pub fn parse_choose_target_basic_land_type_v6(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ChooseBasicLandTypeSpec> {
    require_schema_v6(schema_version, CHOOSE_TARGET_BASIC_LAND_TYPE_OP)?;
    require_op(map, CHOOSE_TARGET_BASIC_LAND_TYPE_OP)?;

    let op_schema_version = exact_u16(
        require_field(map, "schema_version", CHOOSE_TARGET_BASIC_LAND_TYPE_OP)?,
        "choose_target_basic_land_type.schema_version",
    )?;
    match op_schema_version {
        1 => require_exact_key_set(map, BASIC_LAND_V1_KEYS, CHOOSE_TARGET_BASIC_LAND_TYPE_OP)?,
        2 => require_exact_key_set(map, BASIC_LAND_V2_KEYS, CHOOSE_TARGET_BASIC_LAND_TYPE_OP)?,
        3 => require_exact_key_set(map, BASIC_LAND_V3_KEYS, CHOOSE_TARGET_BASIC_LAND_TYPE_OP)?,
        4 => require_exact_key_set(map, BASIC_LAND_V4_KEYS, CHOOSE_TARGET_BASIC_LAND_TYPE_OP)?,
        other => {
            return Err(LoweringError::native(format!(
                "choose_target_basic_land_type unsupported schema_version {other}"
            )));
        }
    }

    let player = exact_str(
        require_field(map, "player", CHOOSE_TARGET_BASIC_LAND_TYPE_OP)?,
        "choose_target_basic_land_type.player",
    )?;
    if player != CONTROLLER_TOKEN {
        return Err(LoweringError::native(format!(
            "choose_target_basic_land_type expected player `{CONTROLLER_TOKEN}`, got `{player}`"
        )));
    }

    let card = match map.get("card") {
        Some(v) => {
            let c = exact_str(v, "choose_target_basic_land_type.card")?;
            if c != TARGET_0_TOKEN {
                return Err(LoweringError::native(format!(
                    "choose_target_basic_land_type expected card `{TARGET_0_TOKEN}`, got `{c}`"
                )));
            }
            Some(c.to_owned())
        }
        None => None,
    };

    let controller = match map.get("controller") {
        Some(v) => {
            let c = exact_str(v, "choose_target_basic_land_type.controller")?;
            if c != CONTROLLER_TOKEN {
                return Err(LoweringError::native(format!(
                    "choose_target_basic_land_type expected controller `{CONTROLLER_TOKEN}`, got `{c}`"
                )));
            }
            Some(c.to_owned())
        }
        None => None,
    };

    let choices = match map.get("choices") {
        Some(v) => {
            let list = exact_str_list(v, "choose_target_basic_land_type.choices")?;
            if list.is_empty() {
                return Err(LoweringError::native(
                    "choose_target_basic_land_type.choices must not be empty",
                ));
            }
            for item in &list {
                if !VALID_BASIC_LAND_TYPES.contains(item) {
                    return Err(LoweringError::native(format!(
                        "choose_target_basic_land_type invalid basic land type `{item}`"
                    )));
                }
            }
            Some(list.into_iter().map(str::to_owned).collect())
        }
        None => None,
    };

    Ok(ChooseBasicLandTypeSpec {
        op_schema_version,
        player: player.to_owned(),
        card,
        controller,
        choices,
    })
}

// ---------------------------------------------------------------------------
// 4. `set_life_total` (13 results.jsonl cards / 23 corpus nodes)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub enum SetLifeTotalTarget {
    Player(String),
    AllActivePlayers,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub enum SetLifeTotalValue {
    Fixed(u32),
    Starting,
    StartingHalfRoundedUp,
    TwiceCurrent,
    Lowest,
    Highest,
    Creatures,
    Permanents,
    ControlledCreatureToughness,
    SourceChargeLifeTotal,
    Library,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SetLifeTotalSpec {
    pub op_schema_version: u16,
    pub target: SetLifeTotalTarget,
    pub value: SetLifeTotalValue,
}

fn parse_set_life_value(value: &Value) -> LoweringResult<SetLifeTotalValue> {
    let obj = require_object(value, "set_life_total.value")?;
    require_version_one(
        require_field(obj, "schema_version", "set_life_total.value")?,
        "set_life_total.value.schema_version",
    )?;
    let kind = exact_str(
        require_field(obj, "kind", "set_life_total.value")?,
        "set_life_total.value.kind",
    )?;
    if kind == "fixed" {
        require_exact_key_set(
            obj,
            &["kind", "schema_version", "total"],
            "set_life_total.value[fixed]",
        )?;
        let total = exact_u32(
            require_field(obj, "total", "set_life_total.value")?,
            "set_life_total.value.total",
        )?;
        return Ok(SetLifeTotalValue::Fixed(total));
    }

    require_exact_key_set(obj, &["kind", "schema_version"], "set_life_total.value")?;
    match kind {
        "starting" => Ok(SetLifeTotalValue::Starting),
        "starting_half_rounded_up" => Ok(SetLifeTotalValue::StartingHalfRoundedUp),
        "twice_current" => Ok(SetLifeTotalValue::TwiceCurrent),
        "lowest" => Ok(SetLifeTotalValue::Lowest),
        "highest" => Ok(SetLifeTotalValue::Highest),
        "creatures" => Ok(SetLifeTotalValue::Creatures),
        "permanents" => Ok(SetLifeTotalValue::Permanents),
        "controlled_creature_toughness" => Ok(SetLifeTotalValue::ControlledCreatureToughness),
        "source_charge_life_total" => Ok(SetLifeTotalValue::SourceChargeLifeTotal),
        "library" => Ok(SetLifeTotalValue::Library),
        other => Err(LoweringError::native(format!(
            "set_life_total unsupported value kind `{other}`"
        ))),
    }
}

pub fn parse_set_life_total_v6(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<SetLifeTotalSpec> {
    require_schema_v6(schema_version, SET_LIFE_TOTAL_OP)?;
    require_op(map, SET_LIFE_TOTAL_OP)?;

    let target = if map.contains_key("scope") {
        require_exact_key_set(map, SET_LIFE_SCOPE_KEYS, SET_LIFE_TOTAL_OP)?;
        let scope = exact_str(
            require_field(map, "scope", SET_LIFE_TOTAL_OP)?,
            "set_life_total.scope",
        )?;
        if scope != "all_active_players" {
            return Err(LoweringError::native(format!(
                "set_life_total unsupported scope `{scope}`"
            )));
        }
        SetLifeTotalTarget::AllActivePlayers
    } else {
        require_exact_key_set(map, SET_LIFE_PLAYER_KEYS, SET_LIFE_TOTAL_OP)?;
        let player = exact_str(
            require_field(map, "player", SET_LIFE_TOTAL_OP)?,
            "set_life_total.player",
        )?;
        match player {
            CONTROLLER_TOKEN | TARGET_0_TOKEN | CONTEXT_DEFENDING_PLAYER_TOKEN => {}
            other => {
                return Err(LoweringError::native(format!(
                    "set_life_total unsupported player token `{other}`"
                )));
            }
        }
        SetLifeTotalTarget::Player(player.to_owned())
    };

    require_version_one(
        require_field(map, "schema_version", SET_LIFE_TOTAL_OP)?,
        "set_life_total.schema_version",
    )?;
    let value = parse_set_life_value(require_field(map, "value", SET_LIFE_TOTAL_OP)?)?;

    Ok(SetLifeTotalSpec {
        op_schema_version: 1,
        target,
        value,
    })
}

// ---------------------------------------------------------------------------
// 5. `choose_champion_exile` / `return_champion_exile` (11 results.jsonl cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseChampionExileSpec {
    pub ability_pair: String,
    pub spec_schema_version: u16,
    pub predicate: Value,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnChampionExileSpec {
    pub ability_pair: String,
}

pub fn parse_choose_champion_exile_v6(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ChooseChampionExileSpec> {
    require_schema_v6(schema_version, CHOOSE_CHAMPION_EXILE_OP)?;
    require_op(map, CHOOSE_CHAMPION_EXILE_OP)?;
    require_exact_key_set(map, CHOOSE_CHAMPION_EXILE_KEYS, CHOOSE_CHAMPION_EXILE_OP)?;

    let ability_pair = exact_nonempty_str(
        require_field(map, "ability_pair", CHOOSE_CHAMPION_EXILE_OP)?,
        "choose_champion_exile.ability_pair",
    )?;
    if !ability_pair.starts_with("champion:") {
        return Err(LoweringError::native(format!(
            "choose_champion_exile.ability_pair must start with `champion:`, got `{ability_pair}`"
        )));
    }

    let spec = require_object(
        require_field(map, "spec", CHOOSE_CHAMPION_EXILE_OP)?,
        "choose_champion_exile.spec",
    )?;
    require_exact_key_set(spec, CHAMPION_SPEC_KEYS, "choose_champion_exile.spec")?;
    require_version_one(
        require_field(spec, "schema_version", "choose_champion_exile.spec")?,
        "choose_champion_exile.spec.schema_version",
    )?;
    let predicate = require_field(spec, "predicate", "choose_champion_exile.spec")?;
    if !predicate.is_object() {
        return Err(LoweringError::native(
            "choose_champion_exile.spec.predicate must be an object",
        ));
    }

    Ok(ChooseChampionExileSpec {
        ability_pair: ability_pair.to_owned(),
        spec_schema_version: 1,
        predicate: predicate.clone(),
    })
}

pub fn parse_return_champion_exile_v6(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ReturnChampionExileSpec> {
    require_schema_v6(schema_version, RETURN_CHAMPION_EXILE_OP)?;
    require_op(map, RETURN_CHAMPION_EXILE_OP)?;
    require_exact_key_set(map, RETURN_CHAMPION_EXILE_KEYS, RETURN_CHAMPION_EXILE_OP)?;

    let ability_pair = exact_nonempty_str(
        require_field(map, "ability_pair", RETURN_CHAMPION_EXILE_OP)?,
        "return_champion_exile.ability_pair",
    )?;
    if !ability_pair.starts_with("champion:") {
        return Err(LoweringError::native(format!(
            "return_champion_exile.ability_pair must start with `champion:`, got `{ability_pair}`"
        )));
    }

    Ok(ReturnChampionExileSpec {
        ability_pair: ability_pair.to_owned(),
    })
}

// ---------------------------------------------------------------------------
// 6. `encode_cipher` (11 results.jsonl cards / 14 corpus nodes)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EncodeCipherSpec {
    pub exile_resolving_spell: bool,
    pub may_encode_on_controlled_creature: bool,
}

pub fn parse_encode_cipher_v6(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<EncodeCipherSpec> {
    require_schema_v6(schema_version, ENCODE_CIPHER_OP)?;
    require_op(map, ENCODE_CIPHER_OP)?;
    require_exact_key_set(map, ENCODE_CIPHER_KEYS, ENCODE_CIPHER_OP)?;

    Ok(EncodeCipherSpec {
        exile_resolving_spell: true,
        may_encode_on_controlled_creature: true,
    })
}

// ---------------------------------------------------------------------------
// Focused unit tests (5 tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(value: Value) -> Map<String, Value> {
        value.as_object().expect("fixture must be object").clone()
    }

    #[test]
    fn give_control_parses_base_and_reflexive_and_rejects_bad_schema_or_extra_keys() {
        let donate = as_map(json!({
            "card": "$target.1",
            "controller": "$target.0",
            "op": "give_control",
            "schema_version": 1,
            "source": "$source"
        }));
        let parsed = parse_give_control_v6(6, &donate).expect("Donate shape must parse");
        assert_eq!(parsed.card, GiveControlCardRef::Target1);
        assert_eq!(parsed.controller, GiveControlRecipient::Target0);
        assert!(parsed.source_control_reflexive.is_none());

        let yes_man = as_map(json!({
            "card": "$source.zone_object",
            "controller": "$target.0",
            "op": "give_control",
            "schema_version": 5,
            "source": "$source",
            "source_control_reflexive": {
                "effects": [{"count": 2, "op": "draw", "player": "$controller", "private": true}],
                "kind": "reflexive_trigger_program",
                "mechanic_ids": ["cr-121-drawing-a-card"],
                "schema_version": 2,
                "target_schema": null
            }
        }));
        let parsed_ym = parse_give_control_v6(6, &yes_man).expect("reflexive shape must parse");
        assert_eq!(parsed_ym.card, GiveControlCardRef::SourceZoneObject);
        assert!(parsed_ym.source_control_reflexive.is_some());

        let max_life = as_map(json!({
            "card": "$source.zone_object",
            "controller": {"kind": "unique_player_maximum", "metric": "subtype:wizard", "schema_version": 1},
            "op": "give_control",
            "schema_version": 3,
            "source": "$source"
        }));
        let parsed_max = parse_give_control_v6(6, &max_life).expect("maximum metric must parse");
        assert_eq!(
            parsed_max.controller,
            GiveControlRecipient::UniquePlayerMaximum {
                metric: "subtype:wizard".to_owned()
            }
        );

        assert!(parse_give_control_v6(5, &donate).is_err());
        let mut extra = donate.clone();
        extra.insert("unexpected".to_owned(), json!(true));
        assert!(parse_give_control_v6(6, &extra).is_err());
    }

    #[test]
    fn gain_control_set_parses_all_corpus_variants_and_rejects_unknown_steps() {
        let targeted = as_map(json!({
            "announced_target_count": true,
            "cards": "$targets",
            "controller": "$controller",
            "duration": "until_end_of_turn",
            "maximum_targets": {"kind": "selected_target_count", "schema_version": 1},
            "op": "gain_control_set",
            "source": "$source",
            "steps": ["gain_control", "untap", "haste"],
            "targeted_control_set_version": 1
        }));
        assert!(matches!(
            parse_gain_control_set_v6(6, &targeted).expect("targeted set must parse"),
            GainControlSetSpec::TargetedSet {
                announced_target_count: true,
                ..
            }
        ));

        let directional = as_map(json!({
            "direction": "left",
            "directional_control_version": 1,
            "op": "gain_control_set"
        }));
        assert_eq!(
            parse_gain_control_set_v6(6, &directional).expect("directional must parse"),
            GainControlSetSpec::Directional {
                direction: SeatDirection::Left
            }
        );

        let attached = as_map(json!({
            "attached_temporary_control_version": 1,
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "permanent",
                "schema_version": 2
            },
            "controller": "$controller",
            "duration": "until_end_of_turn",
            "op": "gain_control_set",
            "source": "$source",
            "steps": ["gain_control", "untap", "haste"]
        }));
        assert!(matches!(
            parse_gain_control_set_v6(6, &attached).expect("attached temp must parse"),
            GainControlSetSpec::AttachedTemporary { .. }
        ));

        let bad_step = as_map(json!({
            "controller": "$controller",
            "duration": "zone_object",
            "op": "gain_control_set",
            "predicate": {},
            "source": "$source",
            "steps": ["gain_control", "destroy"]
        }));
        assert!(parse_gain_control_set_v6(6, &bad_step).is_err());
    }

    #[test]
    fn choose_target_basic_land_type_validates_v1_through_v4_and_choice_names() {
        let v1 = as_map(json!({
            "card": "$target.0",
            "op": "choose_target_basic_land_type",
            "player": "$controller",
            "schema_version": 1
        }));
        assert_eq!(
            parse_choose_target_basic_land_type_v6(6, &v1)
                .expect("v1 must parse")
                .op_schema_version,
            1
        );

        let v3 = as_map(json!({
            "card": "$target.0",
            "choices": ["Plains", "Island"],
            "op": "choose_target_basic_land_type",
            "player": "$controller",
            "schema_version": 3
        }));
        assert_eq!(
            parse_choose_target_basic_land_type_v6(6, &v3)
                .expect("v3 must parse")
                .choices,
            Some(vec!["Plains".to_owned(), "Island".to_owned()])
        );

        let v4 = as_map(json!({
            "op": "choose_target_basic_land_type",
            "player": "$controller",
            "schema_version": 4
        }));
        assert!(parse_choose_target_basic_land_type_v6(6, &v4)
            .expect("v4 must parse")
            .card
            .is_none());

        let bad_choice = as_map(json!({
            "card": "$target.0",
            "choices": ["Wastes"],
            "op": "choose_target_basic_land_type",
            "player": "$controller",
            "schema_version": 3
        }));
        assert!(parse_choose_target_basic_land_type_v6(6, &bad_choice).is_err());
    }

    #[test]
    fn set_life_total_parses_player_and_scope_variants_strictly() {
        let starting = as_map(json!({
            "op": "set_life_total",
            "player": "$controller",
            "schema_version": 1,
            "value": {"kind": "starting", "schema_version": 1}
        }));
        assert_eq!(
            parse_set_life_total_v6(6, &starting).expect("starting must parse"),
            SetLifeTotalSpec {
                op_schema_version: 1,
                target: SetLifeTotalTarget::Player("$controller".to_owned()),
                value: SetLifeTotalValue::Starting,
            }
        );

        let fixed_all = as_map(json!({
            "op": "set_life_total",
            "schema_version": 1,
            "scope": "all_active_players",
            "value": {"kind": "fixed", "schema_version": 1, "total": 10}
        }));
        assert_eq!(
            parse_set_life_total_v6(6, &fixed_all).expect("fixed scope must parse"),
            SetLifeTotalSpec {
                op_schema_version: 1,
                target: SetLifeTotalTarget::AllActivePlayers,
                value: SetLifeTotalValue::Fixed(10),
            }
        );

        let extra_total = as_map(json!({
            "op": "set_life_total",
            "player": "$controller",
            "schema_version": 1,
            "value": {"kind": "lowest", "schema_version": 1, "total": 10}
        }));
        assert!(parse_set_life_total_v6(6, &extra_total).is_err());
    }

    #[test]
    fn champion_pair_and_encode_cipher_enforce_exact_keys_and_prefix() {
        let choose = as_map(json!({
            "ability_pair": "champion:15fca8d6-8a86-4c24-9178-f0b6496518ab:front:n2",
            "op": "choose_champion_exile",
            "spec": {"predicate": {"types_all": ["creature"]}, "schema_version": 1}
        }));
        let parsed_c =
            parse_choose_champion_exile_v6(6, &choose).expect("choose_champion_exile must parse");
        assert!(parsed_c.ability_pair.starts_with("champion:"));

        let ret = as_map(json!({
            "ability_pair": "champion:15fca8d6-8a86-4c24-9178-f0b6496518ab:front:n2",
            "op": "return_champion_exile"
        }));
        assert!(parse_return_champion_exile_v6(6, &ret).is_ok());

        let bad_pair = as_map(json!({
            "ability_pair": "other:123",
            "op": "return_champion_exile"
        }));
        assert!(parse_return_champion_exile_v6(6, &bad_pair).is_err());

        let cipher = as_map(json!({"op": "encode_cipher"}));
        assert_eq!(
            parse_encode_cipher_v6(6, &cipher).expect("encode_cipher must parse"),
            EncodeCipherSpec {
                exile_resolving_spell: true,
                may_encode_on_controlled_creature: true
            }
        );
        let bad_cipher = as_map(json!({"op": "encode_cipher", "extra": 1}));
        assert!(parse_encode_cipher_v6(6, &bad_cipher).is_err());
        assert!(parse_encode_cipher_v6(5, &cipher).is_err());
    }
}
