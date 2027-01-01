//! Split verbatim from `w8_lib_impulsive.rs`: impulsive-exile & discover specs, validators, and tests.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{LoweringResult, exact_nonempty_str};
use crate::lowering::instructions::library_hand::selection_lib_impulsive::{
    DynamicAmountSpec, match_key_set, parse_dynamic_amount, require_exact_map_keys,
    require_exact_op, require_exact_u32_in_range, require_obj, require_one_of,
    require_positive_u16, require_program_schema_v6, required_field,
};

pub(crate) const OP_EXILE_FIXED_LIBRARY_TOPS_AND_CAST: &str = "exile_fixed_library_tops_and_cast";
pub(crate) const OP_DISCOVER: &str = "discover";
pub(crate) const OP_EXILE_TOP_LIBRARY_CARD: &str = "exile_top_library_card";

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
pub(crate) enum ExileTopsCountSpec {
    Fixed(u16),
    X,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ExileFixedLibraryTopsAndCastSpec {
    pub(crate) schema_version: Option<u16>,
    pub(crate) player: String,
    pub(crate) scope: String,
    pub(crate) count: Option<ExileTopsCountSpec>,
    pub(crate) duration: Option<String>,
    pub(crate) supplier: Option<Option<String>>,
    pub(crate) decline: Option<Option<Value>>,
    pub(crate) source: Option<String>,
    pub(crate) minimum_total: Option<u16>,
    pub(crate) wand_of_wonder_d20_version: Option<u32>,
}

pub(crate) fn parse_exile_fixed_library_tops_and_cast(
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
pub(crate) enum DiscoverAmountSpec {
    Fixed(u16),
    Dynamic(DynamicAmountSpec),
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DiscoverSpec {
    pub(crate) schema_version: u16,
    pub(crate) player: String,
    pub(crate) amount: DiscoverAmountSpec,
}

pub(crate) fn is_tapped_treasure_discover(effect: &Value, schema_version: u16) -> bool {
    effect.as_object().is_some_and(|map| parse_discover(map, schema_version).is_ok_and(|spec|
        spec.schema_version == 2 && matches!(spec.amount, DiscoverAmountSpec::Fixed(_))))
}

pub(crate) fn parse_discover(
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
pub(crate) struct LinkedExilePlayRef {
    pub(crate) schema_version: u16,
    pub(crate) binding_id: String,
    pub(crate) mode: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct LinkedColorCastExileRef {
    pub(crate) schema_version: u16,
    pub(crate) binding_id: String,
    pub(crate) color: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum ExileTopLibraryCardSpec {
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

pub(crate) fn parse_exile_top_library_card(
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
