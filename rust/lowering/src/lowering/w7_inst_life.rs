// W7_HOOKLIST:
// - `mod.rs`: `pub mod w7_inst_life;`
// - `instructions.rs` (`lower_life` / `op: "life"` fallback): `super::w7_inst_life::lower_life_op_w8(ctx, map, targets, derivatives)`
// - `instructions.rs` (`lower_lose_life` fallback): `super::w7_inst_life::lower_lose_life_w7(ctx, map, targets, derivatives)`
// - `instructions.rs` (`lower_life_batch` fallback): `super::w7_inst_life::lower_life_batch_w7(ctx, map, targets, derivatives)`
// - `instructions.rs` (`lower_optional_mana_payment`, already routes non-mana to `batch_ops`): `super::w7_inst_life::lower_offer_optional_life_payment_w7(ctx, map, targets, derivatives)`
// - `instructions.rs` (OPCODE_TABLE / fail-closed gap routing, zero-silent-drop diagnostics):
//   - `"set_life_total"` -> `super::w7_inst_life::lower_set_life_total_gap_w7`
//   - `"gain_control_set"` -> `super::w7_inst_life::lower_gain_control_set_gap_w7`
//   - `"exchange_two_life_totals"` -> `super::w7_inst_life::lower_exchange_two_life_totals_gap_w7`
//   - `"cumulative_upkeep_life"` -> `super::w7_inst_life::lower_cumulative_upkeep_life_gap_w7`
//   - `"choose_cards_apnap"` (with `declined_life_loss`) -> `super::w7_inst_life::lower_choose_cards_apnap_declined_life_loss_gap_w7`
//   - `"lose_game"` -> `super::w7_inst_life::lower_lose_game_gap_w7`
//   - `"exchange_life_and_source_characteristic"` -> `super::w7_inst_life::lower_exchange_life_and_source_characteristic_gap_w7`
//   - `"tap_any_number_creatures_gain_life"` -> `super::w7_inst_life::lower_tap_any_number_creatures_gain_life_gap_w7`
//   - `"gain_control"` (with `stack_spell_control`) -> `super::w7_inst_life::lower_gain_control_stack_spell_gap_w7`

//! Wave 7M standalone lowering handlers for life, life-batch, optional life payment,
//! and related fail-closed opcode gaps (`w7_inst_life.json`, 22 packet items, dist=142).
//!
//! Strictly reuses existing `_np_rules_native::game::artifacts::*` types and matches
//! `effects/admission.rs` admission invariants verbatim. Does not invent mirror structs,
//! dispatch on card names, or silently drop unsupported fields.
//!
//! ## Corpus-verified packet disposition (all 22 items)
//! ### Expressible on existing `Operation` / `effects/admission.rs`
//! - `lose_life` `player: "$context.defending_player"` -> `RecipientRef::DeclaredAttack`
//!   (12/27 corpus occ gated on `ability.event == "creature.attacks"`, matching
//!   `artifacts/recipient.rs:183` & `effects/admission.rs:978-988, 1818`;
//!   15/27 `creature.becomes_blocked` fail closed).
//! - `lose_life` `scope: "all_active_players"` -> `RecipientRef::AllPlayers`
//!   (25/33 corpus occ: 23 fixed + `cast_x_effect_amount` + `public_query_effect_amount`;
//!   strictly requires schema v6+ and empty targets).
//! - `lose_life_each_opponent` / `drain_each_opponent` / `life_loss_then_gain_actual`
//!   with 1 parent target slot -> `RecipientRef::Opponents` (`target_slot() == None`,
//!   admitted by `effects/admission.rs:645-700`; covers Deathrite Shaman, Hazel's Nocturne,
//!   Gollum the Abandoned).
//! - `offer_optional_mana_payment` / `offer_optional_payment` with `payment.kind == "life"`
//!   (Arrogant Poet) delegates directly to `super::batch_ops::lower_offer_optional_payment`
//!   -> `OptionalPaymentCost::PayLife`.
//!
//! - `lose_life` `player: "$target.current_controller.0"` (5 occ) and closed
//!   `player: {"index": 0, "kind": "target_controller_information", "schema_version": 1}`
//!   (19 occ) -> `RecipientRef::TargetController { slot: 0 }` (schema v6+, exactly one
//!   non-player object or stack target; paired with `W7Z-5` `recipient.rs` +
//!   `W7AA-1` `instruction.rs`).
//!
//! ### Verified fail-closed gaps (missing artifact/admission/runtime variants)
//! - `lose_life` `$context.player` (28 occ), `$context.previous_controller` (8 occ),
//!   `$context.controller` (8 occ).
//! - `set_life_total` (23 occ), `gain_control_set` (19 occ), `exchange_two_life_totals` (5 occ),
//!   `cumulative_upkeep_life` (5 occ), `choose_cards_apnap` `declined_life_loss` (10 occ),
//!   `lose_game` (12 occ), `exchange_life_and_source_characteristic` (3 occ),
//!   `tap_any_number_creatures_gain_life` (2 occ), `gain_control` `stack_spell_control` (3 occ).
//! - Non-instruction owner gaps: `web-slinging` (`CastPermission`),
//!   `controller_life_above_starting` (turn-history/public-state metric),
//!   `controller_life_at_most` / `controller_life_at_least` (`events::InterveningCondition`),
//!   public quantity scope `life` (`PublicQuery`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, SetLifeTotalValue};
use _np_rules_native::game::artifacts::quantity::{
    AmountExpr, BoundAmountRef, ObjectRead, QueryDomain, QueryQuantity, QueryReduction, TurnMetric,
    ZoneScope,
};
use _np_rules_native::game::artifacts::recipient::{CompanionGain, LifeBatch, RecipientRef};
use _np_rules_native::game::artifacts::{ObjectPredicate, TokenDefinition};

use super::context::{LoweringContext, LoweringResult, as_u16, err, is_spell_source};
use super::quantities::lower_amount_with_bindings;

use super::context::require_exact_keys_in_label as require_exact_keys;

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_str()
        .ok_or_else(|| err(format!("{label}.{key} must be a string")))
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

fn require_announced_x(ctx: &LoweringContext<'_>, label: &str) -> LoweringResult<()> {
    if !ctx
        .record
        .mana_cost
        .as_deref()
        .is_some_and(|cost| cost.contains("{X}") || cost.contains("{x}"))
    {
        return Err(err(format!(
            "{label} announced X amount requires an {{X}} printed mana cost"
        )));
    }
    Ok(())
}

fn reject_unrepresented_amount_kind(raw: &Value, label: &str) -> LoweringResult<()> {
    if let Some(obj) = raw.as_object() {
        if let Some(kind) = obj.get("kind").and_then(Value::as_str) {
            if let Some(diag) = classify_w8_amount_descriptor_gap(kind) {
                return Err(err(format!("{label}: {diag}")));
            }
            if kind == "cast_x_effect_amount"
                && obj.get("schema_version").and_then(as_u16) == Some(5)
            {
                return Err(err(format!(
                    "{label}: `cast_x_effect_amount` schema_version 5 requires explicit half-X rounding metadata before lowering to `BoundAmountRef::AnnouncedX`"
                )));
            }
        }
    }
    Ok(())
}

/// Returns the canonical fail-closed diagnostic for Wave 8 `unrepresented effect amount descriptor`
/// kinds that have no faithful `AmountExpr` / `QueryDomain` / `BoundAmountRef` representation yet.
pub(super) fn classify_w8_amount_descriptor_gap(kind: &str) -> Option<&'static str> {
    match kind {
        "half_quantity" => Some(
            "unrepresented amount kind `half_quantity`: requires player-life operand on `AmountExpr` with `RoundingMode` (12 corpus occ, e.g. Quietus Spike)",
        ),
        "target_player_public_query_amount" => Some(
            "unrepresented amount kind `target_player_public_query_amount`: requires `ZoneScope::TargetPlayer { slot }` on `QueryDomain` (13+ corpus occ, e.g. Theft of Dreams, Corpse Augur, Honorable Scout)",
        ),
        "per_player_public_query_damage_amount" => Some(
            "unrepresented amount kind `per_player_public_query_damage_amount`: requires per-player evaluated `AmountExpr` (4 corpus occ, e.g. Sunspine Lynx)",
        ),
        "per_player_public_query_life_loss_amount" => Some(
            "unrepresented amount kind `per_player_public_query_life_loss_amount`: requires per-player evaluated `AmountExpr` (6 corpus occ, e.g. Archfiend of Despair, Netherborn Phalanx)",
        ),
        "source_entry_x_amount" => Some(
            "unrepresented amount kind `source_entry_x_amount`: requires `BoundAmountRef::SourceEntryX` variant for permanent ETB X (6 corpus occ, e.g. Morlun, The Meathook Massacre, Gadwick)",
        ),
        "devoured_entry_creatures_amount" => Some(
            "unrepresented amount kind `devoured_entry_creatures_amount`: requires `BoundAmountRef` devoured-entry count binding (3 corpus occ, e.g. Skullmulcher, Voracious Dragon)",
        ),
        "nonhand_spells_cast_this_turn" => Some(
            "unrepresented amount kind `nonhand_spells_cast_this_turn`: requires `TurnMetric::NonhandSpellsCast` variant (e.g. Surge of Brilliance)",
        ),
        "paid_exile_creature_power" => Some(
            "unrepresented amount kind `paid_exile_creature_power`: requires paid-exile creature power binding (e.g. Corpse Explosion)",
        ),
        "per_player_current_life_damage_amount" => Some(
            "unrepresented amount kind `per_player_current_life_damage_amount`: requires per-player current-life `AmountExpr` (e.g. Heartless Hidetsugu)",
        ),
        _ => None,
    }
}

/// Lowers Wave 8 life-gain/life-loss amount descriptors that ARE faithfully
/// expressible on existing `artifacts::quantity::AmountExpr` variants, and
/// fails closed with exact diagnostics for unrepresented kinds.
///
/// Faithfully lowers:
/// - `current_turn_spell_count_life` (`recipient: "controller"`, `schema_version: 1`)
///   -> `TurnMetric::SpellsCast { scope: ZoneScope::Controller }` (Aetherflux Reservoir)
/// - `all_player_turn_life_loss_amount` (`schema_version: 1`)
///   -> `TurnMetric::LifeLost { scope: ZoneScope::AllPlayers }` (Tainted Sigil)
fn lower_amount_w8_life(
    ctx: &LoweringContext<'_>,
    raw: &Value,
    label: &str,
) -> LoweringResult<AmountExpr> {
    if let Some(obj) = raw.as_object() {
        match obj.get("kind").and_then(Value::as_str) {
            Some("current_turn_spell_count_life") => {
                if ctx.schema_version < 6 {
                    return Err(err(format!(
                        "{label}: `current_turn_spell_count_life` requires schema version 6+"
                    )));
                }
                require_exact_keys(obj, &["kind", "recipient", "schema_version"], label)?;
                if as_u16(req_field(obj, "schema_version", label)?) != Some(1) {
                    return Err(err(format!(
                        "{label}: `current_turn_spell_count_life` requires schema_version 1"
                    )));
                }
                match req_str(obj, "recipient", label)? {
                    "controller" => {
                        let quantity = QueryQuantity {
                            domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                                scope: ZoneScope::Controller,
                            }),
                            predicate: ObjectPredicate::default(),
                            reduction: QueryReduction::Count,
                        };
                        quantity.validate().map_err(|e| err(e.to_string()))?;
                        return Ok(AmountExpr::PublicQuery {
                            quantity,
                            read: ObjectRead::Current,
                        });
                    }
                    "event_caster" => {
                        return Err(err(format!(
                            "{label}: `current_turn_spell_count_life` for `recipient: \"event_caster\"` requires per-event-player `TurnMetric::SpellsCast` scope (e.g. Rug of Smothering)"
                        )));
                    }
                    other => {
                        return Err(err(format!(
                            "{label}: `current_turn_spell_count_life` has unsupported recipient `{other}`"
                        )));
                    }
                }
            }
            Some("all_player_turn_life_loss_amount") => {
                if ctx.schema_version < 6 {
                    return Err(err(format!(
                        "{label}: `all_player_turn_life_loss_amount` requires schema version 6+"
                    )));
                }
                require_exact_keys(obj, &["kind", "schema_version"], label)?;
                if as_u16(req_field(obj, "schema_version", label)?) != Some(1) {
                    return Err(err(format!(
                        "{label}: `all_player_turn_life_loss_amount` requires schema_version 1"
                    )));
                }
                let quantity = QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::LifeLost {
                        scope: ZoneScope::AllPlayers,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                };
                quantity.validate().map_err(|e| err(e.to_string()))?;
                return Ok(AmountExpr::PublicQuery {
                    quantity,
                    read: ObjectRead::Current,
                });
            }
            _ => {}
        }
    }
    lower_dynamic_life_amount(ctx, raw, label)
}

/// Wave 8 handler for `op: "life"` with `player: "$controller"` and a typed
/// `delta` operand expressible on existing `AmountExpr::PublicQuery` turn-history
/// metrics (e.g. Aetherflux Reservoir, Tainted Sigil).
pub(super) fn lower_life_op_w8(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("life op requires schema version 6+"));
    }
    if req_str(map, "op", "life")? != "life" {
        return Err(err("life op mismatch"));
    }
    if ctx.current_ability.is_none() {
        return Err(err("life op requires an enclosing ability context"));
    }
    if !targets.is_empty() {
        return Err(err(format!(
            "controller life op cannot bind {} additional target(s)",
            targets.len()
        )));
    }
    require_exact_keys(map, &["op", "player", "delta"], "life")?;
    let player = req_str(map, "player", "life")?;
    if player != "$controller" {
        return Err(err(format!(
            "life_op_w8 requires player `$controller`, got `{player}`"
        )));
    }
    let amount = lower_amount_w8_life(ctx, req_field(map, "delta", "life")?, "life.delta")?;
    if contains_announced_x(&amount) && !is_spell_source(ctx) {
        return Err(err(
            "life.delta announced X amount requires a spell resolution context",
        ));
    }
    Ok(Operation::GainLifeAmount {
        amount,
        recipient: RecipientRef::Controller,
    })
}

fn contains_announced_x(amount: &AmountExpr) -> bool {
    match amount {
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => true,
        AmountExpr::Adjusted { expr, .. } => contains_announced_x(expr),
        _ => false,
    }
}

fn is_committed_event_amount_trigger(ctx: &LoweringContext<'_>) -> bool {
    let Some(ability) = ctx.current_ability else {
        return false;
    };
    matches!(
        ability.event.as_str(),
        "damage.dealt"
            | "damage.dealt.self"
            | "damage.received"
            | "combat.damage.received"
            | "life.gained"
            | "life.lost"
            | "life.changed"
    )
}

fn require_committed_event_amount_trigger(
    ctx: &LoweringContext<'_>,
    label: &str,
) -> LoweringResult<()> {
    if ctx.schema_version < 6 {
        return Err(err(format!(
            "{label} committed event amount requires schema version 6+"
        )));
    }
    if !is_committed_event_amount_trigger(ctx) {
        let ev = ctx
            .current_ability
            .map(|a| a.event.as_str())
            .unwrap_or("<none>");
        return Err(err(format!(
            "{label} committed event amount requires a damage or life trigger binding, got event `{ev}`"
        )));
    }
    Ok(())
}

fn lower_dynamic_life_amount(
    ctx: &LoweringContext<'_>,
    raw: &Value,
    label: &str,
) -> LoweringResult<AmountExpr> {
    reject_unrepresented_amount_kind(raw, label)?;
    let amount = lower_amount_with_bindings(raw, None, None, ctx.schema_version)?;
    validate_life_amount(ctx, &amount, label)?;
    Ok(amount)
}

fn validate_life_amount(
    ctx: &LoweringContext<'_>,
    amount: &AmountExpr,
    label: &str,
) -> LoweringResult<()> {
    match amount {
        AmountExpr::Fixed(n) if *n > 0 => Ok(()),
        AmountExpr::Fixed(_) => Err(err(format!("{label} fixed amount must be positive"))),
        AmountExpr::SourceStat { .. } | AmountExpr::PublicQuery { .. } => Ok(()),
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => require_announced_x(ctx, label),
        AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) => {
            require_committed_event_amount_trigger(ctx, label)
        }
        AmountExpr::Adjusted { expr, .. } => validate_life_amount(ctx, expr, label),
        AmountExpr::Captured(BoundAmountRef::SourceEntryX) => Err(err(format!(
            "{label} captured binding `SourceEntryX` is not supported by w7_inst_life"
        ))),
        AmountExpr::FractionOfSubject { .. } => Err(err(format!(
            "{label} fraction-of-subject amount is not supported by w7_inst_life"
        ))),
        AmountExpr::Captured(other) => Err(err(format!(
            "{label} captured binding `{other:?}` is not supported by w7_inst_life"
        ))),
    }
}

fn is_attack_trigger_event(ctx: &LoweringContext<'_>) -> bool {
    let Some(ability) = ctx.current_ability else {
        return false;
    };
    matches!(
        ability.event.as_str(),
        "creature.attacks" | "trigger.attack" | "self.attacks"
    )
}

fn is_target_controller_player_slot0(raw: &Value) -> bool {
    if let Some(s) = raw.as_str() {
        return s == "$target.current_controller.0";
    }
    if let Some(obj) = raw.as_object() {
        return obj.len() == 3
            && obj.get("kind").and_then(Value::as_str) == Some("target_controller_information")
            && obj.get("index").and_then(Value::as_u64) == Some(0)
            && obj.get("schema_version").and_then(Value::as_u64) == Some(1);
    }
    false
}

fn is_non_player_object_or_stack_target(targets: &[TargetRequirement]) -> bool {
    match targets {
        [target] => !target.is_player() && (target.is_battlefield_object() || target.is_stack()),
        _ => false,
    }
}

/// Strict Wave 7M/7AA lowering for `op: "lose_life"`.
///
/// Covers:
/// - `player: "$context.defending_player"` -> `RecipientRef::DeclaredAttack`
///   strictly on attack triggers (`creature.attacks`), matching
///   `artifacts/recipient.rs:183` and `effects/admission.rs:978-988, 1818`.
///   Rejects `creature.becomes_blocked` and any other non-attack event.
/// - `scope: "all_active_players"` -> `RecipientRef::AllPlayers` on schema v6+
///   with empty targets and fixed positive or supported dynamic `AmountExpr`
///   (including `cast_x_effect_amount` and `public_query_effect_amount`).
/// - `player: "$target.current_controller.0"` (5 occ) or closed
///   `player: {"index": 0, "kind": "target_controller_information", "schema_version": 1}`
///   (19 occ) -> `RecipientRef::TargetController { slot: 0 }` on schema v6+
///   with exactly one non-player object or stack target.
///
/// Fails closed with explicit diagnostics for unrepresented player bindings
/// (`$context.player`, `$context.previous_controller`, `$context.controller`).
pub(super) fn lower_lose_life_w7(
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
    if ctx.current_ability.is_none() {
        return Err(err("lose_life requires an enclosing ability context"));
    }

    if map.contains_key("scope") {
        require_exact_keys(map, &["op", "scope", "amount"], "lose_life")?;
        let scope = req_str(map, "scope", "lose_life")?;
        let losers = match scope {
            "all_active_players" => RecipientRef::AllPlayers,
            "each_opponent" => RecipientRef::Opponents,
            other => {
                return Err(err(format!("lose_life has unsupported scope `{other}`")));
            }
        };
        if !targets.is_empty() {
            return Err(err(format!(
                "lose_life scope `{scope}` cannot bind {} additional target(s)",
                targets.len()
            )));
        }
        let amount = lower_dynamic_life_amount(
            ctx,
            req_field(map, "amount", "lose_life")?,
            "lose_life.amount",
        )?;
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
    if is_target_controller_player_slot0(player_val) {
        if !is_non_player_object_or_stack_target(targets) {
            return Err(err(format!(
                "lose_life target-controller binding requires exactly one non-player object or stack target, got {} target(s)",
                targets.len()
            )));
        }
        let amount = lower_dynamic_life_amount(
            ctx,
            req_field(map, "amount", "lose_life")?,
            "lose_life.amount",
        )?;
        return Ok(Operation::LifeBatch {
            batch: LifeBatch {
                amount,
                losers: RecipientRef::TargetController { slot: 0 },
                gain: CompanionGain::None,
            },
        });
    }
    if player_val.is_object() {
        return Err(err(
            "lose_life has unsupported or malformed object `player` binding",
        ));
    }
    let player = req_str(map, "player", "lose_life")?;
    match player {
        "$context.defending_player" => {
            if !targets.is_empty() {
                return Err(err(
                    "defending-player lose_life cannot bind additional targets",
                ));
            }
            if !is_attack_trigger_event(ctx) {
                let ev = ctx
                    .current_ability
                    .map(|a| a.event.as_str())
                    .unwrap_or("<none>");
                return Err(err(format!(
                    "lose_life `$context.defending_player` requires an attack trigger binding (`TriggerEvent::Attacked`/`SelfAttacked`), got event `{ev}`"
                )));
            }
            let amount = lower_dynamic_life_amount(
                ctx,
                req_field(map, "amount", "lose_life")?,
                "lose_life.amount",
            )?;
            Ok(Operation::LifeBatch {
                batch: LifeBatch {
                    amount,
                    losers: RecipientRef::DeclaredAttack,
                    gain: CompanionGain::None,
                },
            })
        }
        "$context.player" => Err(err(
            "lose_life `$context.player` requires a new `RecipientRef` event-player binding variant",
        )),
        "$context.previous_controller" => Err(err(
            "lose_life `$context.previous_controller` requires a new `RecipientRef` previous-controller binding variant",
        )),
        "$context.controller" => Err(err(
            "lose_life `$context.controller` requires a new `RecipientRef` event-controller binding variant",
        )),
        other => Err(err(format!(
            "lose_life has unsupported player binding `{other}`"
        ))),
    }
}

/// Strict Wave 7M lowering for opponent life-batch opcodes when paired with a
/// single target slot (e.g. Deathrite Shaman, Hazel's Nocturne, Gollum the Abandoned).
///
/// `Operation::LifeBatch { losers: RecipientRef::Opponents, .. }` has
/// `target_slot() == None`, so `effects/admission.rs:645-700` admits it alongside
/// a preceding target-consuming operation such as `Exile` on schema v6+.
pub(super) fn lower_life_batch_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("opponents life batch requires schema version 3+"));
    }
    if ctx.current_ability.is_none() {
        return Err(err(
            "opponents life batch requires an enclosing ability context",
        ));
    }
    if targets.len() > 1 {
        return Err(err(format!(
            "opponents life batch supports at most 1 sibling target slot, got {}",
            targets.len()
        )));
    }
    if !targets.is_empty() && ctx.schema_version < 6 {
        return Err(err(
            "opponents life batch with a sibling target slot requires schema version 6+",
        ));
    }

    let op = req_str(map, "op", "life_batch")?;
    match op {
        "lose_life_each_opponent" => {
            require_exact_keys(map, &["op", "amount"], "lose_life_each_opponent")?;
            let raw_amount = req_field(map, "amount", "lose_life_each_opponent")?;
            let amount = if let Some(fixed) = as_positive_u32(raw_amount) {
                AmountExpr::Fixed(fixed as i32)
            } else if ctx.schema_version >= 6 {
                lower_dynamic_life_amount(ctx, raw_amount, "lose_life_each_opponent.amount")?
            } else {
                return Err(err(
                    "lose_life_each_opponent dynamic amount requires schema version 6+",
                ));
            };
            Ok(Operation::LifeBatch {
                batch: LifeBatch {
                    amount,
                    losers: RecipientRef::Opponents,
                    gain: CompanionGain::None,
                },
            })
        }
        "drain_each_opponent" => {
            require_exact_keys(map, &["op", "amount"], "drain_each_opponent")?;
            let raw_amount = req_field(map, "amount", "drain_each_opponent")?;
            let amount = if let Some(fixed) = as_positive_u32(raw_amount) {
                AmountExpr::Fixed(fixed as i32)
            } else if ctx.schema_version >= 6 {
                lower_dynamic_life_amount(ctx, raw_amount, "drain_each_opponent.amount")?
            } else {
                return Err(err(
                    "drain_each_opponent dynamic amount requires schema version 6+",
                ));
            };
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
        "life_loss_then_gain_actual" => {
            require_exact_keys(
                map,
                &["op", "player", "amount", "schema_version"],
                "life_loss_then_gain_actual",
            )?;
            if req_str(map, "player", "life_loss_then_gain_actual")? != "$controller" {
                return Err(err(
                    "life_loss_then_gain_actual requires player `$controller`",
                ));
            }
            if as_u16(req_field(
                map,
                "schema_version",
                "life_loss_then_gain_actual",
            )?) != Some(1)
            {
                return Err(err("life_loss_then_gain_actual requires schema_version 1"));
            }
            let raw_amount = req_field(map, "amount", "life_loss_then_gain_actual")?;
            let amount = if let Some(fixed) = as_positive_u32(raw_amount) {
                AmountExpr::Fixed(fixed as i32)
            } else if ctx.schema_version >= 6 {
                lower_dynamic_life_amount(ctx, raw_amount, "life_loss_then_gain_actual.amount")?
            } else {
                return Err(err(
                    "life_loss_then_gain_actual dynamic amount requires schema version 6+",
                ));
            };
            Ok(Operation::LifeBatch {
                batch: LifeBatch {
                    amount,
                    losers: RecipientRef::Opponents,
                    gain: CompanionGain::CommittedLoss {
                        recipient: RecipientRef::Controller,
                    },
                },
            })
        }
        other => Err(err(format!(
            "life_batch_w7 received unsupported opcode `{other}`"
        ))),
    }
}

/// Strict Wave 7M delegation helper for `offer_optional_payment` /
/// `offer_optional_mana_payment` with `payment.kind` in `["life", "pay_life"]`
/// (e.g. Arrogant Poet -> `OptionalPaymentCost::PayLife`).
pub(super) fn lower_offer_optional_life_payment_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let payment = req_field(map, "payment", "offer_optional_life_payment")?
        .as_object()
        .ok_or_else(|| err("offer_optional_life_payment `payment` must be an object"))?;
    let kind = req_str(payment, "kind", "offer_optional_life_payment.payment")?;
    if !matches!(kind, "life" | "pay_life") {
        return Err(err(format!(
            "offer_optional_life_payment expected payment kind `life` or `pay_life`, got `{kind}`"
        )));
    }
    super::batch_ops::lower_offer_optional_payment(ctx, map, targets, derivatives)
}

// ============================================================================
// Explicit fail-closed gap diagnostics for unrepresented w7_inst_life opcodes
// ============================================================================

fn lower_set_life_total_value_w7(raw: &Value, label: &str) -> LoweringResult<SetLifeTotalValue> {
    let value_map = raw
        .as_object()
        .ok_or_else(|| err(format!("{label} must be an object")))?;
    if as_u16(req_field(value_map, "schema_version", label)?) != Some(1) {
        return Err(err(format!("{label} requires schema_version 1")));
    }
    let kind = req_str(value_map, "kind", label)?;
    match kind {
        "fixed" => {
            require_exact_keys(value_map, &["kind", "total", "schema_version"], label)?;
            let raw_total = req_field(value_map, "total", label)?;
            let total = raw_total
                .as_u64()
                .filter(|n| *n <= u64::from(i32::MAX as u32))
                .ok_or_else(|| {
                    err(format!(
                        "{label}.total must be a non-negative integer within i32 range"
                    ))
                })? as u32;
            Ok(SetLifeTotalValue::Fixed(total))
        }
        "twice_current" => {
            require_exact_keys(value_map, &["kind", "schema_version"], label)?;
            Ok(SetLifeTotalValue::TwiceCurrent)
        }
        "lowest" => {
            require_exact_keys(value_map, &["kind", "schema_version"], label)?;
            Ok(SetLifeTotalValue::LowestActiveLife)
        }
        "highest" => {
            require_exact_keys(value_map, &["kind", "schema_version"], label)?;
            Ok(SetLifeTotalValue::HighestActiveLife)
        }
        "starting" => {
            require_exact_keys(value_map, &["kind", "schema_version"], label)?;
            Ok(SetLifeTotalValue::StartingLife)
        }
        "starting_half_rounded_up" => {
            require_exact_keys(value_map, &["kind", "schema_version"], label)?;
            Ok(SetLifeTotalValue::StartingLifeHalfRoundedUp)
        }
        "creatures" => {
            require_exact_keys(value_map, &["kind", "schema_version"], label)?;
            Ok(SetLifeTotalValue::ControlledCreaturesCount)
        }
        "permanents" => {
            require_exact_keys(value_map, &["kind", "schema_version"], label)?;
            Ok(SetLifeTotalValue::ControlledPermanentsCount)
        }
        "library" => {
            require_exact_keys(value_map, &["kind", "schema_version"], label)?;
            Ok(SetLifeTotalValue::LibraryCount)
        }
        "controlled_creature_toughness" => {
            require_exact_keys(value_map, &["kind", "schema_version"], label)?;
            Ok(SetLifeTotalValue::ControlledCreatureMaxToughness)
        }
        "source_charge_life_total" => {
            require_exact_keys(value_map, &["kind", "schema_version"], label)?;
            Ok(SetLifeTotalValue::SourceChargeCounters)
        }
        other => Err(err(format!(
            "{label} has unsupported value kind `{other}`"
        ))),
    }
}

pub(super) fn lower_set_life_total_gap_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("set_life_total requires schema version 6+"));
    }
    if req_str(map, "op", "set_life_total")? != "set_life_total" {
        return Err(err("set_life_total received unexpected opcode"));
    }
    if as_u16(req_field(map, "schema_version", "set_life_total")?) != Some(1) {
        return Err(err("set_life_total requires schema_version 1"));
    }
    let has_player = map.contains_key("player");
    let has_scope = map.contains_key("scope");
    let recipient = match (has_player, has_scope) {
        (true, false) => {
            require_exact_keys(
                map,
                &["op", "player", "value", "schema_version"],
                "set_life_total",
            )?;
            match req_str(map, "player", "set_life_total")? {
                "$controller" => RecipientRef::Controller,
                "$target.0" => {
                    if targets.len() != 1
                        || !matches!(
                            targets[0],
                            TargetRequirement::Player | TargetRequirement::OpponentPlayer
                        )
                    {
                        return Err(err(
                            "set_life_total `$target.0` requires exactly one Player or OpponentPlayer target",
                        ));
                    }
                    RecipientRef::AnnouncedTarget { slot: 0 }
                }
                "$context.defending_player" => {
                    if !targets.is_empty() {
                        return Err(err(
                            "set_life_total `$context.defending_player` cannot bind additional targets",
                        ));
                    }
                    if !is_attack_trigger_event(ctx) {
                        let ev = ctx
                            .current_ability
                            .map(|a| a.event.as_str())
                            .unwrap_or("<none>");
                        return Err(err(format!(
                            "set_life_total `$context.defending_player` requires an attack trigger binding (`TriggerEvent::Attacked`/`SelfAttacked`), got event `{ev}`"
                        )));
                    }
                    RecipientRef::DeclaredAttack
                }
                other => {
                    return Err(err(format!(
                        "set_life_total has unsupported player binding `{other}`"
                    )));
                }
            }
        }
        (false, true) => {
            require_exact_keys(
                map,
                &["op", "scope", "value", "schema_version"],
                "set_life_total",
            )?;
            if !targets.is_empty() {
                return Err(err(
                    "set_life_total `scope` cannot bind additional targets",
                ));
            }
            match req_str(map, "scope", "set_life_total")? {
                "all_active_players" => RecipientRef::AllPlayers,
                other => {
                    return Err(err(format!(
                        "set_life_total has unsupported scope `{other}`"
                    )));
                }
            }
        }
        _ => {
            return Err(err(
                "set_life_total requires exactly one of `player` or `scope`",
            ));
        }
    };
    let value = lower_set_life_total_value_w7(
        req_field(map, "value", "set_life_total")?,
        "set_life_total.value",
    )?;
    let op = Operation::SetLifeTotal { recipient, value };
    op.validate().map_err(|e| err(e.to_string()))?;
    Ok(op)
}

pub(super) fn lower_gain_control_set_gap_w7(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = req_str(map, "op", "gain_control_set")?;
    Err(err(format!(
        "unsupported effect instruction opcode `{op}`: requires new `Operation::GainControlSet` variant (19 corpus occ)"
    )))
}

pub(super) fn lower_exchange_two_life_totals_gap_w7(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = req_str(map, "op", "exchange_two_life_totals")?;
    Err(err(format!(
        "unsupported effect instruction opcode `{op}`: requires new `Operation::ExchangeLifeTotals` variant (5 corpus occ)"
    )))
}

pub(super) fn lower_cumulative_upkeep_life_gap_w7(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = req_str(map, "op", "cumulative_upkeep_life")?;
    Err(err(format!(
        "unsupported effect instruction opcode `{op}`: requires new `Operation::CumulativeUpkeepLife` variant (5 corpus occ)"
    )))
}

pub(super) fn lower_choose_cards_apnap_declined_life_loss_gap_w7(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !map.contains_key("declined_life_loss") {
        return Err(err(
            "choose_cards_apnap_declined_life_loss_gap_w7 called without `declined_life_loss`",
        ));
    }
    Err(err(
        "choose_cards_apnap has unsupported field `declined_life_loss`: requires `ApnapSelection` declined-life-loss variant (10 corpus occ)",
    ))
}

pub(super) fn lower_lose_game_gap_w7(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = req_str(map, "op", "lose_game")?;
    Err(err(format!(
        "unsupported effect instruction opcode `{op}`: requires new `Operation::LoseGame` variant (12 corpus occ)"
    )))
}

pub(super) fn lower_exchange_life_and_source_characteristic_gap_w7(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = req_str(map, "op", "exchange_life_and_source_characteristic")?;
    Err(err(format!(
        "unsupported effect instruction opcode `{op}`: requires new `Operation::ExchangeLifeAndSourceCharacteristic` variant (3 corpus occ)"
    )))
}

pub(super) fn lower_tap_any_number_creatures_gain_life_gap_w7(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = req_str(map, "op", "tap_any_number_creatures_gain_life")?;
    Err(err(format!(
        "unsupported effect instruction opcode `{op}`: requires new `Operation::TapAnyNumberCreaturesGainLife` variant (2 corpus occ)"
    )))
}

pub(super) fn lower_gain_control_stack_spell_gap_w7(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !map.contains_key("stack_spell_control") {
        return Err(err(
            "gain_control_stack_spell_gap_w7 called without `stack_spell_control`",
        ));
    }
    Err(err(
        "gain_control `stack_spell_control` requires a new `Operation::GainControlStackSpell` variant (3 corpus occ)",
    ))
}

/// Returns the canonical gap diagnostic for non-instruction items in `w7_inst_life.json`.
pub(super) fn classify_w7_inst_life_non_instruction_gap(key: &str) -> Option<&'static str> {
    match key {
        "web-slinging" => Some(
            "lifecycle kind `web-slinging` has no `CastPermission` variant in `artifacts/cast_permissions.rs`",
        ),
        "controller_life_above_starting" => {
            Some("unrepresented turn-history/public-state metric `controller_life_above_starting`")
        }
        "controller_life_at_most" => Some(
            "upkeep intervening condition `controller_life_at_most` requires a new `events::InterveningCondition` variant",
        ),
        "controller_life_at_least" => Some(
            "upkeep intervening condition `controller_life_at_least` requires a new `events::InterveningCondition` variant",
        ),
        "life" => Some("unrepresented public quantity scope `life`"),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

    fn test_record(mana_cost: Option<&str>) -> CardRecord {
        let mut val = json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Test Card",
            "layout": "normal",
            "type_line": "Creature",
            "colors": ["B"],
            "color_identity": ["B"],
            "keywords": [],
            "faces": []
        });
        if let Some(mc) = mana_cost {
            val["mana_cost"] = json!(mc);
        }
        serde_json::from_value(val).expect("valid CardRecord fixture")
    }

    fn test_program_with_event(event: &str) -> CardProgram {
        serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "trust_level": "trusted",
            "requires_arbiter": false,
            "faces": [],
            "abilities": [{
                "key": "trigger:front:n1",
                "ability_id": "trigger:front:n1",
                "event": event,
                "active_zone": "battlefield",
                "trust_level": "trusted",
                "requires_arbiter": false,
                "coverage": [],
                "capability_dependencies": [],
                "effects": [],
                "handlers": []
            }],
            "residuals": []
        }))
        .expect("valid CardProgram fixture")
    }

    fn obj(v: Value) -> Map<String, Value> {
        v.as_object().expect("json object").clone()
    }

    fn ctx_for<'a>(
        record: &'a CardRecord,
        program: &'a CardProgram,
        schema_version: u16,
    ) -> LoweringContext<'a> {
        let mut ctx = LoweringContext::new(record, program, schema_version);
        let ability: Option<&'a AbilityIR> = program.abilities.first();
        ctx.current_ability = ability;
        ctx
    }

    #[test]
    fn lose_life_defending_player_accept_attack_and_reject_blocked_and_extra_target() {
        let rec = test_record(Some("{1}{B}"));
        let atk_prog = test_program_with_event("creature.attacks");
        let atk_ctx = ctx_for(&rec, &atk_prog, 6);
        let mut derivs = Vec::new();

        // Accept: Agate-Blade Assassin shape
        let op = lower_lose_life_w7(
            &atk_ctx,
            &obj(json!({
                "op": "lose_life",
                "player": "$context.defending_player",
                "amount": 1
            })),
            &[],
            &mut derivs,
        )
        .expect("attack trigger defending_player lose_life lowers");
        assert!(matches!(
            op,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(1),
                    losers: RecipientRef::DeclaredAttack,
                    gain: CompanionGain::None,
                }
            }
        ));

        // Reject: schema v5
        let v5_ctx = ctx_for(&rec, &atk_prog, 5);
        assert!(
            lower_lose_life_w7(
                &v5_ctx,
                &obj(json!({
                    "op": "lose_life",
                    "player": "$context.defending_player",
                    "amount": 1
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // Reject: non-empty target slice
        assert!(
            lower_lose_life_w7(
                &atk_ctx,
                &obj(json!({
                    "op": "lose_life",
                    "player": "$context.defending_player",
                    "amount": 1
                })),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .is_err()
        );

        // Reject: creature.becomes_blocked (not admitted in effects/admission.rs:978-988)
        let blk_prog = test_program_with_event("creature.becomes_blocked");
        let blk_ctx = ctx_for(&rec, &blk_prog, 6);
        let blk_err = lower_lose_life_w7(
            &blk_ctx,
            &obj(json!({
                "op": "lose_life",
                "player": "$context.defending_player",
                "amount": 4
            })),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(blk_err.contains("creature.becomes_blocked"));
    }

    #[test]
    fn lose_life_all_active_players_accept_fixed_and_x_and_reject_targets_and_bad_amount() {
        let rec = test_record(Some("{X}{B}{B}"));
        let prog = test_program_with_event("spell.cast");
        let ctx = ctx_for(&rec, &prog, 6);
        let mut derivs = Vec::new();

        // Accept: Caustic Hound fixed amount
        let fixed = lower_lose_life_w7(
            &ctx,
            &obj(json!({
                "op": "lose_life",
                "scope": "all_active_players",
                "amount": 4
            })),
            &[],
            &mut derivs,
        )
        .expect("all_active_players fixed lowers");
        assert!(matches!(
            fixed,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(4),
                    losers: RecipientRef::AllPlayers,
                    gain: CompanionGain::None,
                }
            }
        ));

        // Accept: Death Cloud announced X amount
        let x_op = lower_lose_life_w7(
            &ctx,
            &obj(json!({
                "op": "lose_life",
                "scope": "all_active_players",
                "amount": {
                    "kind": "cast_x_effect_amount",
                    "coefficient": 1,
                    "schema_version": 1
                }
            })),
            &[],
            &mut derivs,
        )
        .expect("all_active_players X lowers");
        assert!(matches!(
            x_op,
            Operation::LifeBatch {
                batch: LifeBatch {
                    losers: RecipientRef::AllPlayers,
                    ..
                }
            }
        ));

        // Reject: target-bearing (Fear // Loathing)
        assert!(
            lower_lose_life_w7(
                &ctx,
                &obj(json!({
                    "op": "lose_life",
                    "scope": "all_active_players",
                    "amount": 2
                })),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .is_err()
        );

        // Reject: unrepresented amount kind
        let kind_err = lower_lose_life_w7(
            &ctx,
            &obj(json!({
                "op": "lose_life",
                "scope": "all_active_players",
                "amount": { "kind": "half_quantity", "schema_version": 1 }
            })),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(kind_err.contains("half_quantity"));
    }

    #[test]
    fn lose_life_target_controller_accepts_object_and_stack_and_rejects_adjacent() {
        let rec = test_record(Some("{U}{U}{B}"));
        let prog = test_program_with_event("spell.cast");
        let ctx = ctx_for(&rec, &prog, 6);
        let mut derivs = Vec::new();
        let stack_target = TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        };

        // Accept: Undermine shape (`$target.current_controller.0` + stack target)
        let tc_str = lower_lose_life_w7(
            &ctx,
            &obj(json!({
                "op": "lose_life",
                "player": "$target.current_controller.0",
                "amount": 3
            })),
            &[stack_target.clone()],
            &mut derivs,
        )
        .expect("`$target.current_controller.0` with stack target lowers on v6");
        assert!(matches!(
            tc_str,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(3),
                    losers: RecipientRef::TargetController { slot: 0 },
                    gain: CompanionGain::None,
                }
            }
        ));

        // Accept: Bitter Downfall shape (`target_controller_information` + creature target)
        let tc_obj = lower_lose_life_w7(
            &ctx,
            &obj(json!({
                "op": "lose_life",
                "player": {
                    "index": 0,
                    "kind": "target_controller_information",
                    "schema_version": 1
                },
                "amount": 2
            })),
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .expect("`target_controller_information` with creature target lowers on v6");
        assert!(matches!(
            tc_obj,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(2),
                    losers: RecipientRef::TargetController { slot: 0 },
                    gain: CompanionGain::None,
                }
            }
        ));

        // Reject: schema v5
        let v5_ctx = ctx_for(&rec, &prog, 5);
        assert!(
            lower_lose_life_w7(
                &v5_ctx,
                &obj(json!({
                    "op": "lose_life",
                    "player": "$target.current_controller.0",
                    "amount": 3
                })),
                &[stack_target.clone()],
                &mut derivs,
            )
            .is_err()
        );

        // Reject: missing target, multi-target, player target, AnyTarget
        for bad_targets in [
            vec![],
            vec![TargetRequirement::Creature, TargetRequirement::Creature],
            vec![TargetRequirement::Player],
            vec![TargetRequirement::AnyTarget],
        ] {
            assert!(
                lower_lose_life_w7(
                    &ctx,
                    &obj(json!({
                        "op": "lose_life",
                        "player": "$target.current_controller.0",
                        "amount": 2
                    })),
                    &bad_targets,
                    &mut derivs,
                )
                .is_err()
            );
        }

        // Reject: extra key on outer map
        assert!(
            lower_lose_life_w7(
                &ctx,
                &obj(json!({
                    "op": "lose_life",
                    "player": "$target.current_controller.0",
                    "amount": 2,
                    "extra": true
                })),
                &[stack_target],
                &mut derivs,
            )
            .is_err()
        );

        // Reject: malformed target_controller_information object (bad index, version, extra key)
        for bad_player in [
            json!({ "index": 1, "kind": "target_controller_information", "schema_version": 1 }),
            json!({ "index": 0, "kind": "target_controller_information", "schema_version": 2 }),
            json!({ "index": 0, "kind": "target_controller_information", "schema_version": 1, "extra": 1 }),
        ] {
            assert!(
                lower_lose_life_w7(
                    &ctx,
                    &obj(json!({
                        "op": "lose_life",
                        "player": bad_player,
                        "amount": 2
                    })),
                    &[TargetRequirement::Creature],
                    &mut derivs,
                )
                .is_err()
            );
        }
    }

    #[test]
    fn lose_life_unrepresented_player_bindings_fail_closed() {
        let rec = test_record(Some("{2}{B}"));
        let prog = test_program_with_event("creature.dies");
        let ctx = ctx_for(&rec, &prog, 6);
        let mut derivs = Vec::new();

        for (binding, needle) in [
            ("$context.player", "event-player"),
            ("$context.previous_controller", "previous-controller"),
            ("$context.controller", "event-controller"),
        ] {
            let msg = lower_lose_life_w7(
                &ctx,
                &obj(json!({
                    "op": "lose_life",
                    "player": binding,
                    "amount": 2
                })),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message;
            assert!(msg.contains(needle), "expected `{needle}` in `{msg}`");
        }
    }

    #[test]
    fn life_batch_with_single_sibling_target_accepts_deathrite_and_rejects_multi_or_v5() {
        let rec = test_record(Some("{B}"));
        let prog = test_program_with_event("ability.activate");
        let ctx = ctx_for(&rec, &prog, 6);
        let mut derivs = Vec::new();

        let op = lower_life_batch_w7(
            &ctx,
            &obj(json!({
                "op": "lose_life_each_opponent",
                "amount": 2
            })),
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .expect("Deathrite Shaman shape lowers on v6");
        assert!(matches!(
            op,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(2),
                    losers: RecipientRef::Opponents,
                    gain: CompanionGain::None,
                }
            }
        ));

        // Reject: schema v5 with sibling target
        let v5_ctx = ctx_for(&rec, &prog, 5);
        assert!(
            lower_life_batch_w7(
                &v5_ctx,
                &obj(json!({
                    "op": "lose_life_each_opponent",
                    "amount": 2
                })),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .is_err()
        );

        // Reject: >1 sibling target slots
        assert!(
            lower_life_batch_w7(
                &ctx,
                &obj(json!({
                    "op": "drain_each_opponent",
                    "amount": 2
                })),
                &[TargetRequirement::Player, TargetRequirement::Creature],
                &mut derivs,
            )
            .is_err()
        );
    }

    #[test]
    fn set_life_total_lowers_all_corpus_shapes_and_gates() {
        let rec = test_record(Some("{5}{W}{W}"));
        let prog = test_program_with_event("spell.cast");
        let ctx = ctx_for(&rec, &prog, 6);
        let v5_ctx = ctx_for(&rec, &prog, 5);
        let atk_prog = test_program_with_event("creature.attacks");
        let atk_ctx = ctx_for(&rec, &atk_prog, 6);
        let unblk_prog = test_program_with_event("creature.unblocked");
        let unblk_ctx = ctx_for(&rec, &unblk_prog, 6);
        let mut derivs = Vec::new();

        // Reject schema v5
        assert!(
            lower_set_life_total_gap_w7(
                &v5_ctx,
                &obj(json!({
                    "op": "set_life_total",
                    "player": "$controller",
                    "schema_version": 1,
                    "value": {"kind": "starting", "schema_version": 1}
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // All 11 SetLifeTotalValue variants on $controller / all_active_players
        let controller_cases = vec![
            (
                json!({"kind": "fixed", "schema_version": 1, "total": 10}),
                SetLifeTotalValue::Fixed(10),
            ),
            (
                json!({"kind": "twice_current", "schema_version": 1}),
                SetLifeTotalValue::TwiceCurrent,
            ),
            (
                json!({"kind": "lowest", "schema_version": 1}),
                SetLifeTotalValue::LowestActiveLife,
            ),
            (
                json!({"kind": "highest", "schema_version": 1}),
                SetLifeTotalValue::HighestActiveLife,
            ),
            (
                json!({"kind": "starting", "schema_version": 1}),
                SetLifeTotalValue::StartingLife,
            ),
            (
                json!({"kind": "starting_half_rounded_up", "schema_version": 1}),
                SetLifeTotalValue::StartingLifeHalfRoundedUp,
            ),
            (
                json!({"kind": "creatures", "schema_version": 1}),
                SetLifeTotalValue::ControlledCreaturesCount,
            ),
            (
                json!({"kind": "permanents", "schema_version": 1}),
                SetLifeTotalValue::ControlledPermanentsCount,
            ),
            (
                json!({"kind": "library", "schema_version": 1}),
                SetLifeTotalValue::LibraryCount,
            ),
            (
                json!({"kind": "controlled_creature_toughness", "schema_version": 1}),
                SetLifeTotalValue::ControlledCreatureMaxToughness,
            ),
            (
                json!({"kind": "source_charge_life_total", "schema_version": 1}),
                SetLifeTotalValue::SourceChargeCounters,
            ),
        ];
        for (raw_val, expected_val) in controller_cases {
            let op = lower_set_life_total_gap_w7(
                &ctx,
                &obj(json!({
                    "op": "set_life_total",
                    "player": "$controller",
                    "schema_version": 1,
                    "value": raw_val
                })),
                &[],
                &mut derivs,
            )
            .expect("controller set_life_total lowers");
            assert_eq!(
                op,
                Operation::SetLifeTotal {
                    recipient: RecipientRef::Controller,
                    value: expected_val,
                }
            );
        }

        // Targeted player ($target.0) with Player and OpponentPlayer
        for req in [TargetRequirement::Player, TargetRequirement::OpponentPlayer] {
            let op = lower_set_life_total_gap_w7(
                &ctx,
                &obj(json!({
                    "op": "set_life_total",
                    "player": "$target.0",
                    "schema_version": 1,
                    "value": {"kind": "fixed", "schema_version": 1, "total": 10}
                })),
                &[req],
                &mut derivs,
            )
            .expect("targeted set_life_total lowers");
            assert_eq!(
                op,
                Operation::SetLifeTotal {
                    recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                    value: SetLifeTotalValue::Fixed(10),
                }
            );
        }

        // Scope: all_active_players
        let op_all = lower_set_life_total_gap_w7(
            &ctx,
            &obj(json!({
                "op": "set_life_total",
                "scope": "all_active_players",
                "schema_version": 1,
                "value": {"kind": "lowest", "schema_version": 1}
            })),
            &[],
            &mut derivs,
        )
        .expect("all_active_players set_life_total lowers");
        assert_eq!(
            op_all,
            Operation::SetLifeTotal {
                recipient: RecipientRef::AllPlayers,
                value: SetLifeTotalValue::LowestActiveLife,
            }
        );

        // $context.defending_player accepted on attack trigger, rejected on creature.unblocked
        let op_def = lower_set_life_total_gap_w7(
            &atk_ctx,
            &obj(json!({
                "op": "set_life_total",
                "player": "$context.defending_player",
                "schema_version": 1,
                "value": {"kind": "fixed", "schema_version": 1, "total": 1}
            })),
            &[],
            &mut derivs,
        )
        .expect("attack trigger defending_player set_life_total lowers");
        assert_eq!(
            op_def,
            Operation::SetLifeTotal {
                recipient: RecipientRef::DeclaredAttack,
                value: SetLifeTotalValue::Fixed(1),
            }
        );
        assert!(
            lower_set_life_total_gap_w7(
                &unblk_ctx,
                &obj(json!({
                    "op": "set_life_total",
                    "player": "$context.defending_player",
                    "schema_version": 1,
                    "value": {"kind": "fixed", "schema_version": 1, "total": 1}
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // Reject invalid target shape, both player+scope, missing both, unknown kind, extra key
        assert!(
            lower_set_life_total_gap_w7(
                &ctx,
                &obj(json!({
                    "op": "set_life_total",
                    "player": "$target.0",
                    "schema_version": 1,
                    "value": {"kind": "fixed", "schema_version": 1, "total": 1}
                })),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .is_err()
        );
        assert!(
            lower_set_life_total_gap_w7(
                &ctx,
                &obj(json!({
                    "op": "set_life_total",
                    "player": "$controller",
                    "scope": "all_active_players",
                    "schema_version": 1,
                    "value": {"kind": "lowest", "schema_version": 1}
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );
        assert!(
            lower_set_life_total_gap_w7(
                &ctx,
                &obj(json!({
                    "op": "set_life_total",
                    "schema_version": 1,
                    "value": {"kind": "lowest", "schema_version": 1}
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );
        assert!(
            lower_set_life_total_gap_w7(
                &ctx,
                &obj(json!({
                    "op": "set_life_total",
                    "player": "$controller",
                    "schema_version": 1,
                    "value": {"kind": "unknown_kind", "schema_version": 1}
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );
        assert!(
            lower_set_life_total_gap_w7(
                &ctx,
                &obj(json!({
                    "op": "set_life_total",
                    "player": "$controller",
                    "schema_version": 1,
                    "extra": true,
                    "value": {"kind": "starting", "schema_version": 1}
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );
    }

    #[test]
    fn gap_handlers_return_explicit_diagnostics() {
        let rec = test_record(Some("{1}{B}"));
        let prog = test_program_with_event("spell.cast");
        let ctx = ctx_for(&rec, &prog, 6);
        let mut derivs = Vec::new();

        assert!(
            lower_gain_control_set_gap_w7(
                &ctx,
                &obj(json!({"op": "gain_control_set"})),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("GainControlSet")
        );

        assert!(
            lower_exchange_two_life_totals_gap_w7(
                &ctx,
                &obj(json!({"op": "exchange_two_life_totals"})),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("ExchangeLifeTotals")
        );

        assert!(
            lower_cumulative_upkeep_life_gap_w7(
                &ctx,
                &obj(json!({"op": "cumulative_upkeep_life"})),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("CumulativeUpkeepLife")
        );

        assert!(
            lower_choose_cards_apnap_declined_life_loss_gap_w7(
                &ctx,
                &obj(json!({"op": "choose_cards_apnap", "declined_life_loss": 3})),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("declined_life_loss")
        );

        assert!(
            lower_lose_game_gap_w7(&ctx, &obj(json!({"op": "lose_game"})), &[], &mut derivs,)
                .unwrap_err()
                .message
                .contains("LoseGame")
        );

        assert!(
            lower_exchange_life_and_source_characteristic_gap_w7(
                &ctx,
                &obj(json!({"op": "exchange_life_and_source_characteristic"})),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("ExchangeLifeAndSourceCharacteristic")
        );

        assert!(
            lower_tap_any_number_creatures_gain_life_gap_w7(
                &ctx,
                &obj(json!({"op": "tap_any_number_creatures_gain_life"})),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("TapAnyNumberCreaturesGainLife")
        );

        assert!(
            lower_gain_control_stack_spell_gap_w7(
                &ctx,
                &obj(json!({"op": "gain_control", "stack_spell_control": 1})),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("GainControlStackSpell")
        );

        for key in [
            "web-slinging",
            "controller_life_above_starting",
            "controller_life_at_most",
            "controller_life_at_least",
            "life",
        ] {
            assert!(
                classify_w7_inst_life_non_instruction_gap(key).is_some(),
                "missing gap classifier for `{key}`"
            );
        }
    }

    #[test]
    fn wave8_life_op_lowers_aetherflux_and_tainted_sigil_and_rejects_adjacent() {
        let rec = test_record(Some("{4}"));
        let prog = test_program_with_event("spell.cast");
        let ctx = ctx_for(&rec, &prog, 6);
        let mut derivs = Vec::new();

        // Accept: Aetherflux Reservoir shape
        let aetherflux = lower_life_op_w8(
            &ctx,
            &obj(json!({
                "op": "life",
                "player": "$controller",
                "delta": {
                    "kind": "current_turn_spell_count_life",
                    "recipient": "controller",
                    "schema_version": 1
                }
            })),
            &[],
            &mut derivs,
        )
        .expect("Aetherflux Reservoir shape lowers on v6");
        assert!(matches!(
            aetherflux,
            Operation::GainLifeAmount {
                recipient: RecipientRef::Controller,
                amount: AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                            scope: ZoneScope::Controller,
                        }),
                        reduction: QueryReduction::Count,
                        ..
                    },
                    read: ObjectRead::Current,
                },
            }
        ));

        // Accept: Tainted Sigil shape
        let tainted_sigil = lower_life_op_w8(
            &ctx,
            &obj(json!({
                "op": "life",
                "player": "$controller",
                "delta": {
                    "kind": "all_player_turn_life_loss_amount",
                    "schema_version": 1
                }
            })),
            &[],
            &mut derivs,
        )
        .expect("Tainted Sigil shape lowers on v6");
        assert!(matches!(
            tainted_sigil,
            Operation::GainLifeAmount {
                recipient: RecipientRef::Controller,
                amount: AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::LifeLost {
                            scope: ZoneScope::AllPlayers,
                        }),
                        reduction: QueryReduction::Count,
                        ..
                    },
                    read: ObjectRead::Current,
                },
            }
        ));

        // Reject: event_caster (Rug of Smothering)
        let rug_err = lower_life_op_w8(
            &ctx,
            &obj(json!({
                "op": "life",
                "player": "$controller",
                "delta": {
                    "kind": "current_turn_spell_count_life",
                    "recipient": "event_caster",
                    "schema_version": 1
                }
            })),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(rug_err.contains("event_caster"));

        // Reject: target_player_public_query_amount (Honorable Scout / Theft of Dreams / Corpse Augur)
        let tp_err = lower_life_op_w8(
            &ctx,
            &obj(json!({
                "op": "life",
                "player": "$controller",
                "delta": {
                    "kind": "target_player_public_query_amount",
                    "schema_version": 1,
                    "target_index": 0,
                    "amount": { "kind": "public_query_effect_amount" }
                }
            })),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(tp_err.contains("ZoneScope::TargetPlayer"));

        // Reject: cast_x_effect_amount sv=5 (Hydroid Krasis half-X rounding)
        let krasis_err = lower_life_op_w8(
            &ctx,
            &obj(json!({
                "op": "life",
                "player": "$controller",
                "delta": {
                    "kind": "cast_x_effect_amount",
                    "coefficient": 1,
                    "schema_version": 5
                }
            })),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(krasis_err.contains("half-X"));

        // Reject: schema v5
        let v5_ctx = ctx_for(&rec, &prog, 5);
        assert!(
            lower_life_op_w8(
                &v5_ctx,
                &obj(json!({
                    "op": "life",
                    "player": "$controller",
                    "delta": {
                        "kind": "all_player_turn_life_loss_amount",
                        "schema_version": 1
                    }
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // Reject: all remaining Wave 8 unrepresented amount descriptor kinds
        for kind in [
            "half_quantity",
            "target_player_public_query_amount",
            "per_player_public_query_damage_amount",
            "per_player_public_query_life_loss_amount",
            "source_entry_x_amount",
            "devoured_entry_creatures_amount",
            "nonhand_spells_cast_this_turn",
            "paid_exile_creature_power",
            "per_player_current_life_damage_amount",
        ] {
            assert!(
                classify_w8_amount_descriptor_gap(kind).is_some(),
                "missing Wave 8 gap classifier for `{kind}`"
            );
        }
    }

    #[test]
    fn wave8_life_op_lowers_committed_event_amount_on_damage_and_life_triggers() {
        let rec = test_record(Some("{1}{W}{B}"));
        let mut derivs = Vec::new();
        let committed_delta = json!({
            "kind": "scalar_effect_amount",
            "origin": "committed_event_amount",
            "schema_version": 1,
            "characteristic": null,
            "coefficient": 1,
            "binding_id": null,
            "history_fact": null
        });
        let life_map = obj(json!({
            "op": "life",
            "player": "$controller",
            "delta": committed_delta
        }));

        for event in [
            "damage.dealt",
            "damage.dealt.self",
            "damage.received",
            "combat.damage.received",
            "life.gained",
            "life.lost",
            "life.changed",
        ] {
            let prog = test_program_with_event(event);
            let ctx = ctx_for(&rec, &prog, 6);
            let op = lower_life_op_w8(&ctx, &life_map, &[], &mut derivs)
                .expect("committed_event_amount life op lowers on v6 damage/life trigger");
            assert!(matches!(
                op,
                Operation::GainLifeAmount {
                    recipient: RecipientRef::Controller,
                    amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
                }
            ));
        }

        // Accept: adjusted coefficient over committed_event_amount
        let dmg_prog = test_program_with_event("damage.dealt.self");
        let dmg_ctx = ctx_for(&rec, &dmg_prog, 6);
        let doubled = lower_life_op_w8(
            &dmg_ctx,
            &obj(json!({
                "op": "life",
                "player": "$controller",
                "delta": {
                    "kind": "scalar_effect_amount",
                    "origin": "committed_event_amount",
                    "schema_version": 1,
                    "characteristic": null,
                    "coefficient": 2,
                    "binding_id": null,
                    "history_fact": null
                }
            })),
            &[],
            &mut derivs,
        )
        .expect("adjusted committed_event_amount life op lowers on v6");
        assert!(matches!(
            doubled,
            Operation::GainLifeAmount {
                recipient: RecipientRef::Controller,
                amount: AmountExpr::Adjusted { .. },
            }
        ));

        // Reject: non-damage/non-life trigger
        let atk_prog = test_program_with_event("creature.attacks");
        let atk_ctx = ctx_for(&rec, &atk_prog, 6);
        let atk_err = lower_life_op_w8(&atk_ctx, &life_map, &[], &mut derivs)
            .unwrap_err()
            .message;
        assert!(atk_err.contains("creature.attacks"));

        // Reject: schema v5
        let v5_ctx = ctx_for(&rec, &dmg_prog, 5);
        assert!(lower_life_op_w8(&v5_ctx, &life_map, &[], &mut derivs).is_err());

        // Reject: non-empty target list
        assert!(
            lower_life_op_w8(&dmg_ctx, &life_map, &[TargetRequirement::Creature], &mut derivs)
                .is_err()
        );

        // Reject: non-spell AnnouncedX even when printed mana cost contains {X}
        let x_rec = test_record(Some("{X}{W}"));
        let x_atk_ctx = ctx_for(&x_rec, &atk_prog, 6);
        let x_err = lower_life_op_w8(
            &x_atk_ctx,
            &obj(json!({
                "op": "life",
                "player": "$controller",
                "delta": {
                    "kind": "cast_x_effect_amount",
                    "coefficient": 1,
                    "schema_version": 1
                }
            })),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(x_err.contains("spell resolution context"));
    }

    #[test]
    fn life_batch_dynamic_amounts_accept_v6_and_reject_v5_or_invalid() {
        let x_rec = test_record(Some("{X}{B}{B}"));
        let non_x_rec = test_record(Some("{2}{B}{B}"));
        let prog = test_program_with_event("spell.cast");
        let x_ctx = ctx_for(&x_rec, &prog, 6);
        let x_ctx_v5 = ctx_for(&x_rec, &prog, 5);
        let non_x_ctx = ctx_for(&non_x_rec, &prog, 6);
        let mut derivs = Vec::new();

        // Accept: Bond of Agony shape (lose_life_each_opponent + cast_x_effect_amount on v6)
        let x_lose_instr = obj(json!({
            "op": "lose_life_each_opponent",
            "amount": {
                "kind": "cast_x_effect_amount",
                "coefficient": 1,
                "schema_version": 1
            }
        }));
        let x_lose = lower_life_batch_w7(&x_ctx, &x_lose_instr, &[], &mut derivs)
            .expect("lose_life_each_opponent cast_x_effect_amount lowers on v6");
        assert!(matches!(
            x_lose,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                    losers: RecipientRef::Opponents,
                    gain: CompanionGain::None,
                }
            }
        ));

        // Accept: dynamic lose_life_each_opponent with single sibling target on v6
        let x_lose_targeted = lower_life_batch_w7(
            &x_ctx,
            &x_lose_instr,
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .expect("dynamic lose_life_each_opponent with 1 sibling target lowers on v6");
        assert!(matches!(
            x_lose_targeted,
            Operation::LifeBatch {
                batch: LifeBatch {
                    losers: RecipientRef::Opponents,
                    gain: CompanionGain::None,
                    ..
                }
            }
        ));

        // Reject: schema v5 or missing {X} in mana cost
        assert!(lower_life_batch_w7(&x_ctx_v5, &x_lose_instr, &[], &mut derivs).is_err());
        assert!(lower_life_batch_w7(&non_x_ctx, &x_lose_instr, &[], &mut derivs).is_err());

        // Accept: Grist, the Hunger Tide shape (lose_life_each_opponent + public_query_effect_amount on v6)
        let pq_lose = lower_life_batch_w7(
            &non_x_ctx,
            &obj(json!({
                "op": "lose_life_each_opponent",
                "amount": {
                    "kind": "public_query_effect_amount",
                    "coefficient": 1,
                    "schema_version": 1,
                    "quantity": {
                        "scope": "controller_zone",
                        "schema_version": 1,
                        "exclude_source": false,
                        "exclude_attached_object": false,
                        "counter_name": null,
                        "query": {
                            "zones": ["graveyard"],
                            "types_all": ["creature"],
                            "types_any": [],
                            "excluded_types": [],
                            "subtypes_all": [],
                            "supertypes_all": [],
                            "colors_all": [],
                            "colors_any": [],
                            "keywords_all": [],
                            "controller": null,
                            "owner": null,
                            "tapped": null,
                            "token": null,
                            "known_to_actor": null,
                            "exclude_ref": null,
                            "include_phased_out": false
                        }
                    }
                }
            })),
            &[],
            &mut derivs,
        )
        .expect("lose_life_each_opponent public_query_effect_amount lowers on v6");
        assert!(matches!(
            pq_lose,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::PublicQuery { .. },
                    losers: RecipientRef::Opponents,
                    gain: CompanionGain::None,
                }
            }
        ));

        // Accept: Exsanguinate shape (life_loss_then_gain_actual + cast_x_effect_amount on v6)
        let exsang_instr = obj(json!({
            "op": "life_loss_then_gain_actual",
            "player": "$controller",
            "schema_version": 1,
            "amount": {
                "kind": "cast_x_effect_amount",
                "coefficient": 1,
                "schema_version": 1
            }
        }));
        let exsang = lower_life_batch_w7(&x_ctx, &exsang_instr, &[], &mut derivs)
            .expect("life_loss_then_gain_actual cast_x_effect_amount lowers on v6");
        assert!(matches!(
            exsang,
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                    losers: RecipientRef::Opponents,
                    gain: CompanionGain::CommittedLoss {
                        recipient: RecipientRef::Controller,
                    },
                }
            }
        ));

        // Reject: schema v5 and non-{X} mana cost for life_loss_then_gain_actual dynamic X
        assert!(lower_life_batch_w7(&x_ctx_v5, &exsang_instr, &[], &mut derivs).is_err());
        assert!(lower_life_batch_w7(&non_x_ctx, &exsang_instr, &[], &mut derivs).is_err());
    }
}
