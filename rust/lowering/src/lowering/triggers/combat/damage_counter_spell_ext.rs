#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringResult, exact_str, exact_str_list, exact_u64, has_exact_keys, err,
};
use crate::lowering::instructions::control_stack_turns::counterspell::{
    check_map_exact_keys, require_schema_v6,
};

const DAMAGE_HISTORY_KEYS: &[&str] = &["kind"];

const ALLOWED_TARGET_KEYS_BASE: &[&str] = &[
    "categories",
    "count",
    "damage_history",
    "types_any",
    "zones",
];
const ALLOWED_TARGET_KEYS_WITH_CONTROLLER: &[&str] = &[
    "categories",
    "controller_relation",
    "count",
    "damage_history",
    "types_any",
    "zones",
];
const ALLOWED_TARGET_KEYS_WITH_ID: &[&str] = &[
    "categories",
    "count",
    "damage_history",
    "id",
    "types_any",
    "zones",
];
const ALLOWED_TARGET_KEYS_WITH_CONTROLLER_AND_ID: &[&str] = &[
    "categories",
    "controller_relation",
    "count",
    "damage_history",
    "id",
    "types_any",
    "zones",
];

// ---------------------------------------------------------------------------
// 4. target schema `damage_history` filter
// ---------------------------------------------------------------------------

/// Admitted `damage_history.kind` predicates mined from the corpus.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum DamageHistoryKind {
    WasDealtDamage,
    DealtDamageToActor,
    DealtDamage,
}

/// Strictly typed `damage_history` filter object.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DamageHistoryTargetFilter {
    pub(crate) kind: DamageHistoryKind,
}

/// Strictly typed target schema wrapper for `damage_history` permanent targets.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DamageHistoryTargetSpec {
    pub(crate) id: Option<String>,
    pub(crate) count: u64,
    pub(crate) controller_relation: Option<String>,
    pub(crate) types_any: Vec<String>,
    pub(crate) damage_history: DamageHistoryTargetFilter,
}

/// Validates and lowers a target schema containing `damage_history` (`schema_version >= 6`).
pub(crate) fn lower_damage_history_target_ext(
    schema_version: u32,
    map: &Map<String, Value>,
) -> LoweringResult<DamageHistoryTargetSpec> {
    require_schema_v6(schema_version, "target.damage_history")?;
    let has_ctrl = map.contains_key("controller_relation");
    let has_id = map.contains_key("id");
    let expected = match (has_ctrl, has_id) {
        (false, false) => ALLOWED_TARGET_KEYS_BASE,
        (true, false) => ALLOWED_TARGET_KEYS_WITH_CONTROLLER,
        (false, true) => ALLOWED_TARGET_KEYS_WITH_ID,
        (true, true) => ALLOWED_TARGET_KEYS_WITH_CONTROLLER_AND_ID,
    };
    check_map_exact_keys(map, expected, "damage_history target schema")?;
    let cats = exact_str_list(&map["categories"], "target.categories")?;
    if cats != ["permanent"] {
        return Err(err(
            "damage_history target requires categories == [\"permanent\"]",
        ));
    }
    let zones = exact_str_list(&map["zones"], "target.zones")?;
    if zones != ["battlefield"] {
        return Err(err(
            "damage_history target requires zones == [\"battlefield\"]",
        ));
    }
    let count = exact_u64(&map["count"], "target.count")?;
    if count != 1 {
        return Err(err("damage_history target currently requires count == 1"));
    }
    let types_any_raw = exact_str_list(&map["types_any"], "target.types_any")?;
    if types_any_raw.is_empty() {
        return Err(err("damage_history target requires non-empty types_any"));
    }
    for ty in &types_any_raw {
        if !matches!(*ty, "creature" | "planeswalker") {
            return Err(err(format!(
                "unsupported damage_history target type `{ty}`"
            )));
        }
    }
    let controller_relation = if has_ctrl {
        let rel = exact_str(&map["controller_relation"], "target.controller_relation")?;
        if rel != "opponent" {
            return Err(err(format!(
                "unsupported damage_history controller_relation `{rel}`"
            )));
        }
        Some(rel.to_string())
    } else {
        None
    };
    let id = if has_id {
        Some(exact_str(&map["id"], "target.id")?.to_string())
    } else {
        None
    };
    let dh_obj = has_exact_keys(
        &map["damage_history"],
        DAMAGE_HISTORY_KEYS,
        "target.damage_history",
    )?;
    let kind = match exact_str(&dh_obj["kind"], "target.damage_history.kind")? {
        "was_dealt_damage" => DamageHistoryKind::WasDealtDamage,
        "dealt_damage_to_actor" => DamageHistoryKind::DealtDamageToActor,
        "dealt_damage" => DamageHistoryKind::DealtDamage,
        other => {
            return Err(err(format!("unsupported damage_history.kind `{other}`")));
        }
    };
    Ok(DamageHistoryTargetSpec {
        id,
        count,
        controller_relation,
        types_any: types_any_raw.into_iter().map(str::to_string).collect(),
        damage_history: DamageHistoryTargetFilter { kind },
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn test_damage_history_target_filter_variants_and_rejections() {
        let t1 = json!({
            "categories": ["permanent"],
            "controller_relation": "opponent",
            "count": 1,
            "damage_history": { "kind": "was_dealt_damage" },
            "types_any": ["creature", "planeswalker"],
            "zones": ["battlefield"]
        });
        let s1 = lower_damage_history_target_ext(6, t1.as_object().unwrap()).unwrap();
        assert_eq!(s1.damage_history.kind, DamageHistoryKind::WasDealtDamage);
        assert_eq!(s1.controller_relation.as_deref(), Some("opponent"));

        let t2 = json!({
            "categories": ["permanent"],
            "count": 1,
            "damage_history": { "kind": "dealt_damage_to_actor" },
            "id": "mode_2_target_1",
            "types_any": ["creature"],
            "zones": ["battlefield"]
        });
        let s2 = lower_damage_history_target_ext(6, t2.as_object().unwrap()).unwrap();
        assert_eq!(
            s2.damage_history.kind,
            DamageHistoryKind::DealtDamageToActor
        );
        assert_eq!(s2.id.as_deref(), Some("mode_2_target_1"));

        let bad = json!({
            "categories": ["permanent"],
            "count": 1,
            "damage_history": { "kind": "unknown_kind" },
            "types_any": ["creature"],
            "zones": ["battlefield"]
        });
        assert!(lower_damage_history_target_ext(6, bad.as_object().unwrap()).is_err());
    }
}
