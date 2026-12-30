//! Standalone Wave 9 lowering helpers for life, draw, drain, and discard opcodes.
//!
//! Mined from `np_project_v6_wave5/results.jsonl` + `np_project_v6_wave6/results.jsonl`
//! + `corpus_enriched_jsonl`.
//! Every public helper matches the `OPCODE_TABLE` `Handler` signature in
//! `super::instructions`:
//! ```ignore
//! fn(
//!     &LoweringContext<'_>,
//!     &Map<String, Value>,
//!     &[TargetRequirement],
//!     &mut Vec<TokenDefinition>,
//! ) -> LoweringResult<Operation>
//! ```
//!
//! Lowers every shape representable on existing `Operation::*` variants without
//! introducing mirror structs or altering existing files, and fails closed with
//! explicit gap diagnostics on unrepresented shapes.
//!
//! ## Top wave5 blocked families covered
//! - `life` (`delta` dynamic -> [`Operation::GainLifeAmount`] for `$controller`;
//!   163 blocked findings in wave5)
//! - `draw` (`count` dynamic -> [`Operation::DrawAmount`] for `$controller`,
//!   `player: "$target.0"` fixed count -> [`Operation::DrawFor`];
//!   139 dynamic + 62 player findings in wave5)
//! - `draw_each_player` (`count` dynamic -> [`Operation::DrawEachPlayerAmount`];
//!   fixed `players: ["$controller", "$target.0"]` -> [`Operation::Sequence`])
//! - `lose_life` (`scope: "each_opponent"`, `player: "$controller" | "$target.0"`
//!   with fixed or dynamic `AmountExpr` -> [`Operation::LifeBatch`])
//! - `drain_each_opponent` / `drain_opponent` (fixed or dynamic `AmountExpr` ->
//!   [`Operation::LifeBatch`] with [`CompanionGain::Simultaneous`])
//! - `discard_whole_hands` / `discard_hands` -> [`Operation::DiscardHands`]
//! - Explicit fail-closed gap handlers for `set_life_total`,
//!   `discard_hands_then_draw`, `exchange_two_life_totals`,
//!   `exchange_life_and_source_characteristic`, `loot`, and `rummage`.

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::Operation;
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::artifacts::recipient::{CompanionGain, LifeBatch, RecipientRef};
use crate::game::artifacts::TokenDefinition;

use super::context::{LoweringContext, LoweringError, LoweringResult};
use super::quantities::lower_amount_with_bindings;

fn err(message: impl Into<String>) -> LoweringError {
    LoweringError::native(message)
}

fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("unexpected key `{key}` in {label}")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required key `{key}` in {label}")));
        }
    }
    Ok(())
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_str()
        .ok_or_else(|| err(format!("{label}.{key} must be a string")))
}

fn req_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_bool()
        .ok_or_else(|| err(format!("{label}.{key} must be a boolean")))
}

fn req_field<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))
}

fn as_positive_u32(val: &Value) -> Option<u32> {
    let n = val.as_u64()?;
    if n == 0 || n > u64::from(i32::MAX as u32) {
        None
    } else {
        Some(n as u32)
    }
}

fn require_announced_x(ctx: &LoweringContext<'_>) -> LoweringResult<()> {
    if !ctx
        .record
        .mana_cost
        .as_deref()
        .is_some_and(|cost| cost.contains("{X}"))
    {
        return Err(err("announced X amount requires an {X} printed mana cost"));
    }
    Ok(())
}

fn validate_dynamic_amount(
    ctx: &LoweringContext<'_>,
    amount: &AmountExpr,
    label: &str,
) -> LoweringResult<()> {
    match amount {
        AmountExpr::Fixed(_)
        | AmountExpr::SourceStat { .. }
        | AmountExpr::PublicQuery { .. } => Ok(()),
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => require_announced_x(ctx),
        AmountExpr::Adjusted { expr, .. } => validate_dynamic_amount(ctx, expr, label),
        AmountExpr::Captured(other) => Err(err(format!(
            "{label} captured binding `{other:?}` is not supported by this lowering path"
        ))),
    }
}

fn lower_dynamic_amount(
    ctx: &LoweringContext<'_>,
    raw: &Value,
    label: &str,
) -> LoweringResult<AmountExpr> {
    let amount = lower_amount_with_bindings(raw, None, None, ctx.schema_version)?;
    if matches!(amount, AmountExpr::Fixed(n) if n <= 0) {
        return Err(err(format!("{label} fixed amount must be positive")));
    }
    validate_dynamic_amount(ctx, &amount, label)?;
    Ok(amount)
}

fn is_single_player_target(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
    )
}

fn is_single_object_or_stack_target(targets: &[TargetRequirement]) -> bool {
    matches!(
        targets,
        [target] if !target.is_player() && (target.is_battlefield_object() || target.is_stack())
    )
}

fn reject_unrepresented_amount_kind(raw: &Value, label: &str) -> LoweringResult<()> {
    if let Some(obj) = raw.as_object() {
        if let Some(kind) = obj.get("kind").and_then(Value::as_str) {
            match kind {
                "half_quantity"
                | "third_quantity"
                | "per_player_public_query_life_loss_amount"
                | "source_entry_x_amount"
                | "existing_named_counter_count"
                | "target_player_public_query_amount"
                | "current_turn_spell_count_life" => {
                    return Err(err(format!(
                        "{label} amount kind `{kind}` is not yet representable in AmountExpr"
                    )));
                }
                "scalar_effect_amount" => match obj.get("origin").and_then(Value::as_str) {
                    Some("committed_event_amount")
                    | Some("event_object_characteristic")
                    | Some("public_characteristic_aggregate")
                    | Some("cast_mana_color_count") => {
                        return Err(err(format!(
                            "{label} scalar origin `{}` is not yet representable in AmountExpr",
                            obj["origin"].as_str().unwrap_or("")
                        )));
                    }
                    _ => {}
                },
                _ => {}
            }
        }
    }
    Ok(())
}

// ============================================================================
// 1. life -> Operation::GainLife | Operation::GainLifeAmount
// ============================================================================

/// Lower `life` into [`Operation::GainLife`] (fixed positive `delta`) or
/// [`Operation::GainLifeAmount`] (V6 dynamic `delta` for `$controller`).
///
/// Fails closed on:
/// - `player: "$target.0"` (admission currently restricts `GainLifeAmount` to
///   `RecipientRef::Controller` or Swords `TargetController`)
/// - `player` object refs (`target_controller_information` belongs to the
///   exact 2-instruction Swords exile path in `instructions::lower_life`)
/// - unrepresented `delta` origins (`committed_event_amount`,
///   `event_object_characteristic`, `public_characteristic_aggregate`).
pub fn lower_life_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("public_life_gain_version") {
        let scope = map
            .get("scope")
            .and_then(Value::as_str)
            .unwrap_or("unknown");
        return Err(err(format!(
            "scoped public life gain (`scope: \"{scope}\"`) requires multi-player GainLifeAmount admission"
        )));
    }
    require_exact_keys(map, &["op", "player", "delta"], "life")?;
    if req_str(map, "op", "life")? != "life" {
        return Err(err("life op mismatch"));
    }

    let player = req_field(map, "player", "life")?;
    if player.is_object() {
        return Err(err(
            "life with object `player` requires the exact preceding exile_permanent and scalar target power",
        ));
    }
    let player_str = player
        .as_str()
        .ok_or_else(|| err("life.player must be a string"))?;
    match player_str {
        "$controller" => {}
        "$target.0" => {
            return Err(err(
                "targeted life gain (`player: \"$target.0\"`) requires RecipientRef::AnnouncedTarget admission in GainLifeAmount",
            ));
        }
        other => {
            return Err(err(format!(
                "life requires `$controller`, got `{other}`"
            )));
        }
    }

    let bounded = if ctx.schema_version == 1 {
        targets.is_empty()
    } else {
        targets.len() <= 1
    };
    if !bounded {
        return Err(err("life gain requires `$controller` and bounded target scope"));
    }

    let delta = req_field(map, "delta", "life")?;
    if let Some(amount) = as_positive_u32(delta) {
        return Ok(Operation::GainLife { amount });
    }

    if ctx.schema_version < 6 {
        return Err(err("dynamic life `delta` requires schema version 6+"));
    }
    reject_unrepresented_amount_kind(delta, "life.delta")?;
    let amount = lower_dynamic_amount(ctx, delta, "life.delta")?;
    Ok(Operation::GainLifeAmount {
        amount,
        recipient: RecipientRef::Controller,
    })
}

// ============================================================================
// 2. draw -> Operation::Draw | Operation::DrawAmount | Operation::DrawFor
// ============================================================================

/// Lower `draw` into:
/// - [`Operation::Draw`] for `$controller` with fixed positive `count`
/// - [`Operation::DrawAmount`] for `$controller` with V6 dynamic `count`
/// - [`Operation::DrawFor`] for `$target.0` with V6 fixed positive `count`
///   and one announced player/opponent target.
///
/// Fails closed on `$context.player`, `$context.controller`, `$target_group.*`,
/// dynamic targeted draw, and unrepresented `count` descriptors.
pub fn lower_draw_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "player", "count", "private"], "draw")?;
    if req_str(map, "op", "draw")? != "draw" {
        return Err(err("draw op mismatch"));
    }
    if !req_bool(map, "private", "draw")? {
        return Err(err("draw instruction requires `private: true`"));
    }

    let player = req_field(map, "player", "draw")?;
    if player.is_object() {
        return Err(err(
            "draw with object `player` requires the exact preceding nonland exile_permanent path",
        ));
    }
    let player_str = player
        .as_str()
        .ok_or_else(|| err("draw.player must be a string"))?;
    let count_val = req_field(map, "count", "draw")?;

    match player_str {
        "$controller" => {
            let bounded = if ctx.schema_version == 1 {
                targets.is_empty()
            } else {
                targets.len() <= 1
            };
            if !bounded {
                return Err(err("draw requires `$controller` and bounded target scope"));
            }
            if let Some(amount) = as_positive_u32(count_val) {
                return Ok(Operation::Draw { amount });
            }
            if ctx.schema_version < 6 {
                return Err(err("dynamic draw `count` requires schema version 6+"));
            }
            reject_unrepresented_amount_kind(count_val, "draw.count")?;
            let amount = lower_dynamic_amount(ctx, count_val, "draw.count")?;
            Ok(Operation::DrawAmount { amount })
        }
        "$target.0" => {
            if ctx.schema_version < 6 {
                return Err(err("targeted draw (`$target.0`) requires schema version 6+"));
            }
            if !is_single_player_target(targets) {
                return Err(err(
                    "targeted draw (`$target.0`) requires one announced player or opponent target",
                ));
            }
            if count_val.is_object() {
                reject_unrepresented_amount_kind(count_val, "draw.count")?;
                return Err(err(
                    "dynamic targeted draw (`$target.0`) requires a new Operation::DrawForAmount variant",
                ));
            }
            let amount = as_positive_u32(count_val).ok_or_else(|| {
                err("targeted draw (`$target.0`) requires a positive fixed integer `count`")
            })?;
            Ok(Operation::DrawFor {
                amount,
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            })
        }
        other => Err(err(format!(
            "draw player binding `{other}` is not yet supported"
        ))),
    }
}

// ============================================================================
// 3. draw_each_player -> DrawEachPlayer | DrawEachPlayerAmount | Sequence
// ============================================================================

/// Lower `draw_each_player` into:
/// - [`Operation::DrawEachPlayer`] (fixed positive `count`, empty targets)
/// - [`Operation::DrawEachPlayerAmount`] (dynamic `count`, empty targets)
/// - [`Operation::Sequence`] of `Draw` + `DrawFor` when `players` is
///   `["$controller", "$target.0"]` with one `OpponentPlayer` target.
pub fn lower_draw_each_player_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("draw_each_player requires schema version 6+"));
    }
    if req_str(map, "op", "draw_each_player")? != "draw_each_player" {
        return Err(err("draw_each_player op mismatch"));
    }

    if map.contains_key("scope") {
        let scope = req_str(map, "scope", "draw_each_player")?;
        return match scope {
            "controller_opponents" | "controller_and_opponents" => Err(err(format!(
                "draw_each_player scope `{scope}` requires Operation::DrawFor with RecipientRef::Opponents admission in effects/admission.rs"
            ))),
            _ => Err(err(format!(
                "draw_each_player scope `{scope}` is not yet representable on Operation::DrawEachPlayer"
            ))),
        };
    }
    if map.contains_key("creature_control_draw_query")
        || map.contains_key("controls_permanent_named")
    {
        return Err(err(
            "conditional draw_each_player predicate is not yet supported",
        ));
    }

    if let Some(private_val) = map.get("private") {
        if private_val.as_bool() != Some(true) {
            return Err(err("draw_each_player requires `private: true` when specified"));
        }
    }
    for key in map.keys() {
        if !matches!(key.as_str(), "op" | "count" | "players" | "private") {
            return Err(err(format!(
                "draw_each_player field `{key}` is not supported"
            )));
        }
    }

    let count_val = req_field(map, "count", "draw_each_player")?;
    let has_players = map.contains_key("players");

    if !has_players && targets.is_empty() {
        if let Some(amount) = as_positive_u32(count_val) {
            return Ok(Operation::DrawEachPlayer { amount });
        }
        reject_unrepresented_amount_kind(count_val, "draw_each_player.count")?;
        let amount = lower_dynamic_amount(ctx, count_val, "draw_each_player.count")?;
        return Ok(Operation::DrawEachPlayerAmount { amount });
    }

    if has_players {
        let players = req_field(map, "players", "draw_each_player")?;
        if let Some(player_str) = players.as_str() {
            if player_str == "$targets" {
                return Err(err(
                    "draw_each_player with `players: \"$targets\"` is not yet supported",
                ));
            }
            if player_str.starts_with("$target_group.") {
                return Err(err(format!(
                    "draw_each_player with `players: \"{player_str}\"` requires Operation::DrawFor with RecipientRef::AnnouncedPlayerSet admission in effects/admission.rs"
                )));
            }
        }
        let arr = players
            .as_array()
            .ok_or_else(|| err("draw_each_player.players must be an array"))?;
        match arr
            .iter()
            .map(Value::as_str)
            .collect::<Option<Vec<_>>>()
            .as_deref()
        {
            Some(["$controller"]) if targets.len() <= 1 => {
                if let Some(amount) = as_positive_u32(count_val) {
                    return Ok(Operation::Draw { amount });
                }
                reject_unrepresented_amount_kind(count_val, "draw_each_player.count")?;
                let amount = lower_dynamic_amount(ctx, count_val, "draw_each_player.count")?;
                return Ok(Operation::DrawAmount { amount });
            }
            Some(["$target.0"]) if is_single_player_target(targets) => {
                if count_val.is_object() {
                    reject_unrepresented_amount_kind(count_val, "draw_each_player.count")?;
                    return Err(err(
                        "dynamic targeted draw_each_player requires a new Operation::DrawForAmount variant",
                    ));
                }
                let amount = as_positive_u32(count_val).ok_or_else(|| {
                    err("targeted draw_each_player requires a positive fixed integer `count`")
                })?;
                return Ok(Operation::DrawFor {
                    amount,
                    recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                });
            }
            Some(["$controller", "$target.0"]) if is_single_player_target(targets) => {
                if count_val.is_object() {
                    reject_unrepresented_amount_kind(count_val, "draw_each_player.count")?;
                    return Err(err(
                        "dynamic two-player draw_each_player requires a new Operation::DrawForAmount variant",
                    ));
                }
                let amount = as_positive_u32(count_val).ok_or_else(|| {
                    err("two-player draw_each_player requires a positive fixed integer `count`")
                })?;
                return Ok(Operation::Sequence {
                    body: vec![
                        Operation::Draw { amount },
                        Operation::DrawFor {
                            amount,
                            recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                        },
                    ],
                });
            }
            Some(["$target.0", "$controller"]) if is_single_player_target(targets) => {
                if count_val.is_object() {
                    reject_unrepresented_amount_kind(count_val, "draw_each_player.count")?;
                    return Err(err(
                        "dynamic two-player draw_each_player requires a new Operation::DrawForAmount variant",
                    ));
                }
                let amount = as_positive_u32(count_val).ok_or_else(|| {
                    err("two-player draw_each_player requires a positive fixed integer `count`")
                })?;
                return Ok(Operation::Sequence {
                    body: vec![
                        Operation::DrawFor {
                            amount,
                            recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                        },
                        Operation::Draw { amount },
                    ],
                });
            }
            _ => {}
        }
    }

    Err(err(
        "draw_each_player uses an unrepresented player scope or target binding",
    ))
}

// ============================================================================
// 4. lose_life -> Operation::LifeBatch
// ============================================================================

/// Lower `lose_life` into [`Operation::LifeBatch`] with [`CompanionGain::None`].
///
/// Supports `scope: "each_opponent"` ([`RecipientRef::Opponents`]) and
/// `scope: "all_active_players"` ([`RecipientRef::AllPlayers`]) on schema v6+
/// with empty target scope, `player: "$controller"` / `"$target.0"`, plus
/// `player: "$target.current_controller.0"` and `target_controller_information`
/// (`index: 0, schema_version: 1`) -> [`RecipientRef::TargetController`] for a
/// single non-player battlefield object or stack target.
///
/// Fails closed with exact gap messages for other object `player` bindings
/// (e.g., `occurrence_controller_information`), context bindings, and
/// unrepresented `amount.kind` (`half_quantity`, `third_quantity`,
/// `per_player_public_query_life_loss_amount`,
/// `target_player_public_query_amount`, `current_turn_spell_count_life`).
pub fn lower_lose_life_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("lose_life requires schema version 6+"));
    }
    if req_str(map, "op", "lose_life")? != "lose_life" {
        return Err(err("lose_life op mismatch"));
    }

    if map.contains_key("scope") {
        require_exact_keys(map, &["op", "scope", "amount"], "lose_life")?;
        let scope = req_str(map, "scope", "lose_life")?;
        let losers = match scope {
            "each_opponent" => RecipientRef::Opponents,
            "all_active_players" => RecipientRef::AllPlayers,
            _ => {
                return Err(err(format!(
                    "lose_life scope `{scope}` with {} target(s) is not supported",
                    targets.len()
                )));
            }
        };
        if !targets.is_empty() {
            return Err(err(format!(
                "lose_life scope `{scope}` with {} target(s) is not supported",
                targets.len()
            )));
        }
        let amount_val = req_field(map, "amount", "lose_life")?;
        reject_unrepresented_amount_kind(amount_val, "lose_life.amount")?;
        let amount = lower_dynamic_amount(ctx, amount_val, "lose_life.amount")?;
        return Ok(Operation::LifeBatch {
            batch: LifeBatch {
                amount,
                losers,
                gain: CompanionGain::None,
            },
        });
    }

    require_exact_keys(map, &["op", "player", "amount"], "lose_life")?;
    let player_val = req_field(map, "player", "lose_life")?;
    let losers = if let Some(player_obj) = player_val.as_object() {
        let kind = player_obj
            .get("kind")
            .and_then(Value::as_str)
            .unwrap_or("unknown");
        if kind != "target_controller_information" {
            return Err(err(format!(
                "lose_life with object player kind `{kind}` requires runtime RecipientRef binding"
            )));
        }
        require_exact_keys(
            player_obj,
            &["index", "kind", "schema_version"],
            "lose_life.player",
        )?;
        if player_obj.get("schema_version").and_then(Value::as_u64) != Some(1) {
            return Err(err(
                "lose_life.player target_controller_information requires `schema_version: 1`",
            ));
        }
        if player_obj.get("index").and_then(Value::as_u64) != Some(0) {
            return Err(err(
                "lose_life.player target_controller_information requires `index: 0`",
            ));
        }
        if !is_single_object_or_stack_target(targets) {
            return Err(err(
                "lose_life target_controller_information requires one non-player object or stack target",
            ));
        }
        RecipientRef::TargetController { slot: 0 }
    } else {
        let player_str = player_val
            .as_str()
            .ok_or_else(|| err("lose_life.player must be a string"))?;
        match player_str {
            "$controller" => {
                if targets.len() > 1 {
                    return Err(err(
                        "controller lose_life supports at most one parent target slot",
                    ));
                }
                RecipientRef::Controller
            }
            "$target.0" => {
                if !is_single_player_target(targets) {
                    return Err(err(
                        "targeted lose_life requires one announced player target",
                    ));
                }
                RecipientRef::AnnouncedTarget { slot: 0 }
            }
            "$target.current_controller.0" => {
                if !is_single_object_or_stack_target(targets) {
                    return Err(err(
                        "lose_life for `$target.current_controller.0` requires one non-player object or stack target",
                    ));
                }
                RecipientRef::TargetController { slot: 0 }
            }
            "$context.player"
            | "$context.defending_player"
            | "$context.previous_controller"
            | "$context.controller"
            | "$context.target" => {
                return Err(err(format!(
                    "lose_life context player binding `{player_str}` requires runtime RecipientRef binding"
                )));
            }
            other => {
                return Err(err(format!(
                    "lose_life player binding `{other}` is not supported"
                )));
            }
        }
    };

    let amount_val = req_field(map, "amount", "lose_life")?;
    reject_unrepresented_amount_kind(amount_val, "lose_life.amount")?;
    let amount = lower_dynamic_amount(ctx, amount_val, "lose_life.amount")?;
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount,
            losers,
            gain: CompanionGain::None,
        },
    })
}

// ============================================================================
// 5. drain_each_opponent / drain_opponent -> Operation::LifeBatch
// ============================================================================

/// Lower `drain_each_opponent` into [`Operation::LifeBatch`] with
/// [`CompanionGain::Simultaneous`], supporting both fixed and dynamic
/// [`AmountExpr`] values.
pub fn lower_drain_each_opponent_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("drain_each_opponent requires schema version 6+"));
    }
    require_exact_keys(map, &["op", "amount"], "drain_each_opponent")?;
    if req_str(map, "op", "drain_each_opponent")? != "drain_each_opponent" {
        return Err(err("drain_each_opponent op mismatch"));
    }
    if !targets.is_empty() {
        return Err(err("drain_each_opponent cannot bind additional targets"));
    }
    let amount_val = req_field(map, "amount", "drain_each_opponent")?;
    reject_unrepresented_amount_kind(amount_val, "drain_each_opponent.amount")?;
    let amount = lower_dynamic_amount(ctx, amount_val, "drain_each_opponent.amount")?;
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount: amount.clone(),
            losers: RecipientRef::Opponents,
            gain: CompanionGain::Simultaneous {
                amount,
                recipient: RecipientRef::Controller,
            },
        },
    })
}

/// Lower `drain_opponent` into [`Operation::LifeBatch`] with
/// [`CompanionGain::Simultaneous`], supporting both fixed and dynamic
/// [`AmountExpr`] values.
pub fn lower_drain_opponent_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("drain_opponent requires schema version 6+"));
    }
    require_exact_keys(map, &["op", "target", "amount"], "drain_opponent")?;
    if req_str(map, "op", "drain_opponent")? != "drain_opponent" {
        return Err(err("drain_opponent op mismatch"));
    }
    if req_str(map, "target", "drain_opponent")? != "$target.0" {
        return Err(err("drain_opponent requires `target: \"$target.0\"`"));
    }
    if !is_single_player_target(targets) {
        return Err(err(
            "drain_opponent requires one announced player or opponent target",
        ));
    }
    let amount_val = req_field(map, "amount", "drain_opponent")?;
    reject_unrepresented_amount_kind(amount_val, "drain_opponent.amount")?;
    let amount = lower_dynamic_amount(ctx, amount_val, "drain_opponent.amount")?;
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount: amount.clone(),
            losers: RecipientRef::AnnouncedTarget { slot: 0 },
            gain: CompanionGain::Simultaneous {
                amount,
                recipient: RecipientRef::Controller,
            },
        },
    })
}

// ============================================================================
// 6. discard_whole_hands / discard_hands -> Operation::DiscardHands
// ============================================================================

/// Lower `discard_whole_hands` / `discard_hands` into [`Operation::DiscardHands`].
pub fn lower_discard_whole_hands_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("discard_whole_hands requires schema version 6+"));
    }
    let op = req_str(map, "op", "discard_whole_hands")?;
    if op != "discard_whole_hands" && op != "discard_hands" {
        return Err(err(format!("unexpected discard opcode `{op}`")));
    }

    for key in map.keys() {
        if !matches!(
            key.as_str(),
            "op" | "players" | "player" | "random_count" | "actor"
        ) {
            return Err(err(format!(
                "discard_whole_hands field `{key}` is not supported by Operation::DiscardHands"
            )));
        }
    }
    if let Some(actor_val) = map.get("actor") {
        if actor_val.as_str() != Some("$controller") {
            return Err(err(
                "discard_whole_hands requires `actor: \"$controller\"` when specified",
            ));
        }
    }

    let scope_val = map
        .get("players")
        .or_else(|| map.get("player"))
        .ok_or_else(|| err("discard_whole_hands requires `players` or `player`"))?;
    let players = match scope_val {
        Value::String(s) => match s.as_str() {
            "all" | "each_player" => {
                if !targets.is_empty() {
                    return Err(err("each-player discard_whole_hands cannot bind targets"));
                }
                RecipientRef::AllPlayers
            }
            "opponents" | "each_opponent" => {
                if !targets.is_empty() {
                    return Err(err("opponents discard_whole_hands cannot bind targets"));
                }
                RecipientRef::Opponents
            }
            "$controller" => {
                if !targets.is_empty() {
                    return Err(err("controller discard_whole_hands cannot bind targets"));
                }
                RecipientRef::Controller
            }
            "$target.0" => {
                if !is_single_player_target(targets) {
                    return Err(err(
                        "targeted discard_whole_hands requires one announced player or opponent target",
                    ));
                }
                RecipientRef::AnnouncedTarget { slot: 0 }
            }
            "$targets" => {
                return Err(err(
                    "discard_whole_hands does not yet support multi-target `$targets` players",
                ));
            }
            other => {
                return Err(err(format!(
                    "discard_whole_hands player scope `{other}` is not supported"
                )));
            }
        },
        Value::Array(arr) => match arr
            .iter()
            .map(Value::as_str)
            .collect::<Option<Vec<_>>>()
            .as_deref()
        {
            Some(["$controller"]) => {
                if !targets.is_empty() {
                    return Err(err("controller discard_whole_hands cannot bind targets"));
                }
                RecipientRef::Controller
            }
            Some(["$target.0"]) => {
                if !is_single_player_target(targets) {
                    return Err(err(
                        "targeted discard_whole_hands requires one announced player or opponent target",
                    ));
                }
                RecipientRef::AnnouncedTarget { slot: 0 }
            }
            _ => {
                return Err(err(format!(
                    "discard_whole_hands player array `{arr:?}` is not supported"
                )));
            }
        },
        other => {
            return Err(err(format!(
                "discard_whole_hands player scope `{other:?}` is not supported"
            )));
        }
    };

    let random_count = match map.get("random_count") {
        None | Some(Value::Null) => None,
        Some(v) => {
            let n = v
                .as_u64()
                .ok_or_else(|| err("discard_whole_hands.random_count must be a positive u8"))?;
            if n == 0 || n > u64::from(u8::MAX) {
                return Err(err(
                    "discard_whole_hands.random_count must be in 1..=255",
                ));
            }
            Some(n as u8)
        }
    };

    Ok(Operation::DiscardHands {
        players,
        random_count,
    })
}

// ============================================================================
// 7. Explicit fail-closed gap handlers for unrepresented wave5 opcodes
// ============================================================================

/// Gap handler for `set_life_total` (15 wave6 cards / 23 corpus occ).
/// No `Operation::SetLifeTotal` variant exists in `artifacts::instruction`.
///
/// Minimal spec:
/// ```ignore
/// Operation::SetLifeTotal {
///     players: RecipientRef, // Controller | AnnouncedTarget { slot: 0 } | AllPlayers (scope: "all_active_players")
///     value: LifeTotalValue, // Fixed(u32) [9] | TwiceCurrent [3] | Lowest [2] | Highest [1]
///                            // | Starting [1] | StartingHalfRoundedUp [1] | Creatures [2]
///                            // | Permanents [1] | ControlledCreatureToughness [1]
///                            // | SourceChargeLifeTotal [1] | Library [1]
/// }
/// ```
/// Corpus keys: `["op", "player", "schema_version", "value"]` (17 occ:
/// `$controller` 11, `$target.0` 5, `$context.defending_player` 1) or
/// `["op", "schema_version", "scope", "value"]` (6 occ: `"all_active_players"`).
pub fn lower_set_life_total_gap(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let kind = map
        .get("value")
        .and_then(Value::as_object)
        .and_then(|v| v.get("kind"))
        .and_then(Value::as_str)
        .unwrap_or("unknown");
    Err(err(format!(
        "set_life_total (value.kind=`{kind}`) requires a new Operation::SetLifeTotal variant"
    )))
}

/// Gap handler for `discard_hands_then_draw` (18 wave6 cards / 20 corpus occ).
/// Requires atomic hand-size capture + wheel draw (no existing single `Operation` variant).
///
/// Minimal spec:
/// ```ignore
/// Operation::DiscardHandsThenDraw {
///     players: RecipientRef,      // Controller [12] | AllPlayers [4] | Opponents [1]
///                                 // (context: $context.defending_player [1], $context.target [2])
///     reduction: HandDrawCount,   // Own [15] | Greatest [3] | None [1] | Fixed(AmountExpr) [1]
///     offset: i8,                 // -1 [1] | 0 [15] | +1 [3]
/// }
/// ```
/// Corpus keys:
/// - `["actor", "offset", "op", "players", "reduction", "schema_version"]` (19 occ; `actor: "$controller"`)
/// - `["actor", "count", "op", "players", "prompt", "schema_version"]` (1 occ; `cast_x_effect_amount`)
pub fn lower_discard_hands_then_draw_gap(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let reduction = map
        .get("reduction")
        .and_then(Value::as_str)
        .unwrap_or("unknown");
    Err(err(format!(
        "discard_hands_then_draw (reduction=`{reduction}`) requires a new wheel/hand-count capture Operation variant"
    )))
}

/// Gap handler for `exchange_two_life_totals` (5 wave6 cards / 5 corpus occ) and
/// `exchange_life_and_source_characteristic` (7 wave5 cards / 6 solo).
///
/// Minimal spec for `exchange_two_life_totals`:
/// ```ignore
/// Operation::ExchangeLifeTotals {
///     first: RecipientRef,  // Controller (2 cards) | AnnouncedTarget { slot: 0 } (3 cards)
///     second: RecipientRef, // AnnouncedTarget { slot: 0 } (2 cards) | AnnouncedTarget { slot: 1 } (3 cards)
/// }
/// ```
/// Corpus keys: `["exchange", "op", "players"]` (5/5 occ):
/// - `exchange.scope == "two_targets"`: `["$target.0", "$target.1"]`, 2 `any` player targets (*Axis of Mortality*, *Profane Transfusion*, *Soul Conduit*)
/// - `exchange.scope == "controller_and_opponent"`: `["$controller", "$target.0"]`, 1 `opponent` player target (*Mirror Universe*, *Magus of the Mirror*)
pub fn lower_exchange_life_gap(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = map
        .get("op")
        .and_then(Value::as_str)
        .unwrap_or("exchange_life");
    Err(err(format!(
        "{op} requires a new Operation::ExchangeLifeTotals variant"
    )))
}

/// Gap handler for `loot` / `rummage` composite opcodes.
/// Decompose upstream into `draw` + `discard` (or add a dedicated composite `Operation`).
pub fn lower_loot_rummage_gap(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = map.get("op").and_then(Value::as_str).unwrap_or("loot");
    Err(err(format!(
        "{op} has no single Operation variant; emit sequential draw/discard instructions or add Operation::Loot/Rummage"
    )))
}

// ============================================================================
// Unit tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn test_record(mana_cost: Option<&str>) -> CardRecord {
        let mut val = json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Test Card",
            "layout": "normal",
            "type_line": "Sorcery",
            "colors": ["U"],
            "color_identity": ["U"],
            "keywords": [],
            "faces": []
        });
        if let Some(mc) = mana_cost {
            val["mana_cost"] = json!(mc);
        }
        serde_json::from_value(val).expect("valid CardRecord fixture")
    }

    fn test_program() -> CardProgram {
        serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "trust_level": "trusted",
            "requires_arbiter": false,
            "faces": [],
            "abilities": [],
            "residuals": []
        }))
        .expect("valid CardProgram fixture")
    }

    fn obj(v: Value) -> Map<String, Value> {
        v.as_object().expect("json object").clone()
    }

    #[test]
    fn life_fixed_and_dynamic_announced_x() {
        let rec = test_record(Some("{X}{W}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        let fixed = lower_life_w9(
            &ctx,
            &obj(json!({"op": "life", "player": "$controller", "delta": 4})),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(fixed, Operation::GainLife { amount: 4 });

        let dyn_x = lower_life_w9(
            &ctx,
            &obj(json!({
                "op": "life",
                "player": "$controller",
                "delta": {"kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1}
            })),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            dyn_x,
            Operation::GainLifeAmount {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                recipient: RecipientRef::Controller,
            }
        );
    }

    #[test]
    fn life_rejects_targeted_and_unrepresented_origins() {
        let rec = test_record(Some("{1}{W}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        let targeted = lower_life_w9(
            &ctx,
            &obj(json!({"op": "life", "player": "$target.0", "delta": 3})),
            &[TargetRequirement::Player],
            &mut derivs,
        );
        assert!(targeted.is_err());

        let event_orig = lower_life_w9(
            &ctx,
            &obj(json!({
                "op": "life",
                "player": "$controller",
                "delta": {
                    "kind": "scalar_effect_amount",
                    "origin": "committed_event_amount",
                    "coefficient": 1,
                    "schema_version": 1
                }
            })),
            &[],
            &mut derivs,
        );
        assert!(event_orig.unwrap_err().message.contains("committed_event_amount"));
    }

    #[test]
    fn draw_fixed_dynamic_and_targeted() {
        let rec = test_record(Some("{X}{U}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        let fixed = lower_draw_w9(
            &ctx,
            &obj(json!({"op": "draw", "player": "$controller", "count": 2, "private": true})),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(fixed, Operation::Draw { amount: 2 });

        let dyn_x = lower_draw_w9(
            &ctx,
            &obj(json!({
                "op": "draw",
                "player": "$controller",
                "count": {"kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1},
                "private": true
            })),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            dyn_x,
            Operation::DrawAmount {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            }
        );

        let tgt = lower_draw_w9(
            &ctx,
            &obj(json!({"op": "draw", "player": "$target.0", "count": 2, "private": true})),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            tgt,
            Operation::DrawFor {
                amount: 2,
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            }
        );
    }

    #[test]
    fn draw_each_player_dynamic_x() {
        let rec = test_record(Some("{X}{U}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        let op = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "count": {"kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1}
            })),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::DrawEachPlayerAmount {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            }
        );
    }

    #[test]
    fn lose_life_and_drain_shapes() {
        let rec = test_record(Some("{X}{B}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        let all_active_instr =
            obj(json!({"op": "lose_life", "scope": "all_active_players", "amount": 2}));
        let all_active = lower_lose_life_w9(&ctx, &all_active_instr, &[], &mut derivs).unwrap();
        assert_eq!(
            all_active,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(2),
                    losers: RecipientRef::AllPlayers,
                    gain: CompanionGain::None,
                },
            }
        );

        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(lower_lose_life_w9(&ctx_v5, &all_active_instr, &[], &mut derivs).is_err());
        assert!(
            lower_lose_life_w9(&ctx, &all_active_instr, &[TargetRequirement::Player], &mut derivs)
                .is_err()
        );

        let drain_x = lower_drain_each_opponent_w9(
            &ctx,
            &obj(json!({
                "op": "drain_each_opponent",
                "amount": {"kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1}
            })),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            drain_x,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                    losers: RecipientRef::Opponents,
                    gain: CompanionGain::Simultaneous {
                        amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                        recipient: RecipientRef::Controller,
                    },
                },
            }
        );
    }

    #[test]
    fn discard_whole_hands_and_gap_handlers() {
        let rec = test_record(Some("{2}{R}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        let dh = lower_discard_whole_hands_w9(
            &ctx,
            &obj(json!({"op": "discard_whole_hands", "players": "all"})),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            dh,
            Operation::DiscardHands {
                players: RecipientRef::AllPlayers,
                random_count: None,
            }
        );

        assert!(lower_set_life_total_gap(
            &ctx,
            &obj(json!({"op": "set_life_total", "value": {"kind": "fixed", "total": 10}})),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message
        .contains("SetLifeTotal"));

        assert!(lower_discard_hands_then_draw_gap(
            &ctx,
            &obj(json!({"op": "discard_hands_then_draw", "reduction": "greatest"})),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message
        .contains("greatest"));

        assert!(lower_exchange_life_gap(
            &ctx,
            &obj(json!({"op": "exchange_two_life_totals"})),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message
        .contains("ExchangeLifeTotals"));

        assert!(lower_loot_rummage_gap(
            &ctx,
            &obj(json!({"op": "loot"})),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message
        .contains("loot"));
    }

    #[test]
    fn adjusted_announced_x_enforces_printed_x() {
        let rec_no_x = test_record(Some("{2}{B}"));
        let rec_with_x = test_record(Some("{X}{B}{B}"));
        let prog = test_program();
        let ctx_no_x = LoweringContext::new(&rec_no_x, &prog, 6);
        let ctx_with_x = LoweringContext::new(&rec_with_x, &prog, 6);
        let mut derivs = Vec::new();

        let instr = obj(json!({
            "op": "lose_life",
            "scope": "each_opponent",
            "amount": {
                "kind": "cast_x_effect_amount",
                "coefficient": 2,
                "schema_version": 2
            }
        }));

        assert!(lower_lose_life_w9(&ctx_no_x, &instr, &[], &mut derivs)
            .unwrap_err()
            .message
            .contains("{X}"));

        let lowered = lower_lose_life_w9(&ctx_with_x, &instr, &[], &mut derivs).unwrap();
        assert!(matches!(
            lowered,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Adjusted { .. },
                    losers: RecipientRef::Opponents,
                    gain: CompanionGain::None,
                }
            }
        ));
    }

    #[test]
    fn wave6_unrepresented_amount_kinds_and_scoped_life_gaps() {
        let rec = test_record(Some("{3}{B}{B}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        for kind in [
            "third_quantity",
            "per_player_public_query_life_loss_amount",
            "source_entry_x_amount",
            "existing_named_counter_count",
        ] {
            let err_msg = lower_lose_life_w9(
                &ctx,
                &obj(json!({
                    "op": "lose_life",
                    "scope": "each_opponent",
                    "amount": {"kind": kind, "schema_version": 1}
                })),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message;
            assert!(err_msg.contains(kind), "expected `{kind}` in `{err_msg}`");
        }

        let color_count_err = lower_draw_w9(
            &ctx,
            &obj(json!({
                "op": "draw",
                "player": "$controller",
                "count": {
                    "kind": "scalar_effect_amount",
                    "origin": "cast_mana_color_count",
                    "coefficient": 1,
                    "schema_version": 6
                },
                "private": true
            })),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(color_count_err.contains("cast_mana_color_count"));

        let public_life_err = lower_life_w9(
            &ctx,
            &obj(json!({
                "op": "life",
                "scope": "all_active_players",
                "delta": 4,
                "public_life_gain_version": 1
            })),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(public_life_err.contains("all_active_players"));
    }

    #[test]
    fn draw_each_player_w7_widening_and_targeted_dynamic_gap() {
        let rec = test_record(Some("{X}{2}{U}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        // Both Player and OpponentPlayer, plus reversed order and optional private: true.
        let both_player = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "players": ["$controller", "$target.0"],
                "count": 2,
                "private": true
            })),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            both_player,
            Operation::Sequence {
                body: vec![
                    Operation::Draw { amount: 2 },
                    Operation::DrawFor {
                        amount: 2,
                        recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                    },
                ],
            }
        );

        let reversed = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "players": ["$target.0", "$controller"],
                "count": 1
            })),
            &[TargetRequirement::OpponentPlayer],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            reversed,
            Operation::Sequence {
                body: vec![
                    Operation::DrawFor {
                        amount: 1,
                        recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                    },
                    Operation::Draw { amount: 1 },
                ],
            }
        );

        let single_tgt = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "players": ["$target.0"],
                "count": 3
            })),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            single_tgt,
            Operation::DrawFor {
                amount: 3,
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            }
        );

        let dyn_tgt_err = lower_draw_w9(
            &ctx,
            &obj(json!({
                "op": "draw",
                "player": "$target.0",
                "count": {"kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1},
                "private": true
            })),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(dyn_tgt_err.contains("DrawForAmount"));
    }

    #[test]
    fn lose_life_context_gaps_and_discard_array_players() {
        let rec = test_record(Some("{1}{B}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        for binding in [
            "$context.player",
            "$context.defending_player",
            "$context.previous_controller",
            "$context.controller",
        ] {
            let err_msg = lower_lose_life_w9(
                &ctx,
                &obj(json!({"op": "lose_life", "player": binding, "amount": 2})),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message;
            assert!(err_msg.contains(binding), "expected `{binding}` in `{err_msg}`");
        }

        let arr_target = lower_discard_whole_hands_w9(
            &ctx,
            &obj(json!({
                "op": "discard_whole_hands",
                "actor": "$controller",
                "players": ["$target.0"],
                "random_count": 2
            })),
            &[TargetRequirement::OpponentPlayer],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            arr_target,
            Operation::DiscardHands {
                players: RecipientRef::AnnouncedTarget { slot: 0 },
                random_count: Some(2),
            }
        );

        let arr_ctrl = lower_discard_whole_hands_w9(
            &ctx,
            &obj(json!({
                "op": "discard_whole_hands",
                "players": ["$controller"]
            })),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            arr_ctrl,
            Operation::DiscardHands {
                players: RecipientRef::Controller,
                random_count: None,
            }
        );

        let multi_err = lower_discard_whole_hands_w9(
            &ctx,
            &obj(json!({"op": "discard_whole_hands", "players": "$targets"})),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(multi_err.contains("$targets"));
    }

    #[test]
    fn lose_life_all_active_players_death_cloud_and_shepherd_of_rot() {
        let prog = test_program();
        let mut derivs = Vec::new();

        // Death Cloud: {X}{B}{B}{B}, all_active_players, cast_x_effect_amount
        let rec_dc = test_record(Some("{X}{B}{B}{B}"));
        let ctx_dc = LoweringContext::new(&rec_dc, &prog, 6);
        let dc = lower_lose_life_w9(
            &ctx_dc,
            &obj(json!({
                "op": "lose_life",
                "scope": "all_active_players",
                "amount": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}
            })),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            dc,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                    losers: RecipientRef::AllPlayers,
                    gain: CompanionGain::None,
                },
            }
        );

        // Shepherd of Rot: {1}{B}, all_active_players, public_query_effect_amount (Zombies on battlefield)
        let rec_sr = test_record(Some("{1}{B}"));
        let ctx_sr = LoweringContext::new(&rec_sr, &prog, 6);
        let sr = lower_lose_life_w9(
            &ctx_sr,
            &obj(json!({
                "op": "lose_life",
                "scope": "all_active_players",
                "amount": {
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
                            "subtypes_all": ["zombie"],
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
                }
            })),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert!(matches!(
            sr,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::PublicQuery { .. },
                    losers: RecipientRef::AllPlayers,
                    gain: CompanionGain::None,
                },
            }
        ));
    }

    #[test]
    fn draw_each_player_w7q_siblings_and_remaining_all_active_reject() {
        let rec = test_record(Some("{2}{B}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        // Accept: Otherworld Atlas (source_characteristic charge counter count)
        let atlas = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "count": {
                    "binding_id": null,
                    "characteristic": null,
                    "coefficient": 1,
                    "counter_name": "charge",
                    "history_fact": null,
                    "kind": "scalar_effect_amount",
                    "origin": "source_characteristic",
                    "schema_version": 2
                }
            })),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert!(matches!(
            atlas,
            Operation::DrawEachPlayerAmount {
                amount: AmountExpr::PublicQuery { .. } | AmountExpr::SourceStat { .. },
            }
        ));

        // Reject: Master of the Feast / Deadpool / Words of Wisdom (scope: controller_opponents)
        let opp_err = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "scope": "controller_opponents",
                "count": 1
            })),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(opp_err.contains("RecipientRef::Opponents"));

        // Reject: Clockwork Fox (scope: controller_and_opponents, controller_count: 2)
        let fox_err = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "scope": "controller_and_opponents",
                "controller_count": 2,
                "count": 1
            })),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(fox_err.contains("RecipientRef::Opponents"));

        // Reject: Huddle Up / Gleaming Splendor (players: $target_group.target_0)
        let grp_err = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "players": "$target_group.target_0",
                "count": 1
            })),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(grp_err.contains("AnnouncedPlayerSet"));

        // Reject: Shatter the Sky / Depopulate, Bonder's Ornament, Jace Memory Adept
        for (instr, needle) in [
            (
                json!({
                    "op": "draw_each_player",
                    "count": 1,
                    "private": true,
                    "creature_control_draw_query": {}
                }),
                "conditional",
            ),
            (
                json!({
                    "op": "draw_each_player",
                    "count": 1,
                    "controls_permanent_named": "Bonder's Ornament"
                }),
                "conditional",
            ),
            (
                json!({
                    "op": "draw_each_player",
                    "count": 20,
                    "players": "$targets"
                }),
                "$targets",
            ),
        ] {
            let msg = lower_draw_each_player_w9(&ctx, &obj(instr), &[], &mut derivs)
                .unwrap_err()
                .message;
            assert!(msg.contains(needle), "expected `{needle}` in `{msg}`");
        }

        // Reject: remaining 6 all_active_players lose_life cards (3 unrepresented AmountExpr kinds)
        for kind in [
            "half_quantity",
            "third_quantity",
            "per_player_public_query_life_loss_amount",
        ] {
            let msg = lower_lose_life_w9(
                &ctx,
                &obj(json!({
                    "op": "lose_life",
                    "scope": "all_active_players",
                    "amount": {"kind": kind, "schema_version": 1}
                })),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message;
            assert!(msg.contains(kind), "expected `{kind}` in `{msg}`");
        }
    }

    #[test]
    fn lose_life_target_controller_accept_and_reject() {
        let rec = test_record(Some("{1}{U}{B}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        let mut derivs = Vec::new();

        let stack_spell = [TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        }];
        let stack_any = [TargetRequirement::StackSpellOrAbility {
            exclude_self: true,
            predicate: None,
        }];

        // Accept: Punish Ignorance / Undermine / Countersquall / Psychic Barrier
        for amount in [3i32, 2, 1] {
            let op = lower_lose_life_w9(
                &ctx,
                &obj(json!({
                    "op": "lose_life",
                    "player": "$target.current_controller.0",
                    "amount": amount
                })),
                &stack_spell,
                &mut derivs,
            )
            .unwrap();
            assert_eq!(
                op,
                Operation::LifeBatch {
                    batch: LifeBatch {
                        amount: AmountExpr::Fixed(amount),
                        losers: RecipientRef::TargetController { slot: 0 },
                        gain: CompanionGain::None,
                    },
                }
            );
        }

        // Accept: Deny the Witch (public_query_effect_amount on StackSpellOrAbility)
        let deny = lower_lose_life_w9(
            &ctx,
            &obj(json!({
                "op": "lose_life",
                "player": "$target.current_controller.0",
                "amount": {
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
                            "subtypes_all": [],
                            "supertypes_all": [],
                            "tapped": null,
                            "token": null,
                            "types_all": ["creature"],
                            "types_any": [],
                            "zones": ["battlefield"]
                        },
                        "schema_version": 1,
                        "scope": "controller_zone"
                    },
                    "schema_version": 1
                }
            })),
            &stack_any,
            &mut derivs,
        )
        .unwrap();
        assert!(matches!(
            deny,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::PublicQuery { .. },
                    losers: RecipientRef::TargetController { slot: 0 },
                    gain: CompanionGain::None,
                },
            }
        ));

        // Accept: target_controller_information (Bitter Downfall on Creature)
        let tci_instr = obj(json!({
            "op": "lose_life",
            "player": {
                "index": 0,
                "kind": "target_controller_information",
                "schema_version": 1
            },
            "amount": 2
        }));
        let tci = lower_lose_life_w9(
            &ctx,
            &tci_instr,
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            tci,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(2),
                    losers: RecipientRef::TargetController { slot: 0 },
                    gain: CompanionGain::None,
                },
            }
        );

        // Reject: schema v5
        assert!(lower_lose_life_w9(
            &ctx_v5,
            &obj(json!({
                "op": "lose_life",
                "player": "$target.current_controller.0",
                "amount": 3
            })),
            &stack_spell,
            &mut derivs,
        )
        .is_err());

        // Reject: player / multi-type / empty / double targets
        for bad_targets in [
            vec![TargetRequirement::Player],
            vec![TargetRequirement::OpponentPlayer],
            vec![TargetRequirement::AnyTarget],
            vec![TargetRequirement::PermanentOrPlayer],
            vec![TargetRequirement::TargetController],
            vec![],
            vec![TargetRequirement::Creature, TargetRequirement::Creature],
        ] {
            assert!(
                lower_lose_life_w9(
                    &ctx,
                    &obj(json!({
                        "op": "lose_life",
                        "player": "$target.current_controller.0",
                        "amount": 3
                    })),
                    &bad_targets,
                    &mut derivs,
                )
                .is_err(),
                "expected reject for targets {bad_targets:?}"
            );
            assert!(
                lower_lose_life_w9(&ctx, &tci_instr, &bad_targets, &mut derivs).is_err(),
                "expected tci reject for targets {bad_targets:?}"
            );
        }

        // Reject: extra top-level key
        assert!(lower_lose_life_w9(
            &ctx,
            &obj(json!({
                "op": "lose_life",
                "player": "$target.current_controller.0",
                "amount": 3,
                "extra": true
            })),
            &stack_spell,
            &mut derivs,
        )
        .is_err());

        // Reject: extra key, wrong index, wrong schema_version in target_controller_information
        for bad_player in [
            json!({"index": 0, "kind": "target_controller_information", "schema_version": 1, "extra": 1}),
            json!({"index": 1, "kind": "target_controller_information", "schema_version": 1}),
            json!({"index": 0, "kind": "target_controller_information", "schema_version": 2}),
        ] {
            assert!(lower_lose_life_w9(
                &ctx,
                &obj(json!({"op": "lose_life", "player": bad_player, "amount": 2})),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .is_err());
        }
    }
}
