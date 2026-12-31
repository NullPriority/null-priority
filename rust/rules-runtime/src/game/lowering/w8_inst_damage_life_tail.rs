//! W8_HOOKLIST:
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      `mod w8_inst_damage_life_tail;`
//! 2. In `rust/rules-runtime/src/game/lowering/instructions.rs` (`lower_damage_fixed_set` / allocated damage):
//!      a) Before line 1007 (`"allocated damage needs its exact single resolving spell body"`):
//!         When `ctx.schema_version >= 6`, dispatch through:
//!         `super::w8_inst_damage_life_tail::parse_allocated_damage_body_v6(ctx.schema_version, ability.event.as_str(), ctx.active_zone, targets_map, effect_nodes)`
//!         for the 12 mined cards (`activate` 5, `permanent.enter.self` 4, `resolve` 1 with trailing `draw`,
//!         `permanent.enter` 1, `creature.dies.self` 1).
//!      b) Before line 1043 (`"divided damage group bounds do not match fixed total"`):
//!         When `ctx.schema_version >= 6` and group `min` is `0` or `1` with `max == total`, dispatch through:
//!         `super::w8_inst_damage_life_tail::parse_divided_damage_group_bounds_v6(ctx.schema_version, targets_map, node_map)`
//!         for the 10 mined cards (`min = 0, max = total` 8c; `min = 1, max = total` 2c).
//!      c) Also mirror hooks (a) and (b) in `rust/rules-runtime/src/game/lowering/w7_inst_damage_combat.rs`
//!         before lines 400 and 445.
//! 3. In `rust/rules-runtime/src/game/lowering/instructions.rs` (`lower_lose_life`):
//!      Before line 1401 (`"lose_life requires `$controller` or `$target.0`, got `{other}`"`):
//!      When `ctx.schema_version >= 6` and `player` is `"$context.defending_player"` or `"$context.player"`,
//!      dispatch through:
//!      `super::w8_inst_damage_life_tail::parse_context_lose_life_v6(ctx.schema_version, ability.event.as_str(), ctx.active_zone, map)`
//!      for the 22 mined cards (`$context.defending_player` 12c on `creature.becomes_blocked`;
//!      `$context.player` 10c on `spell.cast` 5, `step.begin` 2, `card.drawn` 2, `card.second_draw` 1).
//! 4. In `rust/rules-runtime/src/game/lowering/instructions.rs` (`lower_target_controller_life`):
//!      Before line 1284 (`"target-controller life needs the exact preceding exile and power"`):
//!      When `ctx.schema_version >= 6`, dispatch through:
//!      `super::w8_inst_damage_life_tail::parse_target_controller_life_v6(ctx.schema_version, ability.event.as_str(), ctx.active_zone, effect_nodes)`
//!      for the 10 mined cards (`exile_permanent` 4, `move` 2, `destroy` 2, `exile_permanent_targets` 1,
//!      `damage.dealt` `committed_damage_dealer_subtype` 1).
//! 5. In `rust/rules-runtime/src/game/lowering/instructions.rs` (`lower_schedule_turn_skip`) and
//!    `rust/rules-runtime/src/game/lowering/w7_inst_control_attach.rs` (before line 540):
//!      When `ctx.schema_version >= 6`, dispatch through:
//!      `super::w8_inst_damage_life_tail::parse_schedule_turn_skip_v6(ctx.schema_version, ability.event.as_str(), ctx.active_zone, map)`
//!      for the 12 mined cards (`player` 11c, `players: "opponents"` 1c; boundaries `turn`, `combat`, `untap`, `draw`).
//! 6. In `rust/rules-runtime/src/game/lowering/w7_inst_misc_tail.rs` (`lower_move_if_in_zone`):
//!      a) Before line 430 (`"move_if_in_zone shape requires an unrepresented context/zone-change Operation variant"`):
//!         Dispatch through `super::w8_inst_damage_life_tail::parse_move_if_in_zone_shape_v6(ctx.schema_version, map)`
//!         for the 13 mined cards (`death_exile` 3, `discarded_card_play` 2, `discarded_card_exile` 1,
//!         `linked_discard_exile_binding` 1, `event_library_move` 1, `mishra_attack_drain_meld` 1,
//!         `laezels_acrobatics_d20` 1, `redoubled_stormsinger_attack` 1, `descendants_fury` 1,
//!         `turn_controlled_graveyard_exile_return` shield 1).
//!      b) Before line 377 (`"source-bound move_if_in_zone does not accept announced targets"`):
//!         Dispatch through `super::w8_inst_damage_life_tail::parse_move_if_in_zone_targeted_v6(ctx.schema_version, map)`
//!         for the 12 mined cards (`permanent_haunt` 6, `death_exile` 2, `zoyowas_justice` 1,
//!         `unblocked_attacker_damage_redirect` shield 1, `command_the_dreadhorde` 1,
//!         `optional_death_exile_owned_return` 1).
//! 7. In `rust/rules-runtime/src/game/lowering/batch_ops.rs` (`lower_resolve_stack_counter_followup`):
//!      Before line 530 (`"resolve_stack_counter_followup schema_version {ver} is not supported yet"`):
//!      When `ctx.schema_version >= 6` and `ver == 3`, dispatch through:
//!      `super::w8_inst_damage_life_tail::parse_counter_followup_v3(ctx.schema_version, map)`
//!      for the 11 mined cards (`proliferate_at_most_three`, `thopter`, `next_precombat_colors`,
//!      `ooze`, `next_main_colorless`, `draw`, `treasure`, `source_plus_one_counters`, `energy`,
//!      `controller_life`, `hand_cast`).
//!
//! Wave 8I additive zero-compile submodule covering 7 lowering gap families (102 cards) mined from
//! `np_project_v6_wave7_final/results.jsonl` joined with `corpus_enriched_jsonl` (0 missing abilities).
//!
//! Strictness guarantees:
//! - Every typed spec struct carries `#[serde(deny_unknown_fields)]`.
//! - Every public parser entrypoint enforces `schema_version >= 6` (`MIN_W8_SCHEMA_VERSION`).
//! - Exact-key checks (`has_exact_keys`) reject unknown or missing fields.
//! - Zero `todo!`, zero `unimplemented!`, zero card-name dispatch, zero no-op fallbacks.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_nonempty_str, exact_str,
    exact_u32, };

fn has_exact_keys(map: &serde_json::Map<String, serde_json::Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

// ---------------------------------------------------------------------------
// Constants & shared validation helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_SCHEMA_VERSION: u16 = 6;
pub const SOURCE_SELF_TOKEN: &str = "$source";
pub const TARGET_0_TOKEN: &str = "$target.0";
pub const CONTROLLER_TOKEN: &str = "$controller";
pub const CONTEXT_DEFENDING_PLAYER_TOKEN: &str = "$context.defending_player";
pub const CONTEXT_PLAYER_TOKEN: &str = "$context.player";
pub const CONTEXT_TARGET_TOKEN: &str = "$context.target";
pub const DAMAGE_FIXED_SET_OP: &str = "damage_fixed_set";
pub const LOSE_LIFE_OP: &str = "lose_life";
pub const LIFE_OP: &str = "life";
pub const SCHEDULE_TURN_SKIP_OP: &str = "schedule_turn_skip";
pub const MOVE_IF_IN_ZONE_OP: &str = "move_if_in_zone";
pub const COUNTER_FOLLOWUP_OP: &str = "resolve_stack_counter_followup";

fn require_schema_v6(schema_version: u16, feature: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{feature} requires schema version {MIN_W8_SCHEMA_VERSION}+ (got {schema_version})"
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

fn require_op(map: &Map<String, Value>, expected: &str, feature: &str) -> LoweringResult<()> {
    let op = map
        .get("op")
        .ok_or_else(|| LoweringError::native(format!("{feature} missing `op`")))?;
    let op_str = exact_str(op, "op")?;
    if op_str != expected {
        return Err(LoweringError::native(format!(
            "{feature} expected op `{expected}`, got `{op_str}`"
        )));
    }
    Ok(())
}

fn require_exact_str_field(
    map: &Map<String, Value>,
    key: &str,
    expected: &str,
    feature: &str,
) -> LoweringResult<String> {
    let val = map
        .get(key)
        .ok_or_else(|| LoweringError::native(format!("{feature} missing `{key}`")))?;
    let s = exact_str(val, key)?;
    if s != expected {
        return Err(LoweringError::native(format!(
            "{feature} expected `{key}` = `{expected}`, got `{s}`"
        )));
    }
    Ok(s.to_owned())
}

fn require_version_field(
    map: &Map<String, Value>,
    key: &str,
    expected: u32,
    feature: &str,
) -> LoweringResult<u32> {
    let val = map
        .get(key)
        .ok_or_else(|| LoweringError::native(format!("{feature} missing `{key}`")))?;
    let v = exact_u32(val, key)?;
    if v != expected {
        return Err(LoweringError::native(format!(
            "{feature} expected `{key}` = {expected}, got {v}"
        )));
    }
    Ok(v)
}

fn require_positive_u32(map: &Map<String, Value>, key: &str, feature: &str) -> LoweringResult<u32> {
    let val = map
        .get(key)
        .ok_or_else(|| LoweringError::native(format!("{feature} missing `{key}`")))?;
    let n = exact_u32(val, key)?;
    if n == 0 {
        return Err(LoweringError::native(format!(
            "{feature} field `{key}` must be positive"
        )));
    }
    Ok(n)
}

fn require_nonempty_str_array(
    value: &Value,
    label: &str,
) -> LoweringResult<Vec<String>> {
    let arr = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array of strings")))?;
    if arr.is_empty() {
        return Err(LoweringError::native(format!("{label} must be non-empty")));
    }
    let mut out = Vec::with_capacity(arr.len());
    for (idx, item) in arr.iter().enumerate() {
        out.push(exact_nonempty_str(item, &format!("{label}[{idx}]"))?.to_owned());
    }
    Ok(out)
}

fn parse_damage_allocation_header(targets_map: &Map<String, Value>, feature: &str) -> LoweringResult<u32> {
    let da_val = targets_map
        .get("damage_allocation")
        .ok_or_else(|| LoweringError::native(format!("{feature} missing `damage_allocation`")))?;
    let da = da_val
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{feature} `damage_allocation` must be an object")))?;
    require_exact_key_set(da, &["schema_version", "total"], feature)?;
    require_version_field(da, "schema_version", 1, feature)?;
    require_positive_u32(da, "total", feature)
}

fn parse_single_target_group_bounds(
    targets_map: &Map<String, Value>,
    expected_total: u32,
    feature: &str,
) -> LoweringResult<DamageGroupBoundsSpec> {
    let groups = targets_map
        .get("groups")
        .and_then(Value::as_array)
        .ok_or_else(|| LoweringError::native(format!("{feature} missing `groups` array")))?;
    if groups.len() != 1 {
        return Err(LoweringError::native(format!(
            "{feature} requires exactly 1 target group (got {})",
            groups.len()
        )));
    }
    let g = groups[0]
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{feature} group[0] must be an object")))?;

    let min = exact_u32(
        g.get("min")
            .ok_or_else(|| LoweringError::native(format!("{feature} group[0] missing `min`")))?,
        "groups[0].min",
    )?;
    let max = exact_u32(
        g.get("max")
            .ok_or_else(|| LoweringError::native(format!("{feature} group[0] missing `max`")))?,
        "groups[0].max",
    )?;
    if min > max || max != expected_total {
        return Err(LoweringError::native(format!(
            "{feature} invalid bounds min={min} max={max} for total={expected_total}"
        )));
    }

    let categories = require_nonempty_str_array(
        g.get("categories")
            .ok_or_else(|| LoweringError::native(format!("{feature} group[0] missing `categories`")))?,
        "groups[0].categories",
    )?;
    let zones = require_nonempty_str_array(
        g.get("zones")
            .ok_or_else(|| LoweringError::native(format!("{feature} group[0] missing `zones`")))?,
        "groups[0].zones",
    )?;

    let (predicate, combat_state, types_any) = if has_exact_keys(
        g,
        &["categories", "max", "min", "predicate", "zones"],
    ) {
        let pred = exact_nonempty_str(g.get("predicate").unwrap(), "groups[0].predicate")?.to_owned();
        (Some(pred), None, None)
    } else if has_exact_keys(
        g,
        &["categories", "combat_state", "max", "min", "types_any", "zones"],
    ) {
        let cs = exact_nonempty_str(g.get("combat_state").unwrap(), "groups[0].combat_state")?.to_owned();
        let types = require_nonempty_str_array(g.get("types_any").unwrap(), "groups[0].types_any")?;
        (None, Some(cs), Some(types))
    } else if has_exact_keys(
        g,
        &["categories", "max", "min", "types_any", "zones"],
    ) {
        let types = require_nonempty_str_array(g.get("types_any").unwrap(), "groups[0].types_any")?;
        (None, None, Some(types))
    } else {
        return Err(LoweringError::native(format!(
            "{feature} group[0] has unsupported key shape"
        )));
    };

    Ok(DamageGroupBoundsSpec {
        min,
        max,
        categories,
        zones,
        predicate,
        combat_state,
        types_any,
    })
}

// ---------------------------------------------------------------------------
// 1. Allocated damage (12 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageGroupBoundsSpec {
    pub min: u32,
    pub max: u32,
    pub categories: Vec<String>,
    pub zones: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub predicate: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub combat_state: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub types_any: Option<Vec<String>>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TrailingDrawSpec {
    pub count: u32,
    pub player: String,
    pub private: bool,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AllocatedDamageBodySpec {
    pub event: String,
    pub active_zone: String,
    pub source: String,
    pub total: u32,
    pub group: DamageGroupBoundsSpec,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub trailing_draw: Option<TrailingDrawSpec>,
}

/// Parses the 12 mined `allocated damage needs its exact single resolving spell body` abilities.
pub fn parse_allocated_damage_body_v6(
    schema_version: u16,
    event: &str,
    active_zone: &str,
    targets_map: &Map<String, Value>,
    effect_nodes: &[Value],
) -> LoweringResult<AllocatedDamageBodySpec> {
    const FEATURE: &str = "allocated_damage_body_v6";
    require_schema_v6(schema_version, FEATURE)?;

    let valid_event_zone = matches!(
        (event, active_zone),
        ("activate", "battlefield")
            | ("permanent.enter.self", "battlefield")
            | ("permanent.enter", "battlefield")
            | ("creature.dies.self", "battlefield")
            | ("resolve", "stack")
    );
    if !valid_event_zone {
        return Err(LoweringError::native(format!(
            "{FEATURE} unsupported event/zone `{event}`@`{active_zone}`"
        )));
    }

    if effect_nodes.is_empty() || effect_nodes.len() > 2 {
        return Err(LoweringError::native(format!(
            "{FEATURE} expects 1 or 2 effect nodes, got {}",
            effect_nodes.len()
        )));
    }

    let total = parse_damage_allocation_header(targets_map, FEATURE)?;
    let group = parse_single_target_group_bounds(targets_map, total, FEATURE)?;

    let n0 = effect_nodes[0]
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{FEATURE} node[0] must be an object")))?;
    require_exact_key_set(n0, &["op", "amount", "announced_allocation", "source"], FEATURE)?;
    require_op(n0, DAMAGE_FIXED_SET_OP, FEATURE)?;
    let source = require_exact_str_field(n0, "source", SOURCE_SELF_TOKEN, FEATURE)?;
    let amount = require_positive_u32(n0, "amount", FEATURE)?;
    if amount != total {
        return Err(LoweringError::native(format!(
            "{FEATURE} damage amount {amount} != allocation total {total}"
        )));
    }
    if !exact_bool(n0.get("announced_allocation").unwrap(), "announced_allocation")? {
        return Err(LoweringError::native(format!(
            "{FEATURE} `announced_allocation` must be true"
        )));
    }

    let trailing_draw = if effect_nodes.len() == 2 {
        if event != "resolve" || active_zone != "stack" {
            return Err(LoweringError::native(format!(
                "{FEATURE} trailing draw is only allowed on resolve@stack"
            )));
        }
        let n1 = effect_nodes[1]
            .as_object()
            .ok_or_else(|| LoweringError::native(format!("{FEATURE} node[1] must be an object")))?;
        require_exact_key_set(n1, &["op", "count", "player", "private"], FEATURE)?;
        require_op(n1, "draw", FEATURE)?;
        let count = require_positive_u32(n1, "count", FEATURE)?;
        let player = require_exact_str_field(n1, "player", CONTROLLER_TOKEN, FEATURE)?;
        let private = exact_bool(n1.get("private").unwrap(), "private")?;
        Some(TrailingDrawSpec {
            count,
            player,
            private,
        })
    } else {
        None
    };

    Ok(AllocatedDamageBodySpec {
        event: event.to_owned(),
        active_zone: active_zone.to_owned(),
        source,
        total,
        group,
        trailing_draw,
    })
}

// ---------------------------------------------------------------------------
// 2. Divided damage group bounds (10 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DividedDamageGroupSpec {
    pub source: String,
    pub total: u32,
    pub group: DamageGroupBoundsSpec,
}

/// Parses the 10 mined `divided damage group bounds do not match fixed total` specs.
pub fn parse_divided_damage_group_bounds_v6(
    schema_version: u16,
    targets_map: &Map<String, Value>,
    node_map: &Map<String, Value>,
) -> LoweringResult<DividedDamageGroupSpec> {
    const FEATURE: &str = "divided_damage_group_bounds_v6";
    require_schema_v6(schema_version, FEATURE)?;

    let total = parse_damage_allocation_header(targets_map, FEATURE)?;
    let group = parse_single_target_group_bounds(targets_map, total, FEATURE)?;

    require_exact_key_set(node_map, &["op", "amount", "announced_allocation", "source"], FEATURE)?;
    require_op(node_map, DAMAGE_FIXED_SET_OP, FEATURE)?;
    let source = require_exact_str_field(node_map, "source", SOURCE_SELF_TOKEN, FEATURE)?;
    let amount = require_positive_u32(node_map, "amount", FEATURE)?;
    if amount != total {
        return Err(LoweringError::native(format!(
            "{FEATURE} damage amount {amount} != allocation total {total}"
        )));
    }
    if !exact_bool(node_map.get("announced_allocation").unwrap(), "announced_allocation")? {
        return Err(LoweringError::native(format!(
            "{FEATURE} `announced_allocation` must be true"
        )));
    }

    Ok(DividedDamageGroupSpec {
        source,
        total,
        group,
    })
}

// ---------------------------------------------------------------------------
// 3. Context-targeted lose_life (22 cards: 12 defending_player + 10 player)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ContextLoseLifeRecipient {
    DefendingPlayer,
    EventPlayer,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContextLoseLifeSpec {
    pub event: String,
    pub active_zone: String,
    pub recipient: ContextLoseLifeRecipient,
    pub amount: u32,
}

/// Parses the 22 mined `lose_life` abilities targeting `$context.defending_player` or `$context.player`.
pub fn parse_context_lose_life_v6(
    schema_version: u16,
    event: &str,
    active_zone: &str,
    map: &Map<String, Value>,
) -> LoweringResult<ContextLoseLifeSpec> {
    const FEATURE: &str = "context_lose_life_v6";
    require_schema_v6(schema_version, FEATURE)?;
    require_exact_key_set(map, &["op", "amount", "player"], FEATURE)?;
    require_op(map, LOSE_LIFE_OP, FEATURE)?;

    if active_zone != "battlefield" {
        return Err(LoweringError::native(format!(
            "{FEATURE} expected active_zone `battlefield`, got `{active_zone}`"
        )));
    }

    let player_token = exact_str(map.get("player").unwrap(), "player")?;
    let recipient = match player_token {
        CONTEXT_DEFENDING_PLAYER_TOKEN => {
            if event != "creature.becomes_blocked" {
                return Err(LoweringError::native(format!(
                    "{FEATURE} `{CONTEXT_DEFENDING_PLAYER_TOKEN}` requires event `creature.becomes_blocked`, got `{event}`"
                )));
            }
            ContextLoseLifeRecipient::DefendingPlayer
        }
        CONTEXT_PLAYER_TOKEN => {
            if !matches!(
                event,
                "step.begin" | "card.drawn" | "spell.cast" | "card.second_draw"
            ) {
                return Err(LoweringError::native(format!(
                    "{FEATURE} `{CONTEXT_PLAYER_TOKEN}` unsupported event `{event}`"
                )));
            }
            ContextLoseLifeRecipient::EventPlayer
        }
        other => {
            return Err(LoweringError::native(format!(
                "{FEATURE} unsupported player token `{other}`"
            )));
        }
    };

    let amount = require_positive_u32(map, "amount", FEATURE)?;

    Ok(ContextLoseLifeSpec {
        event: event.to_owned(),
        active_zone: active_zone.to_owned(),
        recipient,
        amount,
    })
}

// ---------------------------------------------------------------------------
// 4. Target-controller life (10 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetCharacteristicAmountSpec {
    pub origin: String,
    pub characteristic: Option<String>,
    pub coefficient: i32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum TargetControllerLifeDelta {
    Fixed(u32),
    Scalar(TargetCharacteristicAmountSpec),
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetControllerLifeSpec {
    pub event: String,
    pub active_zone: String,
    pub preceding_op: Option<String>,
    pub player_kind: String,
    pub target_index: Option<u32>,
    pub delta: TargetControllerLifeDelta,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub optional_target_result_index: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub committed_damage_dealer_subtype: Option<String>,
}

fn parse_scalar_effect_amount(
    map: &Map<String, Value>,
    expected_origin: &str,
    feature: &str,
) -> LoweringResult<TargetCharacteristicAmountSpec> {
    require_exact_key_set(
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
        feature,
    )?;
    require_version_field(map, "schema_version", 1, feature)?;
    require_exact_str_field(map, "kind", "scalar_effect_amount", feature)?;
    let origin = require_exact_str_field(map, "origin", expected_origin, feature)?;
    if !map.get("binding_id").unwrap().is_null() {
        return Err(LoweringError::native(format!(
            "{feature} `binding_id` must be null"
        )));
    }
    if !map.get("history_fact").unwrap().is_null() {
        return Err(LoweringError::native(format!(
            "{feature} `history_fact` must be null"
        )));
    }
    let coefficient = exact_i32(map.get("coefficient").unwrap(), "coefficient")?;
    if coefficient != 1 {
        return Err(LoweringError::native(format!(
            "{feature} expected `coefficient` = 1, got {coefficient}"
        )));
    }
    let characteristic = match map.get("characteristic").unwrap() {
        Value::Null => None,
        v => {
            let c = exact_nonempty_str(v, "characteristic")?;
            if !matches!(c, "power" | "toughness" | "mana_value") {
                return Err(LoweringError::native(format!(
                    "{feature} unsupported characteristic `{c}`"
                )));
            }
            Some(c.to_owned())
        }
    };
    Ok(TargetCharacteristicAmountSpec {
        origin,
        characteristic,
        coefficient,
    })
}

/// Parses the 10 mined `target-controller life needs the exact preceding exile and power` abilities.
pub fn parse_target_controller_life_v6(
    schema_version: u16,
    event: &str,
    active_zone: &str,
    effect_nodes: &[Value],
) -> LoweringResult<TargetControllerLifeSpec> {
    const FEATURE: &str = "target_controller_life_v6";
    require_schema_v6(schema_version, FEATURE)?;

    if effect_nodes.len() == 1 && event == "damage.dealt" && active_zone == "battlefield" {
        let life = effect_nodes[0]
            .as_object()
            .ok_or_else(|| LoweringError::native(format!("{FEATURE} node[0] must be an object")))?;
        require_exact_key_set(
            life,
            &[
                "committed_damage_dealer_subtype",
                "delta",
                "op",
                "player",
                "source",
            ],
            FEATURE,
        )?;
        require_op(life, LIFE_OP, FEATURE)?;
        let _ = require_exact_str_field(life, "source", SOURCE_SELF_TOKEN, FEATURE)?;
        let subtype = exact_nonempty_str(
            life.get("committed_damage_dealer_subtype").unwrap(),
            "committed_damage_dealer_subtype",
        )?
        .to_owned();
        let player = life
            .get("player")
            .and_then(Value::as_object)
            .ok_or_else(|| LoweringError::native(format!("{FEATURE} `player` must be an object")))?;
        require_exact_key_set(player, &["kind", "schema_version"], FEATURE)?;
        require_version_field(player, "schema_version", 2, FEATURE)?;
        let player_kind =
            require_exact_str_field(player, "kind", "damage_dealer_controller_information", FEATURE)?;
        let delta_map = life
            .get("delta")
            .and_then(Value::as_object)
            .ok_or_else(|| LoweringError::native(format!("{FEATURE} `delta` must be an object")))?;
        let scalar = parse_scalar_effect_amount(delta_map, "committed_event_amount", FEATURE)?;
        return Ok(TargetControllerLifeSpec {
            event: event.to_owned(),
            active_zone: active_zone.to_owned(),
            preceding_op: None,
            player_kind,
            target_index: None,
            delta: TargetControllerLifeDelta::Scalar(scalar),
            optional_target_result_index: None,
            committed_damage_dealer_subtype: Some(subtype),
        });
    }

    if effect_nodes.len() != 2 {
        return Err(LoweringError::native(format!(
            "{FEATURE} expects 2 effect nodes (or 1 damage.dealt life node), got {}",
            effect_nodes.len()
        )));
    }
    let prev = effect_nodes[0]
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{FEATURE} node[0] must be an object")))?;
    let prev_op = exact_nonempty_str(
        prev.get("op")
            .ok_or_else(|| LoweringError::native(format!("{FEATURE} node[0] missing `op`")))?,
        "node[0].op",
    )?;
    if !matches!(
        prev_op,
        "exile_permanent" | "move" | "destroy" | "exile_permanent_targets"
    ) {
        return Err(LoweringError::native(format!(
            "{FEATURE} unsupported preceding op `{prev_op}`"
        )));
    }

    let life = effect_nodes[1]
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{FEATURE} node[1] must be an object")))?;
    let optional_target_result_index = if has_exact_keys(life, &["op", "delta", "player"]) {
        None
    } else if has_exact_keys(life, &["op", "delta", "optional_target_result", "player"]) {
        let opt = life
            .get("optional_target_result")
            .and_then(Value::as_object)
            .ok_or_else(|| {
                LoweringError::native(format!("{FEATURE} `optional_target_result` must be an object"))
            })?;
        require_exact_key_set(opt, &["index", "schema_version"], FEATURE)?;
        require_version_field(opt, "schema_version", 1, FEATURE)?;
        Some(exact_u32(opt.get("index").unwrap(), "optional_target_result.index")?)
    } else {
        return Err(LoweringError::native(format!(
            "{FEATURE} life node has unsupported key shape"
        )));
    };
    require_op(life, LIFE_OP, FEATURE)?;

    let player = life
        .get("player")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native(format!("{FEATURE} `player` must be an object")))?;
    require_exact_key_set(player, &["index", "kind", "schema_version"], FEATURE)?;
    require_version_field(player, "schema_version", 1, FEATURE)?;
    let player_kind =
        require_exact_str_field(player, "kind", "target_controller_information", FEATURE)?;
    let target_index = exact_u32(player.get("index").unwrap(), "player.index")?;

    let delta_val = life.get("delta").unwrap();
    let delta = if delta_val.is_u64() || delta_val.is_i64() {
        let n = exact_u32(delta_val, "delta")?;
        if n == 0 {
            return Err(LoweringError::native(format!(
                "{FEATURE} fixed `delta` must be positive"
            )));
        }
        TargetControllerLifeDelta::Fixed(n)
    } else if let Some(d_map) = delta_val.as_object() {
        TargetControllerLifeDelta::Scalar(parse_scalar_effect_amount(
            d_map,
            "target_characteristic",
            FEATURE,
        )?)
    } else {
        return Err(LoweringError::native(format!(
            "{FEATURE} `delta` must be a positive integer or scalar_effect_amount object"
        )));
    };

    Ok(TargetControllerLifeSpec {
        event: event.to_owned(),
        active_zone: active_zone.to_owned(),
        preceding_op: Some(prev_op.to_owned()),
        player_kind,
        target_index: Some(target_index),
        delta,
        optional_target_result_index,
        committed_damage_dealer_subtype: None,
    })
}

// ---------------------------------------------------------------------------
// 5. Schedule turn skip (12 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", content = "value", rename_all = "snake_case")]
pub enum TurnSkipRecipient {
    SinglePlayer(String),
    PlayersSet(String),
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleTurnSkipSpec {
    pub event: String,
    pub active_zone: String,
    pub recipient: TurnSkipRecipient,
    pub boundary: String,
    pub count: u32,
    pub scope: String,
}

/// Parses the 12 mined `schedule_turn_skip lacks its exact ordered controller body` nodes.
pub fn parse_schedule_turn_skip_v6(
    schema_version: u16,
    event: &str,
    active_zone: &str,
    map: &Map<String, Value>,
) -> LoweringResult<ScheduleTurnSkipSpec> {
    const FEATURE: &str = "schedule_turn_skip_v6";
    require_schema_v6(schema_version, FEATURE)?;
    require_op(map, SCHEDULE_TURN_SKIP_OP, FEATURE)?;

    let recipient = if has_exact_keys(map, &["op", "player", "spec"]) {
        let p = exact_str(map.get("player").unwrap(), "player")?;
        if !matches!(
            p,
            TARGET_0_TOKEN | CONTROLLER_TOKEN | CONTEXT_TARGET_TOKEN
        ) {
            return Err(LoweringError::native(format!(
                "{FEATURE} unsupported `player` token `{p}`"
            )));
        }
        TurnSkipRecipient::SinglePlayer(p.to_owned())
    } else if has_exact_keys(map, &["op", "players", "spec"]) {
        let ps = exact_str(map.get("players").unwrap(), "players")?;
        if ps != "opponents" {
            return Err(LoweringError::native(format!(
                "{FEATURE} unsupported `players` selector `{ps}`"
            )));
        }
        TurnSkipRecipient::PlayersSet(ps.to_owned())
    } else {
        return Err(LoweringError::native(format!(
            "{FEATURE} requires exact keys [op, player|players, spec]"
        )));
    };

    let spec = map
        .get("spec")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native(format!("{FEATURE} `spec` must be an object")))?;
    require_exact_key_set(spec, &["boundary", "count", "scope"], FEATURE)?;
    let boundary = exact_nonempty_str(spec.get("boundary").unwrap(), "spec.boundary")?;
    if !matches!(boundary, "draw" | "untap" | "turn" | "combat") {
        return Err(LoweringError::native(format!(
            "{FEATURE} unsupported `spec.boundary` `{boundary}`"
        )));
    }
    let count = require_positive_u32(spec, "count", FEATURE)?;
    let scope = exact_nonempty_str(spec.get("scope").unwrap(), "spec.scope")?;
    if !matches!(scope, "next" | "this_turn" | "all_of_next_turn") {
        return Err(LoweringError::native(format!(
            "{FEATURE} unsupported `spec.scope` `{scope}`"
        )));
    }

    Ok(ScheduleTurnSkipSpec {
        event: event.to_owned(),
        active_zone: active_zone.to_owned(),
        recipient,
        boundary: boundary.to_owned(),
        count,
        scope: scope.to_owned(),
    })
}

// ---------------------------------------------------------------------------
// 6. move_if_in_zone shape (13 cards) & targeted (12 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MeldPairSpec {
    pub schema_version: u32,
    pub source: String,
    pub partner: String,
    pub result: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardedCardMoveSpec {
    pub card: String,
    pub from: String,
    pub destination: String,
    pub discard_destination: String,
    pub discard_owner: String,
    pub discard_zone_change_counter: String,
    pub discarded_card_madness_arrival: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub discarded_card_play_version: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub discarded_card_exile_version: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub linked_discard_exile_binding: Option<String>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EventLibraryMoveSpec {
    pub card: String,
    pub components: String,
    pub composition: String,
    pub destination: String,
    pub event_library_move_version: u32,
    pub expected_zone_change_counter: String,
    pub from: String,
    pub owner: String,
    pub position: String,
    pub shuffle: bool,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "variant", rename_all = "snake_case")]
pub enum MoveIfInZoneShapeSpec {
    DeathExile {
        death_exile_arrivals: String,
        death_exile_version: u32,
    },
    DiscardedCard(DiscardedCardMoveSpec),
    EventLibraryMove(EventLibraryMoveSpec),
    MishraAttackDrainMeld {
        version: u32,
        meld_pair: MeldPairSpec,
    },
    LaezelsAcrobaticsD20 {
        version: u32,
    },
    RedoubledStormsingerAttack {
        version: u32,
    },
    DescendantsFury {
        version: u32,
    },
    TurnControlledGraveyardExileReturnShield {
        schema_version: u32,
    },
}

/// Parses the 13 mined `move_if_in_zone shape requires an unrepresented context/zone-change Operation variant` nodes.
pub fn parse_move_if_in_zone_shape_v6(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<MoveIfInZoneShapeSpec> {
    const FEATURE: &str = "move_if_in_zone_shape_v6";
    require_schema_v6(schema_version, FEATURE)?;
    require_op(map, MOVE_IF_IN_ZONE_OP, FEATURE)?;

    if has_exact_keys(map, &["op", "death_exile_arrivals", "death_exile_version"]) {
        return Ok(MoveIfInZoneShapeSpec::DeathExile {
            death_exile_arrivals: exact_nonempty_str(
                map.get("death_exile_arrivals").unwrap(),
                "death_exile_arrivals",
            )?
            .to_owned(),
            death_exile_version: require_version_field(map, "death_exile_version", 1, FEATURE)?,
        });
    }
    if has_exact_keys(
        map,
        &[
            "op",
            "card",
            "destination",
            "discard_destination",
            "discard_owner",
            "discard_zone_change_counter",
            "discarded_card_madness_arrival",
            "discarded_card_play_version",
            "from",
        ],
    ) {
        return Ok(MoveIfInZoneShapeSpec::DiscardedCard(DiscardedCardMoveSpec {
            card: exact_nonempty_str(map.get("card").unwrap(), "card")?.to_owned(),
            from: exact_nonempty_str(map.get("from").unwrap(), "from")?.to_owned(),
            destination: exact_nonempty_str(map.get("destination").unwrap(), "destination")?
                .to_owned(),
            discard_destination: exact_nonempty_str(
                map.get("discard_destination").unwrap(),
                "discard_destination",
            )?
            .to_owned(),
            discard_owner: exact_nonempty_str(map.get("discard_owner").unwrap(), "discard_owner")?
                .to_owned(),
            discard_zone_change_counter: exact_nonempty_str(
                map.get("discard_zone_change_counter").unwrap(),
                "discard_zone_change_counter",
            )?
            .to_owned(),
            discarded_card_madness_arrival: exact_nonempty_str(
                map.get("discarded_card_madness_arrival").unwrap(),
                "discarded_card_madness_arrival",
            )?
            .to_owned(),
            discarded_card_play_version: Some(require_version_field(
                map,
                "discarded_card_play_version",
                1,
                FEATURE,
            )?),
            discarded_card_exile_version: None,
            linked_discard_exile_binding: None,
        }));
    }
    if has_exact_keys(
        map,
        &[
            "op",
            "card",
            "destination",
            "discard_destination",
            "discard_owner",
            "discard_zone_change_counter",
            "discarded_card_exile_version",
            "discarded_card_madness_arrival",
            "from",
        ],
    ) {
        return Ok(MoveIfInZoneShapeSpec::DiscardedCard(DiscardedCardMoveSpec {
            card: exact_nonempty_str(map.get("card").unwrap(), "card")?.to_owned(),
            from: exact_nonempty_str(map.get("from").unwrap(), "from")?.to_owned(),
            destination: exact_nonempty_str(map.get("destination").unwrap(), "destination")?
                .to_owned(),
            discard_destination: exact_nonempty_str(
                map.get("discard_destination").unwrap(),
                "discard_destination",
            )?
            .to_owned(),
            discard_owner: exact_nonempty_str(map.get("discard_owner").unwrap(), "discard_owner")?
                .to_owned(),
            discard_zone_change_counter: exact_nonempty_str(
                map.get("discard_zone_change_counter").unwrap(),
                "discard_zone_change_counter",
            )?
            .to_owned(),
            discarded_card_madness_arrival: exact_nonempty_str(
                map.get("discarded_card_madness_arrival").unwrap(),
                "discarded_card_madness_arrival",
            )?
            .to_owned(),
            discarded_card_play_version: None,
            discarded_card_exile_version: Some(require_version_field(
                map,
                "discarded_card_exile_version",
                1,
                FEATURE,
            )?),
            linked_discard_exile_binding: None,
        }));
    }
    if has_exact_keys(
        map,
        &[
            "op",
            "card",
            "destination",
            "discard_destination",
            "discard_owner",
            "discard_zone_change_counter",
            "discarded_card_madness_arrival",
            "from",
            "linked_discard_exile_binding",
        ],
    ) {
        return Ok(MoveIfInZoneShapeSpec::DiscardedCard(DiscardedCardMoveSpec {
            card: exact_nonempty_str(map.get("card").unwrap(), "card")?.to_owned(),
            from: exact_nonempty_str(map.get("from").unwrap(), "from")?.to_owned(),
            destination: exact_nonempty_str(map.get("destination").unwrap(), "destination")?
                .to_owned(),
            discard_destination: exact_nonempty_str(
                map.get("discard_destination").unwrap(),
                "discard_destination",
            )?
            .to_owned(),
            discard_owner: exact_nonempty_str(map.get("discard_owner").unwrap(), "discard_owner")?
                .to_owned(),
            discard_zone_change_counter: exact_nonempty_str(
                map.get("discard_zone_change_counter").unwrap(),
                "discard_zone_change_counter",
            )?
            .to_owned(),
            discarded_card_madness_arrival: exact_nonempty_str(
                map.get("discarded_card_madness_arrival").unwrap(),
                "discarded_card_madness_arrival",
            )?
            .to_owned(),
            discarded_card_play_version: None,
            discarded_card_exile_version: None,
            linked_discard_exile_binding: Some(
                exact_nonempty_str(
                    map.get("linked_discard_exile_binding").unwrap(),
                    "linked_discard_exile_binding",
                )?
                .to_owned(),
            ),
        }));
    }
    if has_exact_keys(
        map,
        &[
            "op",
            "card",
            "components",
            "composition",
            "destination",
            "event_library_move_version",
            "expected_zone_change_counter",
            "from",
            "owner",
            "position",
            "shuffle",
        ],
    ) {
        return Ok(MoveIfInZoneShapeSpec::EventLibraryMove(
            EventLibraryMoveSpec {
                card: exact_nonempty_str(map.get("card").unwrap(), "card")?.to_owned(),
                components: exact_nonempty_str(map.get("components").unwrap(), "components")?
                    .to_owned(),
                composition: exact_nonempty_str(map.get("composition").unwrap(), "composition")?
                    .to_owned(),
                destination: exact_nonempty_str(map.get("destination").unwrap(), "destination")?
                    .to_owned(),
                event_library_move_version: require_version_field(
                    map,
                    "event_library_move_version",
                    2,
                    FEATURE,
                )?,
                expected_zone_change_counter: exact_nonempty_str(
                    map.get("expected_zone_change_counter").unwrap(),
                    "expected_zone_change_counter",
                )?
                .to_owned(),
                from: exact_nonempty_str(map.get("from").unwrap(), "from")?.to_owned(),
                owner: exact_nonempty_str(map.get("owner").unwrap(), "owner")?.to_owned(),
                position: exact_nonempty_str(map.get("position").unwrap(), "position")?.to_owned(),
                shuffle: exact_bool(map.get("shuffle").unwrap(), "shuffle")?,
            },
        ));
    }
    if has_exact_keys(map, &["op", "meld_pair", "mishra_attack_drain_meld_version"]) {
        let mp = map
            .get("meld_pair")
            .and_then(Value::as_object)
            .ok_or_else(|| {
                LoweringError::native(format!("{FEATURE} `meld_pair` must be an object"))
            })?;
        require_exact_key_set(mp, &["schema_version", "source", "partner", "result"], FEATURE)?;
        return Ok(MoveIfInZoneShapeSpec::MishraAttackDrainMeld {
            version: require_version_field(map, "mishra_attack_drain_meld_version", 1, FEATURE)?,
            meld_pair: MeldPairSpec {
                schema_version: require_version_field(mp, "schema_version", 1, FEATURE)?,
                source: exact_nonempty_str(mp.get("source").unwrap(), "meld_pair.source")?
                    .to_owned(),
                partner: exact_nonempty_str(mp.get("partner").unwrap(), "meld_pair.partner")?
                    .to_owned(),
                result: exact_nonempty_str(mp.get("result").unwrap(), "meld_pair.result")?
                    .to_owned(),
            },
        });
    }
    if has_exact_keys(map, &["op", "laezels_acrobatics_d20_version"]) {
        return Ok(MoveIfInZoneShapeSpec::LaezelsAcrobaticsD20 {
            version: require_version_field(map, "laezels_acrobatics_d20_version", 1, FEATURE)?,
        });
    }
    if has_exact_keys(map, &["op", "redoubled_stormsinger_attack_version"]) {
        return Ok(MoveIfInZoneShapeSpec::RedoubledStormsingerAttack {
            version: require_version_field(
                map,
                "redoubled_stormsinger_attack_version",
                1,
                FEATURE,
            )?,
        });
    }
    if has_exact_keys(map, &["op", "descendants_fury_version"]) {
        return Ok(MoveIfInZoneShapeSpec::DescendantsFury {
            version: require_version_field(map, "descendants_fury_version", 1, FEATURE)?,
        });
    }
    if has_exact_keys(map, &["op", "replacement_shield_v1"]) {
        let shield = map
            .get("replacement_shield_v1")
            .and_then(Value::as_object)
            .ok_or_else(|| {
                LoweringError::native(format!(
                    "{FEATURE} `replacement_shield_v1` must be an object"
                ))
            })?;
        require_exact_key_set(shield, &["kind", "schema_version"], FEATURE)?;
        let _ = require_exact_str_field(
            shield,
            "kind",
            "turn_controlled_graveyard_exile_return",
            FEATURE,
        )?;
        let sv = require_version_field(shield, "schema_version", 1, FEATURE)?;
        return Ok(MoveIfInZoneShapeSpec::TurnControlledGraveyardExileReturnShield {
            schema_version: sv,
        });
    }

    Err(LoweringError::native(format!(
        "{FEATURE} unsupported move_if_in_zone shape"
    )))
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "variant", rename_all = "snake_case")]
pub enum MoveIfInZoneTargetedSpec {
    PermanentHaunt {
        card: String,
        version: u32,
    },
    DeathExile {
        death_exile_arrivals: String,
        death_exile_version: u32,
    },
    ZoyowasJustice {
        version: u32,
    },
    UnblockedAttackerDamageRedirectShield {
        schema_version: u32,
        source: String,
        target: String,
    },
    CommandTheDreadhorde {
        version: u32,
    },
    OptionalDeathExileOwnedReturn {
        card: String,
        version: u32,
    },
}

/// Parses the 12 mined `source-bound move_if_in_zone does not accept announced targets` nodes.
pub fn parse_move_if_in_zone_targeted_v6(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<MoveIfInZoneTargetedSpec> {
    const FEATURE: &str = "move_if_in_zone_targeted_v6";
    require_schema_v6(schema_version, FEATURE)?;
    require_op(map, MOVE_IF_IN_ZONE_OP, FEATURE)?;

    if has_exact_keys(map, &["op", "card", "permanent_haunt_version"]) {
        return Ok(MoveIfInZoneTargetedSpec::PermanentHaunt {
            card: require_exact_str_field(map, "card", TARGET_0_TOKEN, FEATURE)?,
            version: require_version_field(map, "permanent_haunt_version", 1, FEATURE)?,
        });
    }
    if has_exact_keys(map, &["op", "death_exile_arrivals", "death_exile_version"]) {
        return Ok(MoveIfInZoneTargetedSpec::DeathExile {
            death_exile_arrivals: exact_nonempty_str(
                map.get("death_exile_arrivals").unwrap(),
                "death_exile_arrivals",
            )?
            .to_owned(),
            death_exile_version: require_version_field(map, "death_exile_version", 1, FEATURE)?,
        });
    }
    if has_exact_keys(map, &["op", "zoyowas_justice_version"]) {
        return Ok(MoveIfInZoneTargetedSpec::ZoyowasJustice {
            version: require_version_field(map, "zoyowas_justice_version", 1, FEATURE)?,
        });
    }
    if has_exact_keys(map, &["op", "replacement_shield_v1", "source", "target"]) {
        let shield = map
            .get("replacement_shield_v1")
            .and_then(Value::as_object)
            .ok_or_else(|| {
                LoweringError::native(format!(
                    "{FEATURE} `replacement_shield_v1` must be an object"
                ))
            })?;
        require_exact_key_set(shield, &["kind", "schema_version"], FEATURE)?;
        let _ = require_exact_str_field(
            shield,
            "kind",
            "unblocked_attacker_damage_redirect",
            FEATURE,
        )?;
        return Ok(
            MoveIfInZoneTargetedSpec::UnblockedAttackerDamageRedirectShield {
                schema_version: require_version_field(shield, "schema_version", 1, FEATURE)?,
                source: require_exact_str_field(map, "source", SOURCE_SELF_TOKEN, FEATURE)?,
                target: require_exact_str_field(map, "target", TARGET_0_TOKEN, FEATURE)?,
            },
        );
    }
    if has_exact_keys(map, &["op", "command_the_dreadhorde_version"]) {
        return Ok(MoveIfInZoneTargetedSpec::CommandTheDreadhorde {
            version: require_version_field(map, "command_the_dreadhorde_version", 1, FEATURE)?,
        });
    }
    if has_exact_keys(
        map,
        &["op", "card", "optional_death_exile_owned_return_version"],
    ) {
        return Ok(MoveIfInZoneTargetedSpec::OptionalDeathExileOwnedReturn {
            card: require_exact_str_field(map, "card", TARGET_0_TOKEN, FEATURE)?,
            version: require_version_field(
                map,
                "optional_death_exile_owned_return_version",
                1,
                FEATURE,
            )?,
        });
    }

    Err(LoweringError::native(format!(
        "{FEATURE} unsupported targeted move_if_in_zone shape"
    )))
}

// ---------------------------------------------------------------------------
// 7. resolve_stack_counter_followup schema_version 3 (11 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterFollowupV3Result {
    ProliferateAtMostThree,
    Thopter,
    NextPrecombatColors,
    Ooze,
    NextMainColorless,
    Draw,
    Treasure,
    SourcePlusOneCounters,
    Energy,
    ControllerLife,
    HandCast,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterFollowupV3Spec {
    pub schema_version: u32,
    pub stack: String,
    pub result: CounterFollowupV3Result,
}

/// Parses the 11 mined `resolve_stack_counter_followup` schema_version 3 nodes.
pub fn parse_counter_followup_v3(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<CounterFollowupV3Spec> {
    const FEATURE: &str = "resolve_stack_counter_followup_v3";
    require_schema_v6(schema_version, FEATURE)?;
    require_exact_key_set(map, &["op", "result", "schema_version", "stack"], FEATURE)?;
    require_op(map, COUNTER_FOLLOWUP_OP, FEATURE)?;

    let sv = require_version_field(map, "schema_version", 3, FEATURE)?;
    let stack = require_exact_str_field(map, "stack", TARGET_0_TOKEN, FEATURE)?;
    let result_str = exact_nonempty_str(map.get("result").unwrap(), "result")?;
    let result = match result_str {
        "proliferate_at_most_three" => CounterFollowupV3Result::ProliferateAtMostThree,
        "thopter" => CounterFollowupV3Result::Thopter,
        "next_precombat_colors" => CounterFollowupV3Result::NextPrecombatColors,
        "ooze" => CounterFollowupV3Result::Ooze,
        "next_main_colorless" => CounterFollowupV3Result::NextMainColorless,
        "draw" => CounterFollowupV3Result::Draw,
        "treasure" => CounterFollowupV3Result::Treasure,
        "source_plus_one_counters" => CounterFollowupV3Result::SourcePlusOneCounters,
        "energy" => CounterFollowupV3Result::Energy,
        "controller_life" => CounterFollowupV3Result::ControllerLife,
        "hand_cast" => CounterFollowupV3Result::HandCast,
        other => {
            return Err(LoweringError::native(format!(
                "{FEATURE} unsupported result `{other}`"
            )));
        }
    };

    Ok(CounterFollowupV3Spec {
        schema_version: sv,
        stack,
        result,
    })
}

// ---------------------------------------------------------------------------
// Unit tests (5 focused tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn allocated_and_divided_damage_strict_roundtrip() {
        let targets = json!({
            "damage_allocation": { "schema_version": 1, "total": 2 },
            "groups": [{
                "categories": ["player", "permanent"],
                "max": 2,
                "min": 1,
                "predicate": "damageable",
                "zones": ["player", "battlefield"]
            }]
        });
        let nodes = vec![
            json!({
                "amount": 2,
                "announced_allocation": true,
                "op": "damage_fixed_set",
                "source": "$source"
            }),
            json!({
                "count": 1,
                "op": "draw",
                "player": "$controller",
                "private": true
            }),
        ];
        let spec = parse_allocated_damage_body_v6(
            6,
            "resolve",
            "stack",
            targets.as_object().unwrap(),
            &nodes,
        )
        .unwrap();
        assert_eq!(spec.total, 2);
        assert!(spec.trailing_draw.is_some());
        let rt: AllocatedDamageBodySpec =
            serde_json::from_str(&serde_json::to_string(&spec).unwrap()).unwrap();
        assert_eq!(rt, spec);
        assert!(
            parse_allocated_damage_body_v6(
                5,
                "resolve",
                "stack",
                targets.as_object().unwrap(),
                &nodes
            )
            .is_err()
        );

        let div_targets = json!({
            "damage_allocation": { "schema_version": 1, "total": 5 },
            "groups": [{
                "categories": ["permanent"],
                "combat_state": "attacking",
                "max": 5,
                "min": 0,
                "types_any": ["creature"],
                "zones": ["battlefield"]
            }]
        });
        let div_node = json!({
            "amount": 5,
            "announced_allocation": true,
            "op": "damage_fixed_set",
            "source": "$source"
        });
        let div = parse_divided_damage_group_bounds_v6(
            6,
            div_targets.as_object().unwrap(),
            div_node.as_object().unwrap(),
        )
        .unwrap();
        assert_eq!(div.group.min, 0);
        assert_eq!(div.group.max, 5);
    }

    #[test]
    fn context_lose_life_validates_event_and_unknown_keys() {
        let def_node = json!({
            "amount": 3,
            "op": "lose_life",
            "player": "$context.defending_player"
        });
        let spec = parse_context_lose_life_v6(
            6,
            "creature.becomes_blocked",
            "battlefield",
            def_node.as_object().unwrap(),
        )
        .unwrap();
        assert_eq!(spec.recipient, ContextLoseLifeRecipient::DefendingPlayer);
        assert!(
            parse_context_lose_life_v6(
                6,
                "spell.cast",
                "battlefield",
                def_node.as_object().unwrap()
            )
            .is_err()
        );

        let player_node = json!({
            "amount": 2,
            "op": "lose_life",
            "player": "$context.player"
        });
        let p_spec = parse_context_lose_life_v6(
            6,
            "card.drawn",
            "battlefield",
            player_node.as_object().unwrap(),
        )
        .unwrap();
        assert_eq!(p_spec.recipient, ContextLoseLifeRecipient::EventPlayer);
        let extra = json!({
            "amount": 2,
            "op": "lose_life",
            "player": "$context.player",
            "extra": true
        });
        assert!(
            parse_context_lose_life_v6(6, "card.drawn", "battlefield", extra.as_object().unwrap())
                .is_err()
        );
    }

    #[test]
    fn target_controller_life_handles_fixed_and_scalar_deltas() {
        let nodes = vec![
            json!({ "card": "$target.0", "op": "move", "destination": "library", "position": "bottom" }),
            json!({
                "delta": {
                    "binding_id": null,
                    "characteristic": "toughness",
                    "coefficient": 1,
                    "history_fact": null,
                    "kind": "scalar_effect_amount",
                    "origin": "target_characteristic",
                    "schema_version": 1
                },
                "op": "life",
                "player": {
                    "index": 0,
                    "kind": "target_controller_information",
                    "schema_version": 1
                }
            }),
        ];
        let spec = parse_target_controller_life_v6(6, "resolve", "stack", &nodes).unwrap();
        assert_eq!(spec.preceding_op.as_deref(), Some("move"));
        assert!(matches!(spec.delta, TargetControllerLifeDelta::Scalar(_)));
        let rt: TargetControllerLifeSpec =
            serde_json::from_str(&serde_json::to_string(&spec).unwrap()).unwrap();
        assert_eq!(rt, spec);
        assert!(parse_target_controller_life_v6(5, "resolve", "stack", &nodes).is_err());
    }

    #[test]
    fn schedule_turn_skip_covers_single_and_opponents() {
        let single = json!({
            "op": "schedule_turn_skip",
            "player": "$target.0",
            "spec": { "boundary": "combat", "count": 1, "scope": "all_of_next_turn" }
        });
        let s_spec =
            parse_schedule_turn_skip_v6(6, "resolve", "stack", single.as_object().unwrap())
                .unwrap();
        assert_eq!(
            s_spec.recipient,
            TurnSkipRecipient::SinglePlayer("$target.0".to_owned())
        );

        let opp = json!({
            "op": "schedule_turn_skip",
            "players": "opponents",
            "spec": { "boundary": "untap", "count": 1, "scope": "next" }
        });
        let o_spec = parse_schedule_turn_skip_v6(
            6,
            "permanent.turned_face_up",
            "battlefield",
            opp.as_object().unwrap(),
        )
        .unwrap();
        assert_eq!(
            o_spec.recipient,
            TurnSkipRecipient::PlayersSet("opponents".to_owned())
        );
    }

    #[test]
    fn move_if_in_zone_and_counter_followup_v3_strict_validation() {
        let shape = json!({
            "op": "move_if_in_zone",
            "replacement_shield_v1": {
                "kind": "turn_controlled_graveyard_exile_return",
                "schema_version": 1
            }
        });
        let shape_spec = parse_move_if_in_zone_shape_v6(6, shape.as_object().unwrap()).unwrap();
        assert_eq!(
            shape_spec,
            MoveIfInZoneShapeSpec::TurnControlledGraveyardExileReturnShield {
                schema_version: 1
            }
        );

        let targeted = json!({
            "card": "$target.0",
            "op": "move_if_in_zone",
            "permanent_haunt_version": 1
        });
        let tgt_spec = parse_move_if_in_zone_targeted_v6(6, targeted.as_object().unwrap()).unwrap();
        assert_eq!(
            tgt_spec,
            MoveIfInZoneTargetedSpec::PermanentHaunt {
                card: "$target.0".to_owned(),
                version: 1
            }
        );

        let cf = json!({
            "op": "resolve_stack_counter_followup",
            "result": "next_main_colorless",
            "schema_version": 3,
            "stack": "$target.0"
        });
        let cf_spec = parse_counter_followup_v3(6, cf.as_object().unwrap()).unwrap();
        assert_eq!(cf_spec.result, CounterFollowupV3Result::NextMainColorless);
        let rt: CounterFollowupV3Spec =
            serde_json::from_str(&serde_json::to_string(&cf_spec).unwrap()).unwrap();
        assert_eq!(rt, cf_spec);

        let bad_cf = json!({
            "op": "resolve_stack_counter_followup",
            "result": "next_main_colorless",
            "schema_version": 2,
            "stack": "$target.0"
        });
        assert!(parse_counter_followup_v3(6, bad_cf.as_object().unwrap()).is_err());
    }
}
