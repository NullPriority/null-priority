//! `grant_saga_creature_cohort` Saga extension specs and strict JSON validation.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_bool, exact_str, exact_str_list, exact_u32, has_exact_keys,
};
use crate::lowering::saga::chapters::MIN_SAGA_EXT_SCHEMA_VERSION;

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub(crate) const OP_GRANT_SAGA_CREATURE_COHORT: &str = "grant_saga_creature_cohort";

const COHORT_V1_FRAGMENT_KEYS: &[&str] = &[
    "duration",
    "fragment",
    "op",
    "player",
    "query",
    "schema_version",
];
const COHORT_COUNTER_KEYWORDS_KEYS: &[&str] = &[
    "counter",
    "duration",
    "keywords",
    "op",
    "player",
    "query",
    "schema_version",
];
const COHORT_FRAGMENT_KEYS: &[&str] = &["kind", "value"];
const COHORT_ACTIVATED_VALUE_KEYS: &[&str] = &[
    "ability_id",
    "cost_text",
    "effect_text",
    "fixed_mana_outputs",
    "mana",
    "mana_ability",
    "schema_version",
    "semantic_key",
    "sorcery_speed",
    "tap_source",
];

// ---------------------------------------------------------------------------
// `grant_saga_creature_cohort` spec
// ---------------------------------------------------------------------------

/// Duration scope for `grant_saga_creature_cohort`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum SagaCreatureCohortDuration {
    UntilEndOfTurn,
    UntilControllerNextTurn,
}

impl SagaCreatureCohortDuration {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "until_end_of_turn" => Ok(Self::UntilEndOfTurn),
            "until_controller_next_turn" => Ok(Self::UntilControllerNextTurn),
            other => Err(LoweringError::native(format!(
                "unsupported grant_saga_creature_cohort duration `{other}`"
            ))),
        }
    }
}

/// Validated payload shape of `grant_saga_creature_cohort`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub(crate) enum SagaCreatureCohortPayload {
    GrantedActivatedMana {
        ability_id: String,
        semantic_key: String,
        tap_source: bool,
        mana_ability: bool,
        sorcery_speed: bool,
        output_count: usize,
    },
    CountersAndKeywords {
        counter_kind: String,
        counter_amount: u32,
        keywords: Vec<String>,
    },
}

/// Validated specification for `grant_saga_creature_cohort`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) struct SagaCreatureCohortSpec {
    pub(crate) op_schema_version: u32,
    pub(crate) player: String,
    pub(crate) duration: SagaCreatureCohortDuration,
    pub(crate) query: Map<String, Value>,
    pub(crate) payload: SagaCreatureCohortPayload,
}

/// Strictly validate a `grant_saga_creature_cohort` instruction node across both
/// corpus variants (granted activated mana ability and counters+keywords).
pub(crate) fn parse_grant_saga_creature_cohort(
    value: &Value,
    schema_version: u16,
) -> LoweringResult<SagaCreatureCohortSpec> {
    if schema_version < MIN_SAGA_EXT_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "grant_saga_creature_cohort requires schema-v6",
        ));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native("grant_saga_creature_cohort instruction must be a JSON object")
    })?;
    let is_fragment = obj.contains_key("fragment");
    let map = if is_fragment {
        has_exact_keys(
            value,
            COHORT_V1_FRAGMENT_KEYS,
            "grant_saga_creature_cohort.fragment",
        )?
    } else {
        has_exact_keys(
            value,
            COHORT_COUNTER_KEYWORDS_KEYS,
            "grant_saga_creature_cohort.counters_keywords",
        )?
    };
    if exact_str(&map["op"], "grant_saga_creature_cohort.op")? != OP_GRANT_SAGA_CREATURE_COHORT {
        return Err(LoweringError::native(
            "expected op \"grant_saga_creature_cohort\"",
        ));
    }
    let op_schema_version = exact_u32(
        &map["schema_version"],
        "grant_saga_creature_cohort.schema_version",
    )?;
    if !matches!(op_schema_version, 1 | 2) {
        return Err(LoweringError::native(format!(
            "grant_saga_creature_cohort requires op schema_version 1 or 2, got {op_schema_version}"
        )));
    }
    let player = exact_str(&map["player"], "grant_saga_creature_cohort.player")?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "grant_saga_creature_cohort requires player \"$controller\", got {player:?}"
        )));
    }
    let duration = SagaCreatureCohortDuration::parse(exact_str(
        &map["duration"],
        "grant_saga_creature_cohort.duration",
    )?)?;
    let query = map["query"]
        .as_object()
        .ok_or_else(|| LoweringError::native("grant_saga_creature_cohort.query must be an object"))?
        .clone();

    let payload = if is_fragment {
        let frag = has_exact_keys(
            &map["fragment"],
            COHORT_FRAGMENT_KEYS,
            "grant_saga_creature_cohort.fragment",
        )?;
        let frag_kind = exact_str(&frag["kind"], "fragment.kind")?;
        if frag_kind != "granted_activated" {
            return Err(LoweringError::native(format!(
                "unsupported cohort fragment kind `{frag_kind}`"
            )));
        }
        let val = has_exact_keys(
            &frag["value"],
            COHORT_ACTIVATED_VALUE_KEYS,
            "grant_saga_creature_cohort.fragment.value",
        )?;
        let val_schema = exact_u32(&val["schema_version"], "fragment.value.schema_version")?;
        if val_schema != 1 {
            return Err(LoweringError::native(format!(
                "cohort fragment value requires schema_version 1, got {val_schema}"
            )));
        }
        let ability_id = exact_str(&val["ability_id"], "fragment.value.ability_id")?.to_string();
        let semantic_key =
            exact_str(&val["semantic_key"], "fragment.value.semantic_key")?.to_string();
        let tap_source = exact_bool(&val["tap_source"], "fragment.value.tap_source")?;
        let mana_ability = exact_bool(&val["mana_ability"], "fragment.value.mana_ability")?;
        let sorcery_speed = exact_bool(&val["sorcery_speed"], "fragment.value.sorcery_speed")?;
        let outputs = val["fixed_mana_outputs"].as_array().ok_or_else(|| {
            LoweringError::native("fragment.value.fixed_mana_outputs must be an array")
        })?;
        if outputs.is_empty() {
            return Err(LoweringError::native(
                "fragment.value.fixed_mana_outputs must be non-empty",
            ));
        }
        SagaCreatureCohortPayload::GrantedActivatedMana {
            ability_id,
            semantic_key,
            tap_source,
            mana_ability,
            sorcery_speed,
            output_count: outputs.len(),
        }
    } else {
        let counter_obj = map["counter"].as_object().ok_or_else(|| {
            LoweringError::native("grant_saga_creature_cohort.counter must be an object")
        })?;
        if counter_obj.len() != 1 {
            return Err(LoweringError::native(
                "grant_saga_creature_cohort.counter must have exactly one entry",
            ));
        }
        let (counter_kind, raw_amount) = counter_obj
            .iter()
            .next()
            .ok_or_else(|| LoweringError::native("grant_saga_creature_cohort.counter is empty"))?;
        let counter_amount = exact_u32(raw_amount, "grant_saga_creature_cohort.counter.amount")?;
        if counter_amount == 0 {
            return Err(LoweringError::native(
                "grant_saga_creature_cohort.counter amount must be positive",
            ));
        }
        let keywords = exact_str_list(&map["keywords"], "grant_saga_creature_cohort.keywords")?
            .into_iter()
            .map(ToString::to_string)
            .collect::<Vec<_>>();
        if keywords.is_empty() {
            return Err(LoweringError::native(
                "grant_saga_creature_cohort.keywords must be non-empty",
            ));
        }
        SagaCreatureCohortPayload::CountersAndKeywords {
            counter_kind: counter_kind.clone(),
            counter_amount,
            keywords,
        }
    };

    Ok(SagaCreatureCohortSpec {
        op_schema_version,
        player: player.to_string(),
        duration,
        query,
        payload,
    })
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn grant_saga_creature_cohort_validates_v1_fragment_and_v2_counters_keywords() {
        let mana_grant = json!({
            "duration": "until_controller_next_turn",
            "fragment": {
                "kind": "granted_activated",
                "value": {
                    "ability_id": "ability:granted:front:n2",
                    "cost_text": "{T}",
                    "effect_text": "Add one mana of any color.",
                    "fixed_mana_outputs": [{"W": 1}, {"U": 1}, {"B": 1}, {"R": 1}, {"G": 1}],
                    "mana": {},
                    "mana_ability": true,
                    "schema_version": 1,
                    "semantic_key": "9fe1f3ef-2c30-4ccc-9a67-5349e98e2502:ability:granted:front:n2",
                    "sorcery_speed": false,
                    "tap_source": true
                }
            },
            "op": "grant_saga_creature_cohort",
            "player": "$controller",
            "query": {"types_all": ["creature"], "zones": ["battlefield"]},
            "schema_version": 1
        });
        let parsed_mana =
            parse_grant_saga_creature_cohort(&mana_grant, 6).expect("valid mana cohort");
        assert_eq!(
            parsed_mana.duration,
            SagaCreatureCohortDuration::UntilControllerNextTurn
        );
        assert!(matches!(
            parsed_mana.payload,
            SagaCreatureCohortPayload::GrantedActivatedMana {
                output_count: 5,
                tap_source: true,
                mana_ability: true,
                sorcery_speed: false,
                ..
            }
        ));

        let counters_kw = json!({
            "counter": {"+1/+1": 1},
            "duration": "until_end_of_turn",
            "keywords": ["Deathtouch"],
            "op": "grant_saga_creature_cohort",
            "player": "$controller",
            "query": {"types_all": ["artifact", "creature"], "zones": ["battlefield"]},
            "schema_version": 2
        });
        let parsed_ck =
            parse_grant_saga_creature_cohort(&counters_kw, 6).expect("valid counters+kw cohort");
        assert_eq!(
            parsed_ck.duration,
            SagaCreatureCohortDuration::UntilEndOfTurn
        );
        assert_eq!(
            parsed_ck.payload,
            SagaCreatureCohortPayload::CountersAndKeywords {
                counter_kind: "+1/+1".to_string(),
                counter_amount: 1,
                keywords: vec!["Deathtouch".to_string()],
            }
        );

        assert!(parse_grant_saga_creature_cohort(&counters_kw, 5).is_err());
    }
}
