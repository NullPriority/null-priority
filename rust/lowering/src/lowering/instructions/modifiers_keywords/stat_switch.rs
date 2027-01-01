//! Stat-switch v12 and stat-multiplier v19 lowering for
//! `apply_source_characteristics_until_end_of_turn`.
//!
//! Covers:
//! - `fixed-power-toughness-switch-v1` (schema v12): single-object, optional `characteristics`
//!   overlay, predicate-set, and multi-target (`announced_target_count`, `cards: "$targets"`).
//! - `fixed-resolution-stat-multiplier-v1` (schema v19): single-object, `source_attachment`,
//!   predicate-set, and optional boolean keyword grants (`grant_trample`, `grant_first_strike`,
//!   `grant_vigilance`).
//!
//! Zero card-name dispatch, zero silent fallbacks.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringResult, err, exact_bool, exact_i32, exact_keys as has_exact_keys, exact_nonempty_str,
    exact_str, exact_str_list, exact_u16, is_version_one, keyword_from_name,
    require_v6_version_paren as require_v6,
};
use crate::lowering::predicates::lower_object_predicate_ext;
use _np_rules_native::game::artifacts::Keyword;
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::state::Zone;

#[allow(dead_code)]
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

pub(crate) fn require_exact_object<'a>(
    value: &'a Value,
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))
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
pub(crate) enum StatEffectTarget {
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
pub(crate) struct SourceAttachmentRef {
    pub(crate) relation: String,
    pub(crate) required_card_type: String,
    pub(crate) required_color: Option<String>,
    pub(crate) schema_version: u16,
}

/// Typed representation of `maximum_targets: { "kind": "selected_target_count", "schema_version": 1 }`.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct SelectedTargetCountSpec {
    pub(crate) schema_version: u16,
}

/// Optional characteristics overlay attached to a v12 stat-switch node
/// (e.g. *Enter the Avatar State*, *Loki's Scepter*, *Coercive Recruiter*, *Allosaurus Shepherd*).
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct SwitchCharacteristicsOverlay {
    pub(crate) schema_version: u16,
    pub(crate) keywords: Vec<Keyword>,
    pub(crate) subtype: String,
    pub(crate) base_power_toughness: Option<(i32, i32)>,
}

/// Strict typed IR for `apply_source_characteristics_until_end_of_turn` schema v12.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct StatSwitchV12Spec {
    pub(crate) target: StatEffectTarget,
    pub(crate) overlay: Option<SwitchCharacteristicsOverlay>,
}

/// Which stat(s) are multiplied by a schema v19 stat-multiplier instruction.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) enum MultipliedStat {
    Power,
    Toughness,
    PowerAndToughness,
}

/// Strict typed IR for `apply_source_characteristics_until_end_of_turn` schema v19
/// (e.g. *Junk Jet*, *Reckless Amplimancer*, *Rule with an Even Hand*, *Double Trouble*,
/// *Rasaad yn Bashir*, *Nylea's Colossus*).
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct StatMultiplierV19Spec {
    pub(crate) target: StatEffectTarget,
    pub(crate) stat: MultipliedStat,
    pub(crate) factor: u32,
    pub(crate) granted_keywords: Vec<Keyword>,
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
    lower_object_predicate_ext(
        raw_pred,
        Some(&[Zone::Battlefield]),
        None,
        Some(false),
        schema_version,
        false,
        true,
        false,
    )
}

/// Parse and strictly validate `apply_source_characteristics_until_end_of_turn` schema v12
/// (stat-switch; e.g. *Dwarven Thaumaturgist*, *About Face*, *Mannichi, the Fevered Dream*,
/// *Enter the Avatar State*, *Inversion Behemoth*).
pub(crate) fn parse_stat_switch_v12(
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
pub(crate) fn parse_stat_multiplier_v19(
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
}

/// The versioned producer announces zero or more individual creature targets.
pub(in crate::lowering) fn uses_announced_creature_group(schema: &Value, effects: &[Value]) -> bool {
    *schema == serde_json::json!({
        "categories":["permanent"],
        "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"},
        "types_any":["creature"],"zones":["battlefield"]
    }) && matches!(effects, [effect] if *effect == serde_json::json!({
        "op":OP_APPLY_SOURCE_CHARS,"cards":"$targets","announced_target_count":true,
        "maximum_targets":{"kind":"selected_target_count","schema_version":1},"schema_version":12
    }))
}

pub(in crate::lowering) fn lower_announced_creature_group(
    ctx: &crate::lowering::LoweringContext<'_>,
    effect: &Value,
    targets: &[_np_rules_native::game::artifacts::TargetRequirement],
    groups: &[_np_rules_native::game::artifacts::TargetGroup],
) -> LoweringResult<Option<_np_rules_native::game::artifacts::Operation>> {
    use _np_rules_native::game::artifacts::{CardType, Operation, TargetGroup, TargetRequirement};
    use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroupId};
    let Some(ability) = ctx.current_ability else { return Ok(None); };
    if !ability.target_schema.as_ref().is_some_and(|schema| uses_announced_creature_group(schema, &ability.effects))
        || !matches!(ability.effects.as_slice(), [bound] if bound == effect)
    {
        return Ok(None);
    }
    if ctx.schema_version < 6 || ctx.current_instruction_index != Some(0)
        || ability.event != "step.begin" || ability.active_zone != "battlefield"
        || ability.cost_schema.is_some() || !ability.modes.is_empty()
        || !ability.has_capability("continuous.resolution.fixed_power_toughness_switch")
        || !ability.has_capability("target.cardinality.any_number")
        || !targets.is_empty()
        || !matches!(groups, [group] if
            (group.requirement == TargetRequirement::Creature
                || matches!(&group.requirement, TargetRequirement::Object { predicate }
                    if *predicate == ObjectPredicate { zones: vec![Zone::Battlefield],
                        types_any: vec![CardType::Creature], ..Default::default() }))
            && *group == TargetGroup::new(TargetGroupId(0), group.requirement.clone(),
                TargetCount::AnyNumber { minimum: 0 }))
    {
        return Err(err("announced stat switch requires the exact beginning-combat creature group"));
    }
    Ok(Some(Operation::SwitchAnnouncedCreatureStats))
}
