//! W8_HOOKLIST:
//! Additive Wave 8E submodule for stat-switch v12, stat-multiplier v19, and dynamic
//! `power`/`toughness` modifier operands on `apply_source_characteristics_until_end_of_turn`
//! and `modify_stats_until_end_of_turn`.
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_inst_stat_switch;
//!    ```
//!
//! 2. Hook sites in `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!    - `lower_source_modifier_base` (line ~3375, `apply_source_characteristics_until_end_of_turn`):
//!      * When `map.get("schema_version").and_then(Value::as_u64) == Some(12)`:
//!        call `w8_inst_stat_switch::parse_stat_switch_v12(map, ctx.schema_version)`
//!        (covers *Dwarven Thaumaturgist*, *About Face*, *Merfolk Thaumaturgist*,
//!        *Valakut Fireboar*, *Mannichi, the Fevered Dream*, *Enter the Avatar State*,
//!        *Inversion Behemoth*, etc. — 28 corpus nodes).
//!      * When `map.get("schema_version").and_then(Value::as_u64) == Some(19)`:
//!        call `w8_inst_stat_switch::parse_stat_multiplier_v19(map, ctx.schema_version)`
//!        (covers *Junk Jet*, *Reckless Amplimancer*, *Rule with an Even Hand*,
//!        *Double Trouble*, *Rasaad yn Bashir*, *Nylea's Colossus*, etc. — 32 corpus nodes).
//!      * When `map.get("power")` or `map.get("toughness")` is not a fixed `i32` (line ~3520+):
//!        call `w8_inst_stat_switch::parse_dynamic_stat_delta(raw, ctx.schema_version)`
//!        (covers *Yew Spirit*, *Heartlash Cinder*, *Erratic Cyclops*, *Tuya Bearclaw*,
//!        *Xenagos, God of Revels*, *Loxodon Lifechanter*, *Azula, Ruthless Firebender*).
//!    - `lower_target_or_source_modifier` (line ~3272 / ~3291, `modify_stats_until_end_of_turn`):
//!      * When `map.get("power")` or `map.get("toughness")` is not a fixed `i32`:
//!        call `w8_inst_stat_switch::parse_dynamic_stat_delta(raw, ctx.schema_version)`
//!        (covers *Magma Sliver*, *Elder of Laurels*, *Hemosymbic Mite*, *Canopy Crawler*,
//!        *Keldon Flamesage*, *Scent of Nightshade*, *Unwilling Recruit*, *Belbe's Armor*,
//!        *Bloodtithe Harvester*, *Nightmare's Thirst*, *Call for Blood*, *Induce Despair*,
//!        *Enrage*, *Sickening Shoal*, *Tyvar's Stand*).
//!
//! 3. Observed corpus scope (`np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`):
//!    - `fixed-power-toughness-switch-v1`: 16 commander-legal findings (28 corpus v12 nodes):
//!      * 22 single-object (`card`, `op`, `schema_version`)
//!      * 3 single-object + `characteristics` overlay (`card`, `characteristics`, `op`, `schema_version`)
//!      * 1 predicate-set (`op`, `predicate`, `schema_version`)
//!      * 1 predicate-set + `characteristics` overlay (`characteristics`, `op`, `predicate`, `schema_version`)
//!      * 1 multi-target (`announced_target_count`, `cards: "$targets"`, `maximum_targets`, `op`, `schema_version`)
//!    - `fixed-resolution-stat-multiplier-v1`: 9 commander-legal findings (32 corpus v19 nodes):
//!      * 23 single-object (`card`, `factor`, `op`, `schema_version`, `stat`)
//!      * 6 predicate-set (`exclude_source`, `factor`, `op`, `predicate`, `schema_version`, `stat`)
//!      * 2 single-object + boolean keyword grant (`grant_trample` | `grant_first_strike`)
//!      * 1 predicate-set + boolean keyword grant (`grant_vigilance`)
//!      * `stat` in {"power", "toughness", "power and toughness"}, `factor` >= 2 (observed: 2, 3)
//!    - Dynamic `power`/`toughness` (`field \`power\` must be an i32 integer`: 165 cmd / 173 total;
//!      `field \`toughness\` must be an i32 integer`: 3 cmd / 3 total; 168 distinct commander-legal cards).
//!
//! Zero card-name dispatch, zero silent fallbacks, zero modifications to existing files.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringResult, exact_bool, exact_i32, exact_nonempty_str, exact_str,
    exact_str_list, exact_u16, is_version_one, keyword_from_name,
    exact_keys as has_exact_keys,
    err,
};
use super::predicates::lower_object_predicate;
use super::quantities::lower_public_query;
use _np_rules_native::game::artifacts::Keyword;
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::quantity::QueryQuantity;
use _np_rules_native::game::state::Zone;

const MIN_V6_SCHEMA_VERSION: u16 = 6;
const OP_APPLY_SOURCE_CHARS: &str = "apply_source_characteristics_until_end_of_turn";

const STAT_SWITCH_SINGLE_KEYS: &[&str] = &["card", "op", "schema_version"];
const STAT_SWITCH_SINGLE_CHAR_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version"];
const STAT_SWITCH_PRED_KEYS: &[&str] = &["op", "predicate", "schema_version"];
const STAT_SWITCH_PRED_CHAR_KEYS: &[&str] =
    &["characteristics", "op", "predicate", "schema_version"];
const STAT_SWITCH_MULTI_TARGET_KEYS: &[&str] = &[
    "announced_target_count",
    "cards",
    "maximum_targets",
    "op",
    "schema_version",
];

const STAT_MULT_SINGLE_KEYS: &[&str] = &["card", "factor", "op", "schema_version", "stat"];
const STAT_MULT_SINGLE_TRAMPLE_KEYS: &[&str] = &[
    "card",
    "factor",
    "grant_trample",
    "op",
    "schema_version",
    "stat",
];
const STAT_MULT_SINGLE_FIRST_STRIKE_KEYS: &[&str] = &[
    "card",
    "factor",
    "grant_first_strike",
    "op",
    "schema_version",
    "stat",
];
const STAT_MULT_PRED_KEYS: &[&str] = &[
    "exclude_source",
    "factor",
    "op",
    "predicate",
    "schema_version",
    "stat",
];
const STAT_MULT_PRED_VIGILANCE_KEYS: &[&str] = &[
    "exclude_source",
    "factor",
    "grant_vigilance",
    "op",
    "predicate",
    "schema_version",
    "stat",
];

const SOURCE_ATTACHMENT_V2_KEYS: &[&str] =
    &["kind", "relation", "required_card_type", "schema_version"];
const SOURCE_ATTACHMENT_V3_KEYS: &[&str] = &[
    "kind",
    "relation",
    "required_card_type",
    "required_color",
    "schema_version",
];

const CHAR_OVERLAY_V3_SUBTYPE_KEYS: &[&str] = &["keywords", "schema_version", "subtype"];
const CHAR_OVERLAY_V4_SUBTYPE_KEYS: &[&str] = &["keywords", "schema_version", "subtype"];
const CHAR_OVERLAY_V3_BASE_PT_KEYS: &[&str] = &[
    "base_power_toughness",
    "keywords",
    "schema_version",
    "subtype",
];

const MAX_TARGETS_SELECTED_KEYS: &[&str] = &["kind", "schema_version"];

const PUBLIC_QUERY_V1_V3_V4_KEYS: &[&str] = &["coefficient", "kind", "quantity", "schema_version"];
const PUBLIC_QUERY_V2_KEYS: &[&str] = &[
    "binding_id",
    "coefficient",
    "kind",
    "quantity",
    "schema_version",
];
const CAST_X_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];
const SELECTED_HAND_REVEAL_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];
const CONTROLLER_LIFE_KEYS: &[&str] = &["binding_id", "coefficient", "kind", "schema_version"];
const CONTROLLER_EXPERIENCE_KEYS: &[&str] = &["kind", "schema_version"];

const SCALAR_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];
const SCALAR_COUNTER_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "counter_name",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];
const SCALAR_AGGREGATE_KEYS: &[&str] = &[
    "aggregate",
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];

use super::context::require_v6_version_paren as require_v6;

fn require_exact_object<'a>(
    value: &'a Value,
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))
}

fn optional_nonempty_str(value: &Value, label: &str) -> LoweringResult<Option<String>> {
    if value.is_null() {
        return Ok(None);
    }
    Ok(Some(exact_nonempty_str(value, label)?.to_string()))
}

fn require_op(map: &Map<String, Value>, expected: &str) -> LoweringResult<()> {
    let op = exact_str(
        map.get("op").ok_or_else(|| err("missing `op` field"))?,
        "op",
    )?;
    if op != expected {
        return Err(err(format!("expected op `{expected}`, got `{op}`")));
    }
    Ok(())
}

/// Structured reference to a card affected by a stat-switch v12 or stat-multiplier v19 effect.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum StatEffectTarget {
    SourceZoneObject,
    TargetSlot(usize),
    EventPermanentObject,
    SourceAttachment(SourceAttachmentRef),
    BattlefieldPredicate {
        predicate: ObjectPredicate,
        exclude_source: bool,
    },
    AnnouncedTargets {
        maximum_targets: SelectedTargetCountSpec,
    },
}

/// Exact typed representation of `card: { "kind": "source_attachment", ... }` (schema v2 / v3)
/// used by stat-multiplier v19 instructions such as *Junk Jet*.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct SourceAttachmentRef {
    pub relation: String,
    pub required_card_type: String,
    pub required_color: Option<String>,
    pub schema_version: u16,
}

/// Typed representation of `maximum_targets: { "kind": "selected_target_count", "schema_version": 1 }`.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct SelectedTargetCountSpec {
    pub schema_version: u16,
}

/// Optional characteristics overlay attached to a v12 stat-switch node
/// (e.g. *Enter the Avatar State*, *Loki's Scepter*, *Coercive Recruiter*, *Allosaurus Shepherd*).
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct SwitchCharacteristicsOverlay {
    pub schema_version: u16,
    pub keywords: Vec<Keyword>,
    pub subtype: String,
    pub base_power_toughness: Option<(i32, i32)>,
}

/// Strict typed IR for `apply_source_characteristics_until_end_of_turn` schema v12.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct StatSwitchV12Spec {
    pub target: StatEffectTarget,
    pub overlay: Option<SwitchCharacteristicsOverlay>,
}

/// Which stat(s) are multiplied by a schema v19 stat-multiplier instruction.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum MultipliedStat {
    Power,
    Toughness,
    PowerAndToughness,
}

/// Strict typed IR for `apply_source_characteristics_until_end_of_turn` schema v19
/// (e.g. *Junk Jet*, *Reckless Amplimancer*, *Rule with an Even Hand*, *Double Trouble*,
/// *Rasaad yn Bashir*, *Nylea's Colossus*).
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct StatMultiplierV19Spec {
    pub target: StatEffectTarget,
    pub stat: MultipliedStat,
    pub factor: u32,
    pub granted_keywords: Vec<Keyword>,
}

/// Closed set of observed `scalar_effect_amount` origins for dynamic P/T deltas.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum StatScalarOrigin {
    /// sv=1 (characteristic) or sv=2 (counter_name) — *Yew Spirit*, *Hemosymbic Mite*, *Canopy Crawler*.
    SourceCharacteristic {
        characteristic: Option<String>,
        counter_name: Option<String>,
    },
    /// sv=1 — *Keldon Flamesage*, *Arni, Renowned Champion*.
    EventObjectCharacteristic { characteristic: String },
    /// sv=1 — *Subdue*, *Onward // Victory*, *Xenagos, God of Revels*.
    TargetCharacteristic { characteristic: String },
    /// sv=8 — *Erratic Cyclops*, *Manaplasm*, *Livaan, Cultist of Tiamat*.
    CommittedCastSpellManaValue { characteristic: String },
    /// sv=3 with nested `aggregate` object — *Tuya Bearclaw*.
    PublicCharacteristicAggregate { aggregate: Value },
    /// sv=1 with `history_fact` — *Nightmare's Thirst*, *Gumdrop Poisoner*.
    PublicTurnHistory { history_fact: String },
    /// sv=1 — *Field-Tested Frying Pan*.
    CommittedEventAmount,
    /// sv=17 — *Induce Despair*.
    PaidRevealedCreatureCharacteristic { characteristic: String },
    /// sv=13 — *Dina, Soul Steeper*.
    PaidActivationCreatureStat { characteristic: String },
    /// sv=12 — *Demon of Fate's Design*.
    PaidSacrificeManaValue { characteristic: String },
    /// sv=9 — *Call for Blood*.
    PaidSacrificeCreatureStat { characteristic: String },
}

/// Exact typed IR for any `power` or `toughness` operand on
/// `modify_stats_until_end_of_turn` or `apply_source_characteristics_until_end_of_turn`.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum DynamicStatDelta {
    /// Fixed integer delta (allowed pre-v6).
    Fixed(i32),
    /// Legacy string binding `"$x"` (requires v6).
    BoundX,
    /// Legacy string binding `"$neg_x"` (requires v6).
    BoundNegX,
    /// `public_query_effect_amount` (sv=1, 2, 3, 4; e.g. *Magma Sliver*, *Heartlash Cinder*).
    PublicQuery {
        schema_version: u16,
        coefficient: i32,
        binding_id: Option<String>,
        quantity: QueryQuantity,
    },
    /// `cast_x_effect_amount` (sv=1; e.g. *Unwilling Recruit*, *Belbe's Armor*, *Lavaclaw Reaches*).
    CastX { coefficient: i32 },
    /// `selected_hand_reveal_count` (sv=1; e.g. *Scent of Nightshade*).
    SelectedHandRevealCount { coefficient: i32 },
    /// `current_controller_life_effect_amount` (sv=1; e.g. *Loxodon Lifechanter*).
    CurrentControllerLife {
        binding_id: Option<String>,
        coefficient: i32,
    },
    /// `controller_experience_counter_count` (sv=1; e.g. *Azula, Ruthless Firebender*).
    ControllerExperienceCounterCount,
    /// `scalar_effect_amount` with closed origin set (e.g. *Yew Spirit*, *Call for Blood*).
    Scalar {
        schema_version: u16,
        coefficient: i32,
        binding_id: Option<String>,
        origin: StatScalarOrigin,
    },
}

fn parse_source_attachment_ref(value: &Value) -> LoweringResult<SourceAttachmentRef> {
    let map = require_exact_object(value, "source_attachment")?;
    let sv = exact_u16(
        map.get("schema_version")
            .ok_or_else(|| err("source_attachment missing `schema_version`"))?,
        "source_attachment.schema_version",
    )?;
    let expected_keys = match sv {
        1 | 2 => SOURCE_ATTACHMENT_V2_KEYS,
        3 => SOURCE_ATTACHMENT_V3_KEYS,
        other => {
            return Err(err(format!(
                "unsupported source_attachment schema_version {other}"
            )));
        }
    };
    if !has_exact_keys(map, expected_keys) {
        return Err(err(format!(
            "source_attachment v{sv} has unexpected or missing keys"
        )));
    }
    let kind = exact_str(
        map.get("kind")
            .ok_or_else(|| err("source_attachment missing `kind`"))?,
        "source_attachment.kind",
    )?;
    if kind != "source_attachment" {
        return Err(err(format!(
            "expected source_attachment kind, got `{kind}`"
        )));
    }
    let relation = exact_nonempty_str(
        map.get("relation")
            .ok_or_else(|| err("source_attachment missing `relation`"))?,
        "source_attachment.relation",
    )?
    .to_string();
    if !matches!(relation.as_str(), "equipped_object" | "enchanted_object") {
        return Err(err(format!(
            "unsupported source_attachment relation `{relation}`"
        )));
    }
    let required_card_type = exact_nonempty_str(
        map.get("required_card_type")
            .ok_or_else(|| err("source_attachment missing `required_card_type`"))?,
        "source_attachment.required_card_type",
    )?
    .to_string();
    let required_color = if sv == 3 {
        Some(
            exact_nonempty_str(
                map.get("required_color")
                    .ok_or_else(|| err("source_attachment v3 missing `required_color`"))?,
                "source_attachment.required_color",
            )?
            .to_string(),
        )
    } else {
        None
    };
    Ok(SourceAttachmentRef {
        relation,
        required_card_type,
        required_color,
        schema_version: sv,
    })
}

fn parse_card_target(value: &Value, label: &str) -> LoweringResult<StatEffectTarget> {
    if let Some(s) = value.as_str() {
        return match s {
            "$source.zone_object" => Ok(StatEffectTarget::SourceZoneObject),
            "$target.0" => Ok(StatEffectTarget::TargetSlot(0)),
            "$event.permanent_object" => Ok(StatEffectTarget::EventPermanentObject),
            other => Err(err(format!("{label} unsupported card reference `{other}`"))),
        };
    }
    if value.is_object() {
        return Ok(StatEffectTarget::SourceAttachment(
            parse_source_attachment_ref(value)?,
        ));
    }
    Err(err(format!(
        "{label} must be `$source.zone_object`, `$target.0`, `$event.permanent_object`, or a `source_attachment` object"
    )))
}

fn parse_keyword_list(value: &Value, label: &str) -> LoweringResult<Vec<Keyword>> {
    let raw = exact_str_list(value, label)?;
    let mut out = Vec::with_capacity(raw.len());
    for name in raw {
        let kw = keyword_from_name(name)
            .ok_or_else(|| err(format!("{label} contains unknown keyword `{name}`")))?;
        out.push(kw);
    }
    Ok(out)
}

fn parse_switch_overlay(value: &Value) -> LoweringResult<SwitchCharacteristicsOverlay> {
    let map = require_exact_object(value, "characteristics")?;
    let sv = exact_u16(
        map.get("schema_version")
            .ok_or_else(|| err("characteristics missing `schema_version`"))?,
        "characteristics.schema_version",
    )?;
    let (has_base_pt, expected_keys) = match sv {
        3 if has_exact_keys(map, CHAR_OVERLAY_V3_BASE_PT_KEYS) => {
            (true, CHAR_OVERLAY_V3_BASE_PT_KEYS)
        }
        3 => (false, CHAR_OVERLAY_V3_SUBTYPE_KEYS),
        4 => (false, CHAR_OVERLAY_V4_SUBTYPE_KEYS),
        other => {
            return Err(err(format!(
                "unsupported stat-switch characteristics schema_version {other}"
            )));
        }
    };
    if !has_exact_keys(map, expected_keys) {
        return Err(err(format!(
            "stat-switch characteristics v{sv} has unexpected or missing keys"
        )));
    }
    let keywords = parse_keyword_list(
        map.get("keywords")
            .ok_or_else(|| err("characteristics missing `keywords`"))?,
        "characteristics.keywords",
    )?;
    let subtype = exact_nonempty_str(
        map.get("subtype")
            .ok_or_else(|| err("characteristics missing `subtype`"))?,
        "characteristics.subtype",
    )?
    .to_string();
    let base_power_toughness = if has_base_pt {
        let arr = map
            .get("base_power_toughness")
            .and_then(Value::as_array)
            .ok_or_else(|| err("base_power_toughness must be a 2-element integer array"))?;
        if arr.len() != 2 {
            return Err(err("base_power_toughness must have exactly 2 elements"));
        }
        let p = exact_i32(&arr[0], "base_power_toughness[0]")?;
        let t = exact_i32(&arr[1], "base_power_toughness[1]")?;
        Some((p, t))
    } else {
        None
    };
    Ok(SwitchCharacteristicsOverlay {
        schema_version: sv,
        keywords,
        subtype,
        base_power_toughness,
    })
}

fn parse_stat_switch_predicate(
    raw_pred: &Value,
    schema_version: u16,
) -> LoweringResult<ObjectPredicate> {
    lower_object_predicate(
        raw_pred,
        &[Zone::Battlefield],
        ControllerRelation::Any,
        false,
        schema_version,
        true,
        false,
    )
}

/// Parse and strictly validate `apply_source_characteristics_until_end_of_turn` schema v12
/// (stat-switch; e.g. *Dwarven Thaumaturgist*, *About Face*, *Mannichi, the Fevered Dream*,
/// *Enter the Avatar State*, *Inversion Behemoth*).
pub fn parse_stat_switch_v12(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<StatSwitchV12Spec> {
    require_v6(schema_version, "stat_switch_v12")?;
    require_op(map, OP_APPLY_SOURCE_CHARS)?;
    let node_sv = exact_u16(
        map.get("schema_version")
            .ok_or_else(|| err("stat_switch_v12 missing `schema_version`"))?,
        "schema_version",
    )?;
    if node_sv != 12 {
        return Err(err(format!(
            "stat_switch_v12 requires node schema_version 12, got {node_sv}"
        )));
    }

    if has_exact_keys(map, STAT_SWITCH_SINGLE_KEYS) {
        let target = parse_card_target(&map["card"], "stat_switch_v12.card")?;
        return Ok(StatSwitchV12Spec {
            target,
            overlay: None,
        });
    }
    if has_exact_keys(map, STAT_SWITCH_SINGLE_CHAR_KEYS) {
        let target = parse_card_target(&map["card"], "stat_switch_v12.card")?;
        let overlay = parse_switch_overlay(&map["characteristics"])?;
        return Ok(StatSwitchV12Spec {
            target,
            overlay: Some(overlay),
        });
    }
    if has_exact_keys(map, STAT_SWITCH_PRED_KEYS) {
        let predicate = parse_stat_switch_predicate(&map["predicate"], schema_version)?;
        return Ok(StatSwitchV12Spec {
            target: StatEffectTarget::BattlefieldPredicate {
                predicate,
                exclude_source: false,
            },
            overlay: None,
        });
    }
    if has_exact_keys(map, STAT_SWITCH_PRED_CHAR_KEYS) {
        let predicate = parse_stat_switch_predicate(&map["predicate"], schema_version)?;
        let overlay = parse_switch_overlay(&map["characteristics"])?;
        return Ok(StatSwitchV12Spec {
            target: StatEffectTarget::BattlefieldPredicate {
                predicate,
                exclude_source: false,
            },
            overlay: Some(overlay),
        });
    }
    if has_exact_keys(map, STAT_SWITCH_MULTI_TARGET_KEYS) {
        let announced = exact_bool(&map["announced_target_count"], "announced_target_count")?;
        if !announced {
            return Err(err(
                "stat_switch_v12 multi-target requires `announced_target_count: true`",
            ));
        }
        let cards = exact_str(&map["cards"], "cards")?;
        if cards != "$targets" {
            return Err(err(format!(
                "stat_switch_v12 multi-target requires `cards: \"$targets\"`, got `{cards}`"
            )));
        }
        let max_obj = require_exact_object(&map["maximum_targets"], "maximum_targets")?;
        if !has_exact_keys(max_obj, MAX_TARGETS_SELECTED_KEYS) {
            return Err(err("maximum_targets has unexpected or missing keys"));
        }
        let kind = exact_str(&max_obj["kind"], "maximum_targets.kind")?;
        if kind != "selected_target_count" {
            return Err(err(format!(
                "maximum_targets.kind must be `selected_target_count`, got `{kind}`"
            )));
        }
        if !is_version_one(&max_obj["schema_version"]) {
            return Err(err("maximum_targets.schema_version must be 1"));
        }
        return Ok(StatSwitchV12Spec {
            target: StatEffectTarget::AnnouncedTargets {
                maximum_targets: SelectedTargetCountSpec { schema_version: 1 },
            },
            overlay: None,
        });
    }

    Err(err("stat_switch_v12 has unsupported or unexpected key set"))
}

fn parse_multiplied_stat(value: &Value) -> LoweringResult<MultipliedStat> {
    match exact_str(value, "stat")? {
        "power" => Ok(MultipliedStat::Power),
        "toughness" => Ok(MultipliedStat::Toughness),
        "power and toughness" => Ok(MultipliedStat::PowerAndToughness),
        other => Err(err(format!(
            "stat_multiplier_v19 unsupported `stat` value `{other}`"
        ))),
    }
}

fn parse_positive_factor(value: &Value) -> LoweringResult<u32> {
    let f = exact_i32(value, "factor")?;
    if f < 2 {
        return Err(err(format!(
            "stat_multiplier_v19 `factor` must be an integer >= 2, got {f}"
        )));
    }
    Ok(f as u32)
}

/// Parse and strictly validate `apply_source_characteristics_until_end_of_turn` schema v19
/// (stat-multiplier; e.g. *Junk Jet*, *Reckless Amplimancer*, *Rule with an Even Hand*,
/// *Double Trouble*, *Rasaad yn Bashir*, *Nylea's Colossus*).
pub fn parse_stat_multiplier_v19(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<StatMultiplierV19Spec> {
    require_v6(schema_version, "stat_multiplier_v19")?;
    require_op(map, OP_APPLY_SOURCE_CHARS)?;
    let node_sv = exact_u16(
        map.get("schema_version")
            .ok_or_else(|| err("stat_multiplier_v19 missing `schema_version`"))?,
        "schema_version",
    )?;
    if node_sv != 19 {
        return Err(err(format!(
            "stat_multiplier_v19 requires node schema_version 19, got {node_sv}"
        )));
    }

    let (target, granted_keywords) = if has_exact_keys(map, STAT_MULT_SINGLE_KEYS) {
        (
            parse_card_target(&map["card"], "stat_multiplier_v19.card")?,
            Vec::new(),
        )
    } else if has_exact_keys(map, STAT_MULT_SINGLE_TRAMPLE_KEYS) {
        let mut kws = Vec::new();
        if exact_bool(&map["grant_trample"], "grant_trample")? {
            kws.push(Keyword::Trample);
        }
        (
            parse_card_target(&map["card"], "stat_multiplier_v19.card")?,
            kws,
        )
    } else if has_exact_keys(map, STAT_MULT_SINGLE_FIRST_STRIKE_KEYS) {
        let mut kws = Vec::new();
        if exact_bool(&map["grant_first_strike"], "grant_first_strike")? {
            kws.push(Keyword::FirstStrike);
        }
        (
            parse_card_target(&map["card"], "stat_multiplier_v19.card")?,
            kws,
        )
    } else if has_exact_keys(map, STAT_MULT_PRED_KEYS) {
        let exclude_source = exact_bool(&map["exclude_source"], "exclude_source")?;
        let predicate = parse_stat_switch_predicate(&map["predicate"], schema_version)?;
        (
            StatEffectTarget::BattlefieldPredicate {
                predicate,
                exclude_source,
            },
            Vec::new(),
        )
    } else if has_exact_keys(map, STAT_MULT_PRED_VIGILANCE_KEYS) {
        let exclude_source = exact_bool(&map["exclude_source"], "exclude_source")?;
        let predicate = parse_stat_switch_predicate(&map["predicate"], schema_version)?;
        let mut kws = Vec::new();
        if exact_bool(&map["grant_vigilance"], "grant_vigilance")? {
            kws.push(Keyword::Vigilance);
        }
        (
            StatEffectTarget::BattlefieldPredicate {
                predicate,
                exclude_source,
            },
            kws,
        )
    } else {
        return Err(err(
            "stat_multiplier_v19 has unsupported or unexpected key set",
        ));
    };

    let stat = parse_multiplied_stat(&map["stat"])?;
    let factor = parse_positive_factor(&map["factor"])?;

    Ok(StatMultiplierV19Spec {
        target,
        stat,
        factor,
        granted_keywords,
    })
}

fn require_characteristic(map: &Map<String, Value>, label: &str) -> LoweringResult<String> {
    let ch = exact_nonempty_str(
        map.get("characteristic")
            .ok_or_else(|| err(format!("{label} missing `characteristic`")))?,
        &format!("{label}.characteristic"),
    )?;
    if !matches!(ch, "power" | "toughness" | "mana_value") {
        return Err(err(format!("{label} unsupported characteristic `{ch}`")));
    }
    Ok(ch.to_string())
}

fn parse_scalar_origin(map: &Map<String, Value>) -> LoweringResult<(u16, StatScalarOrigin)> {
    let sv = exact_u16(
        map.get("schema_version")
            .ok_or_else(|| err("scalar_effect_amount missing `schema_version`"))?,
        "scalar_effect_amount.schema_version",
    )?;
    let origin = exact_str(
        map.get("origin")
            .ok_or_else(|| err("scalar_effect_amount missing `origin`"))?,
        "scalar_effect_amount.origin",
    )?;

    match (origin, sv) {
        ("source_characteristic", 1) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "source_characteristic v1 has unexpected or missing keys",
                ));
            }
            let ch = require_characteristic(map, "source_characteristic")?;
            Ok((
                sv,
                StatScalarOrigin::SourceCharacteristic {
                    characteristic: Some(ch),
                    counter_name: None,
                },
            ))
        }
        ("source_characteristic", 2) => {
            if !has_exact_keys(map, SCALAR_COUNTER_KEYS) {
                return Err(err(
                    "source_characteristic v2 has unexpected or missing keys",
                ));
            }
            let counter_name =
                exact_nonempty_str(&map["counter_name"], "counter_name")?.to_string();
            Ok((
                sv,
                StatScalarOrigin::SourceCharacteristic {
                    characteristic: None,
                    counter_name: Some(counter_name),
                },
            ))
        }
        ("event_object_characteristic", 1) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "event_object_characteristic v1 has unexpected or missing keys",
                ));
            }
            let ch = require_characteristic(map, "event_object_characteristic")?;
            Ok((
                sv,
                StatScalarOrigin::EventObjectCharacteristic { characteristic: ch },
            ))
        }
        ("target_characteristic", 1) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "target_characteristic v1 has unexpected or missing keys",
                ));
            }
            let ch = require_characteristic(map, "target_characteristic")?;
            Ok((
                sv,
                StatScalarOrigin::TargetCharacteristic { characteristic: ch },
            ))
        }
        ("committed_cast_spell_mana_value", 8) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "committed_cast_spell_mana_value v8 has unexpected or missing keys",
                ));
            }
            let ch = require_characteristic(map, "committed_cast_spell_mana_value")?;
            Ok((
                sv,
                StatScalarOrigin::CommittedCastSpellManaValue { characteristic: ch },
            ))
        }
        ("public_characteristic_aggregate", 3) => {
            if !has_exact_keys(map, SCALAR_AGGREGATE_KEYS) {
                return Err(err(
                    "public_characteristic_aggregate v3 has unexpected or missing keys",
                ));
            }
            let aggregate = map["aggregate"].clone();
            if !aggregate.is_object() {
                return Err(err(
                    "public_characteristic_aggregate.aggregate must be an object",
                ));
            }
            Ok((
                sv,
                StatScalarOrigin::PublicCharacteristicAggregate { aggregate },
            ))
        }
        ("public_turn_history", 1) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err("public_turn_history v1 has unexpected or missing keys"));
            }
            let history_fact =
                exact_nonempty_str(&map["history_fact"], "history_fact")?.to_string();
            Ok((sv, StatScalarOrigin::PublicTurnHistory { history_fact }))
        }
        ("committed_event_amount", 1) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "committed_event_amount v1 has unexpected or missing keys",
                ));
            }
            Ok((sv, StatScalarOrigin::CommittedEventAmount))
        }
        ("paid_revealed_creature_characteristic", 17) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "paid_revealed_creature_characteristic v17 has unexpected or missing keys",
                ));
            }
            let ch = require_characteristic(map, "paid_revealed_creature_characteristic")?;
            Ok((
                sv,
                StatScalarOrigin::PaidRevealedCreatureCharacteristic { characteristic: ch },
            ))
        }
        ("paid_activation_creature_stat", 13) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "paid_activation_creature_stat v13 has unexpected or missing keys",
                ));
            }
            let ch = require_characteristic(map, "paid_activation_creature_stat")?;
            Ok((
                sv,
                StatScalarOrigin::PaidActivationCreatureStat { characteristic: ch },
            ))
        }
        ("paid_sacrifice_mana_value", 12) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "paid_sacrifice_mana_value v12 has unexpected or missing keys",
                ));
            }
            let ch = require_characteristic(map, "paid_sacrifice_mana_value")?;
            Ok((
                sv,
                StatScalarOrigin::PaidSacrificeManaValue { characteristic: ch },
            ))
        }
        ("paid_sacrifice_creature_stat", 9) => {
            if !has_exact_keys(map, SCALAR_KEYS) {
                return Err(err(
                    "paid_sacrifice_creature_stat v9 has unexpected or missing keys",
                ));
            }
            let ch = require_characteristic(map, "paid_sacrifice_creature_stat")?;
            Ok((
                sv,
                StatScalarOrigin::PaidSacrificeCreatureStat { characteristic: ch },
            ))
        }
        (other_origin, other_sv) => Err(err(format!(
            "unsupported scalar_effect_amount origin `{other_origin}` at schema_version {other_sv}"
        ))),
    }
}

/// Parse and strictly validate a `power` or `toughness` operand on
/// `modify_stats_until_end_of_turn` or `apply_source_characteristics_until_end_of_turn`.
///
/// Fixed `i32` integers pass at any schema version; all dynamic shapes require `schema_version >= 6`.
pub fn parse_dynamic_stat_delta(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<DynamicStatDelta> {
    if raw.is_i64() || raw.is_u64() {
        return Ok(DynamicStatDelta::Fixed(exact_i32(raw, "stat_delta")?));
    }

    require_v6(schema_version, "dynamic stat delta")?;

    if let Some(s) = raw.as_str() {
        return match s {
            "$x" => Ok(DynamicStatDelta::BoundX),
            "$neg_x" => Ok(DynamicStatDelta::BoundNegX),
            other => Err(err(format!("unsupported stat delta string `{other}`"))),
        };
    }

    let map = require_exact_object(raw, "stat_delta")?;
    let kind = exact_str(
        map.get("kind")
            .ok_or_else(|| err("dynamic stat delta missing `kind`"))?,
        "stat_delta.kind",
    )?;

    match kind {
        "public_query_effect_amount" => {
            let sv = exact_u16(
                map.get("schema_version")
                    .ok_or_else(|| err("public_query_effect_amount missing `schema_version`"))?,
                "public_query_effect_amount.schema_version",
            )?;
            let binding_id = match sv {
                1 | 3 | 4 => {
                    if !has_exact_keys(map, PUBLIC_QUERY_V1_V3_V4_KEYS) {
                        return Err(err(format!(
                            "public_query_effect_amount v{sv} has unexpected or missing keys"
                        )));
                    }
                    None
                }
                2 => {
                    if !has_exact_keys(map, PUBLIC_QUERY_V2_KEYS) {
                        return Err(err(
                            "public_query_effect_amount v2 has unexpected or missing keys",
                        ));
                    }
                    optional_nonempty_str(&map["binding_id"], "binding_id")?
                }
                other => {
                    return Err(err(format!(
                        "unsupported public_query_effect_amount schema_version {other}"
                    )));
                }
            };
            let coefficient = exact_i32(&map["coefficient"], "coefficient")?;
            let quantity = lower_public_query(&map["quantity"], schema_version)?;
            Ok(DynamicStatDelta::PublicQuery {
                schema_version: sv,
                coefficient,
                binding_id,
                quantity,
            })
        }
        "cast_x_effect_amount" => {
            if !has_exact_keys(map, CAST_X_KEYS) || !is_version_one(&map["schema_version"]) {
                return Err(err("cast_x_effect_amount must match strict v1 shape"));
            }
            Ok(DynamicStatDelta::CastX {
                coefficient: exact_i32(&map["coefficient"], "coefficient")?,
            })
        }
        "selected_hand_reveal_count" => {
            if !has_exact_keys(map, SELECTED_HAND_REVEAL_KEYS)
                || !is_version_one(&map["schema_version"])
            {
                return Err(err("selected_hand_reveal_count must match strict v1 shape"));
            }
            Ok(DynamicStatDelta::SelectedHandRevealCount {
                coefficient: exact_i32(&map["coefficient"], "coefficient")?,
            })
        }
        "current_controller_life_effect_amount" => {
            if !has_exact_keys(map, CONTROLLER_LIFE_KEYS) || !is_version_one(&map["schema_version"])
            {
                return Err(err(
                    "current_controller_life_effect_amount must match strict v1 shape",
                ));
            }
            Ok(DynamicStatDelta::CurrentControllerLife {
                binding_id: optional_nonempty_str(&map["binding_id"], "binding_id")?,
                coefficient: exact_i32(&map["coefficient"], "coefficient")?,
            })
        }
        "controller_experience_counter_count" => {
            if !has_exact_keys(map, CONTROLLER_EXPERIENCE_KEYS)
                || !is_version_one(&map["schema_version"])
            {
                return Err(err(
                    "controller_experience_counter_count must match strict v1 shape",
                ));
            }
            Ok(DynamicStatDelta::ControllerExperienceCounterCount)
        }
        "scalar_effect_amount" => {
            let (sv, origin) = parse_scalar_origin(map)?;
            let coefficient = exact_i32(&map["coefficient"], "coefficient")?;
            let binding_id = optional_nonempty_str(&map["binding_id"], "binding_id")?;
            Ok(DynamicStatDelta::Scalar {
                schema_version: sv,
                coefficient,
                binding_id,
                origin,
            })
        }
        other => Err(err(format!(
            "unsupported dynamic stat delta kind `{other}`"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn stat_switch_v12_parses_single_and_rejects_pre_v6_and_extra_keys() {
        let dwarven = json!({
            "card": "$target.0",
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 12
        });
        let map = dwarven.as_object().expect("object");
        assert!(parse_stat_switch_v12(map, 5).is_err(), "pre-v6 must fail");
        let parsed = parse_stat_switch_v12(map, 6).expect("v6 Dwarven Thaumaturgist / About Face");
        assert_eq!(parsed.target, StatEffectTarget::TargetSlot(0));
        assert!(parsed.overlay.is_none());

        let extra = json!({
            "card": "$target.0",
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 12,
            "extra": true
        });
        assert!(parse_stat_switch_v12(extra.as_object().expect("object"), 6).is_err());
    }

    #[test]
    fn stat_switch_v12_parses_overlay_predicate_and_multi_target() {
        let avatar = json!({
            "card": "$target.0",
            "characteristics": {
                "keywords": ["Flying", "First Strike", "Lifelink", "Hexproof"],
                "schema_version": 4,
                "subtype": "Avatar"
            },
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 12
        });
        let parsed_avatar = parse_stat_switch_v12(avatar.as_object().expect("object"), 6)
            .expect("Enter the Avatar State");
        assert_eq!(parsed_avatar.target, StatEffectTarget::TargetSlot(0));
        let overlay = parsed_avatar.overlay.expect("overlay");
        assert_eq!(overlay.subtype, "Avatar");
        assert_eq!(overlay.keywords.len(), 4);
        assert!(overlay.base_power_toughness.is_none());

        let inversion = json!({
            "announced_target_count": true,
            "cards": "$targets",
            "maximum_targets": { "kind": "selected_target_count", "schema_version": 1 },
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 12
        });
        let parsed_inv = parse_stat_switch_v12(inversion.as_object().expect("object"), 6)
            .expect("Inversion Behemoth");
        assert_eq!(
            parsed_inv.target,
            StatEffectTarget::AnnouncedTargets {
                maximum_targets: SelectedTargetCountSpec { schema_version: 1 }
            }
        );
    }

    #[test]
    fn stat_multiplier_v19_parses_junk_jet_source_attachment_and_rejects_bad_factor() {
        let junk_jet = json!({
            "card": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "schema_version": 2
            },
            "factor": 2,
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 19,
            "stat": "power"
        });
        assert!(parse_stat_multiplier_v19(junk_jet.as_object().expect("object"), 5).is_err());
        let parsed =
            parse_stat_multiplier_v19(junk_jet.as_object().expect("object"), 6).expect("Junk Jet");
        assert_eq!(parsed.stat, MultipliedStat::Power);
        assert_eq!(parsed.factor, 2);
        assert!(parsed.granted_keywords.is_empty());
        assert_eq!(
            parsed.target,
            StatEffectTarget::SourceAttachment(SourceAttachmentRef {
                relation: "equipped_object".to_string(),
                required_card_type: "creature".to_string(),
                required_color: None,
                schema_version: 2,
            })
        );

        let bad_factor = json!({
            "card": "$source.zone_object",
            "factor": 1,
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 19,
            "stat": "power"
        });
        assert!(parse_stat_multiplier_v19(bad_factor.as_object().expect("object"), 6).is_err());

        let event_perm = json!({
            "card": "$event.permanent_object",
            "factor": 2,
            "op": "apply_source_characteristics_until_end_of_turn",
            "schema_version": 19,
            "stat": "power"
        });
        assert!(parse_stat_multiplier_v19(event_perm.as_object().expect("object"), 5).is_err());
        let parsed_event = parse_stat_multiplier_v19(event_perm.as_object().expect("object"), 6)
            .expect("Wolverine, Claws Out");
        assert_eq!(parsed_event.target, StatEffectTarget::EventPermanentObject);
        assert_eq!(parsed_event.stat, MultipliedStat::Power);
        assert_eq!(parsed_event.factor, 2);
    }

    #[test]
    fn dynamic_stat_delta_parses_yew_spirit_and_magma_sliver_and_gates_pre_v6() {
        assert_eq!(
            parse_dynamic_stat_delta(&json!(-2), 1).expect("fixed passes pre-v6"),
            DynamicStatDelta::Fixed(-2)
        );

        let yew_spirit = json!({
            "binding_id": "front:front:n1:scalar:x:361777dc2e4c9081376db1a2",
            "characteristic": "power",
            "coefficient": 1,
            "history_fact": null,
            "kind": "scalar_effect_amount",
            "origin": "source_characteristic",
            "schema_version": 1
        });
        assert!(
            parse_dynamic_stat_delta(&yew_spirit, 5).is_err(),
            "pre-v6 must fail"
        );
        let parsed_yew = parse_dynamic_stat_delta(&yew_spirit, 6).expect("Yew Spirit");
        match parsed_yew {
            DynamicStatDelta::Scalar {
                schema_version: 1,
                coefficient: 1,
                origin:
                    StatScalarOrigin::SourceCharacteristic {
                        characteristic: Some(ref ch),
                        counter_name: None,
                    },
                ..
            } => assert_eq!(ch, "power"),
            other => panic!("unexpected variant: {other:?}"),
        }

        let magma_sliver = json!({
            "coefficient": 1,
            "kind": "public_query_effect_amount",
            "quantity": {
                "counter_name": null,
                "exclude_attached_object": false,
                "exclude_source": false,
                "query": {
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": null,
                    "owner": null,
                    "subtypes_all": ["sliver"],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [],
                    "types_any": [],
                    "zones": ["battlefield"]
                },
                "schema_version": 1,
                "scope": "all_zones"
            },
            "schema_version": 1
        });
        assert!(parse_dynamic_stat_delta(&magma_sliver, 5).is_err());
        match parse_dynamic_stat_delta(&magma_sliver, 6).expect("Magma Sliver") {
            DynamicStatDelta::PublicQuery {
                schema_version: 1,
                coefficient: 1,
                binding_id: None,
                ..
            } => {}
            other => panic!("unexpected variant: {other:?}"),
        }
    }

    #[test]
    fn dynamic_stat_delta_supports_bound_x_and_rejects_unknown_origin() {
        assert_eq!(
            parse_dynamic_stat_delta(&json!("$x"), 6).expect("$x"),
            DynamicStatDelta::BoundX
        );
        assert_eq!(
            parse_dynamic_stat_delta(&json!("$neg_x"), 6).expect("$neg_x"),
            DynamicStatDelta::BoundNegX
        );
        assert!(parse_dynamic_stat_delta(&json!("$x"), 5).is_err());
        assert!(parse_dynamic_stat_delta(&json!("$y"), 6).is_err());

        let unknown_origin = json!({
            "binding_id": null,
            "characteristic": "power",
            "coefficient": 1,
            "history_fact": null,
            "kind": "scalar_effect_amount",
            "origin": "not_a_real_origin",
            "schema_version": 1
        });
        assert!(parse_dynamic_stat_delta(&unknown_origin, 6).is_err());
    }
}
