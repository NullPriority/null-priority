//! Standalone V6 lowering helpers for batch runtime operations.
//!
//! Covers:
//! - `offer_optional_mana_payment` / `offer_optional_payment` -> [`Operation::OfferOptionalPayment`]
//! - `proliferate` -> [`Operation::Proliferate`]
//! - `exploit` -> [`Operation::Exploit`]
//! - `tempt_with_the_ring` -> [`Operation::TemptWithTheRing`]
//! - `cumulative_upkeep` -> [`Operation::CumulativeUpkeep`]
//! - `counter_stack_followup` / `resolve_stack_counter_followup` -> [`Operation::CounterStackFollowup`]
//! - `choose_mana` -> [`Operation::ChooseMana`]
//!
//! Every helper matches the `OPCODE_TABLE` handler signature in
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
//! All seven operations return `true` from `Operation::requires_v6()` and fail
//! closed on schema versions `< 6`, unknown fields, or unverified sub-shapes.

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    Operation, OptionalPaymentCost, RecipientRef,
};
use _np_rules_native::game::artifacts::instruction_path::{InstructionBranch, MAX_CHILD_DEPTH};
use _np_rules_native::game::artifacts::object_predicate::ControllerRelation;
use _np_rules_native::game::artifacts::{ManaCost, TokenDefinition};
use _np_rules_native::game::state::Zone;

use super::context::{
    LoweringContext, LoweringResult, as_u16, err, req_field, require_v6, str_field,
};
use super::instructions::lower_instruction_with_derivatives;
use super::predicates::lower_object_predicate;
use super::quantities::lower_counter_kind;

const COLOR_KEYS: [&str; 6] = ["W", "U", "B", "R", "G", "C"];
const WUBRG_KEYS: [&str; 5] = ["W", "U", "B", "R", "G"];
const CUMULATIVE_UPKEEP_CAP: &str = "counter.producer.cumulative_upkeep_fixed_mana";

// ============================================================================
// 1. offer_optional_mana_payment / offer_optional_payment -> OfferOptionalPayment
// ============================================================================

/// Lower non-mana optional payment instructions into [`Operation::OfferOptionalPayment`].
///
/// Accepts `op` values `"offer_optional_payment"` and `"offer_optional_mana_payment"`
/// (when `payment.kind` is a supported non-mana [`OptionalPaymentCost`]). Mana
/// payments remain handled by `instructions::lower_optional_mana_payment`
/// because [`OptionalPaymentCost`] has no mana variant.
pub fn lower_offer_optional_payment(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "offer_optional_payment")?;

    if let Some(spec) = crate::lowering::triggers::reflexive_reflexive_opt::parse_reflexive_optional(ctx.schema_version, map)?
    {
        return match spec {
            crate::lowering::triggers::reflexive_reflexive_opt::ReflexiveOptionalSpec::NonManaSource(source_spec) => {
                let cost = if source_spec.payment.kind
                    == crate::lowering::choose_option::payments_reflexive_opt::OptionalPaymentKind::Energy
                {
                    let amount = u16::try_from(source_spec.payment.amount).map_err(|_| {
                        err("offer_optional_payment energy `amount` exceeds u16")
                    })?;
                    OptionalPaymentCost::PayEnergy { amount }
                } else {
                    let payment_obj = map
                        .get("payment")
                        .and_then(Value::as_object)
                        .ok_or_else(|| err("offer_optional_payment requires a `payment` object"))?;
                    parse_optional_payment_cost(payment_obj, ctx.schema_version)?
                };
                cost.validate()
                    .map_err(|e| err(format!("invalid optional payment cost: {}", e.detail)))?;
                Ok(Operation::OfferOptionalPayment {
                    payer: RecipientRef::Controller,
                    cost,
                    mandatory: false,
                    then_body: Vec::new(),
                    else_body: vec![Operation::SacrificeSource],
                })
            }
            crate::lowering::triggers::reflexive_reflexive_opt::ReflexiveOptionalSpec::NonManaReflexive(rp_spec)
                if rp_spec.payment.source_ref.as_deref()
                    != Some(crate::lowering::choose_option::payments_reflexive_opt::GRANTING_ATTACHMENT_OBJECT_SENTINEL) =>
            {
                crate::lowering::choose_option::payments::lower_offer_optional_payment_w7(
                    ctx,
                    map,
                    targets,
                    derivatives,
                )
            }
            other => Err(err(other.missing_variant_diagnostic())),
        };
    }

    if map
        .get("payment")
        .and_then(Value::as_object)
        .and_then(|p| p.get("kind"))
        .and_then(Value::as_str)
        == Some("energy")
    {
        let spec = crate::lowering::costs::energy::parse_optional_energy_payment_spec(
            ctx.schema_version,
            &Value::Object(map.clone()),
        )?;
        let cost = OptionalPaymentCost::PayEnergy {
            amount: spec.payment.amount,
        };
        cost.validate()
            .map_err(|e| err(format!("invalid optional payment cost: {}", e.detail)))?;
        let payer = parse_optional_payment_payer(map, targets)?;
        let then_body = if spec.effects.is_empty() {
            Vec::new()
        } else {
            lower_child_ops(
                ctx,
                InstructionBranch::Then,
                &spec.effects,
                targets,
                derivatives,
                1,
            )?
        };
        let else_body = if spec.declined_effects.is_empty() {
            Vec::new()
        } else {
            lower_child_ops(
                ctx,
                InstructionBranch::Else,
                &spec.declined_effects,
                targets,
                derivatives,
                1,
            )?
        };
        return Ok(Operation::OfferOptionalPayment {
            payer,
            cost,
            mandatory: false,
            then_body,
            else_body,
        });
    }

    const ALLOWED_KEYS: &[&str] = &[
        "op",
        "player",
        "payment",
        "cost",
        "effects",
        "then_body",
        "else_body",
        "else_effects",
        "declined_effects",
        "schema_version",
        "kind",
        "reason",
        "role",
    ];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "offer_optional_payment has unsupported field `{key}`"
            )));
        }
    }

    if let Some(op) = str_field(map, "op") {
        if !matches!(op, "offer_optional_payment" | "offer_optional_mana_payment") {
            return Err(err(format!(
                "offer_optional_payment received unexpected op `{op}`"
            )));
        }
    }

    if let Some(ver) = map.get("schema_version") {
        if as_u16(ver).is_none() {
            return Err(err("offer_optional_payment has unsupported schema_version"));
        }
    }

    let payer = parse_optional_payment_payer(map, targets)?;

    let payment_obj = resolve_optional_payment_object(map)?;
    let cost = parse_optional_payment_cost(payment_obj, ctx.schema_version)?;
    cost.validate()
        .map_err(|e| err(format!("invalid optional payment cost: {}", e.detail)))?;

    let then_items = match (map.get("effects"), map.get("then_body")) {
        (Some(a), None) | (None, Some(a)) => a
            .as_array()
            .ok_or_else(|| err("offer_optional_payment body must be an array"))?,
        _ => {
            return Err(err(
                "offer_optional_payment requires exactly one of `effects` or `then_body`",
            ));
        }
    };
    let then_body = lower_child_ops(
        ctx,
        InstructionBranch::Then,
        then_items,
        targets,
        derivatives,
        1,
    )?;

    let else_body = match (
        map.get("else_body"),
        map.get("else_effects"),
        map.get("declined_effects"),
    ) {
        (None, None, None) => Vec::new(),
        (Some(a), None, None) | (None, Some(a), None) | (None, None, Some(a)) => {
            let items = a
                .as_array()
                .ok_or_else(|| err("offer_optional_payment else body must be an array"))?;
            if items.is_empty() {
                Vec::new()
            } else {
                lower_child_ops(ctx, InstructionBranch::Else, items, targets, derivatives, 1)?
            }
        }
        _ => {
            return Err(err(
                "offer_optional_payment accepts at most one of `else_body`, `else_effects`, or `declined_effects`",
            ));
        }
    };

    let mandatory = [
        "zone.reanimate.after_mandatory_creature_sacrifice",
        "cost.sacrifice.mandatory_fixed_artifact_resolution",
        "cost.sacrifice.mandatory_non_demon_resolution",
    ]
    .iter()
    .any(|cap| ctx.has_capability(cap));

    Ok(Operation::OfferOptionalPayment {
        payer,
        cost,
        mandatory,
        then_body,
        else_body,
    })
}

fn resolve_optional_payment_object(map: &Map<String, Value>) -> LoweringResult<&Map<String, Value>> {
    match (map.get("payment"), map.get("cost")) {
        (Some(p), None) | (None, Some(p)) => p
            .as_object()
            .ok_or_else(|| err("offer_optional_payment requires a `payment` or `cost` object")),
        (Some(p), Some(c)) => match (p.as_object(), c.as_object()) {
            (Some(p_obj), None) if c.is_null() => Ok(p_obj),
            (None, Some(c_obj)) if p.is_null() => Ok(c_obj),
            (Some(p_obj), Some(c_obj)) if p_obj == c_obj => Ok(p_obj),
            (Some(_), Some(_)) => Err(err(
                "offer_optional_payment conflicting non-null `payment` and `cost` objects",
            )),
            _ => Err(err(
                "offer_optional_payment accepts at most one of `payment` or `cost`",
            )),
        },
        (None, None) => Err(err(
            "offer_optional_payment requires a `payment` or `cost` object",
        )),
    }
}

fn parse_optional_payment_payer(
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<RecipientRef> {
    match str_field(map, "player") {
        Some("$controller") => Ok(RecipientRef::Controller),
        Some("$context.player") => Ok(RecipientRef::ContextPlayer),
        Some("$target.current_controller.0") => {
            if targets.len() != 1 {
                return Err(err(
                    "offer_optional_payment target controller requires exactly one target",
                ));
            }
            Ok(RecipientRef::TargetController { slot: 0 })
        }
        Some("$target.0") => {
            if targets.len() != 1 {
                return Err(err(
                    "offer_optional_payment target payer requires exactly one target",
                ));
            }
            Ok(RecipientRef::AnnouncedTarget { slot: 0 })
        }
        other => Err(err(format!(
            "offer_optional_payment has unsupported player {other:?}"
        ))),
    }
}

fn parse_optional_payment_cost(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<OptionalPaymentCost> {
    let kind = str_field(map, "kind")
        .ok_or_else(|| err("offer_optional_payment `payment` requires a string `kind`"))?;

    if kind == "mana" {
        return Err(err(
            "offer_optional_payment does not accept `kind: \"mana\"`; route mana payments to Operation::OfferOptionalManaPayment",
        ));
    }

    if let Some(reqs) = map.get("requirements") {
        if !reqs.is_null() {
            return Err(err(
                "offer_optional_payment non-mana `payment.requirements` must be null",
            ));
        }
    }
    if let Some(ver) = map.get("schema_version") {
        if as_u16(ver).is_none() {
            return Err(err(
                "offer_optional_payment `payment.schema_version` must be an integer",
            ));
        }
    }

    const OPTIONAL_COST_KEYS: &[&str] = &["requirements", "schema_version"];

    match kind {
        "sacrifice_source" | "source_sacrifice" => {
            require_keys_with_optional(
                map,
                &["kind"],
                &[
                    "requirements",
                    "schema_version",
                    "predicate",
                    "amount",
                    "source_ref",
                ],
            )?;
            require_null_if_present(map, "predicate", "offer_optional_payment")?;
            if let Some(amt) = map.get("amount") {
                if as_u16(amt) != Some(1) {
                    return Err(err(
                        "offer_optional_payment source sacrifice `amount` must be 1",
                    ));
                }
            }
            require_source_ref_if_present(map, "offer_optional_payment")?;
            Ok(OptionalPaymentCost::SacrificeSource)
        }
        "pay_life" | "life" => {
            require_keys_with_optional(
                map,
                &["kind", "amount"],
                &["requirements", "schema_version", "predicate"],
            )?;
            require_null_if_present(map, "predicate", "offer_optional_payment")?;
            let amount = req_positive_u16(map, "amount")?;
            Ok(OptionalPaymentCost::PayLife { amount })
        }
        "energy" | "pay_energy" => {
            require_keys_with_optional(
                map,
                &["kind", "amount"],
                &["requirements", "schema_version", "predicate"],
            )?;
            require_null_if_present(map, "predicate", "offer_optional_payment")?;
            let amount = req_positive_u16(map, "amount")?;
            Ok(OptionalPaymentCost::PayEnergy { amount })
        }
        "remove_source_counter" => {
            let counter_name = match (map.get("counter"), map.get("counter_name")) {
                (Some(v), None) | (None, Some(v)) => v
                    .as_str()
                    .ok_or_else(|| err("remove_source_counter requires a string `counter`"))?,
                _ => {
                    return Err(err(
                        "remove_source_counter requires exactly one of `counter` or `counter_name`",
                    ));
                }
            };
            let counter_key = if map.contains_key("counter") {
                "counter"
            } else {
                "counter_name"
            };
            require_keys_with_optional(
                map,
                &["kind", counter_key, "amount"],
                &["requirements", "schema_version", "predicate", "source_ref"],
            )?;
            require_null_if_present(map, "predicate", "offer_optional_payment")?;
            require_source_ref_if_present(map, "offer_optional_payment")?;
            let counter = lower_counter_kind(counter_name, schema_version)?;
            let amount = req_positive_u16(map, "amount")?;
            Ok(OptionalPaymentCost::RemoveSourceCounter { counter, amount })
        }
        "discard"
        | "sacrifice"
        | "exile_from_graveyard"
        | "exile"
        | "tap"
        | "blight"
        | "return_to_owner_hand"
        | "return_owner_hand" => {
            require_keys_with_optional(map, &["kind", "predicate", "amount"], OPTIONAL_COST_KEYS)?;
            let amount = req_positive_u16(map, "amount")?;
            let raw_pred = req_field(map, "predicate")?;
            if kind == "exile" {
                let zones = raw_pred
                    .as_object()
                    .and_then(|p| p.get("zones"))
                    .and_then(Value::as_array);
                let is_graveyard_only = zones
                    .map(|z| z.len() == 1 && z[0].as_str() == Some("graveyard"))
                    .unwrap_or(false);
                if !is_graveyard_only {
                    return Err(err(
                        "offer_optional_payment `kind: \"exile\"` requires predicate.zones == [\"graveyard\"]",
                    ));
                }
            }
            let default_zone = match kind {
                "discard" => Zone::Hand,
                "exile_from_graveyard" | "exile" => Zone::Graveyard,
                _ => Zone::Battlefield,
            };
            let predicate = lower_object_predicate(
                raw_pred,
                &[default_zone],
                ControllerRelation::ContextController,
                false,
                schema_version,
                true,
                false,
            )?;
            Ok(match kind {
                "discard" => OptionalPaymentCost::Discard { predicate, amount },
                "sacrifice" => OptionalPaymentCost::Sacrifice { predicate, amount },
                "exile_from_graveyard" | "exile" => {
                    OptionalPaymentCost::ExileFromGraveyard { predicate, amount }
                }
                "tap" => OptionalPaymentCost::Tap { predicate, amount },
                "blight" => OptionalPaymentCost::Blight { predicate, amount },
                "return_to_owner_hand" | "return_owner_hand" => {
                    OptionalPaymentCost::ReturnToOwnerHand { predicate, amount }
                }
                _ => unreachable!(),
            })
        }
        other => Err(err(format!(
            "offer_optional_payment has unsupported payment kind `{other}`"
        ))),
    }
}

// ============================================================================
// 2. proliferate -> Proliferate
// ============================================================================

/// Lower `proliferate` (CR 701.34) into [`Operation::Proliferate`].
///
/// Accepts exact keys `["op"]` or `["op", "proliferate_order_version"]` with
/// `proliferate_order_version == 1`. Fails closed on
/// `proliferate_phase_out_version` or any other extra field.
pub fn lower_proliferate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "proliferate")?;
    if map.contains_key("proliferate_phase_out_version") {
        return Err(err(
            "proliferate_phase_out_version is not supported by Operation::Proliferate",
        ));
    }
    if map.len() == 1 {
        require_exact_keys(map, &["op"])?;
    } else {
        require_exact_keys(map, &["op", "proliferate_order_version"])?;
        if as_u16(&map["proliferate_order_version"]) != Some(1) {
            return Err(err("proliferate requires `proliferate_order_version == 1`"));
        }
    }
    let _ = targets;
    Ok(Operation::Proliferate)
}

// ============================================================================
// 3. exploit -> Exploit
// ============================================================================

/// Lower `exploit` (CR 702.110a/b) into [`Operation::Exploit`].
///
/// Requires exact keys `["op", "player", "source"]`, `player == "$controller"`,
/// `source == "$source"`, empty target list, and a battlefield triggered ability.
pub fn lower_exploit(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "exploit")?;
    require_exact_keys(map, &["op", "player", "source"])?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("exploit requires `player == \"$controller\"`"));
    }
    if str_field(map, "source") != Some("$source") {
        return Err(err("exploit requires `source == \"$source\"`"));
    }
    if !targets.is_empty() {
        return Err(err("exploit does not accept targets"));
    }
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("exploit lacks its checked source ability"))?;
    if ability.active_zone != "battlefield"
        || matches!(ability.event.as_str(), "resolve" | "activate")
    {
        return Err(err("exploit requires a battlefield triggered ability"));
    }
    Ok(Operation::Exploit)
}

// ============================================================================
// 4. tempt_with_the_ring -> TemptWithTheRing
// ============================================================================

/// Lower `tempt_with_the_ring` (CR 701.54a-e) into [`Operation::TemptWithTheRing`].
///
/// Requires exact keys `["op", "player"]` and `player == "$controller"`.
pub fn lower_tempt_with_the_ring(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "tempt_with_the_ring")?;
    require_exact_keys(map, &["op", "player"])?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "tempt_with_the_ring requires `player == \"$controller\"`",
        ));
    }
    Ok(Operation::TemptWithTheRing)
}

// ============================================================================
// 5. cumulative_upkeep -> CumulativeUpkeep
// ============================================================================

/// Lower `cumulative_upkeep` (`fixed-mana-cumulative-upkeep-v1`, CR 702.24)
/// into [`Operation::CumulativeUpkeep`].
///
/// Requires schema v6+, `step.begin` on `battlefield`, no targets, the
/// `counter.producer.cumulative_upkeep_fixed_mana` capability, exact keys
/// `["op", "source", "player", "cost_per_counter"]`, and a non-zero 7-key mana map.
pub fn lower_cumulative_upkeep(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "cumulative_upkeep")?;
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("cumulative_upkeep lacks its checked source ability"))?;
    if ability.event != "step.begin" || ability.active_zone != "battlefield" {
        return Err(err(
            "cumulative_upkeep requires a battlefield `step.begin` trigger",
        ));
    }
    if !targets.is_empty() {
        return Err(err("cumulative_upkeep does not accept targets"));
    }
    if !ctx.has_capability(CUMULATIVE_UPKEEP_CAP) {
        return Err(err(format!(
            "cumulative_upkeep requires capability `{CUMULATIVE_UPKEEP_CAP}`"
        )));
    }
    require_exact_keys(map, &["op", "source", "player", "cost_per_counter"])?;
    if str_field(map, "source") != Some("$source") {
        return Err(err("cumulative_upkeep requires `source == \"$source\"`"));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "cumulative_upkeep requires `player == \"$controller\"`",
        ));
    }
    let cost_map = map
        .get("cost_per_counter")
        .and_then(Value::as_object)
        .ok_or_else(|| err("cumulative_upkeep `cost_per_counter` must be a mana object"))?;
    let cost_per_counter = parse_mana_cost_map(cost_map)?;
    if cost_per_counter.generic == 0 && cost_per_counter.colored == [0; 6] {
        return Err(err("cumulative_upkeep `cost_per_counter` must be non-zero"));
    }
    Ok(Operation::CumulativeUpkeep { cost_per_counter })
}

// ============================================================================
// 6. counter_stack_followup / resolve_stack_counter_followup -> CounterStackFollowup
// ============================================================================

/// Lower `resolve_stack_counter_followup` and `counter_stack_followup` shapes
/// into [`Operation::CounterStackFollowup`].
///
/// Phase A accepts:
/// - `resolve_stack_counter_followup` with exact keys
///   `["op", "schema_version", "stack", "followups"]`, `schema_version == 1`,
///   `stack == "$target.0"`, `followups.len() in 1..=2`, and `targets.len() == 1`.
/// - `counter_stack_followup` with exact keys `["op", "target", "body"]` (or
///   `["op", "stack", "followups"]`), target `"$target.0"` / `0`, non-empty body,
///   and `targets.len() == 1`.
///
/// Schema versions `2 | 3 | 5 | 6 | 7 | 8` validate their exact producer
/// contract shapes and fail closed with the specific missing runtime primitive
/// until `stack_followup_v2.patch` and the version-specific executor hooks land.
pub fn lower_counter_stack_followup(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "counter_stack_followup")?;
    if targets.len() != 1 {
        return Err(err(
            "counter_stack_followup requires exactly one stack target",
        ));
    }

    let op = str_field(map, "op").unwrap_or("counter_stack_followup");
    let destination = parse_counter_destination(ctx, map)?;
    let (target, raw_body) = match op {
        "resolve_stack_counter_followup" => {
            let ver = map.get("schema_version").and_then(as_u16).ok_or_else(|| {
                err("resolve_stack_counter_followup requires integer `schema_version`")
            })?;
            match ver {
                1 => {
                    require_keys_with_optional(
                        map,
                        &["op", "schema_version", "stack", "followups"],
                        &["counter_destination"],
                    )?;
                    let target = parse_stack_target_slot(req_field(map, "stack")?)?;
                    let items = map
                        .get("followups")
                        .and_then(Value::as_array)
                        .ok_or_else(|| {
                            err("resolve_stack_counter_followup `followups` must be an array")
                        })?;
                    if items.is_empty() || items.len() > 2 {
                        return Err(err(
                            "resolve_stack_counter_followup requires 1 or 2 followups in Phase A",
                        ));
                    }
                    (target, items)
                }
                2 => return Err(validate_counter_followup_v2_and_fail(map)),
                3 => return Err(validate_counter_followup_v3_and_fail(map)),
                5 => return Err(validate_counter_followup_v5_and_fail(map)),
                6 => return Err(validate_counter_followup_v6_and_fail(map)),
                7 => return Err(validate_counter_followup_v7_and_fail(map)),
                8 => return Err(validate_counter_followup_v8_and_fail(map)),
                _ => {
                    return Err(err(format!(
                        "resolve_stack_counter_followup schema_version {ver} is not supported yet (Phase A supports only schema_version 1)"
                    )));
                }
            }
        }
        "counter_stack_followup" | "counter_spell" => {
            if map.contains_key("schema_version") {
                let ver = map.get("schema_version").and_then(as_u16).ok_or_else(|| {
                    err("counter_stack_followup requires integer `schema_version`")
                })?;
                if ver != 1 {
                    return Err(err(format!(
                        "counter_stack_followup schema_version {ver} is not supported"
                    )));
                }
                require_keys_with_optional(
                    map,
                    &["op", "schema_version", "stack", "followups"],
                    &["counter_destination"],
                )?;
                let target = parse_stack_target_slot(req_field(map, "stack")?)?;
                let items = map
                    .get("followups")
                    .and_then(Value::as_array)
                    .ok_or_else(|| err("counter_stack_followup `followups` must be an array"))?;
                if items.is_empty() || items.len() > 2 {
                    return Err(err("counter_stack_followup requires 1 or 2 followups"));
                }
                (target, items)
            } else if map.contains_key("body") {
                require_keys_with_optional(
                    map,
                    &["op", "target", "body"],
                    &["counter_destination"],
                )?;
                let target = parse_stack_target_slot(req_field(map, "target")?)?;
                let items = map
                    .get("body")
                    .and_then(Value::as_array)
                    .ok_or_else(|| err("counter_stack_followup `body` must be an array"))?;
                if items.is_empty() {
                    return Err(err("counter_stack_followup requires a non-empty `body`"));
                }
                (target, items)
            } else {
                require_keys_with_optional(
                    map,
                    &["op", "stack", "followups"],
                    &["counter_destination"],
                )?;
                let target = parse_stack_target_slot(req_field(map, "stack")?)?;
                let items = map
                    .get("followups")
                    .and_then(Value::as_array)
                    .ok_or_else(|| err("counter_stack_followup `followups` must be an array"))?;
                if items.is_empty() {
                    return Err(err(
                        "counter_stack_followup requires a non-empty `followups` array",
                    ));
                }
                (target, items)
            }
        }
        other => {
            return Err(err(format!(
                "counter_stack_followup received unexpected op `{other}`"
            )));
        }
    };

    let body = lower_child_ops(
        ctx,
        InstructionBranch::Then,
        raw_body,
        targets,
        derivatives,
        1,
    )?;
    Ok(Operation::CounterStackFollowup {
        target,
        body,
        destination,
    })
}

fn validate_counter_followup_v2_and_fail(
    map: &Map<String, Value>,
) -> super::context::LoweringError {
    if let Err(e) = require_exact_keys(
        map,
        &["op", "schema_version", "stack", "subject", "followups"],
    ) {
        return e;
    }
    if let Err(e) = req_field(map, "stack").and_then(parse_stack_target_slot) {
        return e;
    }
    let subject = match str_field(map, "subject") {
        Some(s @ ("legendary_creature_spell" | "jace_planeswalker_spell")) => s,
        other => {
            return err(format!(
                "resolve_stack_counter_followup schema_version 2 has unsupported subject {other:?}"
            ));
        }
    };
    let followups_ok = map
        .get("followups")
        .and_then(Value::as_array)
        .is_some_and(|items| items.len() == 1);
    if !followups_ok {
        return err(
            "resolve_stack_counter_followup schema_version 2 requires exactly one followup",
        );
    }
    err(format!(
        "resolve_stack_counter_followup schema_version 2 (subject `{subject}`) requires CounterTargetSnapshot characteristic capture and conditional gate in rules-runtime (see stack_followup_v2.patch)"
    ))
}

fn validate_counter_followup_v3_and_fail(
    map: &Map<String, Value>,
) -> super::context::LoweringError {
    if let Err(e) = require_exact_keys(map, &["op", "schema_version", "stack", "result"]) {
        return e;
    }
    if let Err(e) = req_field(map, "stack").and_then(parse_stack_target_slot) {
        return e;
    }
    let result = match str_field(map, "result") {
        Some(
            r @ (
                "controller_life"
                | "treasure"
                | "thopter"
                | "energy"
                | "ooze"
                | "draw"
                | "hand_cast"
                | "next_main_colorless"
                | "next_precombat_colors"
                | "proliferate_at_most_three"
                | "source_plus_one_counters"
            ),
        ) => r,
        other => {
            return err(format!(
                "resolve_stack_counter_followup schema_version 3 has unsupported result {other:?}"
            ));
        }
    };
    let missing_primitive = match result {
        "proliferate_at_most_three" => {
            "CounterTargetSnapshot mana-value condition gate (mv <= 3)"
        }
        "next_main_colorless" | "next_precombat_colors" => {
            "BoundAmountRef::CounterTargetManaValue and delayed dynamic mana trigger"
        }
        "hand_cast" => "BoundAmountRef::CounterTargetManaValue and bounded hand-cast followup",
        "ooze" => "BoundAmountRef::CounterTargetManaValue and dynamic P/T token creation",
        "controller_life" | "source_plus_one_counters" => {
            "BoundAmountRef::CounterTargetManaValue and CounterFollowupPolicy::AlwaysIfTargeted"
        }
        _ => "BoundAmountRef::CounterTargetManaValue",
    };
    err(format!(
        "resolve_stack_counter_followup schema_version 3 (result `{result}`) requires {missing_primitive} in rules-runtime (see stack_followup_v2.patch)"
    ))
}

fn validate_counter_followup_v5_and_fail(
    map: &Map<String, Value>,
) -> super::context::LoweringError {
    if let Err(e) = require_exact_keys(map, &["op", "schema_version", "stack"]) {
        return e;
    }
    if let Err(e) = req_field(map, "stack").and_then(parse_stack_target_slot) {
        return e;
    }
    err(
        "resolve_stack_counter_followup schema_version 5 requires CounterTargetSnapshot card-type capture and shared-type hand-cast followup in rules-runtime (see stack_followup_v2.patch)",
    )
}

fn validate_counter_followup_v6_and_fail(
    map: &Map<String, Value>,
) -> super::context::LoweringError {
    if let Err(e) = require_exact_keys(map, &["op", "schema_version", "stack"]) {
        return e;
    }
    if let Err(e) = req_field(map, "stack").and_then(parse_stack_target_slot) {
        return e;
    }
    err(
        "resolve_stack_counter_followup schema_version 6 requires library top/bottom counter-destination choice in rules-runtime (see stack_followup_v2.patch)",
    )
}

fn validate_counter_followup_v7_and_fail(
    map: &Map<String, Value>,
) -> super::context::LoweringError {
    if let Err(e) = require_exact_keys(map, &["op", "schema_version", "stack"]) {
        return e;
    }
    if let Err(e) = req_field(map, "stack").and_then(parse_stack_target_slot) {
        return e;
    }
    err(
        "resolve_stack_counter_followup schema_version 7 requires delayed TargetController optional up-to-2 draw trigger in rules-runtime (see stack_followup_v2.patch)",
    )
}

fn validate_counter_followup_v8_and_fail(
    map: &Map<String, Value>,
) -> super::context::LoweringError {
    if let Err(e) = require_exact_keys(map, &["op", "schema_version", "stack"]) {
        return e;
    }
    if let Err(e) = req_field(map, "stack").and_then(parse_stack_target_slot) {
        return e;
    }
    err(
        "resolve_stack_counter_followup schema_version 8 requires CounterTargetSnapshot paid_mana capture, BoundAmountRef::CounterTargetPaidMana, and Wizard-gated delayed mana trigger in rules-runtime (see stack_followup_v2.patch)",
    )
}

fn parse_counter_destination(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<_np_rules_native::game::artifacts::instruction::CounterTargetDestination> {
    use _np_rules_native::game::artifacts::instruction::CounterTargetDestination;
    let Some(raw_dest) = map.get("counter_destination") else {
        return Ok(CounterTargetDestination::Graveyard);
    };
    if ctx.schema_version < 6 {
        return Err(err("counter_destination requires schema version 6+"));
    }
    match raw_dest.as_str() {
        Some("graveyard") => Ok(CounterTargetDestination::Graveyard),
        Some("exile") => Ok(CounterTargetDestination::Exile),
        Some("owner_hand") => Ok(CounterTargetDestination::OwnerHand),
        Some("library_top") => Ok(CounterTargetDestination::OwnerLibraryTop),
        Some("library_bottom") => Ok(CounterTargetDestination::OwnerLibraryBottom),
        other => Err(err(format!(
            "unsupported counter_destination `{}`",
            other.unwrap_or("<non-string>")
        ))),
    }
}

fn parse_stack_target_slot(val: &Value) -> LoweringResult<u8> {
    match val {
        Value::String(s) if s == "$target.0" => Ok(0),
        Value::Number(n) => {
            if n.as_u64() == Some(0) {
                Ok(0)
            } else {
                Err(err("counter_stack_followup supports only target slot 0"))
            }
        }
        _ => Err(err(
            "counter_stack_followup target/stack binding must be \"$target.0\" or 0",
        )),
    }
}

// ============================================================================
// 7. choose_mana -> ChooseMana
// ============================================================================

/// Lower `choose_mana` (Phase A: `schema_version` `2` and `5`) into
/// [`Operation::ChooseMana`].
///
/// - `schema_version == 2`: exact keys
///   `["op", "schema_version", "player", "source", "selection", "amount"]`,
///   `player == "$controller"`, `source == "$source"`,
///   `selection ∈ {"one_color", "combination"}`, `amount ∈ 1..=10`,
///   `colors = [true; 5]`.
/// - `schema_version == 5`: same plus exact `colors` field which must be a
///   2-element set of distinct colors from `["W", "U", "B", "R", "G"]` (accepts
///   both WUBRG and alphabetical ordering), `selection == "one_color"`, and
///   `amount == 1`.
///
/// Schema versions `3 | 4 | 6 | 7` (dynamic amounts, `spend_restriction`,
/// `retain_until`) fail closed explicitly.
pub fn lower_choose_mana(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "choose_mana")?;
    let ver = map
        .get("schema_version")
        .and_then(as_u16)
        .ok_or_else(|| err("choose_mana requires integer `schema_version`"))?;

    match ver {
        2 => {
            require_exact_keys(
                map,
                &[
                    "op",
                    "schema_version",
                    "player",
                    "source",
                    "selection",
                    "amount",
                ],
            )?;
        }
        5 => {
            require_exact_keys(
                map,
                &[
                    "op",
                    "schema_version",
                    "player",
                    "source",
                    "selection",
                    "amount",
                    "colors",
                ],
            )?;
        }
        other => {
            return Err(err(format!(
                "choose_mana schema_version {other} is not supported (Phase A supports only 2 and 5)"
            )));
        }
    }

    if str_field(map, "player") != Some("$controller") {
        return Err(err("choose_mana requires `player == \"$controller\"`"));
    }
    if str_field(map, "source") != Some("$source") {
        return Err(err("choose_mana requires `source == \"$source\"`"));
    }

    let combination = match str_field(map, "selection") {
        Some("one_color") => false,
        Some("combination") => true,
        other => {
            return Err(err(format!(
                "choose_mana has unsupported selection {other:?}"
            )));
        }
    };

    let amount = map
        .get("amount")
        .and_then(Value::as_u64)
        .and_then(|n| u32::try_from(n).ok())
        .filter(|n| (1..=10).contains(n))
        .ok_or_else(|| err("choose_mana requires integer `amount` in 1..=10"))?;

    let colors = if ver == 2 {
        [true; 5]
    } else {
        if combination || amount != 1 {
            return Err(err(
                "choose_mana schema_version 5 requires `selection == \"one_color\"` and `amount == 1`",
            ));
        }
        parse_v5_color_pair(req_field(map, "colors")?)?
    };

    Ok(Operation::ChooseMana {
        amount,
        combination,
        colors,
    })
}

fn parse_v5_color_pair(val: &Value) -> LoweringResult<[bool; 5]> {
    let arr = val
        .as_array()
        .ok_or_else(|| err("choose_mana `colors` must be an array"))?;
    if arr.len() != 2 {
        return Err(err(
            "choose_mana schema_version 5 requires exactly 2 colors",
        ));
    }
    let mut indices = [0usize; 2];
    for (slot, item) in arr.iter().enumerate() {
        let code = item
            .as_str()
            .ok_or_else(|| err("choose_mana `colors` entries must be strings"))?;
        let idx = WUBRG_KEYS
            .iter()
            .position(|k| *k == code)
            .ok_or_else(|| err(format!("choose_mana has invalid color `{code}`")))?;
        indices[slot] = idx;
    }
    if indices[0] == indices[1] {
        return Err(err(
            "choose_mana schema_version 5 `colors` must contain 2 distinct colors",
        ));
    }
    let mut mask = [false; 5];
    mask[indices[0]] = true;
    mask[indices[1]] = true;
    Ok(mask)
}

// ============================================================================
// Shared local helpers (self-contained; zero edits to instructions.rs)
// ============================================================================

use super::context::require_exact_instruction_fields as require_exact_keys;

fn require_keys_with_optional(
    map: &Map<String, Value>,
    required: &[&str],
    optional: &[&str],
) -> LoweringResult<()> {
    let has_all_required = required.iter().all(|k| map.contains_key(*k));
    let all_allowed = map
        .keys()
        .all(|k| required.contains(&k.as_str()) || optional.contains(&k.as_str()));
    if has_all_required && all_allowed {
        Ok(())
    } else {
        Err(err(format!(
            "unexpected instruction fields: got {:?}, expected {:?}",
            map.keys().collect::<BTreeSet<_>>(),
            required
        )))
    }
}

fn require_null_if_present(map: &Map<String, Value>, key: &str, op: &str) -> LoweringResult<()> {
    if let Some(val) = map.get(key) {
        if !val.is_null() {
            return Err(err(format!("{op} `{key}` must be null")));
        }
    }
    Ok(())
}

fn require_source_ref_if_present(map: &Map<String, Value>, op: &str) -> LoweringResult<()> {
    if let Some(val) = map.get("source_ref") {
        match val.as_str() {
            Some("$source" | "$source.zone_object") => {}
            other => {
                return Err(err(format!("{op} has unsupported `source_ref` {other:?}")));
            }
        }
    }
    Ok(())
}

fn req_positive_u16(map: &Map<String, Value>, key: &str) -> LoweringResult<u16> {
    map.get(key)
        .and_then(as_u16)
        .filter(|n| *n > 0)
        .ok_or_else(|| err(format!("field `{key}` must be a positive u16")))
}

fn parse_mana_cost_map(map: &Map<String, Value>) -> LoweringResult<ManaCost> {
    if map.len() != 7 || !map.contains_key("GENERIC") {
        return Err(err(
            "mana cost requires exact keys W, U, B, R, G, C, GENERIC",
        ));
    }
    let generic = as_u16(&map["GENERIC"]).ok_or_else(|| err("mana cost GENERIC must be a u16"))?;
    let mut colored = [0u16; 6];
    for (idx, key) in COLOR_KEYS.iter().enumerate() {
        colored[idx] = map
            .get(*key)
            .and_then(as_u16)
            .ok_or_else(|| err(format!("mana cost `{key}` must be a u16")))?;
    }
    Ok(ManaCost { generic, colored })
}

fn lower_child_ops(
    ctx: &LoweringContext<'_>,
    branch: InstructionBranch,
    items: &[Value],
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    depth: usize,
) -> LoweringResult<Vec<Operation>> {
    if depth > MAX_CHILD_DEPTH {
        return Err(err(format!(
            "nested instruction body exceeds MAX_CHILD_DEPTH ({MAX_CHILD_DEPTH})"
        )));
    }
    if items.is_empty() {
        return Err(err(
            "nested instruction body must contain at least one instruction",
        ));
    }
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let child_ctx = ctx.with_instruction_child(branch, out.len());
        out.push(lower_instruction_with_derivatives(
            &child_ctx,
            item,
            targets,
            derivatives,
        )?);
    }
    Ok(out)
}

// ============================================================================
// Unit tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::instruction::CounterKind;
    use serde_json::json;

    fn make_ctx_data(
        event: &str,
        zone: &str,
        caps: Vec<&str>,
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
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Instant"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{1}{U}".to_string()),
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

    fn as_map(val: &Value) -> &Map<String, Value> {
        val.as_object().expect("test payload must be object")
    }

    #[test]
    fn offer_optional_payment_accepts_non_mana_costs_and_rejects_bad_shapes() {
        let payload = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "payment": { "kind": "pay_life", "amount": 2 },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![payload.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert!(matches!(
            lower_offer_optional_payment(&ctx, as_map(&payload), &[], &mut derivs).unwrap(),
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::PayLife { amount: 2 },
                mandatory: false,
                then_body,
                else_body,
            } if then_body.len() == 1 && else_body.is_empty()
        ));

        let counter_payload = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "payment": { "kind": "remove_source_counter", "counter": "+1/+1", "amount": 1 },
            "then_body": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        assert!(matches!(
            lower_offer_optional_payment(&ctx, as_map(&counter_payload), &[], &mut derivs).unwrap(),
            Operation::OfferOptionalPayment {
                cost: OptionalPaymentCost::RemoveSourceCounter {
                    counter: CounterKind::PlusOnePlusOne,
                    amount: 1,
                },
                ..
            }
        ));

        // Reject mana payment (belongs in lower_optional_mana_payment), zero life, unknown field, and v5.
        let mana_payload = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "payment": { "kind": "mana", "requirements": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 1 } },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        assert!(
            lower_offer_optional_payment(&ctx, as_map(&mana_payload), &[], &mut derivs).is_err()
        );

        let zero_life = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "payment": { "kind": "pay_life", "amount": 0 },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        assert!(lower_offer_optional_payment(&ctx, as_map(&zero_life), &[], &mut derivs).is_err());

        let extra_key = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "payment": { "kind": "sacrifice_source" },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
            "bogus": true,
        });
        assert!(lower_offer_optional_payment(&ctx, as_map(&extra_key), &[], &mut derivs).is_err());

        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_offer_optional_payment(&ctx_v5, as_map(&payload), &[], &mut derivs).is_err());
    }

    #[test]
    fn offer_optional_payment_accepts_null_requirements_and_integer_schema_version() {
        let payload = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "schema_version": 2,
            "payment": {
                "kind": "discard",
                "predicate": { "zones": ["hand"], "types_any": ["creature"] },
                "amount": 1,
                "requirements": null,
                "schema_version": 2,
            },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![payload.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        for ver in [2, 6, 8] {
            let mut case = payload.clone();
            case["schema_version"] = json!(ver);
            case["payment"]["schema_version"] = json!(ver);
            assert!(matches!(
                lower_offer_optional_payment(&ctx, as_map(&case), &[], &mut derivs).unwrap(),
                Operation::OfferOptionalPayment {
                    payer: RecipientRef::Controller,
                    cost: OptionalPaymentCost::Discard { amount: 1, .. },
                    mandatory: false,
                    then_body,
                    else_body,
                } if then_body.len() == 1 && else_body.is_empty()
            ));
        }

        // Reject non-null requirements on non-mana payment.
        let mut bad_reqs = payload.clone();
        bad_reqs["payment"]["requirements"] = json!({ "GENERIC": 1 });
        assert!(lower_offer_optional_payment(&ctx, as_map(&bad_reqs), &[], &mut derivs).is_err());

        // Reject non-integer / bool schema_version on outer instruction and payment.
        for bad_ver in [json!(true), json!("2"), json!(2.5), json!(-1), json!(null)] {
            let mut bad_outer = payload.clone();
            bad_outer["schema_version"] = bad_ver.clone();
            assert!(
                lower_offer_optional_payment(&ctx, as_map(&bad_outer), &[], &mut derivs).is_err()
            );

            let mut bad_inner = payload.clone();
            bad_inner["payment"]["schema_version"] = bad_ver;
            assert!(
                lower_offer_optional_payment(&ctx, as_map(&bad_inner), &[], &mut derivs).is_err()
            );
        }
    }

    #[test]
    fn offer_optional_payment_accepts_wave7_corpus_aliases_and_rejects_bad_variants() {
        let life_alias = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 2,
            "payment": { "kind": "life", "amount": 2, "predicate": null, "requirements": null, "schema_version": 2 },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![life_alias.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert!(matches!(
            lower_offer_optional_payment(&ctx, as_map(&life_alias), &[], &mut derivs).unwrap(),
            Operation::OfferOptionalPayment {
                cost: OptionalPaymentCost::PayLife { amount: 2 },
                ..
            }
        ));

        let src_sac = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 2,
            "payment": {
                "kind": "source_sacrifice",
                "amount": 1,
                "predicate": null,
                "requirements": null,
                "schema_version": 7,
                "source_ref": "$source.zone_object",
            },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        assert!(matches!(
            lower_offer_optional_payment(&ctx, as_map(&src_sac), &[], &mut derivs).unwrap(),
            Operation::OfferOptionalPayment {
                cost: OptionalPaymentCost::SacrificeSource,
                ..
            }
        ));

        let mut bad_src_sac = src_sac.clone();
        bad_src_sac["payment"]["amount"] = json!(2);
        assert!(
            lower_offer_optional_payment(&ctx, as_map(&bad_src_sac), &[], &mut derivs).is_err()
        );

        let mut bad_src_ref = src_sac.clone();
        bad_src_ref["payment"]["source_ref"] = json!("$target.0");
        assert!(
            lower_offer_optional_payment(&ctx, as_map(&bad_src_ref), &[], &mut derivs).is_err()
        );

        let counter_name_alias = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 2,
            "payment": {
                "kind": "remove_source_counter",
                "amount": 1,
                "counter_name": "charge",
                "predicate": null,
                "requirements": null,
                "schema_version": 4,
                "source_ref": "$source.zone_object",
            },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        assert!(matches!(
            lower_offer_optional_payment(&ctx, as_map(&counter_name_alias), &[], &mut derivs)
                .unwrap(),
            Operation::OfferOptionalPayment {
                cost: OptionalPaymentCost::RemoveSourceCounter { amount: 1, .. },
                ..
            }
        ));

        let mut both_counter_keys = counter_name_alias.clone();
        both_counter_keys["payment"]["counter"] = json!("charge");
        assert!(
            lower_offer_optional_payment(&ctx, as_map(&both_counter_keys), &[], &mut derivs)
                .is_err()
        );

        let exile_gy = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 2,
            "payment": {
                "kind": "exile",
                "amount": 1,
                "predicate": { "zones": ["graveyard"], "types_all": ["creature"] },
                "requirements": null,
                "schema_version": 3,
            },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        assert!(matches!(
            lower_offer_optional_payment(&ctx, as_map(&exile_gy), &[], &mut derivs).unwrap(),
            Operation::OfferOptionalPayment {
                cost: OptionalPaymentCost::ExileFromGraveyard { amount: 1, .. },
                ..
            }
        ));

        let mut exile_bf = exile_gy.clone();
        exile_bf["payment"]["predicate"]["zones"] = json!(["battlefield"]);
        assert!(lower_offer_optional_payment(&ctx, as_map(&exile_bf), &[], &mut derivs).is_err());

        let bounce_alias = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 2,
            "payment": {
                "kind": "return_owner_hand",
                "amount": 1,
                "predicate": { "zones": ["battlefield"], "types_all": ["creature"] },
                "requirements": null,
                "schema_version": 11,
            },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        assert!(matches!(
            lower_offer_optional_payment(&ctx, as_map(&bounce_alias), &[], &mut derivs).unwrap(),
            Operation::OfferOptionalPayment {
                cost: OptionalPaymentCost::ReturnToOwnerHand { amount: 1, .. },
                ..
            }
        ));
    }

    #[test]
    fn proliferate_accepts_bare_and_order_v1_and_rejects_phase_out() {
        let bare = json!({ "op": "proliferate" });
        let ordered = json!({ "op": "proliferate", "proliferate_order_version": 1 });
        let phase_out = json!({ "op": "proliferate", "proliferate_phase_out_version": 1 });
        let bad_ver = json!({ "op": "proliferate", "proliferate_order_version": 2 });

        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![bare.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_proliferate(&ctx, as_map(&bare), &[], &mut derivs).unwrap(),
            Operation::Proliferate
        );
        assert_eq!(
            lower_proliferate(&ctx, as_map(&ordered), &[], &mut derivs).unwrap(),
            Operation::Proliferate
        );
        assert!(lower_proliferate(&ctx, as_map(&phase_out), &[], &mut derivs).is_err());
        assert!(lower_proliferate(&ctx, as_map(&bad_ver), &[], &mut derivs).is_err());

        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_proliferate(&ctx_v5, as_map(&bare), &[], &mut derivs).is_err());
    }

    #[test]
    fn exploit_requires_battlefield_trigger_and_exact_shape() {
        let payload = json!({ "op": "exploit", "player": "$controller", "source": "$source" });
        let (rec, prog) = make_ctx_data(
            "permanent.enter.self",
            "battlefield",
            vec![],
            vec![payload.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_exploit(&ctx, as_map(&payload), &[], &mut derivs).unwrap(),
            Operation::Exploit
        );

        let bad_player = json!({ "op": "exploit", "player": "$target.0", "source": "$source" });
        assert!(lower_exploit(&ctx, as_map(&bad_player), &[], &mut derivs).is_err());
        assert!(
            lower_exploit(
                &ctx,
                as_map(&payload),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        let (rec_s, prog_s) = make_ctx_data("resolve", "stack", vec![], vec![payload.clone()]);
        let base_s = LoweringContext::new(&rec_s, &prog_s, 6);
        let ctx_s = base_s
            .for_ability(&prog_s.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_exploit(&ctx_s, as_map(&payload), &[], &mut derivs).is_err());
    }

    #[test]
    fn tempt_with_the_ring_accepts_exact_shape_and_rejects_extras() {
        let payload = json!({ "op": "tempt_with_the_ring", "player": "$controller" });
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![payload.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_tempt_with_the_ring(&ctx, as_map(&payload), &[], &mut derivs).unwrap(),
            Operation::TemptWithTheRing
        );

        let extra = json!({ "op": "tempt_with_the_ring", "player": "$controller", "count": 2 });
        let bad_player = json!({ "op": "tempt_with_the_ring", "player": "$opponent" });
        assert!(lower_tempt_with_the_ring(&ctx, as_map(&extra), &[], &mut derivs).is_err());
        assert!(lower_tempt_with_the_ring(&ctx, as_map(&bad_player), &[], &mut derivs).is_err());
    }

    #[test]
    fn cumulative_upkeep_checks_trigger_capability_and_nonzero_cost() {
        let payload = json!({
            "op": "cumulative_upkeep",
            "source": "$source",
            "player": "$controller",
            "cost_per_counter": { "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 1 },
        });
        let (rec, prog) = make_ctx_data(
            "step.begin",
            "battlefield",
            vec![CUMULATIVE_UPKEEP_CAP],
            vec![payload.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_cumulative_upkeep(&ctx, as_map(&payload), &[], &mut derivs).unwrap(),
            Operation::CumulativeUpkeep {
                cost_per_counter: ManaCost {
                    generic: 1,
                    colored: [0, 1, 0, 0, 0, 0],
                },
            }
        );

        // Zero mana cost rejected.
        let zero = json!({
            "op": "cumulative_upkeep",
            "source": "$source",
            "player": "$controller",
            "cost_per_counter": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 },
        });
        assert!(lower_cumulative_upkeep(&ctx, as_map(&zero), &[], &mut derivs).is_err());

        // Missing capability rejected.
        let (rec_nc, prog_nc) =
            make_ctx_data("step.begin", "battlefield", vec![], vec![payload.clone()]);
        let base_nc = LoweringContext::new(&rec_nc, &prog_nc, 6);
        let ctx_nc = base_nc
            .for_ability(&prog_nc.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_cumulative_upkeep(&ctx_nc, as_map(&payload), &[], &mut derivs).is_err());
    }

    #[test]
    fn counter_stack_followup_accepts_v1_and_body_and_rejects_v3() {
        let v1 = json!({
            "op": "resolve_stack_counter_followup",
            "schema_version": 1,
            "stack": "$target.0",
            "followups": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        let direct = json!({
            "op": "counter_stack_followup",
            "target": "$target.0",
            "body": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        let v3 = json!({
            "op": "resolve_stack_counter_followup",
            "schema_version": 3,
            "stack": "$target.0",
            "result": "next_main_colorless",
        });

        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![v1.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let targets = [TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        }];
        let mut derivs = Vec::new();

        assert!(matches!(
            lower_counter_stack_followup(&ctx, as_map(&v1), &targets, &mut derivs).unwrap(),
            Operation::CounterStackFollowup { target: 0, body, .. } if body.len() == 1
        ));
        assert!(matches!(
            lower_counter_stack_followup(&ctx, as_map(&direct), &targets, &mut derivs).unwrap(),
            Operation::CounterStackFollowup { target: 0, body, .. } if body.len() == 1
        ));
        assert!(lower_counter_stack_followup(&ctx, as_map(&v3), &targets, &mut derivs).is_err());
        assert!(lower_counter_stack_followup(&ctx, as_map(&v1), &[], &mut derivs).is_err());
    }

    #[test]
    fn counter_stack_followup_splits_schema_versions_and_validates_shapes() {
        let targets = [TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        }];
        let mut derivs = Vec::new();
        let make_ctx = |payload: &Value| {
            let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![payload.clone()]);
            (rec, prog)
        };

        let cases = [
            (
                json!({
                    "op": "resolve_stack_counter_followup",
                    "schema_version": 2,
                    "stack": "$target.0",
                    "subject": "legendary_creature_spell",
                    "followups": [{ "op": "tempt_with_the_ring", "player": "$controller" }],
                }),
                "CounterTargetSnapshot",
            ),
            (
                json!({
                    "op": "resolve_stack_counter_followup",
                    "schema_version": 3,
                    "stack": "$target.0",
                    "result": "proliferate_at_most_three",
                }),
                "mv <= 3",
            ),
            (
                json!({
                    "op": "resolve_stack_counter_followup",
                    "schema_version": 3,
                    "stack": "$target.0",
                    "result": "energy",
                }),
                "CounterTargetManaValue",
            ),
            (
                json!({
                    "op": "resolve_stack_counter_followup",
                    "schema_version": 5,
                    "stack": "$target.0",
                }),
                "shared-type hand-cast",
            ),
            (
                json!({
                    "op": "resolve_stack_counter_followup",
                    "schema_version": 6,
                    "stack": "$target.0",
                }),
                "library top/bottom",
            ),
            (
                json!({
                    "op": "resolve_stack_counter_followup",
                    "schema_version": 7,
                    "stack": "$target.0",
                }),
                "optional up-to-2 draw",
            ),
            (
                json!({
                    "op": "resolve_stack_counter_followup",
                    "schema_version": 8,
                    "stack": "$target.0",
                }),
                "paid_mana",
            ),
        ];

        for (payload, needle) in cases {
            let (rec, prog) = make_ctx(&payload);
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            let msg = lower_counter_stack_followup(&ctx, as_map(&payload), &targets, &mut derivs)
                .unwrap_err()
                .to_string();
            assert!(
                msg.contains(needle),
                "expected `{needle}` in diagnostic `{msg}`"
            );
        }

        let bad_result = json!({
            "op": "resolve_stack_counter_followup",
            "schema_version": 3,
            "stack": "$target.0",
            "result": "unknown_result",
        });
        let (rec, prog) = make_ctx(&bad_result);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let bad_msg =
            lower_counter_stack_followup(&ctx, as_map(&bad_result), &targets, &mut derivs)
                .unwrap_err()
                .to_string();
        assert!(bad_msg.contains("unsupported result"));
    }

    #[test]
    fn counter_stack_followup_maps_v6_counter_destination() {
        use _np_rules_native::game::artifacts::instruction::CounterTargetDestination;

        let cases = [
            ("graveyard", CounterTargetDestination::Graveyard),
            ("exile", CounterTargetDestination::Exile),
            ("owner_hand", CounterTargetDestination::OwnerHand),
            ("library_top", CounterTargetDestination::OwnerLibraryTop),
            (
                "library_bottom",
                CounterTargetDestination::OwnerLibraryBottom,
            ),
        ];
        let targets = [TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        }];
        let mut derivs = Vec::new();
        for (raw, expected) in cases {
            let payload = json!({
                "op": "resolve_stack_counter_followup",
                "schema_version": 1,
                "stack": "$target.0",
                "counter_destination": raw,
                "followups": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
            });
            let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![payload.clone()]);
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert!(matches!(
                lower_counter_stack_followup(&ctx, as_map(&payload), &targets, &mut derivs).unwrap(),
                Operation::CounterStackFollowup { target: 0, destination, .. } if destination == expected
            ));
        }

        let bad = json!({
            "op": "resolve_stack_counter_followup",
            "schema_version": 1,
            "stack": "$target.0",
            "counter_destination": "exile_with_suspend",
            "followups": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![bad.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_counter_stack_followup(&ctx, as_map(&bad), &targets, &mut derivs).is_err());

        let v5_exile = json!({
            "op": "resolve_stack_counter_followup",
            "schema_version": 1,
            "stack": "$target.0",
            "counter_destination": "exile",
            "followups": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        let (rec5, prog5) = make_ctx_data("resolve", "stack", vec![], vec![v5_exile.clone()]);
        let base5 = LoweringContext::new(&rec5, &prog5, 5);
        let ctx5 = base5
            .for_ability(&prog5.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_counter_stack_followup(&ctx5, as_map(&v5_exile), &targets, &mut derivs).is_err()
        );
    }

    #[test]
    fn choose_mana_accepts_v2_and_v5_and_rejects_invalid_shapes() {
        let v2_combo = json!({
            "op": "choose_mana",
            "schema_version": 2,
            "player": "$controller",
            "source": "$source",
            "selection": "combination",
            "amount": 2,
        });
        let v5_pair = json!({
            "op": "choose_mana",
            "schema_version": 5,
            "player": "$controller",
            "source": "$source",
            "selection": "one_color",
            "amount": 1,
            "colors": ["R", "G"],
        });
        let v5_alpha_pair = json!({
            "op": "choose_mana",
            "schema_version": 5,
            "player": "$controller",
            "source": "$source",
            "selection": "one_color",
            "amount": 1,
            "colors": ["G", "R"],
        });
        let v5_duplicate = json!({
            "op": "choose_mana",
            "schema_version": 5,
            "player": "$controller",
            "source": "$source",
            "selection": "one_color",
            "amount": 1,
            "colors": ["R", "R"],
        });
        let v6_restricted = json!({
            "op": "choose_mana",
            "schema_version": 6,
            "player": "$controller",
            "source": "$source",
            "selection": "combination",
            "amount": 2,
            "spend_restriction": "mana-restriction-v1|spell.subtypes_any=dragon",
        });

        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![v2_combo.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_choose_mana(&ctx, as_map(&v2_combo), &[], &mut derivs).unwrap(),
            Operation::ChooseMana {
                amount: 2,
                combination: true,
                colors: [true; 5],
            }
        );
        assert_eq!(
            lower_choose_mana(&ctx, as_map(&v5_pair), &[], &mut derivs).unwrap(),
            Operation::ChooseMana {
                amount: 1,
                combination: false,
                colors: [false, false, false, true, true],
            }
        );
        assert_eq!(
            lower_choose_mana(&ctx, as_map(&v5_alpha_pair), &[], &mut derivs).unwrap(),
            Operation::ChooseMana {
                amount: 1,
                combination: false,
                colors: [false, false, false, true, true],
            }
        );
        assert!(lower_choose_mana(&ctx, as_map(&v5_duplicate), &[], &mut derivs).is_err());
        assert!(lower_choose_mana(&ctx, as_map(&v6_restricted), &[], &mut derivs).is_err());

        let zero_amt = json!({
            "op": "choose_mana",
            "schema_version": 2,
            "player": "$controller",
            "source": "$source",
            "selection": "one_color",
            "amount": 0,
        });
        assert!(lower_choose_mana(&ctx, as_map(&zero_amt), &[], &mut derivs).is_err());
    }

    #[test]
    fn offer_optional_payment_threads_instruction_child_path_to_derivatives() {
        let token_op = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Soldier Token",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature \u{2014} Soldier",
                "colors": ["W"],
                "power": "1",
                "toughness": "1",
                "literal_token_name_version": 1,
            },
        });
        let payload = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "cost": { "kind": "pay_life", "amount": 2 },
            "then_body": [
                { "op": "draw", "player": "$controller", "count": 1, "private": true },
                token_op,
            ],
            "else_body": [token_op],
        });
        let (record, program) = make_ctx_data(
            "resolve",
            "stack",
            vec!["token.creation.fixed_definition"],
            vec![payload.clone()],
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        let op = lower_offer_optional_payment(&ctx, as_map(&payload), &[], &mut derivs).unwrap();
        assert!(matches!(op, Operation::OfferOptionalPayment { .. }));
        assert_eq!(derivs.len(), 2);
        let expected_then = ctx
            .with_instruction_child(InstructionBranch::Then, 1)
            .instruction_path();
        let expected_else = ctx
            .with_instruction_child(InstructionBranch::Else, 0)
            .instruction_path();
        assert_eq!(derivs[0].instruction_path, expected_then);
        assert_eq!(derivs[1].instruction_path, expected_else);

        // Adjacent rejects: empty then_body and schema version < 6.
        let mut empty_then = payload.clone();
        empty_then["then_body"] = json!([]);
        assert!(lower_offer_optional_payment(&ctx, as_map(&empty_then), &[], &mut derivs).is_err());
        let base_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v5 = base_v5
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_offer_optional_payment(&ctx_v5, as_map(&payload), &[], &mut derivs).is_err());
    }

    #[test]
    fn offer_optional_payment_lowers_non_mana_source_maintenance_and_rejects_energy() {
        let life_source = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object",
            "payment": {
                "kind": "life",
                "amount": 2,
                "predicate": null,
                "requirements": null,
                "schema_version": 2,
            },
        });
        let (rec, prog) = make_ctx_data(
            "step.begin",
            "battlefield",
            vec![],
            vec![life_source.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert!(matches!(
            lower_offer_optional_payment(&ctx, as_map(&life_source), &[], &mut derivs).unwrap(),
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::PayLife { amount: 2 },
                mandatory: false,
                then_body,
                else_body,
            } if then_body.is_empty() && else_body == vec![Operation::SacrificeSource]
        ));

        let exile_source = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object",
            "payment": {
                "kind": "exile",
                "amount": 1,
                "predicate": { "owner": "$controller", "zones": ["graveyard"] },
                "requirements": null,
                "schema_version": 3,
            },
        });
        assert!(matches!(
            lower_offer_optional_payment(&ctx, as_map(&exile_source), &[], &mut derivs).unwrap(),
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::ExileFromGraveyard { amount: 1, .. },
                mandatory: false,
                then_body,
                else_body,
            } if then_body.is_empty() && else_body == vec![Operation::SacrificeSource]
        ));

        let energy_source = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object",
            "payment": {
                "kind": "energy",
                "amount": 2,
                "predicate": null,
                "requirements": null,
                "schema_version": 2,
            },
        });
        assert!(matches!(
            lower_offer_optional_payment(&ctx, as_map(&energy_source), &[], &mut derivs).unwrap(),
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::PayEnergy { amount: 2 },
                mandatory: false,
                then_body,
                else_body,
            } if then_body.is_empty() && else_body == vec![Operation::SacrificeSource]
        ));

        let mut bad_source = life_source.clone();
        bad_source["source"] = json!("$target.0");
        assert!(lower_offer_optional_payment(&ctx, as_map(&bad_source), &[], &mut derivs).is_err());

        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_offer_optional_payment(&ctx_v5, as_map(&life_source), &[], &mut derivs).is_err()
        );
    }

    #[test]
    fn offer_optional_payment_fails_closed_on_reflexive_program_and_energy() {
        let non_mana_reflexive = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 4,
            "payment": {
                "amount": 1,
                "kind": "sacrifice",
                "predicate": { "types_any": ["creature"], "zones": ["battlefield"] },
                "requirements": null,
                "schema_version": 2,
            },
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 1,
                "mechanic_ids": ["cr-121-drawing-a-card"],
                "target_schema": { "categories": ["player"], "count": 1, "zones": ["player"] },
                "effects": [{ "op": "draw", "player": "$target.0", "count": 1, "private": true }],
            },
        });
        let (rec, prog) =
            make_ctx_data("resolve", "stack", vec![], vec![non_mana_reflexive.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        let rp_lowered =
            lower_offer_optional_payment(&ctx, as_map(&non_mana_reflexive), &[], &mut derivs)
                .expect("targeted non-mana reflexive_program should lower on v6+");
        assert!(matches!(
            rp_lowered,
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::Sacrifice { amount: 1, .. },
                mandatory: false,
                ref then_body,
                ref else_body,
            } if else_body.is_empty()
                && matches!(
                    then_body.as_slice(),
                    [Operation::ReflexiveTrigger {
                        controller: RecipientRef::Controller,
                        target_schema_present: true,
                        targets,
                        target_groups,
                        ..
                    }] if targets.len() == 1 && target_groups.is_empty()
                )
        ));

        let untargeted_reflexive = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "schema_version": 4,
            "payment": {
                "amount": 1,
                "kind": "sacrifice",
                "predicate": { "types_any": ["creature"], "zones": ["battlefield"] },
                "requirements": null,
                "schema_version": 2,
            },
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 1,
                "mechanic_ids": ["cr-121-drawing-a-card"],
                "target_schema": null,
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
            },
        });
        let lowered =
            lower_offer_optional_payment(&ctx, as_map(&untargeted_reflexive), &[], &mut derivs)
                .expect("untargeted non-mana reflexive_program should lower on v6+");
        assert!(matches!(
            lowered,
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::Sacrifice { amount: 1, .. },
                mandatory: false,
                ref then_body,
                ref else_body,
            } if else_body.is_empty()
                && matches!(
                    then_body.as_slice(),
                    [Operation::ReflexiveTrigger {
                        controller: RecipientRef::Controller,
                        target_schema_present: false,
                        targets,
                        target_groups,
                        body,
                        paid_x_binding: false,
                        mechanic_ids,
                    }] if targets.is_empty() && target_groups.is_empty() && body == &vec![Operation::Draw { amount: 1 }]
                        && mechanic_ids == &vec!["cr-121-drawing-a-card".to_string()]
                )
        ));

        let mana_reflexive = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 4,
            "cost": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0, "GENERIC": 1 },
            "payment": {
                "amount": 1,
                "kind": "mana",
                "predicate": null,
                "requirements": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0, "GENERIC": 1 },
                "schema_version": 2,
            },
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 1,
                "mechanic_ids": ["cr-115-targets"],
                "target_schema": { "categories": ["permanent"], "count": 1, "zones": ["battlefield"] },
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
            },
        });
        let mana_rp_err =
            lower_offer_optional_payment(&ctx, as_map(&mana_reflexive), &[], &mut derivs)
                .unwrap_err();
        assert!(mana_rp_err.message.contains("Operation::ReflexiveTrigger"));

        let energy_opt = json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "schema_version": 2,
            "payment": {
                "kind": "energy",
                "amount": 2,
                "predicate": null,
                "requirements": null,
                "schema_version": 2,
            },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        assert!(matches!(
            lower_offer_optional_payment(&ctx, as_map(&energy_opt), &[], &mut derivs).unwrap(),
            Operation::OfferOptionalPayment {
                cost: OptionalPaymentCost::PayEnergy { amount: 2 },
                mandatory: false,
                ..
            }
        ));

        let energy_cost_alias = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "cost": { "kind": "energy", "amount": 2 },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        assert!(matches!(
            lower_offer_optional_payment(&ctx, as_map(&energy_cost_alias), &[], &mut derivs)
                .unwrap(),
            Operation::OfferOptionalPayment {
                cost: OptionalPaymentCost::PayEnergy { amount: 2 },
                mandatory: false,
                ..
            }
        ));

        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_offer_optional_payment(&ctx_v5, as_map(&non_mana_reflexive), &[], &mut derivs)
                .is_err()
        );
    }

    #[test]
    fn offer_optional_payment_sets_mandatory_only_for_verified_capabilities() {
        let payload = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "payment": {
                "kind": "sacrifice",
                "amount": 1,
                "predicate": { "types_any": ["creature"], "zones": ["battlefield"] },
            },
            "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }],
        });
        let mut derivs = Vec::new();
        for cap in [
            "zone.reanimate.after_mandatory_creature_sacrifice",
            "cost.sacrifice.mandatory_fixed_artifact_resolution",
            "cost.sacrifice.mandatory_non_demon_resolution",
        ] {
            let (rec, prog) = make_ctx_data("resolve", "stack", vec![cap], vec![payload.clone()]);
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert!(matches!(
                lower_offer_optional_payment(&ctx, as_map(&payload), &[], &mut derivs).unwrap(),
                Operation::OfferOptionalPayment {
                    mandatory: true,
                    ..
                }
            ));
        }

        // Non-mandatory / source fallback capability stays `mandatory: false`.
        let (rec_fb, prog_fb) = make_ctx_data(
            "step.begin",
            "battlefield",
            vec!["trigger.source.mandatory_creature_sacrifice_fallback"],
            vec![payload.clone()],
        );
        let base_fb = LoweringContext::new(&rec_fb, &prog_fb, 6);
        let ctx_fb = base_fb
            .for_ability(&prog_fb.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(matches!(
            lower_offer_optional_payment(&ctx_fb, as_map(&payload), &[], &mut derivs).unwrap(),
            Operation::OfferOptionalPayment {
                mandatory: false,
                ..
            }
        ));
    }

    #[test]
    fn offer_optional_payment_mirror_keys_accept_identical_or_null_and_reject_conflicts() {
        let pay_life_2 = json!({ "kind": "pay_life", "amount": 2 });
        let pay_life_3 = json!({ "kind": "pay_life", "amount": 3 });
        let draw_effect = json!([{ "op": "draw", "player": "$controller", "count": 1, "private": true }]);

        // Exact identical mirror accepted.
        let identical = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "payment": pay_life_2,
            "cost": pay_life_2,
            "effects": draw_effect,
        });
        // Non-null payment + null cost accepted.
        let null_cost = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "payment": pay_life_2,
            "cost": null,
            "effects": draw_effect,
        });
        // Null payment + non-null cost accepted.
        let null_payment = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "payment": null,
            "cost": pay_life_2,
            "effects": draw_effect,
        });
        // Conflicting non-null payment vs cost rejected (fail closed).
        let conflict = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "payment": pay_life_2,
            "cost": pay_life_3,
            "effects": draw_effect,
        });
        // Both null rejected.
        let both_null = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "payment": null,
            "cost": null,
            "effects": draw_effect,
        });

        let mut derivs = Vec::new();
        for case in [identical, null_cost, null_payment] {
            let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![case.clone()]);
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert!(matches!(
                lower_offer_optional_payment(&ctx, as_map(&case), &[], &mut derivs).unwrap(),
                Operation::OfferOptionalPayment {
                    cost: OptionalPaymentCost::PayLife { amount: 2 },
                    ..
                }
            ));
        }

        for bad in [conflict, both_null] {
            let (rec, prog) = make_ctx_data("resolve", "stack", vec![], vec![bad.clone()]);
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base
                .for_ability(&prog.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert!(lower_offer_optional_payment(&ctx, as_map(&bad), &[], &mut derivs).is_err());
        }
    }
}
