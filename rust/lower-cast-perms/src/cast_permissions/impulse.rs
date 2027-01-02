//! Split verbatim from `w8_lib_impulsive.rs`: impulsive-exile & discover specs, validators, and tests.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringError, LoweringResult, exact_nonempty_str, exact_str, exact_u16, exact_u32,
};

const MIN_PROGRAM_SCHEMA_VERSION: u16 = 6;

fn require_program_schema_v6(program_schema_version: u16, op: &str) -> LoweringResult<()> {
    if program_schema_version < MIN_PROGRAM_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "`{op}` requires program schema version >= {MIN_PROGRAM_SCHEMA_VERSION}, got {program_schema_version}"
        )));
    }
    Ok(())
}

fn require_exact_op(map: &Map<String, Value>, expected_op: &str) -> LoweringResult<()> {
    let raw = map
        .get("op")
        .ok_or_else(|| LoweringError::native(format!("`{expected_op}` missing field `op`")))?;
    let op = exact_str(raw, &format!("`{expected_op}`.op"))?;
    if op != expected_op {
        return Err(LoweringError::native(format!(
            "expected op `{expected_op}`, got `{op}`"
        )));
    }
    Ok(())
}

fn has_exact_key_set(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn require_exact_map_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_key_set(map, expected) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} has unexpected keys: got {got:?}, expected {expected:?}"
        )));
    }
    Ok(())
}

fn match_key_set(
    map: &Map<String, Value>,
    variants: &[&[&str]],
    label: &str,
) -> LoweringResult<usize> {
    if let Some(idx) = variants
        .iter()
        .position(|keys| has_exact_key_set(map, keys))
    {
        return Ok(idx);
    }
    let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
    got.sort_unstable();
    Err(LoweringError::native(format!(
        "{label} has unexpected key set: {got:?}"
    )))
}

fn required_field<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| LoweringError::native(format!("{label} missing required field `{key}`")))
}

fn require_obj<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an object")))
}

fn require_positive_u16(value: &Value, label: &str) -> LoweringResult<u16> {
    let n = exact_u16(value, label)?;
    if n == 0 {
        return Err(LoweringError::native(format!("{label} must be >= 1")));
    }
    Ok(n)
}

fn require_exact_u32_in_range(
    value: &Value,
    min: u32,
    max: u32,
    label: &str,
) -> LoweringResult<u32> {
    let n = exact_u32(value, label)?;
    if n < min || n > max {
        return Err(LoweringError::native(format!(
            "{label} must be in {min}..={max}, got {n}"
        )));
    }
    Ok(n)
}

fn require_one_of<'a>(
    value: &'a Value,
    allowed: &[&str],
    label: &str,
) -> LoweringResult<&'a str> {
    let s = exact_str(value, label)?;
    if allowed.contains(&s) {
        Ok(s)
    } else {
        Err(LoweringError::native(format!(
            "{label} has unsupported value `{s}` (expected one of {allowed:?})"
        )))
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DynamicAmountSpec {
    pub kind: String,
    pub schema_version: u16,
    pub payload: Value,
}

pub fn parse_dynamic_amount(value: &Value, label: &str) -> LoweringResult<DynamicAmountSpec> {
    let map = require_obj(value, label)?;
    let kind = exact_str(
        required_field(map, "kind", label)?,
        &format!("{label}.kind"),
    )?;
    let schema_version = require_positive_u16(
        required_field(map, "schema_version", label)?,
        &format!("{label}.schema_version"),
    )?;
    match kind {
        "public_query_effect_amount" => {
            if !has_exact_key_set(
                map,
                &[
                    "binding_id",
                    "coefficient",
                    "kind",
                    "quantity",
                    "schema_version",
                ],
            ) && !has_exact_key_set(map, &["coefficient", "kind", "quantity", "schema_version"])
            {
                return Err(LoweringError::native(format!(
                    "{label} public_query_effect_amount has unexpected keys"
                )));
            }
            if !required_field(map, "quantity", label)?.is_object() {
                return Err(LoweringError::native(format!(
                    "{label}.quantity must be an object"
                )));
            }
        }
        "cast_x_effect_amount" => {
            require_exact_map_keys(map, &["coefficient", "kind", "schema_version"], label)?;
        }
        "scalar_effect_amount" => {
            if !has_exact_key_set(
                map,
                &[
                    "binding_id",
                    "characteristic",
                    "coefficient",
                    "history_fact",
                    "kind",
                    "origin",
                    "schema_version",
                ],
            ) && !has_exact_key_set(
                map,
                &[
                    "binding_id",
                    "characteristic",
                    "coefficient",
                    "counter_name",
                    "history_fact",
                    "kind",
                    "origin",
                    "schema_version",
                ],
            ) {
                return Err(LoweringError::native(format!(
                    "{label} scalar_effect_amount has unexpected keys"
                )));
            }
            let _ = exact_nonempty_str(
                required_field(map, "origin", label)?,
                &format!("{label}.origin"),
            )?;
        }
        "actual_cast_mana_total" => {
            require_exact_map_keys(map, &["kind", "schema_version"], label)?;
        }
        other => {
            return Err(LoweringError::native(format!(
                "{label} has unsupported dynamic amount kind `{other}`"
            )));
        }
    }
    Ok(DynamicAmountSpec {
        kind: kind.to_owned(),
        schema_version,
        payload: value.clone(),
    })
}

pub const OP_EXILE_FIXED_LIBRARY_TOPS_AND_CAST: &str = "exile_fixed_library_tops_and_cast";
pub const OP_DISCOVER: &str = "discover";
pub const OP_EXILE_TOP_LIBRARY_CARD: &str = "exile_top_library_card";

// ---------------------------------------------------------------------------
// 5. exile_fixed_library_tops_and_cast (18 wave7 cards; 29 corpus nodes / 10 keysets)
// ---------------------------------------------------------------------------

const EXILE_TOPS_VARIANTS: &[&[&str]] = &[
    &[
        "count",
        "duration",
        "op",
        "player",
        "schema_version",
        "scope",
    ],
    &[
        "decline",
        "op",
        "player",
        "schema_version",
        "scope",
        "supplier",
    ],
    &["count", "op", "player", "schema_version", "scope"],
    &[
        "count",
        "duration",
        "op",
        "player",
        "schema_version",
        "scope",
        "supplier",
    ],
    &["op", "player", "schema_version", "scope"],
    &[
        "count",
        "op",
        "player",
        "schema_version",
        "scope",
        "supplier",
    ],
    &["op", "player", "schema_version", "scope", "supplier"],
    &["op", "player", "scope", "wand_of_wonder_d20_version"],
    &[
        "op",
        "player",
        "schema_version",
        "scope",
        "source",
        "supplier",
    ],
    &["minimum_total", "op", "player", "schema_version", "scope"],
];

const ALLOWED_EXILE_TOPS_SCOPES: &[&str] = &[
    "controller_chosen_impulse",
    "opponent_chosen_impulse",
    "each_library",
    "announced_instant_sorcery_subset",
    "controller_library",
    "controller_resolving_play",
    "each_library_nonland_resolving_casts",
    "opponent_spell_exile_die_limit",
    "announced_opponent_resolving_free_play",
    "each_library_nonland_opponent_election",
    "targeted_exiled_land_source_return",
    "targeted_exile_land_entry",
    "cast_event_library",
    "opponent_prefix_distinct_lands_one_spell",
    "controller_total_mana_value",
    "top_exile_one_per_type",
    "target_opponent_nonland_end_turn_free_cast",
];

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum ExileTopsCountSpec {
    Fixed(u16),
    X,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileFixedLibraryTopsAndCastSpec {
    pub schema_version: Option<u16>,
    pub player: String,
    pub scope: String,
    pub count: Option<ExileTopsCountSpec>,
    pub duration: Option<String>,
    pub supplier: Option<Option<String>>,
    pub decline: Option<Option<Value>>,
    pub source: Option<String>,
    pub minimum_total: Option<u16>,
    pub wand_of_wonder_d20_version: Option<u32>,
}

pub fn parse_exile_fixed_library_tops_and_cast(
    map: &Map<String, Value>,
    program_schema_version: u16,
) -> LoweringResult<ExileFixedLibraryTopsAndCastSpec> {
    require_program_schema_v6(program_schema_version, OP_EXILE_FIXED_LIBRARY_TOPS_AND_CAST)?;
    require_exact_op(map, OP_EXILE_FIXED_LIBRARY_TOPS_AND_CAST)?;
    let _ = match_key_set(
        map,
        EXILE_TOPS_VARIANTS,
        OP_EXILE_FIXED_LIBRARY_TOPS_AND_CAST,
    )?;

    let schema_version = match map.get("schema_version") {
        Some(v) => Some(require_positive_u16(
            v,
            "exile_fixed_library_tops_and_cast.schema_version",
        )?),
        None => None,
    };
    let player = require_one_of(
        required_field(map, "player", OP_EXILE_FIXED_LIBRARY_TOPS_AND_CAST)?,
        &["$controller"],
        "exile_fixed_library_tops_and_cast.player",
    )?
    .to_owned();
    let scope = require_one_of(
        required_field(map, "scope", OP_EXILE_FIXED_LIBRARY_TOPS_AND_CAST)?,
        ALLOWED_EXILE_TOPS_SCOPES,
        "exile_fixed_library_tops_and_cast.scope",
    )?
    .to_owned();
    let count = match map.get("count") {
        Some(Value::String(s)) if s == "$x" => Some(ExileTopsCountSpec::X),
        Some(other) => Some(ExileTopsCountSpec::Fixed(require_positive_u16(
            other,
            "exile_fixed_library_tops_and_cast.count",
        )?)),
        None => None,
    };
    let duration = match map.get("duration") {
        Some(v) => Some(
            require_one_of(
                v,
                &["until_end_of_turn", "until_end_of_next_turn"],
                "exile_fixed_library_tops_and_cast.duration",
            )?
            .to_owned(),
        ),
        None => None,
    };
    let supplier = match map.get("supplier") {
        Some(Value::Null) => Some(None),
        Some(v) => Some(Some(
            require_one_of(
                v,
                &["$target.0", "$context.player"],
                "exile_fixed_library_tops_and_cast.supplier",
            )?
            .to_owned(),
        )),
        None => None,
    };
    let decline = match map.get("decline") {
        Some(Value::Null) => Some(None),
        Some(v) => {
            let obj = require_obj(v, "exile_fixed_library_tops_and_cast.decline")?;
            require_exact_map_keys(
                obj,
                &["amount", "op", "source"],
                "exile_fixed_library_tops_and_cast.decline",
            )?;
            let _ = exact_nonempty_str(
                required_field(obj, "op", "decline")?,
                "exile_fixed_library_tops_and_cast.decline.op",
            )?;
            Some(Some(v.clone()))
        }
        None => None,
    };
    let source = match map.get("source") {
        Some(v) => Some(
            require_one_of(
                v,
                &["$source.zone_object"],
                "exile_fixed_library_tops_and_cast.source",
            )?
            .to_owned(),
        ),
        None => None,
    };
    let minimum_total = match map.get("minimum_total") {
        Some(v) => Some(require_positive_u16(
            v,
            "exile_fixed_library_tops_and_cast.minimum_total",
        )?),
        None => None,
    };
    let wand_of_wonder_d20_version = match map.get("wand_of_wonder_d20_version") {
        Some(v) => Some(require_exact_u32_in_range(
            v,
            1,
            1,
            "exile_fixed_library_tops_and_cast.wand_of_wonder_d20_version",
        )?),
        None => None,
    };

    Ok(ExileFixedLibraryTopsAndCastSpec {
        schema_version,
        player,
        scope,
        count,
        duration,
        supplier,
        decline,
        source,
        minimum_total,
        wand_of_wonder_d20_version,
    })
}


// ---------------------------------------------------------------------------
// 7. discover (18 wave7 cards; 24 corpus nodes / 1 keyset)
// ---------------------------------------------------------------------------

const DISCOVER_KEYS: &[&str] = &["amount", "op", "player", "schema_version"];

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum DiscoverAmountSpec {
    Fixed(u16),
    Dynamic(DynamicAmountSpec),
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscoverSpec {
    pub schema_version: u16,
    pub player: String,
    pub amount: DiscoverAmountSpec,
}

pub fn is_tapped_treasure_discover(effect: &Value, schema_version: u16) -> bool {
    effect.as_object().is_some_and(|map| parse_discover(map, schema_version).is_ok_and(|spec|
        spec.schema_version == 2 && matches!(spec.amount, DiscoverAmountSpec::Fixed(_))))
}

pub fn parse_discover(
    map: &Map<String, Value>,
    program_schema_version: u16,
) -> LoweringResult<DiscoverSpec> {
    require_program_schema_v6(program_schema_version, OP_DISCOVER)?;
    require_exact_op(map, OP_DISCOVER)?;
    require_exact_map_keys(map, DISCOVER_KEYS, OP_DISCOVER)?;

    let schema_version = require_exact_u32_in_range(
        required_field(map, "schema_version", OP_DISCOVER)?,
        1,
        2,
        "discover.schema_version",
    )? as u16;
    let player = require_one_of(
        required_field(map, "player", OP_DISCOVER)?,
        &["$controller"],
        "discover.player",
    )?
    .to_owned();
    let amount = match required_field(map, "amount", OP_DISCOVER)? {
        Value::Object(_) => DiscoverAmountSpec::Dynamic(parse_dynamic_amount(
            required_field(map, "amount", OP_DISCOVER)?,
            "discover.amount",
        )?),
        other => DiscoverAmountSpec::Fixed(require_positive_u16(other, "discover.amount")?),
    };

    Ok(DiscoverSpec {
        schema_version,
        player,
        amount,
    })
}


// ---------------------------------------------------------------------------
// 8. exile_top_library_card (15 wave7 cards; 20 corpus nodes / 6 keysets)
// ---------------------------------------------------------------------------

const EXILE_TOP_BASE_KEYS: &[&str] = &["op", "player"];
const EXILE_TOP_LINKED_PLAY_KEYS: &[&str] = &["linked_exile_play", "op", "player"];
const EXILE_TOP_PLAY_UNTIL_KEYS: &[&str] = &["op", "play_until_next_exile_by_actor", "player"];
const EXILE_TOP_LINKED_COLOR_KEYS: &[&str] = &["linked_color_cast_exile", "op", "player"];
const EXILE_TOP_SHARED_TURN_KEYS: &[&str] =
    &["binding_id", "op", "schema_version", "shared_turn_exile"];
const EXILE_TOP_LANDFALL_KEYS: &[&str] = &["linked_landfall_play", "op", "player"];

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedExilePlayRef {
    pub schema_version: u16,
    pub binding_id: String,
    pub mode: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedColorCastExileRef {
    pub schema_version: u16,
    pub binding_id: String,
    pub color: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum ExileTopLibraryCardSpec {
    Plain {
        player: String,
    },
    LinkedExilePlay {
        player: String,
        linked_exile_play: LinkedExilePlayRef,
    },
    PlayUntilNextExile {
        player: String,
        play_until_next_exile_by_actor: u32,
    },
    LinkedColorCastExile {
        player: String,
        linked_color_cast_exile: LinkedColorCastExileRef,
    },
    SharedTurnExile {
        schema_version: u16,
        binding_id: String,
        shared_turn_exile: String,
    },
    LinkedLandfallPlay {
        player: String,
        linked_landfall_play: u32,
    },
}

fn parse_exile_top_player(map: &Map<String, Value>) -> LoweringResult<String> {
    Ok(require_one_of(
        required_field(map, "player", OP_EXILE_TOP_LIBRARY_CARD)?,
        &[
            "$context.target",
            "$controller",
            "$target.0",
            "$context.player",
        ],
        "exile_top_library_card.player",
    )?
    .to_owned())
}

pub fn parse_exile_top_library_card(
    map: &Map<String, Value>,
    program_schema_version: u16,
) -> LoweringResult<ExileTopLibraryCardSpec> {
    require_program_schema_v6(program_schema_version, OP_EXILE_TOP_LIBRARY_CARD)?;
    require_exact_op(map, OP_EXILE_TOP_LIBRARY_CARD)?;
    let variant = match_key_set(
        map,
        &[
            EXILE_TOP_BASE_KEYS,
            EXILE_TOP_LINKED_PLAY_KEYS,
            EXILE_TOP_PLAY_UNTIL_KEYS,
            EXILE_TOP_LINKED_COLOR_KEYS,
            EXILE_TOP_SHARED_TURN_KEYS,
            EXILE_TOP_LANDFALL_KEYS,
        ],
        OP_EXILE_TOP_LIBRARY_CARD,
    )?;

    match variant {
        0 => Ok(ExileTopLibraryCardSpec::Plain {
            player: parse_exile_top_player(map)?,
        }),
        1 => {
            let obj = require_obj(
                required_field(map, "linked_exile_play", OP_EXILE_TOP_LIBRARY_CARD)?,
                "exile_top_library_card.linked_exile_play",
            )?;
            require_exact_map_keys(
                obj,
                &["binding_id", "mode", "schema_version"],
                "exile_top_library_card.linked_exile_play",
            )?;
            Ok(ExileTopLibraryCardSpec::LinkedExilePlay {
                player: parse_exile_top_player(map)?,
                linked_exile_play: LinkedExilePlayRef {
                    schema_version: require_exact_u32_in_range(
                        required_field(obj, "schema_version", "linked_exile_play")?,
                        1,
                        1,
                        "linked_exile_play.schema_version",
                    )? as u16,
                    binding_id: exact_nonempty_str(
                        required_field(obj, "binding_id", "linked_exile_play")?,
                        "linked_exile_play.binding_id",
                    )?
                    .to_owned(),
                    mode: exact_nonempty_str(
                        required_field(obj, "mode", "linked_exile_play")?,
                        "linked_exile_play.mode",
                    )?
                    .to_owned(),
                },
            })
        }
        2 => Ok(ExileTopLibraryCardSpec::PlayUntilNextExile {
            player: parse_exile_top_player(map)?,
            play_until_next_exile_by_actor: require_exact_u32_in_range(
                required_field(
                    map,
                    "play_until_next_exile_by_actor",
                    OP_EXILE_TOP_LIBRARY_CARD,
                )?,
                1,
                2,
                "exile_top_library_card.play_until_next_exile_by_actor",
            )?,
        }),
        3 => {
            let obj = require_obj(
                required_field(map, "linked_color_cast_exile", OP_EXILE_TOP_LIBRARY_CARD)?,
                "exile_top_library_card.linked_color_cast_exile",
            )?;
            require_exact_map_keys(
                obj,
                &["binding_id", "color", "schema_version"],
                "exile_top_library_card.linked_color_cast_exile",
            )?;
            Ok(ExileTopLibraryCardSpec::LinkedColorCastExile {
                player: parse_exile_top_player(map)?,
                linked_color_cast_exile: LinkedColorCastExileRef {
                    schema_version: require_exact_u32_in_range(
                        required_field(obj, "schema_version", "linked_color_cast_exile")?,
                        1,
                        1,
                        "linked_color_cast_exile.schema_version",
                    )? as u16,
                    binding_id: exact_nonempty_str(
                        required_field(obj, "binding_id", "linked_color_cast_exile")?,
                        "linked_color_cast_exile.binding_id",
                    )?
                    .to_owned(),
                    color: require_one_of(
                        required_field(obj, "color", "linked_color_cast_exile")?,
                        &["W", "U", "B", "R", "G"],
                        "linked_color_cast_exile.color",
                    )?
                    .to_owned(),
                },
            })
        }
        4 => Ok(ExileTopLibraryCardSpec::SharedTurnExile {
            schema_version: require_exact_u32_in_range(
                required_field(map, "schema_version", OP_EXILE_TOP_LIBRARY_CARD)?,
                1,
                1,
                "exile_top_library_card.schema_version",
            )? as u16,
            binding_id: exact_nonempty_str(
                required_field(map, "binding_id", OP_EXILE_TOP_LIBRARY_CARD)?,
                "exile_top_library_card.binding_id",
            )?
            .to_owned(),
            shared_turn_exile: require_one_of(
                required_field(map, "shared_turn_exile", OP_EXILE_TOP_LIBRARY_CARD)?,
                &["each", "refill"],
                "exile_top_library_card.shared_turn_exile",
            )?
            .to_owned(),
        }),
        _ => Ok(ExileTopLibraryCardSpec::LinkedLandfallPlay {
            player: parse_exile_top_player(map)?,
            linked_landfall_play: require_exact_u32_in_range(
                required_field(map, "linked_landfall_play", OP_EXILE_TOP_LIBRARY_CARD)?,
                1,
                1,
                "exile_top_library_card.linked_landfall_play",
            )?,
        }),
    }
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    #[test]
    fn exile_fixed_library_tops_accepts_target_opponent_nonland_end_turn_free_cast() {
        let bolas = json!({
            "op": "exile_fixed_library_tops_and_cast",
            "schema_version": 1,
            "player": "$controller",
            "scope": "target_opponent_nonland_end_turn_free_cast",
            "supplier": "$target.0"
        });
        let parsed = parse_exile_fixed_library_tops_and_cast(bolas.as_object().unwrap(), 6).unwrap();
        assert_eq!(parsed.scope, "target_opponent_nonland_end_turn_free_cast");
        assert_eq!(parsed.supplier, Some(Some("$target.0".to_owned())));
        assert!(parse_exile_fixed_library_tops_and_cast(bolas.as_object().unwrap(), 5).is_err());
    }

    #[test]
    fn exile_top_library_card_parses_all_corpus_variants_and_rejects_bad_values() {
        let play_until = json!({
            "op": "exile_top_library_card",
            "player": "$controller",
            "play_until_next_exile_by_actor": 2
        });
        assert!(matches!(
            parse_exile_top_library_card(play_until.as_object().unwrap(), 6).unwrap(),
            ExileTopLibraryCardSpec::PlayUntilNextExile {
                play_until_next_exile_by_actor: 2,
                ..
            }
        ));

        let color_cast = json!({
            "op": "exile_top_library_card",
            "player": "$target.0",
            "linked_color_cast_exile": {
                "schema_version": 1,
                "binding_id": "ability-exile:87c4084140d399698d4f5d7d",
                "color": "U"
            }
        });
        assert!(matches!(
            parse_exile_top_library_card(color_cast.as_object().unwrap(), 6).unwrap(),
            ExileTopLibraryCardSpec::LinkedColorCastExile { .. }
        ));

        let mut bad_color = color_cast;
        bad_color["linked_color_cast_exile"]["color"] = json!("C");
        assert!(parse_exile_top_library_card(bad_color.as_object().unwrap(), 6).is_err());

        let shared_each = json!({
            "op": "exile_top_library_card",
            "schema_version": 1,
            "binding_id": "ability-exile:c29dfd0172d807eeb5fb554c",
            "shared_turn_exile": "each"
        });
        assert!(matches!(
            parse_exile_top_library_card(shared_each.as_object().unwrap(), 6).unwrap(),
            ExileTopLibraryCardSpec::SharedTurnExile { ref shared_turn_exile, .. }
                if shared_turn_exile == "each"
        ));

        let landfall = json!({
            "op": "exile_top_library_card",
            "player": "$controller",
            "linked_landfall_play": 1
        });
        assert!(matches!(
            parse_exile_top_library_card(landfall.as_object().unwrap(), 6).unwrap(),
            ExileTopLibraryCardSpec::LinkedLandfallPlay {
                linked_landfall_play: 1,
                ..
            }
        ));

        let bad_shared = json!({
            "op": "exile_top_library_card",
            "schema_version": 1,
            "binding_id": "ability-exile:c29dfd0172d807eeb5fb554c",
            "shared_turn_exile": "invalid"
        });
        assert!(parse_exile_top_library_card(bad_shared.as_object().unwrap(), 6).is_err());
    }
}
