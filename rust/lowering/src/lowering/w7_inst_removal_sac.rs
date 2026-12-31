// W7_HOOKLIST:
// Expressible / partial handlers (ready to wire into instructions.rs / mod.rs):
// - `lower_destroy_targets` -> `OPCODE_TABLE`: `("destroy_targets", super::w7_inst_removal_sac::lower_destroy_targets)` (dist=50; fixed `maximum_targets: N` with `cards: "$targets"` on battlefield permanent targets; rejects dynamic/X `announced_target_count`)
// - `lower_destroy_all_source_incarnation` -> fallback inside `instructions::lower_destroy_all` (dist=21; supports `source: "$source" | "$source.zone_object"` + `source_incarnation_exclusion_version: 1` when `set.exclude_source == true`, plus `selection_kind: "target_relative_power_destruction"` v1 at `schema_version >= 6` with declared targets; rejects `attached_permanent_destruction` and `followup`)
// - `lower_offer_optional_source_sacrifice` -> fallback inside `instructions::lower_optional_mana_payment` / `batch_ops::lower_offer_optional_payment` (dist=9; lowers `payment.kind: "source_sacrifice" | "sacrifice_source"` to `Operation::OfferOptionalPayment { cost: OptionalPaymentCost::SacrificeSource, .. }`; Wave 8M: delegates `op: "offer_optional_mana_payment"` with top-level `source` at `schema_version >= 6` to `w8_inst_sacrifice_opt::lower_source_sacrifice_optional_payment` -> `Operation::OfferOptionalManaPayment { else_body: [SacrificeSource], .. }`, fail-closing on the 7 `NeedsRuntimeVariant` upkeep shapes)
// - `lower_kicked_branch_general` -> fallback inside `instructions::lower_conditional_branch` (dist=5; lowers `kicked_cast` v1 on resolving spells with declared kicker at `schema_version >= 6` without requiring preceding `bounce` on `$target.0`)
// - `lower_bounce_extended` -> fallback inside `instructions::lower_bounce` (dist=4; lowers `$source`/`$source.zone_object` even when other instructions declare targets, plus `$target_group.<id>.0` -> `ReturnToHand { target: 0 }`; rejects `$event.permanent_object`)
//
// Strict fail-closed gap guards (15 packet items not representable on existing Operation / Modifier / ApnapSelection / effects/admission.rs):
// - `lower_destroy_all_followup_guard` (dist=22; `destroy_all.followup` result binding missing on `DestructionBatch`; Wave 8M: validates sv>=6 shapes via `w8_inst_destroy_regen::parse_destroy_all_spec` before returning fail-closed diagnostic)
// - `lower_conditional_type_removal_guard` (dist=19; handled in `continuous/static_effects.rs` via `PublicCondition::QuantityAtMost` + `AttachedFormChange::RemoveCreature` on sv>=6; not an effect-instruction `Operation`)
// - `lower_source_modifier_remove_keywords_guard` (dist=14; `layers::Modifier` has no `remove_keywords` field)
// - `lower_apnap_any_number_sacrifice_guard` (dist=14; `ApnapSelection` has no committed-sacrifice count binding/followup)
// - `lower_attached_type_operation_guard` (dist=9; missing attached `subtypes`/`remove_types` continuous operation)
// - `lower_mass_destruction_counter_mv_guard` (dist=8; `ManaValueFilter` holds literal `u32`, not dynamic source-counter `scalar_effect_amount`)
// - `lower_apnap_greatest_power_sacrifice_guard` (dist=7; `ApnapSelection` lacks greatest-power / greatest-mana-value sacrifice rule)
// - `lower_ward_v3_sacrifice_scope_guard` (dist=5; static ward v3 sacrifice scope is not an effect `Operation`)
// - `lower_apnap_target_sacrifice_toughness_life_guard` (dist=4; `ApnapSelection` lacks target-sacrifice-toughness-life followup)
// - `lower_etb_opponent_sacrifice_unless_pay_guard` (dist=3; no `Opponents` sacrifice-unless-pay `Operation`)
// - `lower_zone_change_sacrifice_price_guard` (dist=3; cost descriptor gap, not an effect instruction `Operation`)
// - `lower_upkeep_destroy_least_power_self_sac_guard` (dist=2; no least-power creature selection `Operation`)
// - `lower_remove_ability_fragment_guard` (dist=2; no `Operation` for removing a static component fragment until end of turn)
// - `lower_apnap_keep_three_then_sacrifice_guard` (dist=2; `ApnapSelection` lacks keep-three-then-sacrifice mode)
// - `lower_remove_from_combat_guard` (dist=2; no `Operation::RemoveFromCombat` variant)
// - `lower_optional_payment_affected_sacrifice_alt_guard` (dist=2; `OfferOptionalPayment::validate()` requires non-empty `then_body`, and corpus uses `effects: []` + `declined_effects` + `$context.player`)

//! Wave 7M closed lowering handlers and fail-closed gap guards for removal,
//! bounce, source-incarnation mass destruction, optional source sacrifice,
//! and kicked conditional branches.
//!
//! Zero `todo!`, zero `unimplemented!`, zero silent no-ops, zero card-name dispatch.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    Operation, OptionalPaymentCost, RecipientRef,
};
use _np_rules_native::game::artifacts::instruction_path::{EffectCondition, InstructionBranch};
use _np_rules_native::game::artifacts::object_predicate::ControllerRelation;
use _np_rules_native::game::artifacts::recipient::{
    DestructionBatch, RegenerationPolicy, RelativePowerScope,
};
use _np_rules_native::game::state::Zone;

use super::context::{LoweringContext, LoweringResult, err, str_field, as_u16, is_spell_source};
use super::instructions::lower_instruction_with_derivatives;
use super::predicates::{lower_mana_value_filter, lower_object_predicate};

const CAP_COUNTER_ABSENCE: &str = "state_query.permanent.counter_absence";
const CAP_MANA_VALUE_FILTER: &str = "state_query.permanent.mana_value_filter";
const CAP_DESTROY_FIXED_SET: &str = "permanent.destroy.fixed_set";

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, op: &str) -> LoweringResult<&'a str> {
    str_field(map, key).ok_or_else(|| err(format!("`{op}` requires string field `{key}`")))
}

fn req_bool(map: &Map<String, Value>, key: &str, op: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| err(format!("`{op}` requires boolean field `{key}`")))
}

use super::context::require_allowed_keys_in_op as require_allowed_keys;

use super::context::require_exact_keys_for_op as require_exact_keys;

fn is_source_binding(raw: &str) -> bool {
    matches!(raw, "$source" | "$source.zone_object")
}

fn is_event_zone(ctx: &LoweringContext<'_>, event: &str, zone: &str) -> bool {
    ctx.current_ability
        .is_some_and(|a| a.event == event && a.active_zone == zone)
}

fn has_sacrifice_source_cost(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .and_then(|a| a.cost_schema.as_ref())
        .and_then(Value::as_object)
        .and_then(|c| c.get("sacrifice_source"))
        .and_then(Value::as_bool)
        == Some(true)
}

fn is_battlefield_object_target(target: &TargetRequirement) -> bool {
    match target {
        TargetRequirement::Creature
        | TargetRequirement::Planeswalker
        | TargetRequirement::Battle
        | TargetRequirement::CreatureOrPlaneswalker => true,
        TargetRequirement::Object { predicate } => {
            predicate.zones.as_slice() == [Zone::Battlefield]
        }
        _ => false,
    }
}

fn parse_regeneration(map: &Map<String, Value>, op: &str) -> LoweringResult<RegenerationPolicy> {
    match map.get("regeneration_prohibited") {
        None => Ok(RegenerationPolicy::Allowed),
        Some(v) if v.as_bool() == Some(true) => Ok(RegenerationPolicy::Prohibited),
        Some(_) => Err(err(format!(
            "`{op}` requires `regeneration_prohibited` to be `true` when present"
        ))),
    }
}

fn parse_controller_relation(raw: &str, op: &str) -> LoweringResult<ControllerRelation> {
    match raw {
        "any" => Ok(ControllerRelation::Any),
        "actor" | "controller" | "self" => Ok(ControllerRelation::ContextController),
        "opponent" | "opponents" => Ok(ControllerRelation::Opponent),
        other => Err(err(format!(
            "`{op}` has unsupported controller_relation `{other}`"
        ))),
    }
}

// ============================================================================
// 1. destroy_targets (dist=50) -> DestructionBatch / Destroy / Sequence
// ============================================================================

/// Closed lowerer for `"destroy_targets"` with fixed `maximum_targets`.
///
/// - `cards` must be `"$targets"`.
/// - `maximum_targets` must be a fixed positive integer matching `targets.len()`.
/// - Rejects `announced_target_count: true` and dynamic `maximum_targets`
///   expressions (e.g. `cast_x_effect_amount`).
/// - All declared targets must be battlefield permanent targets.
/// - Single target lowers to `Operation::Destroy { target: 0 }` (sv < 3 creature)
///   or `Operation::DestructionBatch` (sv >= 3).
/// - Multiple targets (sv >= 4) lower to `Operation::Sequence` of
///   `Operation::DestructionBatch { recipients: AnnouncedTarget { slot }, .. }`.
pub(super) fn lower_destroy_targets(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_allowed_keys(
        map,
        &[
            "op",
            "cards",
            "maximum_targets",
            "regeneration_prohibited",
            "announced_target_count",
        ],
        "destroy_targets",
    )?;
    if map.get("announced_target_count").and_then(Value::as_bool) == Some(true) {
        return Err(err(
            "destroy_targets with `announced_target_count: true` has no native dynamic-count Operation",
        ));
    }
    if req_str(map, "cards", "destroy_targets")? != "$targets" {
        return Err(err("destroy_targets requires `cards: \"$targets\"`"));
    }
    let regeneration = parse_regeneration(map, "destroy_targets")?;
    let max_targets = map
        .get("maximum_targets")
        .and_then(Value::as_u64)
        .and_then(|n| u8::try_from(n).ok())
        .filter(|&n| n > 0)
        .ok_or_else(|| {
            err("destroy_targets requires a fixed positive integer `maximum_targets`")
        })?;
    if targets.len() != usize::from(max_targets) {
        return Err(err(format!(
            "destroy_targets `maximum_targets` ({max_targets}) does not match declared target slot count ({})",
            targets.len()
        )));
    }
    if !targets.iter().all(is_battlefield_object_target) {
        return Err(err(
            "destroy_targets requires all declared targets to be battlefield permanents",
        ));
    }

    if ctx.schema_version < 3 {
        if max_targets == 1
            && targets == [TargetRequirement::Creature]
            && regeneration == RegenerationPolicy::Allowed
        {
            return Ok(Operation::Destroy { target: 0 });
        }
        return Err(err(
            "legacy destroy_targets (schema_version < 3) requires a single creature target without regeneration_prohibited",
        ));
    }

    if ctx.current_ability.is_none() {
        return Err(err("destroy_targets requires an active ability context"));
    }

    if max_targets == 1 {
        return Ok(Operation::DestructionBatch {
            batch: DestructionBatch {
                recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                regeneration,
            },
        });
    }

    if ctx.schema_version < 4 {
        return Err(err(
            "multi-target destroy_targets requires schema_version >= 4 for Operation::Sequence",
        ));
    }

    let body = (0..max_targets)
        .map(|slot| Operation::DestructionBatch {
            batch: DestructionBatch {
                recipients: RecipientRef::AnnouncedTarget { slot },
                regeneration,
            },
        })
        .collect();
    Ok(Operation::Sequence { body })
}

// ============================================================================
// 2. destroy_all followup guard (dist=22)
// ============================================================================

/// Explicit fail-closed guard for `destroy_all` selectors carrying `followup`.
pub(super) fn lower_destroy_all_followup_guard(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("followup") {
        if ctx.schema_version >= 6 {
            if let Ok(spec) =
                super::w8_inst_destroy_regen::parse_destroy_all_spec(map, ctx.schema_version)
            {
                return Err(err(format!(
                    "destroy_all `followup` (sv={}, {:?}) is unsupported: DestructionBatch has no per-destroyed-permanent result binding",
                    spec.followup.schema_version, spec.followup.effect
                )));
            }
        }
        return Err(err(
            "destroy_all `followup` is unsupported: DestructionBatch has no per-destroyed-permanent result binding",
        ));
    }
    Err(err(
        "lower_destroy_all_followup_guard called without `followup` field",
    ))
}

// ============================================================================
// 3. destroy_all source_incarnation_exclusion (dist=21)
// ============================================================================

/// Closed lowerer for `destroy_all` accepting `source: "$source" | "$source.zone_object"`,
/// optional `source_incarnation_exclusion_version: 1` (requiring `set.exclude_source: true`),
/// and `selection_kind: "target_relative_power_destruction"` (sv >= 6 with declared targets).
///
/// Explicitly rejects `selection_kind: "attached_permanent_destruction"` and `followup`,
/// which lack native `Operation` variants.
pub(super) fn lower_destroy_all_source_incarnation(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("`destroy_all` requires schema_version >= 3"));
    }
    if let Some(followup) = map.get("followup") {
        if !followup.is_null() {
            if ctx.schema_version >= 6 {
                if let Ok(spec) =
                    super::w8_inst_destroy_regen::parse_destroy_all_spec(map, ctx.schema_version)
                {
                    return Err(err(format!(
                        "destroy_all `followup` (sv={}, {:?}) is unsupported: DestructionBatch has no per-destroyed-permanent result binding",
                        spec.followup.schema_version, spec.followup.effect
                    )));
                }
            }
            return Err(err(
                "destroy_all `followup` is unsupported: DestructionBatch has no per-destroyed-permanent result binding",
            ));
        }
    }
    require_allowed_keys(
        map,
        &[
            "op",
            "source",
            "set",
            "regeneration_prohibited",
            "source_incarnation_exclusion_version",
        ],
        "destroy_all",
    )?;
    if !is_source_binding(req_str(map, "source", "destroy_all")?) {
        return Err(err(
            "`destroy_all` requires `source` to be `\"$source\"` or `\"$source.zone_object\"`",
        ));
    }
    let source_incarnation_exclusion = match map.get("source_incarnation_exclusion_version") {
        None => false,
        Some(v) if v.as_u64() == Some(1) => true,
        Some(_) => {
            return Err(err(
                "`destroy_all` requires `source_incarnation_exclusion_version` to be `1` when present",
            ));
        }
    };
    let regeneration = parse_regeneration(map, "destroy_all")?;
    let selector = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("`destroy_all` requires object field `set`"))?;

    if let Some(kind) = str_field(selector, "selection_kind") {
        if kind == "target_relative_power_destruction" {
            if ctx.schema_version < 6 {
                return Err(err(
                    "`destroy_all` `target_relative_power_destruction` requires schema_version >= 6",
                ));
            }
            if targets.is_empty() {
                return Err(err(
                    "`destroy_all` `target_relative_power_destruction` requires at least one declared target",
                ));
            }
            if source_incarnation_exclusion {
                return Err(err(
                    "`destroy_all` `target_relative_power_destruction` does not support `source_incarnation_exclusion_version`",
                ));
            }
            if regeneration != RegenerationPolicy::Allowed {
                return Err(err(
                    "`destroy_all` `target_relative_power_destruction` does not support `regeneration_prohibited`",
                ));
            }
            require_exact_keys(
                selector,
                &["schema_version", "scope", "selection_kind", "target_ref"],
                "destroy_all.set",
            )?;
            if as_u16(&selector["schema_version"]) != Some(1) {
                return Err(err(
                    "`destroy_all` `target_relative_power_destruction` requires `schema_version: 1`",
                ));
            }
            if req_str(selector, "target_ref", "destroy_all.set")? != "$target.0" {
                return Err(err(
                    "`destroy_all` `target_relative_power_destruction` requires `target_ref: \"$target.0\"`",
                ));
            }
            let scope = match req_str(selector, "scope", "destroy_all.set")? {
                "greater" => RelativePowerScope::Greater,
                "less_than_controlled" => RelativePowerScope::LessThanControlled,
                other => {
                    return Err(err(format!(
                        "`destroy_all` `target_relative_power_destruction` has unsupported scope `{other}`"
                    )));
                }
            };
            return Ok(Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::BattlefieldRelativePower {
                        slot: 0,
                        scope,
                        predicate: None,
                    },
                    regeneration: RegenerationPolicy::Allowed,
                },
            });
        }
        return Err(err(format!(
            "`destroy_all` selection_kind `{kind}` has no native DestructionBatch representation"
        )));
    }

    if !targets.is_empty() {
        return Err(err(
            "`destroy_all` requires no targets unless using `selection_kind: \"target_relative_power_destruction\"`",
        ));
    }

    let has_mv = selector.contains_key("mana_value_filter");
    let has_counter_absence = selector
        .get("query")
        .and_then(Value::as_object)
        .and_then(|q| q.get("state_predicate"))
        .and_then(Value::as_object)
        .is_some_and(|sp| sp.contains_key("counter_absence"));

    let expected_keys: &[&str] = if has_mv {
        &[
            "controller_relation",
            "target_controller",
            "query",
            "exclude_source",
            "mana_value_filter",
        ]
    } else {
        &[
            "controller_relation",
            "target_controller",
            "query",
            "exclude_source",
        ]
    };
    require_exact_keys(selector, expected_keys, "destroy_all.set")?;
    if !selector["target_controller"].is_null() {
        return Err(err("`destroy_all.set` requires `target_controller: null`"));
    }

    if has_mv || has_counter_absence {
        if ctx.schema_version < 6 {
            return Err(err(
                "`destroy_all` mana_value_filter and counter_absence sweeps require schema_version >= 6",
            ));
        }
        let activated_sweep = has_counter_absence
            && !has_mv
            && is_event_zone(ctx, "activate", "battlefield")
            && has_sacrifice_source_cost(ctx)
            && ctx.has_capability(CAP_DESTROY_FIXED_SET)
            && ctx.has_capability(CAP_COUNTER_ABSENCE);
        if !is_spell_source(ctx) && !activated_sweep {
            return Err(err(
                "`destroy_all` filtered sweep requires a resolving spell or sacrifice-source activated sweep",
            ));
        }
        if has_counter_absence && !ctx.has_capability(CAP_COUNTER_ABSENCE) {
            return Err(err(
                "`destroy_all` counter_absence requires capability `state_query.permanent.counter_absence`",
            ));
        }
        if has_mv && !ctx.has_capability(CAP_MANA_VALUE_FILTER) {
            return Err(err(
                "`destroy_all` mana_value_filter requires capability `state_query.permanent.mana_value_filter`",
            ));
        }
    }

    let relation = parse_controller_relation(
        req_str(selector, "controller_relation", "destroy_all.set")?,
        "destroy_all.set",
    )?;
    let exclude_source = req_bool(selector, "exclude_source", "destroy_all.set")?;
    if source_incarnation_exclusion && !exclude_source {
        return Err(err(
            "`destroy_all` `source_incarnation_exclusion_version: 1` requires `set.exclude_source: true`",
        ));
    }
    let mut predicate = lower_object_predicate(
        &selector["query"],
        &[Zone::Battlefield],
        relation,
        exclude_source,
        ctx.schema_version,
        false,
        has_counter_absence,
    )?;
    if has_mv {
        predicate.mana_value = Some(lower_mana_value_filter(&selector["mana_value_filter"])?);
    }

    Ok(Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients: RecipientRef::Battlefield { predicate },
            regeneration,
        },
    })
}

// ============================================================================
// 4. offer_optional_payment source_sacrifice (dist=9) -> OptionalPaymentCost::SacrificeSource
// ============================================================================

/// Closed lowerer for optional source-sacrifice payments into
/// `Operation::OfferOptionalPayment { cost: OptionalPaymentCost::SacrificeSource, .. }`.
///
/// Accepts `op` values `"offer_optional_payment"` and `"offer_optional_mana_payment"`
/// when `payment.kind` is `"source_sacrifice"` or `"sacrifice_source"`.
pub(super) fn lower_offer_optional_source_sacrifice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "offer_optional_payment source_sacrifice requires schema_version >= 6",
        ));
    }
    if str_field(map, "op") == Some("offer_optional_mana_payment") && map.contains_key("source") {
        return match super::w8_inst_sacrifice_opt::lower_source_sacrifice_optional_payment(
            ctx.schema_version,
            map,
            targets,
        )? {
            super::w8_inst_sacrifice_opt::SourceSacrificeOutcome::Lowered(op) => Ok(op),
            super::w8_inst_sacrifice_opt::SourceSacrificeOutcome::NeedsRuntimeVariant(spec) => {
                Err(err(spec.missing_variant_diagnostic()))
            }
        };
    }
    require_allowed_keys(
        map,
        &[
            "op",
            "player",
            "payment",
            "effects",
            "then_body",
            "else_body",
            "declined_effects",
            "schema_version",
        ],
        "offer_optional_payment",
    )?;
    if let Some(op) = str_field(map, "op") {
        if !matches!(op, "offer_optional_payment" | "offer_optional_mana_payment") {
            return Err(err(format!(
                "offer_optional_source_sacrifice received unexpected op `{op}`"
            )));
        }
    }
    if let Some(ver) = map.get("schema_version") {
        if as_u16(ver).is_none() {
            return Err(err("offer_optional_payment has invalid schema_version"));
        }
    }

    let payer = match req_str(map, "player", "offer_optional_payment")? {
        "$controller" => RecipientRef::Controller,
        "$target.0" => {
            if !matches!(
                targets.first(),
                Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
            ) {
                return Err(err(
                    "offer_optional_payment `$target.0` payer requires a declared player target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        other => {
            return Err(err(format!(
                "offer_optional_payment source_sacrifice has unsupported payer `{other}`"
            )));
        }
    };

    let payment = map
        .get("payment")
        .and_then(Value::as_object)
        .ok_or_else(|| err("offer_optional_payment requires object field `payment`"))?;
    require_allowed_keys(
        payment,
        &[
            "kind",
            "amount",
            "predicate",
            "requirements",
            "schema_version",
            "source_ref",
        ],
        "offer_optional_payment.payment",
    )?;
    let kind = req_str(payment, "kind", "offer_optional_payment.payment")?;
    if !matches!(kind, "source_sacrifice" | "sacrifice_source") {
        return Err(err(format!(
            "offer_optional_payment has unsupported payment kind `{kind}` for source sacrifice lowerer"
        )));
    }
    if let Some(amt) = payment.get("amount") {
        if as_u16(amt) != Some(1) {
            return Err(err(
                "offer_optional_payment source_sacrifice `amount` must be 1",
            ));
        }
    }
    if let Some(pred) = payment.get("predicate") {
        if !pred.is_null() {
            return Err(err(
                "offer_optional_payment source_sacrifice `predicate` must be null",
            ));
        }
    }
    if let Some(reqs) = payment.get("requirements") {
        if !reqs.is_null() {
            return Err(err(
                "offer_optional_payment source_sacrifice `requirements` must be null",
            ));
        }
    }
    if let Some(src) = payment.get("source_ref") {
        let raw = src.as_str().ok_or_else(|| {
            err("offer_optional_payment source_sacrifice `source_ref` must be a string")
        })?;
        if !is_source_binding(raw) {
            return Err(err(
                "offer_optional_payment source_sacrifice `source_ref` must be `$source` or `$source.zone_object`",
            ));
        }
    }

    let then_items = match (map.get("effects"), map.get("then_body")) {
        (Some(v), None) | (None, Some(v)) => v
            .as_array()
            .ok_or_else(|| err("offer_optional_payment `effects` must be an array"))?,
        _ => {
            return Err(err(
                "offer_optional_payment requires exactly one of `effects` or `then_body`",
            ));
        }
    };
    if then_items.is_empty() {
        return Err(err(
            "offer_optional_payment requires a non-empty `effects` body",
        ));
    }

    let mut then_body = Vec::with_capacity(then_items.len());
    for (idx, child) in then_items.iter().enumerate() {
        let child_ctx = ctx.with_instruction_child(InstructionBranch::Then, idx);
        then_body.push(lower_instruction_with_derivatives(
            &child_ctx,
            child,
            targets,
            derivatives,
        )?);
    }

    let else_items = match (map.get("else_body"), map.get("declined_effects")) {
        (Some(v), None) | (None, Some(v)) => Some(
            v.as_array()
                .ok_or_else(|| err("offer_optional_payment `else_body` must be an array"))?,
        ),
        (None, None) => None,
        (Some(_), Some(_)) => {
            return Err(err(
                "offer_optional_payment accepts at most one of `else_body` or `declined_effects`",
            ));
        }
    };
    let mut else_body = Vec::new();
    if let Some(items) = else_items {
        else_body.reserve(items.len());
        for (idx, child) in items.iter().enumerate() {
            let child_ctx = ctx.with_instruction_child(InstructionBranch::Else, idx);
            else_body.push(lower_instruction_with_derivatives(
                &child_ctx,
                child,
                targets,
                derivatives,
            )?);
        }
    }

    Ok(Operation::OfferOptionalPayment {
        payer,
        cost: OptionalPaymentCost::SacrificeSource,
        mandatory: false,
        then_body,
        else_body,
    })
}

// ============================================================================
// 5. kicked_cast branch without preceding bounce (dist=5)
// ============================================================================

/// Closed lowerer for `kicked_cast` v1 conditional branches on resolving spells
/// with a declared kicker cost at `schema_version >= 6`.
///
/// Unlike legacy V4/V5 lowering, `effects/admission.rs` admits any non-empty
/// `then_body` on `EffectCondition::PaidKicker` at `schema_version >= 6` without
/// requiring a preceding `bounce` on `$target.0`.
pub(super) fn lower_kicked_branch_general(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "general kicked branch without preceding bounce requires schema_version >= 6",
        ));
    }
    require_exact_keys(map, &["op", "condition", "effects"], "conditional_branch")?;
    let cond = map["condition"]
        .as_object()
        .ok_or_else(|| err("conditional_branch `condition` must be an object"))?;
    if str_field(cond, "kind") != Some("kicked_cast") || as_u16(&cond["schema_version"]) != Some(1)
    {
        return Err(err("only kicked_cast condition v1 is supported"));
    }
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("kicked branch requires an active ability context"))?;
    if !is_spell_source(ctx) {
        return Err(err("kicked branch requires a resolving spell"));
    }
    let has_kicker =
        super::costs::lower_spell_cost(ctx, ability)?.is_some_and(|cost| cost.kicker.is_some());
    if !has_kicker {
        return Err(err("kicked branch references an undeclared kicker payment"));
    }
    let children = map["effects"]
        .as_array()
        .ok_or_else(|| err("kicked branch `effects` must be an array"))?;
    if children.is_empty() {
        return Err(err("kicked branch requires at least one child instruction"));
    }

    let mut then_body = Vec::with_capacity(children.len());
    for (idx, child) in children.iter().enumerate() {
        let child_ctx = ctx.with_instruction_child(InstructionBranch::Then, idx);
        then_body.push(lower_instruction_with_derivatives(
            &child_ctx,
            child,
            targets,
            derivatives,
        )?);
    }

    Ok(Operation::Conditional {
        condition: EffectCondition::PaidKicker,
        then_body,
        else_body: Vec::new(),
    })
}

// ============================================================================
// 6. bounce extended (dist=4) -> ReturnSourceToHand / ReturnToHand
// ============================================================================

/// Closed lowerer for `"bounce"` supporting:
/// - `card == "$source" | "$source.zone_object"` -> `Operation::ReturnSourceToHand`
///   (permits sibling instructions to consume declared targets, e.g. tap/reanimate + self-bounce).
/// - `card == "$target.<slot>"` -> `Operation::ReturnToHand { target: slot }`.
/// - `card == "$target_group.clause_0.0"` -> `Operation::ReturnToHand { target: 0 }`.
/// - Explicitly rejects `$event.permanent_object` (no native `Operation`).
pub(super) fn lower_bounce_extended(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"], "bounce")?;
    let card = req_str(map, "card", "bounce")?;

    if is_source_binding(card) {
        return Ok(Operation::ReturnSourceToHand);
    }
    if card == "$event.permanent_object" {
        return Err(err(
            "bounce on `$event.permanent_object` has no native Operation variant",
        ));
    }

    let slot: u8 = if let Some(rest) = card.strip_prefix("$target.") {
        rest.parse::<u8>()
            .map_err(|_| err(format!("bounce has invalid target slot `{card}`")))?
    } else if card == "$target_group.clause_0.0" {
        0
    } else {
        return Err(err(format!(
            "bounce has unsupported `card` reference `{card}`"
        )));
    };

    let target = targets
        .get(usize::from(slot))
        .ok_or_else(|| err(format!("bounce target slot `{slot}` is not declared")))?;
    if *target == TargetRequirement::Creature
        || (ctx.schema_version >= 4 && is_battlefield_object_target(target))
    {
        return Ok(Operation::ReturnToHand { target: slot });
    }
    Err(err(
        "bounce requires a creature or V4+ battlefield permanent target",
    ))
}

// ============================================================================
// Fail-closed documented gap guards (15 remaining packet items)
// ============================================================================

pub(super) fn lower_conditional_type_removal_guard(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "conditional creature type removal is a continuous static modifier (handled in continuous/static_effects.rs via PublicCondition::QuantityAtMost and AttachedFormChange::RemoveCreature on sv>=6), not an effect Operation",
    ))
}

pub(super) fn lower_source_modifier_remove_keywords_guard(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("remove_keywords") {
        return Err(err(
            "source modifier `remove_keywords` is unsupported: layers::Modifier has no keyword-removal field",
        ));
    }
    Err(err(
        "lower_source_modifier_remove_keywords_guard called without `remove_keywords`",
    ))
}

pub(super) fn lower_apnap_any_number_sacrifice_guard(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("any_number_sacrifice_result") {
        return Err(err(
            "choose_cards_apnap `any_number_sacrifice_result` is unsupported: ApnapSelection lacks committed-sacrifice count binding and followup",
        ));
    }
    Err(err(
        "lower_apnap_any_number_sacrifice_guard called without `any_number_sacrifice_result`",
    ))
}

pub(super) fn lower_attached_type_operation_guard(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "unsupported attached type operation (subtypes, remove_types): no native continuous-effect Operation",
    ))
}

pub(super) fn lower_mass_destruction_counter_mv_guard(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "mass destruction counter-based mana_value_filter requires dynamic AmountExpr on ManaValueFilter (currently literal u32 only)",
    ))
}

pub(super) fn lower_apnap_greatest_power_sacrifice_guard(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("greatest_power_sacrifice") {
        return Err(err(
            "choose_cards_apnap `greatest_power_sacrifice` is unsupported: ApnapSelection lacks greatest-power / greatest-mana-value sacrifice policy",
        ));
    }
    Err(err(
        "lower_apnap_greatest_power_sacrifice_guard called without `greatest_power_sacrifice`",
    ))
}

pub(super) fn lower_ward_v3_sacrifice_scope_guard(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "unsupported ward v3 sacrifice scope: static ward cost is outside effect Operation lowering",
    ))
}

pub(super) fn lower_apnap_target_sacrifice_toughness_life_guard(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("target_sacrifice_toughness_life") {
        return Err(err(
            "choose_cards_apnap `target_sacrifice_toughness_life` is unsupported: ApnapSelection lacks sacrifice-toughness life-gain followup",
        ));
    }
    Err(err(
        "lower_apnap_target_sacrifice_toughness_life_guard called without `target_sacrifice_toughness_life`",
    ))
}

pub(super) fn lower_etb_opponent_sacrifice_unless_pay_guard(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "unsupported effect instruction opcode `etb_opponent_sacrifice_unless_pay`: no native Opponents sacrifice-unless-pay Operation",
    ))
}

pub(super) fn lower_zone_change_sacrifice_price_guard(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "Native zone-change sacrifice price requires a closed v1 descriptor (cost schema gap, not effect Operation)",
    ))
}

pub(super) fn lower_upkeep_destroy_least_power_self_sac_guard(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "unsupported effect instruction opcode `upkeep_destroy_least_power_self_sac`: no native least-power creature selection Operation",
    ))
}

pub(super) fn lower_remove_ability_fragment_guard(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "unsupported effect instruction opcode `remove_ability_fragment`: no native Operation removes a static component fragment until end of turn",
    ))
}

pub(super) fn lower_apnap_keep_three_then_sacrifice_guard(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("keep_three_then_sacrifice") {
        return Err(err(
            "choose_cards_apnap `keep_three_then_sacrifice` is unsupported: ApnapSelection lacks keep-three-then-sacrifice mode",
        ));
    }
    Err(err(
        "lower_apnap_keep_three_then_sacrifice_guard called without `keep_three_then_sacrifice`",
    ))
}

pub(super) fn lower_remove_from_combat_guard(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "unsupported effect instruction opcode `remove_from_combat`: no native Operation::RemoveFromCombat variant",
    ))
}

pub(super) fn lower_optional_payment_affected_sacrifice_alt_guard(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("affected_player_sacrifice_alternative") {
        return Err(err(
            "offer_optional_payment `affected_player_sacrifice_alternative` is unsupported: OfferOptionalPayment::validate() requires non-empty then_body",
        ));
    }
    Err(err(
        "lower_optional_payment_affected_sacrifice_alt_guard called without `affected_player_sacrifice_alternative`",
    ))
}

// ============================================================================
// Unit tests (accept + adjacent reject)
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use serde_json::json;

    fn make_ctx_data(
        event: &str,
        zone: &str,
        caps: Vec<&str>,
        cost_schema: Option<Value>,
        effects: Vec<Value>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            cost_schema,
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test JSON must be an object")
    }

    fn battlefield_target() -> TargetRequirement {
        TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
        }
    }

    #[test]
    fn destroy_targets_accepts_single_and_multi_and_rejects_dynamic_x() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], None, vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut deriv = Vec::new();

        // Single target (Rock Soldiers shape)
        let single = json!({"op": "destroy_targets", "cards": "$targets", "maximum_targets": 1});
        let op = lower_destroy_targets(&ctx, as_map(&single), &[battlefield_target()], &mut deriv)
            .unwrap();
        assert!(matches!(
            op,
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                    regeneration: RegenerationPolicy::Allowed,
                }
            }
        ));

        // Two targets (Peace and Quiet / Rain of Salt shape)
        let pair = json!({"op": "destroy_targets", "cards": "$targets", "maximum_targets": 2});
        let op2 = lower_destroy_targets(
            &ctx,
            as_map(&pair),
            &[battlefield_target(), battlefield_target()],
            &mut deriv,
        )
        .unwrap();
        assert!(matches!(op2, Operation::Sequence { body } if body.len() == 2));

        // Adjacent reject: announced_target_count / dynamic X (Eliminate the Competition)
        let dyn_x = json!({
            "op": "destroy_targets",
            "cards": "$targets",
            "announced_target_count": true,
            "maximum_targets": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}
        });
        assert!(
            lower_destroy_targets(&ctx, as_map(&dyn_x), &[battlefield_target()], &mut deriv)
                .is_err()
        );

        // Adjacent reject: mismatched target slot count
        assert!(
            lower_destroy_targets(&ctx, as_map(&pair), &[battlefield_target()], &mut deriv)
                .is_err()
        );
    }

    #[test]
    fn destroy_all_source_incarnation_accepts_worldslayer_and_rejects_relative_power() {
        let (rec, prog) =
            make_ctx_data("combat_damage.player", "battlefield", vec![], None, vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut deriv = Vec::new();

        let worldslayer = json!({
            "op": "destroy_all",
            "source": "$source.zone_object",
            "source_incarnation_exclusion_version": 1,
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "exclude_source": true,
                "query": {
                    "colors_all": [], "colors_any": [], "controller": null,
                    "exclude_ref": null, "excluded_types": [],
                    "include_phased_out": false, "keywords_all": [],
                    "known_to_actor": null, "owner": null,
                    "subtypes_all": [], "supertypes_all": [],
                    "tapped": null, "token": null,
                    "types_all": [], "types_any": [],
                    "zones": ["battlefield"]
                }
            }
        });
        let op = lower_destroy_all_source_incarnation(&ctx, as_map(&worldslayer), &[], &mut deriv)
            .unwrap();
        assert!(matches!(op, Operation::DestructionBatch { .. }));

        // target_relative_power_destruction without targets fails closed
        let fell = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "schema_version": 1,
                "scope": "greater",
                "selection_kind": "target_relative_power_destruction",
                "target_ref": "$target.0"
            }
        });
        assert!(
            lower_destroy_all_source_incarnation(&ctx, as_map(&fell), &[], &mut deriv).is_err()
        );

        // target_relative_power_destruction with target at sv >= 6 lowers (Fell the Mighty / Mandate of Abaddon)
        let fell_op = lower_destroy_all_source_incarnation(
            &ctx,
            as_map(&fell),
            &[battlefield_target()],
            &mut deriv,
        )
        .unwrap();
        assert_eq!(
            fell_op,
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::BattlefieldRelativePower {
                        slot: 0,
                        scope: RelativePowerScope::Greater,
                        predicate: None,
                    },
                    regeneration: RegenerationPolicy::Allowed,
                },
            }
        );

        let mandate = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "schema_version": 1,
                "scope": "less_than_controlled",
                "selection_kind": "target_relative_power_destruction",
                "target_ref": "$target.0"
            }
        });
        let mandate_op = lower_destroy_all_source_incarnation(
            &ctx,
            as_map(&mandate),
            &[battlefield_target()],
            &mut deriv,
        )
        .unwrap();
        assert_eq!(
            mandate_op,
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::BattlefieldRelativePower {
                        slot: 0,
                        scope: RelativePowerScope::LessThanControlled,
                        predicate: None,
                    },
                    regeneration: RegenerationPolicy::Allowed,
                },
            }
        );

        // Schema-v6 gate for target_relative_power_destruction
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_destroy_all_source_incarnation(
                &ctx_v5,
                as_map(&fell),
                &[battlefield_target()],
                &mut deriv,
            )
            .is_err()
        );

        // Adjacent reject: source_incarnation_exclusion_version without exclude_source
        let bad_excl = json!({
            "op": "destroy_all",
            "source": "$source.zone_object",
            "source_incarnation_exclusion_version": 1,
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "exclude_source": false,
                "query": {"zones": ["battlefield"]}
            }
        });
        assert!(
            lower_destroy_all_source_incarnation(&ctx, as_map(&bad_excl), &[], &mut deriv).is_err()
        );
    }

    #[test]
    fn offer_optional_source_sacrifice_accepts_and_rejects_bad_amount() {
        let (rec, prog) =
            make_ctx_data("combat_damage.player", "battlefield", vec![], None, vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut deriv = Vec::new();

        let good = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 2,
            "payment": {
                "kind": "source_sacrifice",
                "amount": 1,
                "predicate": null,
                "requirements": null,
                "schema_version": 7,
                "source_ref": "$source.zone_object"
            },
            "effects": [{"op": "draw", "player": "$controller", "count": 1, "private": true}]
        });
        let op =
            lower_offer_optional_source_sacrifice(&ctx, as_map(&good), &[], &mut deriv).unwrap();
        assert!(matches!(
            op,
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::SacrificeSource,
                ..
            }
        ));

        // Adjacent reject: amount != 1
        let bad_amt = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "payment": {"kind": "source_sacrifice", "amount": 2, "source_ref": "$source.zone_object"},
            "effects": [{"op": "draw", "player": "$controller", "count": 1, "private": true}]
        });
        assert!(
            lower_offer_optional_source_sacrifice(&ctx, as_map(&bad_amt), &[], &mut deriv).is_err()
        );
    }

    #[test]
    fn bounce_extended_accepts_source_and_clause_group_and_rejects_event_object() {
        let (rec, prog) = make_ctx_data("activate", "battlefield", vec![], None, vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut deriv = Vec::new();

        // Source self-bounce even with sibling target (Mtenda Griffin / Cyclopean Snare)
        let self_b = json!({"op": "bounce", "card": "$source"});
        assert_eq!(
            lower_bounce_extended(
                &ctx,
                as_map(&self_b),
                &[TargetRequirement::Creature],
                &mut deriv
            )
            .unwrap(),
            Operation::ReturnSourceToHand
        );

        // Clause 0 group target (Aether Helix)
        let grp = json!({"op": "bounce", "card": "$target_group.clause_0.0"});
        assert_eq!(
            lower_bounce_extended(&ctx, as_map(&grp), &[battlefield_target()], &mut deriv).unwrap(),
            Operation::ReturnToHand { target: 0 }
        );

        // Adjacent reject: $event.permanent_object (Dissipation Field)
        let ev = json!({"op": "bounce", "card": "$event.permanent_object"});
        assert!(lower_bounce_extended(&ctx, as_map(&ev), &[], &mut deriv).is_err());
    }

    #[test]
    fn kicked_branch_general_rejects_without_declared_kicker() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], None, vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut deriv = Vec::new();

        let branch = json!({
            "op": "conditional_branch",
            "condition": {"kind": "kicked_cast", "schema_version": 1},
            "effects": [{"op": "draw", "player": "$controller", "count": 1, "private": true}]
        });
        assert!(lower_kicked_branch_general(&ctx, as_map(&branch), &[], &mut deriv).is_err());
    }

    #[test]
    fn all_fail_closed_guards_return_err() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], None, vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut deriv = Vec::new();

        let cases = [
            json!({"followup": {}}),
            json!({"remove_keywords": ["Trample"]}),
            json!({"any_number_sacrifice_result": {}}),
            json!({"greatest_power_sacrifice": {}}),
            json!({"target_sacrifice_toughness_life": {}}),
            json!({"keep_three_then_sacrifice": 1}),
            json!({"affected_player_sacrifice_alternative": 2}),
        ];
        assert!(
            lower_destroy_all_followup_guard(&ctx, as_map(&cases[0]), &[], &mut deriv).is_err()
        );
        assert!(
            lower_conditional_type_removal_guard(&ctx, as_map(&cases[0]), &[], &mut deriv).is_err()
        );
        assert!(
            lower_source_modifier_remove_keywords_guard(&ctx, as_map(&cases[1]), &[], &mut deriv)
                .is_err()
        );
        assert!(
            lower_apnap_any_number_sacrifice_guard(&ctx, as_map(&cases[2]), &[], &mut deriv)
                .is_err()
        );
        assert!(
            lower_attached_type_operation_guard(&ctx, as_map(&cases[0]), &[], &mut deriv).is_err()
        );
        assert!(
            lower_mass_destruction_counter_mv_guard(&ctx, as_map(&cases[0]), &[], &mut deriv)
                .is_err()
        );
        assert!(
            lower_apnap_greatest_power_sacrifice_guard(&ctx, as_map(&cases[3]), &[], &mut deriv)
                .is_err()
        );
        assert!(
            lower_ward_v3_sacrifice_scope_guard(&ctx, as_map(&cases[0]), &[], &mut deriv).is_err()
        );
        assert!(
            lower_apnap_target_sacrifice_toughness_life_guard(
                &ctx,
                as_map(&cases[4]),
                &[],
                &mut deriv
            )
            .is_err()
        );
        assert!(
            lower_etb_opponent_sacrifice_unless_pay_guard(&ctx, as_map(&cases[0]), &[], &mut deriv)
                .is_err()
        );
        assert!(
            lower_zone_change_sacrifice_price_guard(&ctx, as_map(&cases[0]), &[], &mut deriv)
                .is_err()
        );
        assert!(
            lower_upkeep_destroy_least_power_self_sac_guard(
                &ctx,
                as_map(&cases[0]),
                &[],
                &mut deriv
            )
            .is_err()
        );
        assert!(
            lower_remove_ability_fragment_guard(&ctx, as_map(&cases[0]), &[], &mut deriv).is_err()
        );
        assert!(
            lower_apnap_keep_three_then_sacrifice_guard(&ctx, as_map(&cases[5]), &[], &mut deriv)
                .is_err()
        );
        assert!(lower_remove_from_combat_guard(&ctx, as_map(&cases[0]), &[], &mut deriv).is_err());
        assert!(
            lower_optional_payment_affected_sacrifice_alt_guard(
                &ctx,
                as_map(&cases[6]),
                &[],
                &mut deriv
            )
            .is_err()
        );
    }

    #[test]
    fn offer_optional_mana_payment_with_source_delegates_to_w8_sacrifice_opt() {
        let (rec, prog) = make_ctx_data("upkeep", "battlefield", vec![], None, vec![]);
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut deriv = Vec::new();

        // Standard 5-key mana-payment-unless-sacrifice-source (55 corpus nodes)
        let phantasmal = json!({
            "op": "offer_optional_mana_payment",
            "payment": {
                "amount": 1,
                "kind": "mana",
                "predicate": null,
                "requirements": { "B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 1, "W": 0 },
                "schema_version": 2
            },
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object"
        });
        let op =
            lower_offer_optional_source_sacrifice(&ctx_v6, as_map(&phantasmal), &[], &mut deriv)
                .unwrap();
        assert_eq!(
            op,
            Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                price: _np_rules_native::game::artifacts::ManaCost {
                    generic: 0,
                    colored: [0, 1, 0, 0, 0, 0],
                },
                then_body: Vec::new(),
                else_body: vec![Operation::SacrificeSource],
            }
        );

        // Schema-v6 gate
        assert!(
            lower_offer_optional_source_sacrifice(&ctx_v5, as_map(&phantasmal), &[], &mut deriv)
                .is_err()
        );

        // Energy upkeep variant now delegates to W8 and lowers losslessly to PayEnergy
        let energy = json!({
            "energy_cost": 1,
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 63,
            "source": "$source.zone_object"
        });
        let energy_op =
            lower_offer_optional_source_sacrifice(&ctx_v6, as_map(&energy), &[], &mut deriv)
                .unwrap();
        assert_eq!(
            energy_op,
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::PayEnergy { amount: 1 },
                then_body: Vec::new(),
                else_body: vec![Operation::SacrificeSource],
                mandatory: false,
            }
        );
    }

    #[test]
    fn destroy_all_followup_uses_w8_destroy_regen_diagnostic() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], None, vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut deriv = Vec::new();

        let life_followup = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {"controller_relation": "any", "exclude_source": false, "query": {}},
            "followup": {
                "schema_version": 1,
                "scope": {"controller_relation": "any"},
                "effect": {"op": "life", "delta": 2, "player": "$controller"}
            }
        });
        let err_guard =
            lower_destroy_all_followup_guard(&ctx, as_map(&life_followup), &[], &mut deriv)
                .unwrap_err();
        assert!(err_guard.message.contains("sv=1"));
        assert!(err_guard.message.contains("LifeDelta"));

        let err_inc =
            lower_destroy_all_source_incarnation(&ctx, as_map(&life_followup), &[], &mut deriv)
                .unwrap_err();
        assert!(err_inc.message.contains("sv=1"));
        assert!(err_inc.message.contains("LifeDelta"));
    }
}
