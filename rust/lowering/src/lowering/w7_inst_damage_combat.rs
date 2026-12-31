//! Wave 7M closed lowering helpers for damage, allocated damage, paid-sacrifice damage,
//! and combat-damage instruction shapes.
//!
//! Strictly reuses existing `_np_rules_native::game::artifacts::*` and `effects/admission.rs` contracts:
//! zero mirror structs, zero `todo!`/`unimplemented!`, zero card-name dispatch, zero silent drops.
//!
//! // W7_HOOKLIST:
//! // 1. `lowering/mod.rs`:
//! //    `mod w7_inst_damage_combat;`
//! // 2. `lowering/instructions.rs` — `is_admitted_targeted_damage_source(ctx)`:
//! //    delegate V6 triggered-ability check to
//! //    `super::w7_inst_damage_combat::is_admitted_targeted_damage_source_w7(ctx)`
//! //    (closes `Summon: Esper Ramuh` `saga.chapter` & any non-delayed V6 battlefield trigger
//! //    matching `effects/admission.rs::has_targeted_damage_frame`, dist=52 solo=41).
//! // 3. `lowering/instructions.rs` — `require_single_sacrifice_cost(ctx)` / `lower_damage`:
//! //    delegate `paid_sacrifice_creature_stat` check to
//! //    `super::w7_inst_damage_combat::lower_paid_damage_w7(ctx, map, targets, derivatives)`
//! //    (closes `Fling` where single creature sacrifice is in `cost_schema.additional_costs`,
//! //    dist=4 solo=4).
//! // 4. `lowering/instructions.rs` — `lower_damage_fixed_set` / `lower_allocated_damage`:
//! //    when `map.contains_key("announced_allocation")`, delegate to
//! //    `super::w7_inst_damage_combat::lower_allocated_damage_w7(ctx, map)`
//! //    (closes `Flameshot` fixed `Split` total>=1 with creature group `min: 1, max <= total`,
//! //    dist=5 solo=5; and `Rock Slide` variable `SplitAmount(AnnouncedX)` when declared X
//! //    and capability are present, dist=4 solo=4).
//! // 5. `lowering/instructions.rs` — `lower_damage_batch_base`:
//! //    surface exact `effects/admission.rs` / `DamageBatch::has_closed_groups()` diagnostics
//! //    via `super::w7_inst_damage_combat::check_damage_fixed_set_gap_w7(map)` for
//! //    `fixed_target_controller_damage` (`Granger Guildmage`, dist=66) and multi-permanent
//! //    group sets (`Flame Sweep`, dist=3).
//! // 6. Already closed in `lowering/prevention.rs` (verified read-only):
//! //    - `Ethereal Haze` (dist=42): `source_ref: null` filtered by `.filter(|v| !v.is_null())`
//! //    - `Kor Haven` (dist=5): `target_ref: null` filtered by `.filter(|v| !v.is_null())`
//! //    - `Defend the Hearth` (dist=2): `recipient_kind: "player"` -> `ScopeTargetKind::Player`
//! //    - `Moonlight Geist` (dist=13): `chosen_source` -> `ScopeObjectRef::Source` combat filter
//! // 7. Remaining verified_fail_closed (missing Operation/DamageRule/admission primitives):
//! //    - `Prismatic Circle` (`choose_damage_source` / `next_instance`, dist=37)
//! //    - `Phantom Nantuko` (`prevention.damage.fixed-self-counter.v1`, dist=33)
//! //    - `Candletrap` / `Sandskin` (`DamageRule::PreventAll` `$attached`/multi-scope, dist=31+8)
//! //    - `Phyrexian War Beast` / `Sarkhan's Rage` (`admission.rs::tapped_controller_source`, dist=29+2)
//! //    - `Arc Mage` (`admission.rs:1220` spell-only `AllocatedDamage`, dist=12)
//! //    - `Arrow Volley Trap` (`admission.rs:1256` `min: 1` & no `combat_state` filter, dist=9)
//! //    - `Comeuppance` (`aftermath` prevention feedback, dist=8)
//! //    - `Extra Arms` (`event_damage_source` binding on `Operation::Damage`, dist=7)
//! //    - `Combustible Gearhulk` (`optional_source_damage`, dist=6)
//! //    - `Heroic Sacrifice` (`create_damage_redirection`, dist=5)
//! //    - `Browbeat` (`collective_source_damage`, dist=5)
//! //    - `Armored Transport` (`DamageRule::PreventAll` `combat_pair`, dist=4)
//! //    - `Electro, Assaulting Battery` (`offer_departure_x_player_damage`, dist=3)
//! //    - `Traitor's Roar` (`CreaturePowerDamage` `target_controller_information`, dist=2)
//! //    - `Silas Renn, Seeker Adept` (`combat_damage_zone_result`, dist=2)
//! //    - `Charging Tuskodon` (`DamageRule::Multiply` self-identity source, dist=2)
//! //    - `Wojek Apothecary` (`DamagePreventionScope` Radiance `selector`, dist=2)
//! //    - `Lightning, Army of One` (`grant_target_combat_damage_multiplier`, dist=2)


use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::{TargetGroupId, TargetRequirement};
use _np_rules_native::game::artifacts::allocated_damage::AllocatedDamage;
use _np_rules_native::game::artifacts::cost::CostSlotId;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use _np_rules_native::game::artifacts::recipient::RecipientRef;

use super::context::{LoweringContext, LoweringError, LoweringResult, err, str_field, req_field, as_u16, is_spell_source};
use super::input::AbilityIR;
use super::quantities::lower_amount_with_bindings;

fn require_ability<'a>(ctx: &LoweringContext<'a>) -> LoweringResult<&'a AbilityIR> {
    ctx.current_ability
        .ok_or_else(|| err("instruction lacks its checked source ability"))
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a str> {
    str_field(map, key).ok_or_else(|| err(format!("field `{key}` must be a string")))
}

fn req_array<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a [Value]> {
    req_field(map, key)?
        .as_array()
        .map(Vec::as_slice)
        .ok_or_else(|| err(format!("field `{key}` must be an array")))
}

use super::context::require_exact_instruction_fields as require_exact_keys;

fn as_positive_u32(value: &Value) -> Option<u32> {
    value
        .as_i64()
        .filter(|&v| v > 0)
        .and_then(|v| u32::try_from(v).ok())
}

fn has_declared_x(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    ctx.record
        .mana_cost
        .as_deref()
        .is_some_and(|cost| cost.contains("{X}"))
        || ability.has_coverage("announced_x")
}

fn is_single_str_array(val: &Value, expected: &str) -> bool {
    val.as_array()
        .is_some_and(|a| a.len() == 1 && a[0].as_str() == Some(expected))
}

fn is_damageable_or_creature_group_w7(group: &Map<String, Value>) -> bool {
    let cats = group.get("categories").and_then(Value::as_array);
    let zones = group.get("zones").and_then(Value::as_array);
    let any_target = str_field(group, "predicate") == Some("damageable")
        && cats.is_some_and(|a| {
            a.len() == 2 && a[0].as_str() == Some("player") && a[1].as_str() == Some("permanent")
        })
        && zones.is_some_and(|a| {
            a.len() == 2 && a[0].as_str() == Some("player") && a[1].as_str() == Some("battlefield")
        });
    let creature_only = cats.is_some_and(|a| a.len() == 1 && a[0].as_str() == Some("permanent"))
        && zones.is_some_and(|a| a.len() == 1 && a[0].as_str() == Some("battlefield"))
        && (group
            .get("types_any")
            .is_some_and(|v| is_single_str_array(v, "creature"))
            || group
                .get("types_all")
                .is_some_and(|v| is_single_str_array(v, "creature")))
        && !group.contains_key("combat_state");
    any_target || creature_only
}

/// Returns true if the active ability matches `effects/admission.rs::has_targeted_damage_frame`.
///
/// Closes `Summon: Esper Ramuh` (`saga.chapter`, dist=52 solo=41) and any other non-delayed
/// schema-v6 battlefield triggered ability carrying `current_ability_fragment_required` and
/// `damage.source.stack_current_or_lki`.
pub(super) fn is_admitted_targeted_damage_source_w7(ctx: &LoweringContext<'_>) -> bool {
    if ctx.schema_version == 1 {
        return true;
    }
    let Some(ab) = ctx.current_ability else {
        return false;
    };
    if is_spell_source(ctx) {
        return true;
    }
    if ctx.schema_version >= 6
        && ab.event == "activate"
        && ab.active_zone == "battlefield"
        && ctx.has_capability("damage.source.stack_current_or_lki")
    {
        return true;
    }
    if ctx.schema_version >= 3 && ab.event == "activate" && ab.active_zone == "battlefield" {
        if let Some(costs) = ab.cost_schema.as_ref().and_then(Value::as_object) {
            if ctx.schema_version >= 5
                && ctx.has_capability("activation.selected_zone_change.fixed")
                && costs
                    .get("choices")
                    .and_then(Value::as_array)
                    .is_some_and(|c| c.len() == 1)
            {
                return true;
            }
            let mana_zero = costs
                .get("mana")
                .and_then(Value::as_object)
                .is_some_and(|m| m.values().all(|v| v.as_u64() == Some(0)));
            let tap_or_sac = costs.get("tap_source").and_then(Value::as_bool) == Some(true)
                || costs.get("sacrifice_source").and_then(Value::as_bool) == Some(true);
            return mana_zero && tap_or_sac;
        }
        return false;
    }
    // Mirrors `effects/admission.rs::has_targeted_damage_frame` lines 2140-2148:
    // schema-v6 admits every non-delayed-boundary triggered ability with a checked source frame.
    if ctx.schema_version >= 6
        && ab.active_zone == "battlefield"
        && ab.has_coverage("current_ability_fragment_required")
        && ab.event != "resolve"
        && ab.event != "activate"
        && !ab.event.starts_with("delayed.")
        && ctx.has_capability("damage.source.stack_current_or_lki")
    {
        return true;
    }
    if ctx.schema_version >= 2
        && ab.event == "permanent.enter.self"
        && ab.active_zone == "battlefield"
    {
        return true;
    }
    false
}

/// Validates that the resolving spell declares exactly one battlefield creature sacrifice cost,
/// accepting either `cost_schema.objects` (legacy shape) or `cost_schema.additional_costs`
/// (`Fling` shape, dist=4 solo=4).
pub(super) fn require_single_creature_sacrifice_cost_w7(
    ctx: &LoweringContext<'_>,
) -> LoweringResult<()> {
    let ability = require_ability(ctx)?;
    let Some(costs) = ability.cost_schema.as_ref().and_then(Value::as_object) else {
        return Err(err(
            "paid damage requires its one declared creature sacrifice cost",
        ));
    };
    if let Some(objs) = costs.get("objects").and_then(Value::as_array) {
        if objs.len() == 1
            && objs[0].as_object().and_then(|o| str_field(o, "kind")) == Some("sacrifice")
        {
            return Ok(());
        }
    }
    if let Some(add_costs) = costs.get("additional_costs").and_then(Value::as_array) {
        if add_costs.len() == 1 {
            if let Some(entry) = add_costs[0].as_object() {
                let kind_ok = str_field(entry, "kind") == Some("sacrifice");
                let count_ok = as_positive_u32(&entry["count"]) == Some(1);
                let pred = entry.get("predicate").and_then(Value::as_object);
                let pred_ok = pred.is_some_and(|p| {
                    let zone_ok = p
                        .get("zones")
                        .is_some_and(|z| is_single_str_array(z, "battlefield"));
                    let creature_ok = p
                        .get("types_any")
                        .is_some_and(|t| is_single_str_array(t, "creature"))
                        || p.get("types_all")
                            .is_some_and(|t| is_single_str_array(t, "creature"));
                    zone_ok && creature_ok
                });
                if kind_ok && count_ok && pred_ok {
                    return Ok(());
                }
            }
        }
    }
    Err(err(
        "paid damage requires its one declared creature sacrifice cost",
    ))
}

/// Lowers `op: "damage"` with `amount.origin: "paid_sacrifice_creature_stat"` into
/// [`Operation::DamageAmount`] binding `CostSlotId(0)` (`Fling`, dist=4 solo=4).
pub(super) fn lower_paid_damage_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 || !is_spell_source(ctx) {
        return Err(err("paid sacrifice damage requires a V3+ resolving spell"));
    }
    require_exact_keys(map, &["op", "source", "target", "amount"])?;
    if req_str(map, "op")? != "damage" || req_str(map, "source")? != "$source" {
        return Err(err(
            "paid damage requires `op: damage` and `source: $source`",
        ));
    }
    if req_str(map, "target")? != "$target.0" || targets.len() != 1 {
        return Err(err(
            "targeted damage requires `$target.0` and one target slot",
        ));
    }
    let amount_val = req_field(map, "amount")?;
    if amount_val.as_object().and_then(|o| str_field(o, "origin"))
        != Some("paid_sacrifice_creature_stat")
    {
        return Err(err(
            "paid damage requires `amount.origin == paid_sacrifice_creature_stat`",
        ));
    }
    require_single_creature_sacrifice_cost_w7(ctx)?;
    let amount =
        lower_amount_with_bindings(amount_val, Some(CostSlotId(0)), None, ctx.schema_version)?;
    Ok(Operation::DamageAmount { amount, target: 0 })
}

fn hand_activation_reserves_source_free(ab: &AbilityIR) -> bool {
    let Some(costs) = ab.cost_schema.as_ref().and_then(Value::as_object) else {
        return false;
    };
    let mana_zero = costs
        .get("mana")
        .and_then(Value::as_object)
        .is_some_and(|m| m.values().all(|v| v.as_u64() == Some(0)));
    let reserves = costs.get("tap_source").and_then(Value::as_bool) == Some(true)
        || costs.get("sacrifice_source").and_then(Value::as_bool) == Some(true)
        || costs.get("exile_source").and_then(Value::as_bool) == Some(true);
    mana_zero && reserves
}

/// Schema-v6-gated targeted-damage source admission mirroring
/// `w8_inst_damage_ext::AdmittedDamageSourceEventKind` and
/// `effects/admission.rs::has_targeted_damage_frame`.
///
/// - The 11 battlefield triggered `(event, active_zone)` pairs and `("card.cycled.self", "hand")`
///   match the V6 non-delayed `AbilityKind::Triggered` arm in
///   `effects/admission.rs::has_targeted_damage_frame`, which does not require
///   `current_ability_fragment_required`, `damage.source.stack_current_or_lki`, or
///   `active_zone == "battlefield"`.
/// - `("activate", "hand")` is admitted only when the activation cost is zero-mana and
///   reserves the source (`tap_source || sacrifice_source || exile_source`), matching the
///   V3+ `AbilityKind::Activated` arm of `effects/admission.rs::has_targeted_damage_frame`.
fn is_admitted_w8_targeted_damage_source_v6(ctx: &LoweringContext<'_>) -> bool {
    if ctx.schema_version < 6 {
        return false;
    }
    let Some(ab) = ctx.current_ability else {
        return false;
    };
    match (ab.event.as_str(), ab.active_zone.as_str()) {
        ("damage.received", "battlefield")
        | ("combat.damage.received", "battlefield")
        | ("spell.cast", "battlefield")
        | ("creature.dies", "battlefield")
        | ("creature.attacks", "battlefield")
        | ("damage.dealt", "battlefield")
        | ("damage.dealt.self", "battlefield")
        | ("permanent.leave.self", "battlefield")
        | ("counter.put", "battlefield")
        | ("creature.enter", "battlefield")
        | ("object.became_target", "battlefield")
        | ("card.cycled.self", "hand") => true,
        ("activate", "hand") => hand_activation_reserves_source_free(ab),
        _ => false,
    }
}

fn is_w8_extended_damage_target_ref_v6(target_ref: &str) -> bool {
    matches!(
        target_ref,
        "$context.player"
            | "$context.previous_controller"
            | "$target_group.clause_0.0"
            | "$context.target"
            | "$target.current_controller.0"
            | "$context.defending_player"
            | "$context.controller"
            | "$event.entry_object"
            | "$event.permanent_object"
    )
}

/// Lowers `damage` into [`Operation::Damage`] or [`Operation::DamageAmount`] using the widened
/// `is_admitted_targeted_damage_source_w7` check (`Summon: Esper Ramuh`, dist=52 solo=41),
/// the schema-v6 `w8_inst_damage_ext` source pairs admitted by
/// `effects/admission.rs::has_targeted_damage_frame`, and `lower_paid_damage_w7`
/// (`Fling`, dist=4 solo=4).
pub(super) fn lower_targeted_damage_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "source", "target", "amount"])?;
    if req_str(map, "op")? != "damage" {
        return Err(err("expected `damage` opcode"));
    }
    if str_field(map, "source") != Some("$source") {
        return Err(err("damage instruction requires `$source` binding"));
    }
    if ctx.schema_version >= 6 {
        if let Some(target_obj) = map.get("target").and_then(Value::as_object) {
            if target_obj.len() == 3
                && str_field(target_obj, "kind") == Some("target_controller_information")
                && target_obj.get("schema_version").and_then(Value::as_u64) == Some(1)
            {
                if let Some(index) = target_obj.get("index").and_then(Value::as_u64) {
                    if index != 0 || targets.is_empty() {
                        return Err(err(
                            "targeted damage with target_controller_information v1 requires index 0 and at least one target slot",
                        ));
                    }
                    if !is_admitted_targeted_damage_source_w7(ctx)
                        && !is_admitted_w8_targeted_damage_source_v6(ctx)
                    {
                        return Err(err(
                            "targeted damage requires a spell or admitted source ability",
                        ));
                    }
                    let amount_val = req_field(map, "amount")?;
                    if let Some(amount) = as_positive_u32(amount_val) {
                        return Ok(Operation::DamageTo {
                            amount,
                            recipient: RecipientRef::TargetController { slot: 0 },
                        });
                    }
                    return Err(err(
                        "target_controller_information v1 damage requires a positive fixed amount (no DamageToAmount operation exists)",
                    ));
                }
            }
        }
    }
    let target_ref = req_str(map, "target")?;
    if target_ref == "$controller" {
        if ctx.schema_version >= 6 && targets.is_empty() {
            if let Some(ab) = ctx.current_ability {
                let caps: Vec<&str> = ab
                    .capability_dependencies
                    .iter()
                    .map(String::as_str)
                    .collect();
                if let Ok(spec) = super::w8_inst_damage_ext::parse_controller_damage_subscription_v6(
                    ctx.schema_version,
                    ab.event.as_str(),
                    ab.active_zone.as_str(),
                    map,
                    &caps,
                ) {
                    return match spec.amount {
                        super::w8_inst_damage_ext::DamageAmountExtSpec::Fixed(amount) => {
                            Ok(Operation::DamageTo {
                                amount,
                                recipient: RecipientRef::Controller,
                            })
                        }
                        super::w8_inst_damage_ext::DamageAmountExtSpec::Structured {
                            kind,
                            ..
                        } => Err(err(format!(
                            "controller damage non-self-tap subscription requires a positive fixed amount (dynamic `{kind}` is not yet admitted)"
                        ))),
                    };
                }
            }
        }
        return Err(err(
            "controller damage requires schema version 4+, no targets, and exact committed self-tap subscription (effects/admission.rs::tapped_controller_source)",
        ));
    }
    if ctx.schema_version >= 6 && target_ref == "$context.player" {
        let Some(ab) = ctx.current_ability else {
            return Err(err(
                "targeted damage to `$context.player` requires a triggered source ability",
            ));
        };
        if ab.event == "resolve" || ab.event == "activate" || ab.event.starts_with("delayed.") {
            return Err(err(
                "targeted damage to `$context.player` requires a non-delayed triggered ability (effects/admission.rs::validate_damage)",
            ));
        }
        let amount_val = req_field(map, "amount")?;
        if let Some(amount) = as_positive_u32(amount_val) {
            return Ok(Operation::DamageTo {
                amount,
                recipient: RecipientRef::ContextPlayer,
            });
        }
        return Err(err(
            "`$context.player` damage requires a positive fixed amount (no DamageToAmount operation exists)",
        ));
    }
    if target_ref != "$target.0" || targets.len() != 1 {
        if ctx.schema_version >= 6 && is_w8_extended_damage_target_ref_v6(target_ref) {
            return Err(err(format!(
                "targeted damage requires `$target.0` and one target slot (extended target `{target_ref}` is not yet admitted by effects/admission.rs::validate_damage)"
            )));
        }
        return Err(err(
            "targeted damage requires `$target.0` and one target slot",
        ));
    }
    if !is_admitted_targeted_damage_source_w7(ctx) && !is_admitted_w8_targeted_damage_source_v6(ctx)
    {
        return Err(err(
            "targeted damage requires a spell or admitted source ability",
        ));
    }
    let amount_val = req_field(map, "amount")?;
    if let Some(amount) = as_positive_u32(amount_val) {
        return Ok(Operation::Damage { amount, target: 0 });
    }
    if amount_val.as_object().and_then(|o| str_field(o, "origin"))
        == Some("paid_sacrifice_creature_stat")
    {
        return lower_paid_damage_w7(ctx, map, targets, derivatives);
    }
    if ctx.schema_version >= 6 && amount_val.is_object() {
        let amount = lower_amount_with_bindings(amount_val, None, None, ctx.schema_version)?;
        match &amount {
            AmountExpr::Captured(BoundAmountRef::AnnouncedX) => {
                if !is_spell_source(ctx) {
                    return Err(err(
                        "announced X targeted damage requires a resolving spell",
                    ));
                }
                let ab = require_ability(ctx)?;
                if !has_declared_x(ctx, ab) {
                    return Err(err("announced X targeted damage lacks declared X"));
                }
            }
            AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue) => {
                return Err(err(
                    "targeted damage does not admit committed cast mana value operand",
                ));
            }
            AmountExpr::Fixed(v) if *v <= 0 => {
                return Err(err("targeted damage amount must be positive"));
            }
            _ => {}
        }
        return Ok(Operation::DamageAmount { amount, target: 0 });
    }
    Err(err("targeted damage has an unsupported amount operand"))
}

fn is_plain_announced_x_obj(val: &Value) -> bool {
    let Some(obj) = val.as_object() else {
        return false;
    };
    obj.len() == 3
        && str_field(obj, "kind") == Some("x")
        && obj.get("increment").and_then(Value::as_i64) == Some(0)
        && obj.get("double_from").is_some_and(Value::is_null)
}

/// Lowers `damage_fixed_set` with `announced_allocation: true` directly into:
/// - `AllocatedDamage::Split { group: TargetGroupId(0), total }` for any positive fixed `total`
///   with `min: 1` and `1 <= max <= total` on a damageable or creature group (`Flameshot`,
///   dist=5 solo=5 — removes the obsolete `total == 2 || total == 3` cap to match
///   `effects/admission.rs:1244-1260`).
/// - `AllocatedDamage::SplitAmount { group: TargetGroupId(0), total: AnnouncedX }` for V2 X-damage
///   allocated spells (`Rock Slide`, dist=4 solo=4 — matches `effects/admission.rs:1262-1280`).
///
/// Fails closed on non-spell sources (`Arc Mage`, dist=12), `min == 0` / `combat_state`
/// (`Arrow Volley Trap`, dist=9), non-zero `increment`, non-null `double_from`, or missing `{X}`.
pub(super) fn lower_allocated_damage_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("allocated damage requires schema version 6+"));
    }
    let ability = require_ability(ctx)?;
    if !is_spell_source(ctx) || ability.effects.len() != 1 {
        return Err(err(
            "allocated damage needs its exact single resolving spell body",
        ));
    }
    require_exact_keys(map, &["op", "source", "amount", "announced_allocation"])?;
    if req_str(map, "op")? != "damage_fixed_set"
        || map.get("announced_allocation").and_then(Value::as_bool) != Some(true)
        || str_field(map, "source") != Some("$source")
    {
        return Err(err("divided damage lacks its source or capability"));
    }
    let schema = ability
        .target_schema
        .as_ref()
        .and_then(Value::as_object)
        .ok_or_else(|| err("divided damage requires a target schema object"))?;
    require_exact_keys(schema, &["damage_allocation", "groups"])?;
    let alloc = schema["damage_allocation"]
        .as_object()
        .ok_or_else(|| err("damage_allocation must be an object"))?;
    let groups = req_array(schema, "groups")?;
    if groups.len() != 1 {
        return Err(err("divided damage requires exactly one damageable group"));
    }
    let group = groups[0]
        .as_object()
        .ok_or_else(|| err("divided damage group must be an object"))?;
    if !is_damageable_or_creature_group_w7(group) {
        return Err(err(
            "divided damage group is outside admitted damageable/creature TargetRequirement domain",
        ));
    }

    match as_u16(&alloc["schema_version"]) {
        Some(1) => {
            if !ctx.has_capability("damage.batch.announced_allocation") {
                return Err(err("divided damage lacks its source or capability"));
            }
            let total = as_positive_u32(req_field(map, "amount")?)
                .ok_or_else(|| err("divided damage fixed total must be positive"))?;
            if as_positive_u32(&alloc["total"]) != Some(total) {
                return Err(err("damage_allocation does not match declared fixed total"));
            }
            let min = as_u16(&group["min"]);
            let max = as_positive_u32(&group["max"]);
            if min != Some(1) || max.is_none_or(|m| m == 0 || m > total) {
                return Err(err("divided damage group bounds do not match fixed total"));
            }
            Ok(Operation::AllocatedDamage {
                allocation: AllocatedDamage::Split {
                    group: TargetGroupId(0),
                    total,
                },
            })
        }
        Some(2) => {
            if !ctx.has_capability("damage.batch.announced_variable_allocation")
                && !ctx.has_capability("damage.batch.announced_allocation")
            {
                return Err(err("divided damage lacks its source or capability"));
            }
            if !has_declared_x(ctx, ability) {
                return Err(err("variable divided X damage lacks declared `{X}` cost"));
            }
            let eff_amount = req_field(map, "amount")?
                .as_object()
                .ok_or_else(|| err("variable divided damage `amount` must be an object"))?;
            if as_u16(&eff_amount["schema_version"]) != Some(2)
                || !is_plain_announced_x_obj(req_field(eff_amount, "amount")?)
                || !is_plain_announced_x_obj(req_field(alloc, "amount")?)
            {
                return Err(err(
                    "variable divided damage requires plain AnnouncedX (increment=0, double_from=null)",
                ));
            }
            Ok(Operation::AllocatedDamage {
                allocation: AllocatedDamage::SplitAmount {
                    group: TargetGroupId(0),
                    total: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                },
            })
        }
        _ => Err(err("unsupported damage_allocation schema_version")),
    }
}

/// Returns an explicit fail-closed diagnostic for `damage_fixed_set` shapes not yet
/// representable on `DamageBatch::has_closed_groups()`.
pub(super) fn check_damage_fixed_set_gap_w7(map: &Map<String, Value>) -> LoweringResult<()> {
    if map.contains_key("fixed_target_controller_damage") {
        return Err(err(
            "damage_fixed_set `fixed_target_controller_damage` requires DamageBatch::has_closed_groups() support for [AnnouncedTarget, Controller]",
        ));
    }
    if let Some(groups) = map.get("groups").and_then(Value::as_array) {
        if groups.len() == 2
            && groups
                .iter()
                .all(|g| g.as_object().and_then(|o| str_field(o, "kind")) == Some("permanents"))
        {
            return Err(err(
                "damage_fixed_set with two permanent groups requires DamageBatch::has_closed_groups() support for [Permanents, Permanents]",
            ));
        }
    }
    Ok(())
}

/// Fail-closed diagnostic helper for unrepresentable Wave 7M opcodes.
pub(super) fn reject_unsupported_damage_opcode_w7(op: &str) -> LoweringError {
    match op {
        "choose_damage_source" => err(
            "unsupported effect instruction opcode `choose_damage_source` (missing Operation::ChooseDamageSource / next_instance shield)",
        ),
        "create_damage_redirection" => err(
            "unsupported effect instruction opcode `create_damage_redirection` (missing Operation::CreateDamageRedirection)",
        ),
        "offer_departure_x_player_damage" => err(
            "unsupported effect instruction opcode `offer_departure_x_player_damage` (missing reflexive departure X payment damage op)",
        ),
        "combat_damage_zone_result" => err(
            "unsupported effect instruction opcode `combat_damage_zone_result` (missing GY artifact cast-grant op)",
        ),
        "grant_target_combat_damage_multiplier" => err(
            "unsupported effect instruction opcode `grant_target_combat_damage_multiplier` (missing dynamic damage multiplier grant op)",
        ),
        other => err(format!(
            "unsupported damage/combat instruction opcode `{other}`"
        )),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
    use serde_json::json;

    fn make_ctx<'a>(
        record: &'a CardRecord,
        program: &'a CardProgram,
        ability: &'a AbilityIR,
        schema_version: u16,
    ) -> LoweringContext<'a> {
        let mut ctx = LoweringContext::new(record, program, schema_version);
        ctx.current_ability = Some(ability);
        ctx
    }

    fn base_record(name: &str, mana_cost: Option<&str>) -> (CardRecord, CardProgram) {
        let record = CardRecord {
            name: name.to_string(),
            mana_cost: mana_cost.map(str::to_string),
            ..CardRecord::default()
        };
        let program = CardProgram::default();
        (record, program)
    }

    fn caps(values: &[&str]) -> Vec<String> {
        values.iter().map(|s| (*s).to_string()).collect()
    }

    #[test]
    fn targeted_damage_admits_v6_saga_chapter_and_rejects_delayed_or_missing_cap() {
        let (record, program) = base_record("Summon: Esper Ramuh", Some("{3}{R}"));
        let saga_ab = AbilityIR {
            event: "saga.chapter".to_string(),
            active_zone: "battlefield".to_string(),
            coverage: vec!["current_ability_fragment_required".to_string()],
            capability_dependencies: caps(&["damage.source.stack_current_or_lki"]),
            ..AbilityIR::default()
        };
        let ctx = make_ctx(&record, &program, &saga_ab, 6);
        let eff =
            json!({ "op": "damage", "source": "$source", "target": "$target.0", "amount": 2 });
        let op = lower_targeted_damage_w7(
            &ctx,
            eff.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &mut Vec::new(),
        )
        .expect("v6 saga.chapter should admit targeted damage");
        assert_eq!(
            op,
            Operation::Damage {
                amount: 2,
                target: 0
            }
        );

        // Adjacent reject: delayed boundary trigger.
        let delayed_ab = AbilityIR {
            event: "delayed.end_step".to_string(),
            active_zone: "battlefield".to_string(),
            coverage: vec!["current_ability_fragment_required".to_string()],
            ..AbilityIR::default()
        };
        let delayed_ctx = make_ctx(&record, &program, &delayed_ab, 6);
        assert!(
            lower_targeted_damage_w7(
                &delayed_ctx,
                eff.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
            )
            .is_err()
        );

        // Adjacent reject: missing capability.
        let (r2, p2) = base_record("Summon: Esper Ramuh", Some("{3}{R}"));
        let saga_ab_no_cap = AbilityIR {
            capability_dependencies: Vec::new(),
            ..saga_ab.clone()
        };
        let no_cap_ctx = make_ctx(&r2, &p2, &saga_ab_no_cap, 6);
        assert!(!is_admitted_targeted_damage_source_w7(&no_cap_ctx));
    }

    #[test]
    fn paid_damage_accepts_fling_additional_costs_and_rejects_bad_costs() {
        let (record, program) = base_record("Fling", Some("{1}{R}"));
        let ab = AbilityIR {
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            cost_schema: Some(json!({
                "additional_costs": [{
                    "choice_field": "sacrifice_cards",
                    "count": 1,
                    "kind": "sacrifice",
                    "predicate": {
                        "zones": ["battlefield"],
                        "types_any": ["creature"]
                    }
                }]
            })),
            ..AbilityIR::default()
        };
        let ctx = make_ctx(&record, &program, &ab, 6);
        assert!(require_single_creature_sacrifice_cost_w7(&ctx).is_ok());

        // Adjacent reject: non-creature sacrifice.
        let bad_ab = AbilityIR {
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            cost_schema: Some(json!({
                "additional_costs": [{
                    "count": 1,
                    "kind": "sacrifice",
                    "predicate": {
                        "zones": ["battlefield"],
                        "types_any": ["artifact"]
                    }
                }]
            })),
            ..AbilityIR::default()
        };
        assert!(
            require_single_creature_sacrifice_cost_w7(&make_ctx(&record, &program, &bad_ab, 6))
                .is_err()
        );

        // Adjacent reject: count == 2.
        let bad_count = AbilityIR {
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            cost_schema: Some(json!({
                "additional_costs": [{
                    "count": 2,
                    "kind": "sacrifice",
                    "predicate": {
                        "zones": ["battlefield"],
                        "types_any": ["creature"]
                    }
                }]
            })),
            ..AbilityIR::default()
        };
        assert!(
            require_single_creature_sacrifice_cost_w7(&make_ctx(&record, &program, &bad_count, 6))
                .is_err()
        );
    }

    #[test]
    fn allocated_damage_accepts_flameshot_and_rock_slide_and_rejects_adjacent() {
        // Flameshot: fixed Split total=3, min=1, max=3, creatures.
        let (record, program) = base_record("Flameshot", Some("{3}{R}"));
        let eff = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 3,
            "announced_allocation": true
        });
        let ab = AbilityIR {
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            capability_dependencies: caps(&["damage.batch.announced_allocation"]),
            effects: vec![eff.clone()],
            target_schema: Some(json!({
                "damage_allocation": { "schema_version": 1, "total": 3 },
                "groups": [{
                    "categories": ["permanent"],
                    "zones": ["battlefield"],
                    "types_any": ["creature"],
                    "min": 1,
                    "max": 3
                }]
            })),
            ..AbilityIR::default()
        };
        let ctx = make_ctx(&record, &program, &ab, 6);
        assert_eq!(
            lower_allocated_damage_w7(&ctx, eff.as_object().unwrap()).unwrap(),
            Operation::AllocatedDamage {
                allocation: AllocatedDamage::Split {
                    group: TargetGroupId(0),
                    total: 3,
                }
            }
        );

        // Adjacent reject: Arrow Volley Trap min=0 & combat_state.
        let min_zero_ab = AbilityIR {
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            effects: vec![eff.clone()],
            target_schema: Some(json!({
                "damage_allocation": { "schema_version": 1, "total": 3 },
                "groups": [{
                    "categories": ["permanent"],
                    "zones": ["battlefield"],
                    "types_any": ["creature"],
                    "combat_state": "attacking",
                    "min": 0,
                    "max": 3
                }]
            })),
            ..AbilityIR::default()
        };
        assert!(
            lower_allocated_damage_w7(
                &make_ctx(&record, &program, &min_zero_ab, 6),
                eff.as_object().unwrap()
            )
            .is_err()
        );

        // Rock Slide: variable SplitAmount(AnnouncedX).
        let (rx, px) = base_record("Rock Slide", Some("{X}{R}"));
        let eff_x = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": { "schema_version": 2, "amount": { "kind": "x", "increment": 0, "double_from": null } },
            "announced_allocation": true
        });
        let ab_x = AbilityIR {
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            capability_dependencies: caps(&["damage.batch.announced_variable_allocation"]),
            effects: vec![eff_x.clone()],
            target_schema: Some(json!({
                "damage_allocation": {
                    "schema_version": 2,
                    "amount": { "kind": "x", "increment": 0, "double_from": null }
                },
                "groups": [{
                    "categories": ["permanent"],
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "min": 1,
                    "max": 0
                }]
            })),
            ..AbilityIR::default()
        };
        assert_eq!(
            lower_allocated_damage_w7(&make_ctx(&rx, &px, &ab_x, 6), eff_x.as_object().unwrap())
                .unwrap(),
            Operation::AllocatedDamage {
                allocation: AllocatedDamage::SplitAmount {
                    group: TargetGroupId(0),
                    total: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                }
            }
        );

        // Adjacent reject: non-zero increment on X.
        let eff_bad_x = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": { "schema_version": 2, "amount": { "kind": "x", "increment": 1, "double_from": null } },
            "announced_allocation": true
        });
        assert!(
            lower_allocated_damage_w7(
                &make_ctx(&rx, &px, &ab_x, 6),
                eff_bad_x.as_object().unwrap()
            )
            .is_err()
        );

        // Adjacent reject: missing {X} mana cost.
        let (rx_no_x, px_no_x) = base_record("Rock Slide", Some("{2}{R}"));
        assert!(
            lower_allocated_damage_w7(
                &make_ctx(&rx_no_x, &px_no_x, &ab_x, 6),
                eff_x.as_object().unwrap()
            )
            .is_err()
        );
    }

    #[test]
    fn damage_fixed_set_gap_diagnostics_are_explicit() {
        let granger = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 2,
            "fixed_target_controller_damage": { "controller_amount": 1, "target_amount": 1, "schema_version": 1 }
        });
        assert!(
            check_damage_fixed_set_gap_w7(granger.as_object().unwrap())
                .unwrap_err()
                .message
                .contains("fixed_target_controller_damage")
        );

        let sweep = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 2,
            "groups": [{ "kind": "permanents" }, { "kind": "permanents" }]
        });
        assert!(
            check_damage_fixed_set_gap_w7(sweep.as_object().unwrap())
                .unwrap_err()
                .message
                .contains("two permanent groups")
        );
    }

    #[test]
    fn w8l_targeted_damage_source_pairs_are_v6_gated_and_fail_closed() {
        let (record, program) = base_record("W8 Source Test", Some("{2}{R}"));
        let eff = json!({
            "op": "damage",
            "source": "$source",
            "target": "$target.0",
            "amount": 2
        });

        // V6 battlefield trigger from w8_inst_damage_ext without extra coverage/cap
        // matches effects/admission.rs::has_targeted_damage_frame.
        let recv_ab = AbilityIR {
            event: "damage.received".to_string(),
            active_zone: "battlefield".to_string(),
            ..AbilityIR::default()
        };
        assert_eq!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 6),
                eff.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
            )
            .unwrap(),
            Operation::Damage {
                amount: 2,
                target: 0,
            }
        );

        // Schema-v5 rejects the same trigger.
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 5),
                eff.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
            )
            .is_err()
        );

        // Hand activation admitted only when zero-mana and source-reserving.
        let hand_free = AbilityIR {
            event: "activate".to_string(),
            active_zone: "hand".to_string(),
            cost_schema: Some(json!({
                "mana": { "R": 0 },
                "exile_source": true
            })),
            ..AbilityIR::default()
        };
        assert_eq!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &hand_free, 6),
                eff.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
            )
            .unwrap(),
            Operation::Damage {
                amount: 2,
                target: 0,
            }
        );

        let hand_paid = AbilityIR {
            event: "activate".to_string(),
            active_zone: "hand".to_string(),
            cost_schema: Some(json!({
                "mana": { "R": 1 },
                "exile_source": true
            })),
            ..AbilityIR::default()
        };
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &hand_paid, 6),
                eff.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
            )
            .is_err()
        );

        // Extended target slots not yet admitted by validate_damage stay fail-closed.
        let prev_ctrl = json!({
            "op": "damage",
            "source": "$source",
            "target": "$context.previous_controller",
            "amount": 1
        });
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 6),
                prev_ctrl.as_object().unwrap(),
                &[],
                &mut Vec::new(),
            )
            .unwrap_err()
            .message
            .contains("validate_damage")
        );

        // `$context.player` IS admitted by effects/admission.rs::validate_damage for V6 triggered abilities.
        let ctx_player = json!({
            "op": "damage",
            "source": "$source",
            "target": "$context.player",
            "amount": 1
        });
        assert_eq!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 6),
                ctx_player.as_object().unwrap(),
                &[],
                &mut Vec::new(),
            )
            .unwrap(),
            Operation::DamageTo {
                amount: 1,
                recipient: RecipientRef::ContextPlayer,
            }
        );
        // Schema-v5 stays fail-closed.
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 5),
                ctx_player.as_object().unwrap(),
                &[],
                &mut Vec::new(),
            )
            .is_err()
        );
        // Non-triggered (resolve / activate / delayed) stays fail-closed.
        for bad_event in ["resolve", "activate", "delayed.end_step"] {
            let bad_ab = AbilityIR {
                event: bad_event.to_string(),
                active_zone: "battlefield".to_string(),
                ..AbilityIR::default()
            };
            assert!(
                lower_targeted_damage_w7(
                    &make_ctx(&record, &program, &bad_ab, 6),
                    ctx_player.as_object().unwrap(),
                    &[],
                    &mut Vec::new(),
                )
                .is_err()
            );
        }
        // Dynamic amount stays fail-closed.
        let ctx_player_dyn = json!({
            "op": "damage",
            "source": "$source",
            "target": "$context.player",
            "amount": { "kind": "x", "increment": 0, "double_from": null }
        });
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 6),
                ctx_player_dyn.as_object().unwrap(),
                &[],
                &mut Vec::new(),
            )
            .unwrap_err()
            .message
            .contains("DamageToAmount")
        );

        let tci = json!({
            "op": "damage",
            "source": "$source",
            "target": {
                "index": 0,
                "kind": "target_controller_information",
                "schema_version": 1
            },
            "amount": 1
        });
        assert_eq!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 6),
                tci.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
            )
            .unwrap(),
            Operation::DamageTo {
                amount: 1,
                recipient: RecipientRef::TargetController { slot: 0 },
            }
        );

        let tci_bad_index = json!({
            "op": "damage",
            "source": "$source",
            "target": {
                "index": 1,
                "kind": "target_controller_information",
                "schema_version": 1
            },
            "amount": 1
        });
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 6),
                tci_bad_index.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
            )
            .unwrap_err()
            .message
            .contains("target_controller_information")
        );

        let tci_dynamic = json!({
            "op": "damage",
            "source": "$source",
            "target": {
                "index": 0,
                "kind": "target_controller_information",
                "schema_version": 1
            },
            "amount": {
                "kind": "x",
                "increment": 0,
                "double_from": null
            }
        });
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &recv_ab, 6),
                tci_dynamic.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
            )
            .unwrap_err()
            .message
            .contains("DamageToAmount")
        );

        let ctrl_ab = AbilityIR {
            event: "step.begin".to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: caps(&[
                "damage.amount.positive",
                "damage.result.player_life",
                "damage.source.stack_current_or_lki",
            ]),
            ..AbilityIR::default()
        };
        let ctrl_eff = json!({
            "op": "damage",
            "source": "$source",
            "target": "$controller",
            "amount": 2
        });
        assert_eq!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &ctrl_ab, 6),
                ctrl_eff.as_object().unwrap(),
                &[],
                &mut Vec::new(),
            )
            .unwrap(),
            Operation::DamageTo {
                amount: 2,
                recipient: RecipientRef::Controller,
            }
        );
        // Schema-v5 stays fail-closed.
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &ctrl_ab, 5),
                ctrl_eff.as_object().unwrap(),
                &[],
                &mut Vec::new(),
            )
            .unwrap_err()
            .message
            .contains("tapped_controller_source")
        );
        // Dynamic amounts stay fail-closed.
        for dynamic_kind in ["scalar_effect_amount", "public_query_effect_amount"] {
            let ctrl_dynamic = json!({
                "op": "damage",
                "source": "$source",
                "target": "$controller",
                "amount": { "kind": dynamic_kind }
            });
            assert!(
                lower_targeted_damage_w7(
                    &make_ctx(&record, &program, &ctrl_ab, 6),
                    ctrl_dynamic.as_object().unwrap(),
                    &[],
                    &mut Vec::new(),
                )
                .unwrap_err()
                .message
                .contains("not yet admitted")
            );
        }
        // `permanent.graveyard` on battlefield is also admitted by parse_controller_damage_subscription_v6.
        let ctrl_gy_ab = AbilityIR {
            event: "permanent.graveyard".to_string(),
            ..ctrl_ab.clone()
        };
        assert_eq!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &ctrl_gy_ab, 6),
                ctrl_eff.as_object().unwrap(),
                &[],
                &mut Vec::new(),
            )
            .unwrap(),
            Operation::DamageTo {
                amount: 2,
                recipient: RecipientRef::Controller,
            }
        );
        // Missing capability stays fail-closed.
        let ctrl_no_cap = AbilityIR {
            capability_dependencies: Vec::new(),
            ..ctrl_ab
        };
        assert!(
            lower_targeted_damage_w7(
                &make_ctx(&record, &program, &ctrl_no_cap, 6),
                ctrl_eff.as_object().unwrap(),
                &[],
                &mut Vec::new(),
            )
            .unwrap_err()
            .message
            .contains("tapped_controller_source")
        );
    }

    #[test]
    fn targeted_damage_admits_v6_cycle_target_and_self_damage_triggers() {
        let (record, program) = base_record("Trigger Damage Test", Some("{2}{R}"));
        let eff = json!({
            "op": "damage",
            "source": "$source",
            "target": "$target.0",
            "amount": 3
        });

        for (event, zone) in [
            ("card.cycled.self", "hand"),
            ("object.became_target", "battlefield"),
            ("damage.dealt.self", "battlefield"),
        ] {
            let ab = AbilityIR {
                event: event.to_string(),
                active_zone: zone.to_string(),
                ..AbilityIR::default()
            };
            assert_eq!(
                lower_targeted_damage_w7(
                    &make_ctx(&record, &program, &ab, 6),
                    eff.as_object().unwrap(),
                    &[TargetRequirement::Creature],
                    &mut Vec::new(),
                )
                .unwrap(),
                Operation::Damage {
                    amount: 3,
                    target: 0,
                }
            );
            // Schema-v5 stays fail-closed.
            assert!(
                lower_targeted_damage_w7(
                    &make_ctx(&record, &program, &ab, 5),
                    eff.as_object().unwrap(),
                    &[TargetRequirement::Creature],
                    &mut Vec::new(),
                )
                .is_err()
            );
        }

        // Adjacent mismatched zones stay fail-closed.
        for (event, zone) in [
            ("card.cycled.self", "battlefield"),
            ("object.became_target", "hand"),
            ("damage.dealt.self", "hand"),
        ] {
            let ab = AbilityIR {
                event: event.to_string(),
                active_zone: zone.to_string(),
                ..AbilityIR::default()
            };
            assert!(
                lower_targeted_damage_w7(
                    &make_ctx(&record, &program, &ab, 6),
                    eff.as_object().unwrap(),
                    &[TargetRequirement::Creature],
                    &mut Vec::new(),
                )
                .is_err()
            );
        }
    }
}
