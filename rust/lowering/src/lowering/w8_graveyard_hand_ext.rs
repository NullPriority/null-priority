//! W8_HOOKLIST:
//! Additive Wave 8F zero-compile submodule providing strict closed typed specs,
//! validators, and focused unit tests for six graveyard/hand lowering opcodes.
//!
//! Corpus audit (`np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl` [77 shards]):
//! - `return_graveyard_card_to_owner_hand`:
//!     * results.jsonl: 221 cards (`lowered`: 121, `blocked_native`: 85, `blocked_upstream`: 15),
//!       including 28 exact W9 fallback findings on `schema_version=2` (`$context.card` +
//!       `$context.card_zone_change_counter`, e.g. *Demonic Vigor*, *Spine of Ish Sah*, *Squee's Embrace*).
//!     * corpus_enriched_jsonl: 405 nodes / 349 distinct cards across 5 exact key sets.
//! - `recycle_graveyards_into_libraries`:
//!     * results.jsonl: 29 cards (`blocked_native`: 24, `blocked_upstream`: 5; 20 solo opcode).
//!     * corpus_enriched_jsonl: 36 nodes / 34 distinct cards across 10 exact `(player, recycling)` variants.
//! - `choose_own_graveyard_return`:
//!     * results.jsonl: 22 cards (`blocked_native`: 21, `blocked_upstream`: 1; 21 solo opcode).
//!     * corpus_enriched_jsonl: 33 nodes / 29 distinct cards across 3 exact outer key sets.
//! - `cast_targeted_graveyard_spell`:
//!     * results.jsonl: 19 cards (`blocked_native`: 19; 17 solo opcode).
//!     * corpus_enriched_jsonl: 19 nodes / 19 distinct cards across 9 exact key sets.
//! - `return_random_graveyard_cards`:
//!     * results.jsonl: 10 cards (`blocked_native`: 10; 7 solo opcode).
//!     * corpus_enriched_jsonl: 11 nodes / 11 distinct cards (`actor`, `count`, `op`, `selection`).
//! - `grant_owned_graveyard_turn_play`:
//!     * results.jsonl: 4 cards (`blocked_native`: 4; 4 solo opcode).
//!     * corpus_enriched_jsonl: 5 nodes / 5 distinct cards (`schema_version` in 1..=4).
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_graveyard_hand_ext;
//!    ```
//!
//! 2. Hook sites in `rust/rules-runtime/src/game/lowering/instructions.rs` (`OPCODE_TABLE`):
//!    - `"return_graveyard_card_to_owner_hand"` (existing fallback at line ~1946 -> `w9_gy_exact_ops::lower_return_graveyard_card_to_owner_hand`):
//!      Validate via `w8_graveyard_hand_ext::parse_return_graveyard_card_to_owner_hand(map)`.
//!    - `"recycle_graveyards_into_libraries"` (currently unhooked; W9 fail-closed stub in `w9_gy_exact_ops.rs:693`):
//!      Validate via `w8_graveyard_hand_ext::parse_recycle_graveyards_into_libraries(map)`.
//!    - `"choose_own_graveyard_return"` (currently unhooked; W9 fail-closed stub in `w9_gy_exact_ops.rs:599`):
//!      Validate via `w8_graveyard_hand_ext::parse_choose_own_graveyard_return(map)`.
//!    - `"cast_targeted_graveyard_spell"` (currently unhooked):
//!      Validate via `w8_graveyard_hand_ext::parse_cast_targeted_graveyard_spell(map)`.
//!    - `"return_random_graveyard_cards"` (currently unhooked; W9 fail-closed stub in `w9_gy_exact_ops.rs:770`):
//!      Validate via `w8_graveyard_hand_ext::parse_return_random_graveyard_cards(map)`.
//!    - `"grant_owned_graveyard_turn_play"` (currently unhooked):
//!      Validate via `w8_graveyard_hand_ext::parse_grant_owned_graveyard_turn_play(map)`.
//!
//! 3. Runtime unlocks required outside this standalone submodule:
//!    - `return_graveyard_card_to_owner_hand`: LKI-checked `$context.card` + `$context.card_zone_change_counter`
//!      return variant, `$target_group.*` binding resolution, and conditional subtype draw / power life-gain followups.
//!    - `recycle_graveyards_into_libraries`: library-destination shuffle/bottoming variant covering
//!      `include_hand`, `include_source`, `random_bottom`, `arrival_owner`, `nonland_and_gain_life`,
//!      and `return_owned_commanders`.
//!    - `choose_own_graveyard_return`: untargeted graveyard choice return (with MV/total-MV budgets,
//!      excluded subtype/object IDs, alternate subtype, committed sacrifice count), opponent-chosen
//!      hand return, and defender-scoped graveyard selection.
//!    - `cast_targeted_graveyard_spell`: targeted graveyard cast-with-replacement-exile `Operation`
//!      covering owner relation, optional scope/MV/subtype/version/per-opponent modifiers.
//!    - `return_random_graveyard_cards`: RNG-seeded random graveyard selection returning fixed or
//!      `cast_x_effect_amount` cards matching a subject/subtype filter.
//!    - `grant_owned_graveyard_turn_play`: turn-duration permission to play/cast owned graveyard cards.
//!
//! Zero card-name dispatch, zero silent fallbacks, zero modifications to existing files.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::CardType;

use super::context::{
    LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_nonempty_str, exact_str,
    exact_str_list, exact_u16, exact_u32, exact_u64,
};

// ---------------------------------------------------------------------------
// Opcode constants
// ---------------------------------------------------------------------------

pub const OP_RETURN_GY_TO_HAND: &str = "return_graveyard_card_to_owner_hand";
pub const OP_RECYCLE_GY_TO_LIB: &str = "recycle_graveyards_into_libraries";
pub const OP_CHOOSE_OWN_GY_RETURN: &str = "choose_own_graveyard_return";
pub const OP_CAST_TARGETED_GY_SPELL: &str = "cast_targeted_graveyard_spell";
pub const OP_RETURN_RANDOM_GY_CARDS: &str = "return_random_graveyard_cards";
pub const OP_GRANT_OWNED_GY_TURN_PLAY: &str = "grant_owned_graveyard_turn_play";

// ---------------------------------------------------------------------------
// Local strict map key helper (exact-match, sorted error reporting)
// ---------------------------------------------------------------------------

fn require_exact_map_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    let exact = map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key));
    if !exact {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} has unexpected keys: got {got:?}, expected {expected:?}"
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

fn require_true(value: &Value, label: &str) -> LoweringResult<()> {
    if !exact_bool(value, label)? {
        return Err(LoweringError::native(format!("{label} must be `true`")));
    }
    Ok(())
}

fn require_version_u16(value: &Value, expected: u16, label: &str) -> LoweringResult<u16> {
    let got = exact_u16(value, label)?;
    if got != expected {
        return Err(LoweringError::native(format!(
            "{label} must be {expected}, got {got}"
        )));
    }
    Ok(got)
}

fn require_positive_u32(value: &Value, label: &str) -> LoweringResult<u32> {
    let got = exact_u32(value, label)?;
    if got == 0 {
        return Err(LoweringError::native(format!("{label} must be positive")));
    }
    Ok(got)
}

fn require_object<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

fn parse_card_type_list(value: &Value, label: &str) -> LoweringResult<Vec<CardType>> {
    let raw = exact_str_list(value, label)?;
    let mut out = Vec::with_capacity(raw.len());
    for (idx, item) in raw.iter().enumerate() {
        let ct = card_type_from_name(item).ok_or_else(|| {
            LoweringError::native(format!("{label}[{idx}] has unsupported card type {item:?}"))
        })?;
        if !out.contains(&ct) {
            out.push(ct);
        }
    }
    Ok(out)
}

fn parse_target_group_ref(raw: &str) -> Option<(String, u8)> {
    let rest = raw.strip_prefix("$target_group.")?;
    let (group, slot_str) = rest.rsplit_once('.')?;
    if group.is_empty() {
        return None;
    }
    let slot = slot_str.parse::<u8>().ok()?;
    Some((group.to_string(), slot))
}

// ===========================================================================
// 1. return_graveyard_card_to_owner_hand
// ===========================================================================

const RET_PLAIN_KEYS: &[&str] = &["card", "op"];
const RET_LKI_KEYS: &[&str] = &[
    "card",
    "expected_zone_change_counter",
    "op",
    "schema_version",
];
const RET_V3_KEYS: &[&str] = &["card", "op", "schema_version"];
const RET_SUBTYPE_DRAW_KEYS: &[&str] = &["card", "graveyard_return_subtype_draw", "op"];
const RET_POWER_LIFE_KEYS: &[&str] = &["card", "op", "subtype_gy_return_power_life"];
const RET_FOLLOWUP_KEYS: &[&str] = &["schema_version", "subtype"];

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum ReturnGraveyardCardRef {
    Target0,
    TargetGroup {
        group: String,
        slot: u8,
    },
    ContextCardLki {
        expected_zone_change_counter: String,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum ReturnGraveyardFollowup {
    None,
    SubtypeDraw {
        schema_version: u32,
        subtype: String,
    },
    SubtypePowerLife {
        schema_version: u32,
        subtype: String,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct ReturnGraveyardCardToOwnerHandSpec {
    pub card: ReturnGraveyardCardRef,
    pub schema_version: Option<u16>,
    pub followup: ReturnGraveyardFollowup,
}

fn parse_return_followup(
    value: &Value,
    label: &str,
    is_power_life: bool,
) -> LoweringResult<ReturnGraveyardFollowup> {
    let obj = require_object(value, label)?;
    require_exact_map_keys(obj, RET_FOLLOWUP_KEYS, label)?;
    let schema_version =
        require_positive_u32(&obj["schema_version"], &format!("{label}.schema_version"))?;
    let subtype = exact_nonempty_str(&obj["subtype"], &format!("{label}.subtype"))?.to_string();
    if is_power_life {
        Ok(ReturnGraveyardFollowup::SubtypePowerLife {
            schema_version,
            subtype,
        })
    } else {
        Ok(ReturnGraveyardFollowup::SubtypeDraw {
            schema_version,
            subtype,
        })
    }
}

pub fn parse_return_graveyard_card_to_owner_hand(
    map: &Map<String, Value>,
) -> LoweringResult<ReturnGraveyardCardToOwnerHandSpec> {
    require_exact_op(map, OP_RETURN_GY_TO_HAND)?;

    if map.contains_key("expected_zone_change_counter") {
        require_exact_map_keys(map, RET_LKI_KEYS, OP_RETURN_GY_TO_HAND)?;
        let card = exact_str(&map["card"], "`return_graveyard_card_to_owner_hand`.card")?;
        if card != "$context.card" {
            return Err(LoweringError::native(format!(
                "`{OP_RETURN_GY_TO_HAND}` LKI shape requires card=\"$context.card\", got {card:?}"
            )));
        }
        let zcc = exact_str(
            &map["expected_zone_change_counter"],
            "`return_graveyard_card_to_owner_hand`.expected_zone_change_counter",
        )?;
        if zcc != "$context.card_zone_change_counter" {
            return Err(LoweringError::native(format!(
                "`{OP_RETURN_GY_TO_HAND}` LKI shape requires expected_zone_change_counter=\"$context.card_zone_change_counter\", got {zcc:?}"
            )));
        }
        let sv = require_version_u16(
            &map["schema_version"],
            2,
            "`return_graveyard_card_to_owner_hand`.schema_version",
        )?;
        return Ok(ReturnGraveyardCardToOwnerHandSpec {
            card: ReturnGraveyardCardRef::ContextCardLki {
                expected_zone_change_counter: zcc.to_string(),
            },
            schema_version: Some(sv),
            followup: ReturnGraveyardFollowup::None,
        });
    }

    if map.contains_key("graveyard_return_subtype_draw") {
        require_exact_map_keys(map, RET_SUBTYPE_DRAW_KEYS, OP_RETURN_GY_TO_HAND)?;
        let card = exact_str(&map["card"], "`return_graveyard_card_to_owner_hand`.card")?;
        if card != "$target.0" {
            return Err(LoweringError::native(format!(
                "`{OP_RETURN_GY_TO_HAND}` subtype_draw shape requires card=\"$target.0\", got {card:?}"
            )));
        }
        let followup = parse_return_followup(
            &map["graveyard_return_subtype_draw"],
            "`return_graveyard_card_to_owner_hand`.graveyard_return_subtype_draw",
            false,
        )?;
        return Ok(ReturnGraveyardCardToOwnerHandSpec {
            card: ReturnGraveyardCardRef::Target0,
            schema_version: None,
            followup,
        });
    }

    if map.contains_key("subtype_gy_return_power_life") {
        require_exact_map_keys(map, RET_POWER_LIFE_KEYS, OP_RETURN_GY_TO_HAND)?;
        let card = exact_str(&map["card"], "`return_graveyard_card_to_owner_hand`.card")?;
        if card != "$target.0" {
            return Err(LoweringError::native(format!(
                "`{OP_RETURN_GY_TO_HAND}` power_life shape requires card=\"$target.0\", got {card:?}"
            )));
        }
        let followup = parse_return_followup(
            &map["subtype_gy_return_power_life"],
            "`return_graveyard_card_to_owner_hand`.subtype_gy_return_power_life",
            true,
        )?;
        return Ok(ReturnGraveyardCardToOwnerHandSpec {
            card: ReturnGraveyardCardRef::Target0,
            schema_version: None,
            followup,
        });
    }

    if map.contains_key("schema_version") {
        require_exact_map_keys(map, RET_V3_KEYS, OP_RETURN_GY_TO_HAND)?;
        let card = exact_str(&map["card"], "`return_graveyard_card_to_owner_hand`.card")?;
        if card != "$target.0" {
            return Err(LoweringError::native(format!(
                "`{OP_RETURN_GY_TO_HAND}` schema_version=3 shape requires card=\"$target.0\", got {card:?}"
            )));
        }
        let sv = require_version_u16(
            &map["schema_version"],
            3,
            "`return_graveyard_card_to_owner_hand`.schema_version",
        )?;
        return Ok(ReturnGraveyardCardToOwnerHandSpec {
            card: ReturnGraveyardCardRef::Target0,
            schema_version: Some(sv),
            followup: ReturnGraveyardFollowup::None,
        });
    }

    require_exact_map_keys(map, RET_PLAIN_KEYS, OP_RETURN_GY_TO_HAND)?;
    let card = exact_str(&map["card"], "`return_graveyard_card_to_owner_hand`.card")?;
    let card_ref = if card == "$target.0" {
        ReturnGraveyardCardRef::Target0
    } else if let Some((group, slot)) = parse_target_group_ref(card) {
        ReturnGraveyardCardRef::TargetGroup { group, slot }
    } else {
        return Err(LoweringError::native(format!(
            "`{OP_RETURN_GY_TO_HAND}` has unsupported card reference {card:?}"
        )));
    };

    Ok(ReturnGraveyardCardToOwnerHandSpec {
        card: card_ref,
        schema_version: None,
        followup: ReturnGraveyardFollowup::None,
    })
}

// ===========================================================================
// 2. recycle_graveyards_into_libraries
// ===========================================================================

const RECYCLE_OUTER_KEYS: &[&str] = &["op", "player", "recycling"];
const RECYCLE_PLAIN_KEYS: &[&str] = &["schema_version", "scope"];
const RECYCLE_INCLUDE_HAND_KEYS: &[&str] = &["include_hand", "schema_version", "scope"];
const RECYCLE_INCLUDE_SOURCE_KEYS: &[&str] = &["include_source", "schema_version", "scope"];
const RECYCLE_RANDOM_BOTTOM_KEYS: &[&str] = &["random_bottom", "schema_version", "scope"];
const RECYCLE_NONLAND_LIFE_KEYS: &[&str] = &["nonland_and_gain_life", "schema_version", "scope"];
const RECYCLE_COMMANDERS_KEYS: &[&str] = &["return_owned_commanders", "schema_version", "scope"];

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum RecyclePlayerRef {
    Controller,
    Target0,
    All,
    ContextOwner,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum RecycleScope {
    Controller,
    TargetPlayer,
    AllPlayers,
    ArrivalOwner,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum RecycleMode {
    Plain,
    IncludeHand,
    IncludeSource,
    RandomBottom,
    ArrivalOwner,
    NonlandAndGainLife,
    ReturnOwnedCommanders,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct RecycleGraveyardsSpec {
    pub player: RecyclePlayerRef,
    pub scope: RecycleScope,
    pub schema_version: u16,
    pub mode: RecycleMode,
}

fn parse_recycle_player(raw: &str) -> LoweringResult<RecyclePlayerRef> {
    match raw {
        "$controller" => Ok(RecyclePlayerRef::Controller),
        "$target.0" => Ok(RecyclePlayerRef::Target0),
        "all" => Ok(RecyclePlayerRef::All),
        "$context.owner" => Ok(RecyclePlayerRef::ContextOwner),
        other => Err(LoweringError::native(format!(
            "`{OP_RECYCLE_GY_TO_LIB}` has unsupported player {other:?}"
        ))),
    }
}

fn parse_recycle_scope(raw: &str) -> LoweringResult<RecycleScope> {
    match raw {
        "controller" => Ok(RecycleScope::Controller),
        "target_player" => Ok(RecycleScope::TargetPlayer),
        "all_players" => Ok(RecycleScope::AllPlayers),
        "arrival_owner" => Ok(RecycleScope::ArrivalOwner),
        other => Err(LoweringError::native(format!(
            "`{OP_RECYCLE_GY_TO_LIB}` has unsupported scope {other:?}"
        ))),
    }
}

pub fn parse_recycle_graveyards_into_libraries(
    map: &Map<String, Value>,
) -> LoweringResult<RecycleGraveyardsSpec> {
    require_exact_op(map, OP_RECYCLE_GY_TO_LIB)?;
    require_exact_map_keys(map, RECYCLE_OUTER_KEYS, OP_RECYCLE_GY_TO_LIB)?;

    let player = parse_recycle_player(exact_str(
        &map["player"],
        "`recycle_graveyards_into_libraries`.player",
    )?)?;
    let rec_label = "`recycle_graveyards_into_libraries`.recycling";
    let rec = require_object(&map["recycling"], rec_label)?;
    let sv = exact_u16(
        rec.get("schema_version")
            .ok_or_else(|| LoweringError::native(format!("{rec_label} missing schema_version")))?,
        &format!("{rec_label}.schema_version"),
    )?;
    let scope = parse_recycle_scope(exact_str(
        rec.get("scope")
            .ok_or_else(|| LoweringError::native(format!("{rec_label} missing scope")))?,
        &format!("{rec_label}.scope"),
    )?)?;

    let mode = match sv {
        1 => {
            require_exact_map_keys(rec, RECYCLE_PLAIN_KEYS, rec_label)?;
            let ok = matches!(
                (player, scope),
                (RecyclePlayerRef::Controller, RecycleScope::Controller)
                    | (RecyclePlayerRef::Target0, RecycleScope::TargetPlayer)
                    | (RecyclePlayerRef::All, RecycleScope::AllPlayers)
            );
            if !ok {
                return Err(LoweringError::native(format!(
                    "`{OP_RECYCLE_GY_TO_LIB}` v1 player/scope mismatch: {player:?}/{scope:?}"
                )));
            }
            RecycleMode::Plain
        }
        2 => {
            require_exact_map_keys(rec, RECYCLE_INCLUDE_HAND_KEYS, rec_label)?;
            require_true(&rec["include_hand"], &format!("{rec_label}.include_hand"))?;
            let ok = matches!(
                (player, scope),
                (RecyclePlayerRef::Controller, RecycleScope::Controller)
                    | (RecyclePlayerRef::All, RecycleScope::AllPlayers)
            );
            if !ok {
                return Err(LoweringError::native(format!(
                    "`{OP_RECYCLE_GY_TO_LIB}` v2 include_hand player/scope mismatch: {player:?}/{scope:?}"
                )));
            }
            RecycleMode::IncludeHand
        }
        3 => {
            require_exact_map_keys(rec, RECYCLE_INCLUDE_SOURCE_KEYS, rec_label)?;
            require_true(
                &rec["include_source"],
                &format!("{rec_label}.include_source"),
            )?;
            if (player, scope) != (RecyclePlayerRef::Controller, RecycleScope::Controller) {
                return Err(LoweringError::native(format!(
                    "`{OP_RECYCLE_GY_TO_LIB}` v3 include_source requires controller/controller"
                )));
            }
            RecycleMode::IncludeSource
        }
        4 => {
            require_exact_map_keys(rec, RECYCLE_RANDOM_BOTTOM_KEYS, rec_label)?;
            require_true(&rec["random_bottom"], &format!("{rec_label}.random_bottom"))?;
            if (player, scope) != (RecyclePlayerRef::Target0, RecycleScope::TargetPlayer) {
                return Err(LoweringError::native(format!(
                    "`{OP_RECYCLE_GY_TO_LIB}` v4 random_bottom requires $target.0/target_player"
                )));
            }
            RecycleMode::RandomBottom
        }
        5 => {
            require_exact_map_keys(rec, RECYCLE_PLAIN_KEYS, rec_label)?;
            if (player, scope) != (RecyclePlayerRef::ContextOwner, RecycleScope::ArrivalOwner) {
                return Err(LoweringError::native(format!(
                    "`{OP_RECYCLE_GY_TO_LIB}` v5 requires $context.owner/arrival_owner"
                )));
            }
            RecycleMode::ArrivalOwner
        }
        6 => {
            require_exact_map_keys(rec, RECYCLE_NONLAND_LIFE_KEYS, rec_label)?;
            require_true(
                &rec["nonland_and_gain_life"],
                &format!("{rec_label}.nonland_and_gain_life"),
            )?;
            if (player, scope) != (RecyclePlayerRef::Controller, RecycleScope::Controller) {
                return Err(LoweringError::native(format!(
                    "`{OP_RECYCLE_GY_TO_LIB}` v6 nonland_and_gain_life requires controller/controller"
                )));
            }
            RecycleMode::NonlandAndGainLife
        }
        7 => {
            require_exact_map_keys(rec, RECYCLE_COMMANDERS_KEYS, rec_label)?;
            require_true(
                &rec["return_owned_commanders"],
                &format!("{rec_label}.return_owned_commanders"),
            )?;
            if (player, scope) != (RecyclePlayerRef::Controller, RecycleScope::Controller) {
                return Err(LoweringError::native(format!(
                    "`{OP_RECYCLE_GY_TO_LIB}` v7 return_owned_commanders requires controller/controller"
                )));
            }
            RecycleMode::ReturnOwnedCommanders
        }
        other => {
            return Err(LoweringError::native(format!(
                "`{OP_RECYCLE_GY_TO_LIB}` has unsupported recycling.schema_version={other}"
            )));
        }
    };

    Ok(RecycleGraveyardsSpec {
        player,
        scope,
        schema_version: sv,
        mode,
    })
}

// ===========================================================================
// 3. choose_own_graveyard_return
// ===========================================================================

const CHOOSE_GY_STD_KEYS: &[&str] = &["op", "player", "selection"];
const CHOOSE_GY_OPPONENT_KEYS: &[&str] = &["op", "opponent_hand_return", "player"];
const CHOOSE_GY_DEFENDER_KEYS: &[&str] = &[
    "defender",
    "defender_chosen",
    "graveyard_owner",
    "op",
    "player",
    "selection",
];

const CHOOSE_SEL_BASE_KEYS: &[&str] = &["schema_version", "types_any"];
const CHOOSE_SEL_EXCLUDED_SUBTYPE_KEYS: &[&str] =
    &["excluded_creature_subtype", "schema_version", "types_any"];
const CHOOSE_SEL_MV_MAX_KEYS: &[&str] = &["mana_value_max", "schema_version", "types_any"];
const CHOOSE_SEL_TOTAL_MV_MAX_KEYS: &[&str] =
    &["schema_version", "total_mana_value_max", "types_any"];
const CHOOSE_SEL_EXCLUDED_IDS_KEYS: &[&str] =
    &["excluded_object_ids", "schema_version", "types_any"];
const CHOOSE_SEL_ALT_SUBTYPE_KEYS: &[&str] = &["alternate_subtype", "schema_version", "types_any"];
const CHOOSE_SEL_COMMITTED_KEYS: &[&str] = &["committed_count", "schema_version", "types_any"];
const COMMITTED_COUNT_KEYS: &[&str] = &["kind", "schema_version"];

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum ChooseGraveyardModifier {
    None,
    ExcludedCreatureSubtype(String),
    ManaValueMax(u32),
    TotalManaValueMax(u32),
    ExcludedObjectIds(Vec<String>),
    AlternateSubtype(String),
    CommittedSacrificeCount,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct ChooseGraveyardSelection {
    pub schema_version: u16,
    pub types_any: Vec<CardType>,
    pub modifier: ChooseGraveyardModifier,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum OpponentHandReturnKind {
    TargetCreatureCard,
    Opponent,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum ChooseOwnGraveyardReturnSpec {
    OwnSelection(ChooseGraveyardSelection),
    OpponentHandReturn {
        player: String,
        kind: OpponentHandReturnKind,
    },
    DefenderScopedSelection {
        defender: String,
        defender_chosen: bool,
        graveyard_owner: String,
        selection: ChooseGraveyardSelection,
    },
}

fn parse_choose_gy_selection(
    value: &Value,
    label: &str,
) -> LoweringResult<ChooseGraveyardSelection> {
    let sel = require_object(value, label)?;
    let sv = exact_u16(
        sel.get("schema_version")
            .ok_or_else(|| LoweringError::native(format!("{label} missing schema_version")))?,
        &format!("{label}.schema_version"),
    )?;
    if !(1..=13).contains(&sv) {
        return Err(LoweringError::native(format!(
            "{label}.schema_version={sv} is outside observed range 1..=13"
        )));
    }
    let types_any = parse_card_type_list(
        sel.get("types_any")
            .ok_or_else(|| LoweringError::native(format!("{label} missing types_any")))?,
        &format!("{label}.types_any"),
    )?;

    let modifier = if sel.contains_key("excluded_creature_subtype") {
        require_exact_map_keys(sel, CHOOSE_SEL_EXCLUDED_SUBTYPE_KEYS, label)?;
        if sv != 3 {
            return Err(LoweringError::native(format!(
                "{label}.excluded_creature_subtype requires schema_version=3, got {sv}"
            )));
        }
        ChooseGraveyardModifier::ExcludedCreatureSubtype(
            exact_nonempty_str(
                &sel["excluded_creature_subtype"],
                &format!("{label}.excluded_creature_subtype"),
            )?
            .to_string(),
        )
    } else if sel.contains_key("mana_value_max") {
        require_exact_map_keys(sel, CHOOSE_SEL_MV_MAX_KEYS, label)?;
        if sv != 4 {
            return Err(LoweringError::native(format!(
                "{label}.mana_value_max requires schema_version=4, got {sv}"
            )));
        }
        ChooseGraveyardModifier::ManaValueMax(exact_u32(
            &sel["mana_value_max"],
            &format!("{label}.mana_value_max"),
        )?)
    } else if sel.contains_key("total_mana_value_max") {
        require_exact_map_keys(sel, CHOOSE_SEL_TOTAL_MV_MAX_KEYS, label)?;
        if !matches!(sv, 8 | 13) {
            return Err(LoweringError::native(format!(
                "{label}.total_mana_value_max requires schema_version 8 or 13, got {sv}"
            )));
        }
        ChooseGraveyardModifier::TotalManaValueMax(exact_u32(
            &sel["total_mana_value_max"],
            &format!("{label}.total_mana_value_max"),
        )?)
    } else if sel.contains_key("excluded_object_ids") {
        require_exact_map_keys(sel, CHOOSE_SEL_EXCLUDED_IDS_KEYS, label)?;
        if !matches!(sv, 9 | 10) {
            return Err(LoweringError::native(format!(
                "{label}.excluded_object_ids requires schema_version 9 or 10, got {sv}"
            )));
        }
        let ids = exact_str_list(
            &sel["excluded_object_ids"],
            &format!("{label}.excluded_object_ids"),
        )?
        .into_iter()
        .map(str::to_string)
        .collect();
        ChooseGraveyardModifier::ExcludedObjectIds(ids)
    } else if sel.contains_key("alternate_subtype") {
        require_exact_map_keys(sel, CHOOSE_SEL_ALT_SUBTYPE_KEYS, label)?;
        if sv != 12 {
            return Err(LoweringError::native(format!(
                "{label}.alternate_subtype requires schema_version=12, got {sv}"
            )));
        }
        ChooseGraveyardModifier::AlternateSubtype(
            exact_nonempty_str(
                &sel["alternate_subtype"],
                &format!("{label}.alternate_subtype"),
            )?
            .to_string(),
        )
    } else if sel.contains_key("committed_count") {
        require_exact_map_keys(sel, CHOOSE_SEL_COMMITTED_KEYS, label)?;
        if sv != 7 {
            return Err(LoweringError::native(format!(
                "{label}.committed_count requires schema_version=7, got {sv}"
            )));
        }
        let cc_label = format!("{label}.committed_count");
        let cc = require_object(&sel["committed_count"], &cc_label)?;
        require_exact_map_keys(cc, COMMITTED_COUNT_KEYS, &cc_label)?;
        if exact_str(&cc["kind"], &format!("{cc_label}.kind"))? != "committed_sacrifice_count" {
            return Err(LoweringError::native(format!(
                "{cc_label}.kind must be \"committed_sacrifice_count\""
            )));
        }
        require_version_u16(
            &cc["schema_version"],
            1,
            &format!("{cc_label}.schema_version"),
        )?;
        ChooseGraveyardModifier::CommittedSacrificeCount
    } else {
        require_exact_map_keys(sel, CHOOSE_SEL_BASE_KEYS, label)?;
        ChooseGraveyardModifier::None
    };

    Ok(ChooseGraveyardSelection {
        schema_version: sv,
        types_any,
        modifier,
    })
}

pub fn parse_choose_own_graveyard_return(
    map: &Map<String, Value>,
) -> LoweringResult<ChooseOwnGraveyardReturnSpec> {
    require_exact_op(map, OP_CHOOSE_OWN_GY_RETURN)?;

    if map.contains_key("opponent_hand_return") {
        require_exact_map_keys(map, CHOOSE_GY_OPPONENT_KEYS, OP_CHOOSE_OWN_GY_RETURN)?;
        let player = exact_str(&map["player"], "`choose_own_graveyard_return`.player")?;
        let raw_kind = exact_str(
            &map["opponent_hand_return"],
            "`choose_own_graveyard_return`.opponent_hand_return",
        )?;
        let kind = match (raw_kind, player) {
            ("target_creature_card", "$target.0") => OpponentHandReturnKind::TargetCreatureCard,
            ("opponent", "$controller") => OpponentHandReturnKind::Opponent,
            _ => {
                return Err(LoweringError::native(format!(
                    "`{OP_CHOOSE_OWN_GY_RETURN}` invalid opponent_hand_return={raw_kind:?} for player={player:?}"
                )));
            }
        };
        return Ok(ChooseOwnGraveyardReturnSpec::OpponentHandReturn {
            player: player.to_string(),
            kind,
        });
    }

    if map.contains_key("defender") || map.contains_key("graveyard_owner") {
        require_exact_map_keys(map, CHOOSE_GY_DEFENDER_KEYS, OP_CHOOSE_OWN_GY_RETURN)?;
        let player = exact_str(&map["player"], "`choose_own_graveyard_return`.player")?;
        let defender = exact_str(&map["defender"], "`choose_own_graveyard_return`.defender")?;
        let gy_owner = exact_str(
            &map["graveyard_owner"],
            "`choose_own_graveyard_return`.graveyard_owner",
        )?;
        let defender_chosen = exact_bool(
            &map["defender_chosen"],
            "`choose_own_graveyard_return`.defender_chosen",
        )?;
        if player != "$controller"
            || gy_owner != "$controller"
            || defender != "$context.defending_player"
        {
            return Err(LoweringError::native(format!(
                "`{OP_CHOOSE_OWN_GY_RETURN}` defender shape requires player/graveyard_owner=\"$controller\" and defender=\"$context.defending_player\""
            )));
        }
        let selection = parse_choose_gy_selection(
            &map["selection"],
            "`choose_own_graveyard_return`.selection",
        )?;
        return Ok(ChooseOwnGraveyardReturnSpec::DefenderScopedSelection {
            defender: defender.to_string(),
            defender_chosen,
            graveyard_owner: gy_owner.to_string(),
            selection,
        });
    }

    require_exact_map_keys(map, CHOOSE_GY_STD_KEYS, OP_CHOOSE_OWN_GY_RETURN)?;
    let player = exact_str(&map["player"], "`choose_own_graveyard_return`.player")?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "`{OP_CHOOSE_OWN_GY_RETURN}` requires player=\"$controller\", got {player:?}"
        )));
    }
    let selection =
        parse_choose_gy_selection(&map["selection"], "`choose_own_graveyard_return`.selection")?;
    Ok(ChooseOwnGraveyardReturnSpec::OwnSelection(selection))
}

// ===========================================================================
// 4. cast_targeted_graveyard_spell
// ===========================================================================

const CAST_GY_ALLOWED_MODIFIERS: &[&str] = &[
    "owned_trigger_cast_scope",
    "mana_value_maximum",
    "paid_attack_graveyard_cast_version",
    "any_type_paid_cast_version",
    "owned_entry_instant_cast_version",
    "own_graveyard_play_subtype",
    "first_paid_cast_version",
    "per_opponent_cast",
];

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum CastOwnerRelation {
    You,
    Opponent,
    Any,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum OwnedTriggerCastScope {
    InstantSorcery,
    InstantSorceryMv3,
    InstantSorceryMv4,
    ArtifactInstantSorceryMv4,
    ArtifactInstantSorceryExileNonpermanent,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum CastTargetedGraveyardModifier {
    None,
    OwnedTriggerScope(OwnedTriggerCastScope),
    ManaValueMaximum(u32),
    PaidAttackVersion1,
    AnyTypePaidCastVersion1,
    OwnedEntryInstantVersion1,
    OwnGraveyardPlaySubtype(String),
    FirstPaidCastVersion1,
    PerOpponentCast,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct CastTargetedGraveyardSpellSpec {
    pub has_target_card: bool,
    pub exile_on_graveyard: bool,
    pub owner_relation: CastOwnerRelation,
    pub modifier: CastTargetedGraveyardModifier,
}

pub fn parse_cast_targeted_graveyard_spell(
    map: &Map<String, Value>,
) -> LoweringResult<CastTargetedGraveyardSpellSpec> {
    require_exact_op(map, OP_CAST_TARGETED_GY_SPELL)?;

    for key in map.keys() {
        let k = key.as_str();
        let allowed = matches!(
            k,
            "op" | "player" | "owner_relation" | "exile_on_graveyard" | "card"
        ) || CAST_GY_ALLOWED_MODIFIERS.contains(&k);
        if !allowed {
            return Err(LoweringError::native(format!(
                "`{OP_CAST_TARGETED_GY_SPELL}` has unexpected key {k:?}"
            )));
        }
    }

    let player = exact_str(
        map.get("player").ok_or_else(|| {
            LoweringError::native(format!("`{OP_CAST_TARGETED_GY_SPELL}` missing player"))
        })?,
        "`cast_targeted_graveyard_spell`.player",
    )?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "`{OP_CAST_TARGETED_GY_SPELL}` requires player=\"$controller\", got {player:?}"
        )));
    }

    let owner_relation = match exact_str(
        map.get("owner_relation").ok_or_else(|| {
            LoweringError::native(format!(
                "`{OP_CAST_TARGETED_GY_SPELL}` missing owner_relation"
            ))
        })?,
        "`cast_targeted_graveyard_spell`.owner_relation",
    )? {
        "you" => CastOwnerRelation::You,
        "opponent" => CastOwnerRelation::Opponent,
        "any" => CastOwnerRelation::Any,
        other => {
            return Err(LoweringError::native(format!(
                "`{OP_CAST_TARGETED_GY_SPELL}` has unsupported owner_relation {other:?}"
            )));
        }
    };

    let exile_on_graveyard = exact_bool(
        map.get("exile_on_graveyard").ok_or_else(|| {
            LoweringError::native(format!(
                "`{OP_CAST_TARGETED_GY_SPELL}` missing exile_on_graveyard"
            ))
        })?,
        "`cast_targeted_graveyard_spell`.exile_on_graveyard",
    )?;

    let has_target_card = if let Some(card_val) = map.get("card") {
        let card = exact_str(card_val, "`cast_targeted_graveyard_spell`.card")?;
        if card != "$target.0" {
            return Err(LoweringError::native(format!(
                "`{OP_CAST_TARGETED_GY_SPELL}` requires card=\"$target.0\" when present, got {card:?}"
            )));
        }
        true
    } else {
        false
    };

    let present_mods: Vec<&str> = CAST_GY_ALLOWED_MODIFIERS
        .iter()
        .copied()
        .filter(|k| map.contains_key(*k))
        .collect();
    if present_mods.len() > 1 {
        return Err(LoweringError::native(format!(
            "`{OP_CAST_TARGETED_GY_SPELL}` accepts at most one modifier key, got {present_mods:?}"
        )));
    }

    let modifier = match present_mods.first().copied() {
        None => CastTargetedGraveyardModifier::None,
        Some("owned_trigger_cast_scope") => {
            let scope = match exact_str(
                &map["owned_trigger_cast_scope"],
                "`cast_targeted_graveyard_spell`.owned_trigger_cast_scope",
            )? {
                "instant_sorcery" => OwnedTriggerCastScope::InstantSorcery,
                "instant_sorcery_mv3" => OwnedTriggerCastScope::InstantSorceryMv3,
                "instant_sorcery_mv4" => OwnedTriggerCastScope::InstantSorceryMv4,
                "artifact_instant_sorcery_mv4" => OwnedTriggerCastScope::ArtifactInstantSorceryMv4,
                "artifact_instant_sorcery_exile_nonpermanent" => {
                    OwnedTriggerCastScope::ArtifactInstantSorceryExileNonpermanent
                }
                other => {
                    return Err(LoweringError::native(format!(
                        "`{OP_CAST_TARGETED_GY_SPELL}` has unsupported owned_trigger_cast_scope {other:?}"
                    )));
                }
            };
            CastTargetedGraveyardModifier::OwnedTriggerScope(scope)
        }
        Some("mana_value_maximum") => CastTargetedGraveyardModifier::ManaValueMaximum(exact_u32(
            &map["mana_value_maximum"],
            "`cast_targeted_graveyard_spell`.mana_value_maximum",
        )?),
        Some("paid_attack_graveyard_cast_version") => {
            require_version_u16(
                &map["paid_attack_graveyard_cast_version"],
                1,
                "`cast_targeted_graveyard_spell`.paid_attack_graveyard_cast_version",
            )?;
            CastTargetedGraveyardModifier::PaidAttackVersion1
        }
        Some("any_type_paid_cast_version") => {
            require_version_u16(
                &map["any_type_paid_cast_version"],
                1,
                "`cast_targeted_graveyard_spell`.any_type_paid_cast_version",
            )?;
            CastTargetedGraveyardModifier::AnyTypePaidCastVersion1
        }
        Some("owned_entry_instant_cast_version") => {
            require_version_u16(
                &map["owned_entry_instant_cast_version"],
                1,
                "`cast_targeted_graveyard_spell`.owned_entry_instant_cast_version",
            )?;
            CastTargetedGraveyardModifier::OwnedEntryInstantVersion1
        }
        Some("own_graveyard_play_subtype") => {
            CastTargetedGraveyardModifier::OwnGraveyardPlaySubtype(
                exact_nonempty_str(
                    &map["own_graveyard_play_subtype"],
                    "`cast_targeted_graveyard_spell`.own_graveyard_play_subtype",
                )?
                .to_string(),
            )
        }
        Some("first_paid_cast_version") => {
            require_version_u16(
                &map["first_paid_cast_version"],
                1,
                "`cast_targeted_graveyard_spell`.first_paid_cast_version",
            )?;
            CastTargetedGraveyardModifier::FirstPaidCastVersion1
        }
        Some("per_opponent_cast") => {
            require_true(
                &map["per_opponent_cast"],
                "`cast_targeted_graveyard_spell`.per_opponent_cast",
            )?;
            CastTargetedGraveyardModifier::PerOpponentCast
        }
        Some(other) => {
            return Err(LoweringError::native(format!(
                "`{OP_CAST_TARGETED_GY_SPELL}` unexpected modifier key {other:?}"
            )));
        }
    };

    Ok(CastTargetedGraveyardSpellSpec {
        has_target_card,
        exile_on_graveyard,
        owner_relation,
        modifier,
    })
}

// ===========================================================================
// 5. return_random_graveyard_cards
// ===========================================================================

const RANDOM_GY_KEYS: &[&str] = &["actor", "count", "op", "selection"];
const RANDOM_GY_SEL_KEYS: &[&str] = &["schema_version", "subject", "subtype"];
const RANDOM_GY_CAST_X_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum RandomGraveyardCount {
    Fixed(u32),
    CastXEffectAmount { coefficient: u32 },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum RandomGraveyardSubject {
    Card,
    CreatureCard,
    InstantCard,
    InstantOrSorceryCard,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct ReturnRandomGraveyardCardsSpec {
    pub count: RandomGraveyardCount,
    pub schema_version: u16,
    pub subject: RandomGraveyardSubject,
    pub subtype: Option<String>,
}

pub fn parse_return_random_graveyard_cards(
    map: &Map<String, Value>,
) -> LoweringResult<ReturnRandomGraveyardCardsSpec> {
    require_exact_op(map, OP_RETURN_RANDOM_GY_CARDS)?;
    require_exact_map_keys(map, RANDOM_GY_KEYS, OP_RETURN_RANDOM_GY_CARDS)?;

    let actor = exact_str(&map["actor"], "`return_random_graveyard_cards`.actor")?;
    if actor != "$controller" {
        return Err(LoweringError::native(format!(
            "`{OP_RETURN_RANDOM_GY_CARDS}` requires actor=\"$controller\", got {actor:?}"
        )));
    }

    let count = match &map["count"] {
        Value::Number(_) => RandomGraveyardCount::Fixed(require_positive_u32(
            &map["count"],
            "`return_random_graveyard_cards`.count",
        )?),
        Value::Object(obj) => {
            require_exact_map_keys(
                obj,
                RANDOM_GY_CAST_X_KEYS,
                "`return_random_graveyard_cards`.count",
            )?;
            let kind = exact_str(&obj["kind"], "`return_random_graveyard_cards`.count.kind")?;
            if kind != "cast_x_effect_amount" {
                return Err(LoweringError::native(format!(
                    "`{OP_RETURN_RANDOM_GY_CARDS}` count.kind must be \"cast_x_effect_amount\", got {kind:?}"
                )));
            }
            require_version_u16(
                &obj["schema_version"],
                1,
                "`return_random_graveyard_cards`.count.schema_version",
            )?;
            let coefficient = require_positive_u32(
                &obj["coefficient"],
                "`return_random_graveyard_cards`.count.coefficient",
            )?;
            RandomGraveyardCount::CastXEffectAmount { coefficient }
        }
        _ => {
            return Err(LoweringError::native(format!(
                "`{OP_RETURN_RANDOM_GY_CARDS}` count must be a positive integer or cast_x_effect_amount object"
            )));
        }
    };

    let sel_label = "`return_random_graveyard_cards`.selection";
    let sel = require_object(&map["selection"], sel_label)?;
    require_exact_map_keys(sel, RANDOM_GY_SEL_KEYS, sel_label)?;
    let schema_version = exact_u16(
        &sel["schema_version"],
        &format!("{sel_label}.schema_version"),
    )?;
    if !matches!(schema_version, 1 | 3) {
        return Err(LoweringError::native(format!(
            "{sel_label}.schema_version must be 1 or 3, got {schema_version}"
        )));
    }

    let subject = match exact_str(&sel["subject"], &format!("{sel_label}.subject"))? {
        "card" => RandomGraveyardSubject::Card,
        "creature card" => RandomGraveyardSubject::CreatureCard,
        "instant card" => RandomGraveyardSubject::InstantCard,
        "instant or sorcery card" => RandomGraveyardSubject::InstantOrSorceryCard,
        other => {
            return Err(LoweringError::native(format!(
                "{sel_label}.subject has unsupported value {other:?}"
            )));
        }
    };

    let subtype = match &sel["subtype"] {
        Value::Null => None,
        Value::String(_) => {
            Some(exact_nonempty_str(&sel["subtype"], &format!("{sel_label}.subtype"))?.to_string())
        }
        _ => {
            return Err(LoweringError::native(format!(
                "{sel_label}.subtype must be null or a non-empty string"
            )));
        }
    };

    Ok(ReturnRandomGraveyardCardsSpec {
        count,
        schema_version,
        subject,
        subtype,
    })
}

// ===========================================================================
// 6. grant_owned_graveyard_turn_play
// ===========================================================================

const GRANT_TURN_PLAY_KEYS: &[&str] = &["op", "player", "schema_version"];

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct GrantOwnedGraveyardTurnPlaySpec {
    pub schema_version: u16,
}

pub fn parse_grant_owned_graveyard_turn_play(
    map: &Map<String, Value>,
) -> LoweringResult<GrantOwnedGraveyardTurnPlaySpec> {
    require_exact_op(map, OP_GRANT_OWNED_GY_TURN_PLAY)?;
    require_exact_map_keys(map, GRANT_TURN_PLAY_KEYS, OP_GRANT_OWNED_GY_TURN_PLAY)?;

    let player = exact_str(&map["player"], "`grant_owned_graveyard_turn_play`.player")?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "`{OP_GRANT_OWNED_GY_TURN_PLAY}` requires player=\"$controller\", got {player:?}"
        )));
    }
    let raw_sv = exact_u64(
        &map["schema_version"],
        "`grant_owned_graveyard_turn_play`.schema_version",
    )?;
    if !(1..=4).contains(&raw_sv) {
        return Err(LoweringError::native(format!(
            "`{OP_GRANT_OWNED_GY_TURN_PLAY}` schema_version must be in 1..=4, got {raw_sv}"
        )));
    }
    Ok(GrantOwnedGraveyardTurnPlaySpec {
        schema_version: raw_sv as u16,
    })
}

// ===========================================================================
// Focused unit tests
// ===========================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("test JSON must be an object")
    }

    #[test]
    fn return_gy_to_hand_parses_plain_lki_v3_and_followups_and_rejects_bad_lki() {
        let plain = json!({"op": "return_graveyard_card_to_owner_hand", "card": "$target.0"});
        assert_eq!(
            parse_return_graveyard_card_to_owner_hand(as_map(&plain)).unwrap(),
            ReturnGraveyardCardToOwnerHandSpec {
                card: ReturnGraveyardCardRef::Target0,
                schema_version: None,
                followup: ReturnGraveyardFollowup::None,
            }
        );

        let lki = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "schema_version": 2
        });
        assert!(matches!(
            parse_return_graveyard_card_to_owner_hand(as_map(&lki))
                .unwrap()
                .card,
            ReturnGraveyardCardRef::ContextCardLki { .. }
        ));

        let draw = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$target.0",
            "graveyard_return_subtype_draw": {"schema_version": 115, "subtype": "zombie"}
        });
        assert_eq!(
            parse_return_graveyard_card_to_owner_hand(as_map(&draw))
                .unwrap()
                .followup,
            ReturnGraveyardFollowup::SubtypeDraw {
                schema_version: 115,
                subtype: "zombie".to_string(),
            }
        );

        let bad_lki = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "schema_version": 3
        });
        assert!(parse_return_graveyard_card_to_owner_hand(as_map(&bad_lki)).is_err());
    }

    #[test]
    fn recycle_graveyards_validates_all_versions_and_rejects_mismatches() {
        let campfire = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$controller",
            "recycling": {"return_owned_commanders": true, "schema_version": 7, "scope": "controller"}
        });
        assert_eq!(
            parse_recycle_graveyards_into_libraries(as_map(&campfire)).unwrap(),
            RecycleGraveyardsSpec {
                player: RecyclePlayerRef::Controller,
                scope: RecycleScope::Controller,
                schema_version: 7,
                mode: RecycleMode::ReturnOwnedCommanders,
            }
        );

        let endurance = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$target.0",
            "recycling": {"random_bottom": true, "schema_version": 4, "scope": "target_player"}
        });
        assert_eq!(
            parse_recycle_graveyards_into_libraries(as_map(&endurance))
                .unwrap()
                .mode,
            RecycleMode::RandomBottom
        );

        let bad_scope = json!({
            "op": "recycle_graveyards_into_libraries",
            "player": "$controller",
            "recycling": {"random_bottom": true, "schema_version": 4, "scope": "target_player"}
        });
        assert!(parse_recycle_graveyards_into_libraries(as_map(&bad_scope)).is_err());
    }

    #[test]
    fn choose_own_gy_return_parses_selection_opponent_and_defender_shapes() {
        let lively = json!({
            "op": "choose_own_graveyard_return",
            "player": "$controller",
            "selection": {"schema_version": 8, "total_mana_value_max": 4, "types_any": ["creature"]}
        });
        assert_eq!(
            parse_choose_own_graveyard_return(as_map(&lively)).unwrap(),
            ChooseOwnGraveyardReturnSpec::OwnSelection(ChooseGraveyardSelection {
                schema_version: 8,
                types_any: vec![CardType::Creature],
                modifier: ChooseGraveyardModifier::TotalManaValueMax(4),
            })
        );

        let skullwinder = json!({
            "op": "choose_own_graveyard_return",
            "opponent_hand_return": "opponent",
            "player": "$controller"
        });
        assert_eq!(
            parse_choose_own_graveyard_return(as_map(&skullwinder)).unwrap(),
            ChooseOwnGraveyardReturnSpec::OpponentHandReturn {
                player: "$controller".to_string(),
                kind: OpponentHandReturnKind::Opponent,
            }
        );

        let kami = json!({
            "defender": "$context.defending_player",
            "defender_chosen": false,
            "graveyard_owner": "$controller",
            "op": "choose_own_graveyard_return",
            "player": "$controller",
            "selection": {"schema_version": 6, "types_any": []}
        });
        assert!(matches!(
            parse_choose_own_graveyard_return(as_map(&kami)).unwrap(),
            ChooseOwnGraveyardReturnSpec::DefenderScopedSelection {
                defender_chosen: false,
                ..
            }
        ));
    }

    #[test]
    fn cast_targeted_gy_spell_validates_modifiers_and_rejects_multiple() {
        let victor = json!({
            "card": "$target.0",
            "exile_on_graveyard": true,
            "op": "cast_targeted_graveyard_spell",
            "owned_trigger_cast_scope": "artifact_instant_sorcery_mv4",
            "owner_relation": "you",
            "player": "$controller"
        });
        assert_eq!(
            parse_cast_targeted_graveyard_spell(as_map(&victor)).unwrap(),
            CastTargetedGraveyardSpellSpec {
                has_target_card: true,
                exile_on_graveyard: true,
                owner_relation: CastOwnerRelation::You,
                modifier: CastTargetedGraveyardModifier::OwnedTriggerScope(
                    OwnedTriggerCastScope::ArtifactInstantSorceryMv4
                ),
            }
        );

        let sword = json!({
            "exile_on_graveyard": true,
            "mana_value_maximum": 2,
            "op": "cast_targeted_graveyard_spell",
            "owner_relation": "you",
            "player": "$controller"
        });
        assert!(
            !parse_cast_targeted_graveyard_spell(as_map(&sword))
                .unwrap()
                .has_target_card
        );

        let conflict = json!({
            "card": "$target.0",
            "exile_on_graveyard": true,
            "mana_value_maximum": 2,
            "op": "cast_targeted_graveyard_spell",
            "owner_relation": "you",
            "per_opponent_cast": true,
            "player": "$controller"
        });
        assert!(parse_cast_targeted_graveyard_spell(as_map(&conflict)).is_err());
    }

    #[test]
    fn random_return_and_turn_play_enforce_closed_schemas() {
        let reap = json!({
            "actor": "$controller",
            "count": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1},
            "op": "return_random_graveyard_cards",
            "selection": {"schema_version": 1, "subject": "card", "subtype": null}
        });
        assert_eq!(
            parse_return_random_graveyard_cards(as_map(&reap)).unwrap(),
            ReturnRandomGraveyardCardsSpec {
                count: RandomGraveyardCount::CastXEffectAmount { coefficient: 1 },
                schema_version: 1,
                subject: RandomGraveyardSubject::Card,
                subtype: None,
            }
        );

        let ghoul = json!({
            "actor": "$controller",
            "count": 1,
            "op": "return_random_graveyard_cards",
            "selection": {"schema_version": 1, "subject": "creature card", "subtype": "zombie"}
        });
        assert_eq!(
            parse_return_random_graveyard_cards(as_map(&ghoul))
                .unwrap()
                .subtype
                .as_deref(),
            Some("zombie")
        );

        let kethis = json!({
            "op": "grant_owned_graveyard_turn_play",
            "player": "$controller",
            "schema_version": 4
        });
        assert_eq!(
            parse_grant_owned_graveyard_turn_play(as_map(&kethis)).unwrap(),
            GrantOwnedGraveyardTurnPlaySpec { schema_version: 4 }
        );

        let bad_sv = json!({
            "op": "grant_owned_graveyard_turn_play",
            "player": "$controller",
            "schema_version": 5
        });
        assert!(parse_grant_owned_graveyard_turn_play(as_map(&bad_sv)).is_err());
    }
}
