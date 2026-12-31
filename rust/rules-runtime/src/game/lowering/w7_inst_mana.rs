//! Wave 7M (`w7_inst_mana`) + Wave 8K mana & optional-payment lowering handlers.
//!
//! Covers:
//! 1. The 48-item `w7_inst_mana.json` packet (`dist=436`), including the closed
//!    v3 unconditional source-sacrifice lowering (`Operation::SacrificeSource`).
//! 2. Wave 8K schema-v6-gated integration bridges for:
//!    - `lowering/w8_mana_tap_free.rs` (72 `blocked_native` tap-free mana cards):
//!      * `TapFreeManaSpec::Sacrifice` with `FixedBundle` (54 cards) or 5-color
//!        WUBRG `OneFrom` (1 card, *Wild Cantor*) lowers losslessly into a
//!        validated `ActivationSpec`.
//!      * `TapFreeManaSpec::Sacrifice` with `MultipleOfOneColor` (1 card,
//!        *Verdant Eidolon*) fails closed: `artifacts/activation.rs::ManaOutput`
//!        has no `MultipleOfOneColor` variant.
//!      * `TapFreeManaSpec::Filter` (12 cards) and `TapFreeManaSpec::LifePaid`
//!        (2 cards) fail closed: `artifacts/cost.rs::validate_priced_mana_input`
//!        requires `tap_source` or `sacrifice_source`.
//!      * `TapFreeManaSpec::LimitEotSacrifice` (2 cards) fails closed: no
//!        turn-threshold delayed-sacrifice rider exists on `ActivationSpec` /
//!        `ActivationRequirements`.
//!    - `lowering/w8_mana_conditions.rs` (95 `blocked_native` mana activations):
//!      * Provides strict, lossless v6 field converters for types that already
//!        exist in `artifacts/` (`ManaCost`, `SourceCounterCost`,
//!        `ActivationUseLimit::{OncePerTurn, ExhaustOnce}`,
//!        `ActivationPriceOption`).
//!      * `try_lower_w8_mana_condition` fails closed with exact missing-variant
//!        diagnostics because `ActivationSpec::validate()`
//!        (`artifacts/activation.rs:514-525`) rejects non-empty requirements and
//!        supplemental costs on `ActivationResult::Mana`, `ManaSpendRestriction`
//!        (`artifacts/activation.rs:97-101`) lacks the 4 W8F variants,
//!        `CounterKind` lacks `-0/-1`, and no `sacrifice_if_no_counters` rider
//!        exists.
//!
//! Zero shortcuts, zero `todo!`/`unimplemented!`, zero card-name dispatch.
//!
//! // W7_HOOKLIST:
//! // 1. In `lowering/mod.rs`:
//! //      mod w7_inst_mana; (already registered)
//! //      pub mod w8_mana_conditions; (already registered)
//! //      pub mod w8_mana_tap_free; (already registered)
//! // 2. In `lowering/instructions.rs:6297`, `lower_optional_mana_payment` already
//! //    calls `super::w7_inst_mana::try_lower_unconditional_source_sacrifice(ctx, map, targets)`
//! //    and delegates `source` optional-mana shapes to `w8_inst_sacrifice_opt`.
//! //    Note: `Operation::OfferOptionalManaPayment::validate()` (`artifacts/instruction.rs:1371`)
//! //    and `Operation::OfferOptionalPayment::validate()` (`artifacts/instruction.rs:1462`)
//! //    already allow empty `then_body` when `else_body` is non-empty.
//! // 3. In `lowering/activations.rs`:
//! //      - At the `flags.mana_ability` gate (~line 5082), call
//! //        `super::w7_inst_mana::lower_tap_free_mana_activation(ctx.schema_version, raw, &ability.effects)`
//! //        when `!flags.tap_source && !flags.sorcery_speed && ability.target_schema.is_none()`.
//! //      - At the checked-conditions gate (~line 4849), call
//! //        `super::w7_inst_mana::try_lower_w8_mana_condition(ctx.schema_version, raw)`
//! //        for battlefield mana abilities to validate and surface exact fail-closed
//! //        diagnostics (ready to emit `ActivationSpec` once `ActivationSpec::validate()`
//! //        admits requirements/supplemental costs on `ActivationResult::Mana`).
//! // 4. Already closed in existing modules (no new hook needed):
//! //      - `Chandra, Bold Pyromancer` (dist=7, solo=5): `mana_op::lower_mana` ignores `_targets`.
//! //      - `Black Market` (dist=5, solo=3): `mana_op::lower_mana` lowers `first_main_source_counter_mana_amount`.
//! //      - `Shizuko, Caller of Autumn` (dist=3, solo=3): `mana_op::lower_mana` lowers `$context.player`.
//! //      - `Caged Sun` (dist=2, solo=2): `mana_rider::lower_mana_rider` lowers `scope: "controller"` v3.

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::activation_requirements::{
    ActivationPriceOption, ActivationUseLimit, PriceOptionId, SourceCounterCost,
};
use crate::game::artifacts::instruction::Operation;
use crate::game::artifacts::{
    ActivationAccess, ActivationCost, ActivationRequirements, ActivationResult, ActivationSpec,
    ActivationTiming, ManaCost, ManaOutput, TokenDefinition,
};

use super::context::{LoweringContext, LoweringError, LoweringResult, exact_str, exact_u32};
use super::quantities::lower_counter_kind;
use super::w8_mana_conditions::{
    W8ManaActivationLimit, W8ManaConditionSpec, W8ManaCostOption, W8ManaPrice,
    W8ManaSourceCounterRemovalCost, W8ManaSpendRestrictionSpec, is_w8_mana_condition_candidate,
    lower_w8_mana_condition,
};
use super::w8_mana_tap_free::{
    MIN_W8_SCHEMA_VERSION, TapFreeManaOutput, TapFreeManaSpec, parse_tap_free_mana_ability,
};

const UNCONDITIONAL_SACRIFICE_KEYS: &[&str] = &[
    "op",
    "payment",
    "player",
    "schema_version",
    "source",
];

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

/// Strictly lower the unconditional source-sacrifice form emitted under
/// `op: "offer_optional_mana_payment"` with `payment: null` and
/// `source: "$source.zone_object"` (81 corpus cards, e.g. `Underworld Breach`,
/// `Impetuous Devils`, `Labyrinth Guardian`, `Tar Pit Warrior`, `Seasinger`).
///
/// Returns:
/// - `None` when the instruction is not a `payment: null` + `source` envelope
///   (so the caller falls through to ordinary optional-payment lowering).
/// - `Some(Ok(Operation::SacrificeSource))` when all fields match the closed
///   v3 controller source-sacrifice contract exactly.
/// - `Some(Err(...))` when the envelope is malformed or carries unsupported fields.
pub(super) fn try_lower_unconditional_source_sacrifice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> Option<LoweringResult<Operation>> {
    if map.get("op").and_then(Value::as_str) != Some("offer_optional_mana_payment") {
        return None;
    }
    if !map.contains_key("source") {
        return None;
    }
    if !matches!(map.get("payment"), Some(Value::Null)) {
        return None;
    }
    // Leave v7/v8/v9/v10/v11/v63 alternative/cumulative/counter/energy upkeep
    // envelopes to dedicated fail-closed diagnostics.
    if map.len() != UNCONDITIONAL_SACRIFICE_KEYS.len()
        || !UNCONDITIONAL_SACRIFICE_KEYS
            .iter()
            .all(|k| map.contains_key(*k))
    {
        return Some(Err(err(
            "offer_optional_mana_payment unconditional source sacrifice requires exact keys \
             `op`, `payment`, `player`, `schema_version`, `source`",
        )));
    }
    Some(lower_unconditional_source_sacrifice(ctx, map, targets))
}

/// Strict entrypoint for the closed unconditional source-sacrifice shape.
pub(super) fn lower_unconditional_source_sacrifice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "offer_optional_mana_payment unconditional source sacrifice requires schema version 6+",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "offer_optional_mana_payment unconditional source sacrifice does not accept targets",
        ));
    }
    if map.len() != UNCONDITIONAL_SACRIFICE_KEYS.len()
        || !UNCONDITIONAL_SACRIFICE_KEYS
            .iter()
            .all(|k| map.contains_key(*k))
    {
        return Err(err(
            "offer_optional_mana_payment unconditional source sacrifice requires exact keys \
             `op`, `payment`, `player`, `schema_version`, `source`",
        ));
    }
    if exact_str(&map["op"], "offer_optional_mana_payment.op")? != "offer_optional_mana_payment" {
        return Err(err(
            "expected op `offer_optional_mana_payment` for unconditional source sacrifice",
        ));
    }
    if !map["payment"].is_null() {
        return Err(err(
            "offer_optional_mana_payment unconditional source sacrifice requires `payment: null`",
        ));
    }
    let sv = exact_u32(&map["schema_version"], "offer_optional_mana_payment.schema_version")?;
    if sv != 3 {
        return Err(err(format!(
            "offer_optional_mana_payment unconditional source sacrifice requires schema_version 3, got {sv}"
        )));
    }
    let player = exact_str(&map["player"], "offer_optional_mana_payment.player")?;
    if player != "$controller" {
        return Err(err(format!(
            "offer_optional_mana_payment unconditional source sacrifice requires player `$controller`, got `{player}`"
        )));
    }
    let source = exact_str(&map["source"], "offer_optional_mana_payment.source")?;
    if source != "$source.zone_object" {
        return Err(err(format!(
            "offer_optional_mana_payment unconditional source sacrifice requires source `$source.zone_object`, got `{source}`"
        )));
    }

    let op = Operation::SacrificeSource;
    op.validate()
        .map_err(|e| err(format!("invalid unconditional source sacrifice operation: {e}")))?;
    Ok(op)
}

/// Produce precise fail-closed diagnostics for the blocked `offer_optional_mana_payment`
/// sub-shapes in Wave 7M (`w7_inst_mana.json`).
///
/// Never emits fake no-ops or inverted branches.
pub(super) fn diagnose_blocked_optional_mana_payment(map: &Map<String, Value>) -> LoweringError {
    if map.contains_key("reflexive_program") {
        return err(
            "offer_optional_mana_payment `reflexive_program` requires native reflexive trigger \
             program support on Operation::OfferOptionalManaPayment",
        );
    }
    if map.contains_key("action") {
        return err(
            "offer_optional_mana_payment `action` requires a dedicated native Operation variant \
             (e.g. `etb_discard_draw_nonland_tokens`)",
        );
    }
    if map.contains_key("energy_result") || map.contains_key("target_value_energy") {
        return err(
            "offer_optional_mana_payment energy payment/result fields require native energy cost \
             support on Operation::OfferOptionalPayment",
        );
    }
    if map.contains_key("beneficiary") {
        return err(
            "offer_optional_mana_payment `beneficiary` with `$context.player` requires \
             RecipientRef::ContextPlayer admission in artifacts::instruction::is_player_recipient",
        );
    }
    if map.get("player").and_then(Value::as_str) == Some("$context.player") {
        return err(
            "offer_optional_mana_payment player `$context.player` requires \
             RecipientRef::ContextPlayer admission in artifacts::instruction::is_player_recipient",
        );
    }
    if map.contains_key("source") {
        if let Some(payment) = map.get("payment").and_then(Value::as_object) {
            return match payment.get("kind").and_then(Value::as_str) {
                Some("mana") => err(
                    "offer_optional_mana_payment (sacrifice source unless mana paid) requires \
                     Operation::OfferOptionalManaPayment::validate() (artifacts/instruction.rs:1357) \
                     to allow empty `then_body` with non-empty `else_body`",
                ),
                Some(kind) => err(format!(
                    "offer_optional_mana_payment (sacrifice source unless `{kind}` paid) requires \
                     Operation::OfferOptionalPayment::validate() (artifacts/instruction.rs:1448) \
                     to allow empty `then_body` with non-empty `else_body`"
                )),
                None => err(
                    "offer_optional_mana_payment with `source` requires string `payment.kind`",
                ),
            };
        }
    }
    if let Some(payment) = map.get("payment").and_then(Value::as_object) {
        if payment.get("kind").and_then(Value::as_str) == Some("hybrid_mana") {
            return err(
                "offer_optional_mana_payment `hybrid_mana` requires hybrid ManaCost representation \
                 on Operation::OfferOptionalManaPayment",
            );
        }
    }
    err("offer_optional_mana_payment shape is not expressible on existing Operation variants")
}

/// Unified `OPCODE_TABLE`-compatible adapter for Wave 7M testing and optional direct dispatch.
#[allow(dead_code)]
pub(super) fn lower_offer_optional_mana_payment_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if let Some(result) = try_lower_unconditional_source_sacrifice(ctx, map, targets) {
        return result;
    }
    Err(diagnose_blocked_optional_mana_payment(map))
}

// ---------------------------------------------------------------------------
// Wave 8K: `w8_mana_tap_free` schema-v6 integration bridge
// ---------------------------------------------------------------------------

/// Losslessly convert a validated `TapFreeManaOutput` into `artifacts::ManaOutput`.
///
/// Fails closed for `MultipleOfOneColor` (no matching variant on `ManaOutput`
/// in `artifacts/activation.rs`) and for any `OneFrom` domain rejected by
/// `ManaOutput::validate()` (e.g. fewer than 2 colors in `FixedColors`).
#[allow(dead_code)]
pub(super) fn lower_tap_free_mana_output(output: &TapFreeManaOutput) -> LoweringResult<ManaOutput> {
    output.validate()?;
    let converted = output.to_mana_output().ok_or_else(|| {
        err(
            "tap-free mana output `multiple_of_one_color` requires adding \
             `ManaOutput::MultipleOfOneColor { amount, domain }` in artifacts/activation.rs",
        )
    })?;
    converted.validate().map_err(err)?;
    Ok(converted)
}

/// Strictly lower a schema-v6 tap-free activated mana source parsed by
/// `w8_mana_tap_free::parse_tap_free_mana_ability`.
///
/// Losslessly admitted path (verified against `ActivationSpec::validate(None)`
/// and `artifacts/cost.rs::validate_priced_mana_input`):
/// - `TapFreeManaSpec::Sacrifice` with `FixedBundle` (54 cards) or five-color
///   WUBRG `OneFrom` (1 card, *Wild Cantor*).
///   Runtime note: `events/mana_production.rs::prepare_mana_production`
///   additionally enforces `ObjectKind::Card`, non-Land Artifact/Creature types,
///   and empty requirements for `is_v6_non_token_sacrifice`.
///
/// Fail-closed paths (no runtime admission/variant exists yet):
/// - `TapFreeManaSpec::Sacrifice` with `MultipleOfOneColor` (*Verdant Eidolon*)
///   or non-five-color `OneFrom`.
/// - `TapFreeManaSpec::Filter` (12 cards): rejected by
///   `artifacts/cost.rs::validate_priced_mana_input` (`!tap_source && !sacrifice_source`).
/// - `TapFreeManaSpec::LifePaid` (2 cards): rejected by
///   `artifacts/cost.rs::validate_priced_mana_input` (`!tap_source && !sacrifice_source`).
/// - `TapFreeManaSpec::LimitEotSacrifice` (2 cards): no turn-threshold delayed
///   sacrifice rider exists on `ActivationSpec` or `ActivationRequirements`.
#[allow(dead_code)]
pub(super) fn lower_tap_free_mana_activation(
    schema_version: u16,
    pinned: &Map<String, Value>,
    effect_nodes: &[Value],
) -> LoweringResult<ActivationSpec> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(err(format!(
            "tap-free mana activation lowering requires schema_version >= {MIN_W8_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let parsed = parse_tap_free_mana_ability(schema_version, pinned, effect_nodes)?;
    match parsed {
        TapFreeManaSpec::Sacrifice(spec) => {
            let output = lower_tap_free_mana_output(&spec.output)?;
            let activation = ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: spec.mana_cost,
                    tap_source: false,
                    sacrifice_source: true,
                    exile_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                },
                result: ActivationResult::Mana(output),
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            };
            activation.validate(None).map_err(|reason| {
                err(format!(
                    "tap-free sacrifice mana activation rejected by ActivationSpec::validate: {reason}"
                ))
            })?;
            Ok(activation)
        }
        TapFreeManaSpec::Filter(spec) => {
            let _output = lower_tap_free_mana_output(&spec.output)?;
            Err(err(
                "tap-free mana filter requires admitting `!tap_source && !sacrifice_source` \
                 nonzero mana inputs in artifacts/cost.rs::validate_priced_mana_input",
            ))
        }
        TapFreeManaSpec::LifePaid(spec) => {
            let _output = lower_tap_free_mana_output(&spec.output)?;
            Err(err(
                "tap-free life-paid mana requires admitting `!tap_source && !sacrifice_source` \
                 life-payment inputs in artifacts/cost.rs::validate_priced_mana_input",
            ))
        }
        TapFreeManaSpec::LimitEotSacrifice(spec) => Err(err(format!(
            "tap-free mana `mana_activation_limit_eot_sacrifice` (threshold={}) requires \
             a turn-threshold delayed sacrifice rider on ActivationSpec / ActivationRequirements",
            spec.eot_sacrifice_threshold
        ))),
    }
}

// ---------------------------------------------------------------------------
// Wave 8K: `w8_mana_conditions` schema-v6 lossless field converters & bridge
// ---------------------------------------------------------------------------

/// Checked conversion from `W8ManaPrice` (`u32` buckets) to `artifacts::ManaCost` (`u16` buckets).
#[allow(dead_code)]
pub(super) fn lower_w8_mana_price(price: W8ManaPrice) -> LoweringResult<ManaCost> {
    let to_u16 = |val: u32, field: &str| {
        u16::try_from(val)
            .map_err(|_| err(format!("mana condition price field `{field}` overflows u16: {val}")))
    };
    Ok(ManaCost {
        generic: to_u16(price.generic, "GENERIC")?,
        colored: [
            to_u16(price.w, "W")?,
            to_u16(price.u, "U")?,
            to_u16(price.b, "B")?,
            to_u16(price.r, "R")?,
            to_u16(price.g, "G")?,
            to_u16(price.c, "C")?,
        ],
    })
}

/// Losslessly convert `W8ManaSourceCounterRemovalCost` into `SourceCounterCost`.
#[allow(dead_code)]
pub(super) fn lower_w8_source_counter_cost(
    schema_version: u16,
    cost: &W8ManaSourceCounterRemovalCost,
) -> LoweringResult<SourceCounterCost> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(err(format!(
            "source counter cost lowering requires schema_version >= {MIN_W8_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    if cost.amount == 0 {
        return Err(err("source_counter_removal_cost.amount must be >= 1"));
    }
    let counter = lower_counter_kind(&cost.counter_name, schema_version)?;
    Ok(SourceCounterCost {
        counter,
        amount: cost.amount,
    })
}

/// Losslessly convert `W8ManaActivationLimit` into `ActivationUseLimit`.
#[allow(dead_code)]
pub(super) const fn lower_w8_mana_activation_limit(
    limit: W8ManaActivationLimit,
) -> ActivationUseLimit {
    match limit {
        W8ManaActivationLimit::OncePerTurn => ActivationUseLimit::OncePerTurn,
        W8ManaActivationLimit::ExhaustOnce => ActivationUseLimit::ExhaustOnce,
    }
}

/// Losslessly convert `W8ManaCostOption` entries into ordinal-indexed `ActivationPriceOption`s.
#[allow(dead_code)]
pub(super) fn lower_w8_mana_price_options(
    options: &[W8ManaCostOption],
) -> LoweringResult<Vec<ActivationPriceOption>> {
    let mut out = Vec::with_capacity(options.len());
    for (idx, opt) in options.iter().enumerate() {
        let ordinal = u16::try_from(idx).map_err(|_| {
            err(format!(
                "mana_cost_options ordinal {idx} overflows PriceOptionId(u16)"
            ))
        })?;
        let snow = u16::try_from(opt.snow_payment).map_err(|_| {
            err(format!(
                "mana_cost_options[{idx}].snow_payment overflows u16: {}",
                opt.snow_payment
            ))
        })?;
        let mana = lower_w8_mana_price(opt.requirements)?;
        out.push(ActivationPriceOption {
            id: PriceOptionId(ordinal),
            mana,
            life: opt.life_payment,
            snow,
        });
    }
    let reqs = ActivationRequirements {
        price_options: out.clone(),
        ..ActivationRequirements::default()
    };
    reqs.validate_price_options()
        .map_err(|e| err(format!("invalid mana_cost_options: {e}")))?;
    Ok(out)
}

/// Produce precise fail-closed diagnostics for a validated `W8ManaConditionSpec`.
///
/// Every W8F field is currently rejected on `ActivationResult::Mana` by
/// `ActivationSpec::validate()` (`artifacts/activation.rs:514-525`),
/// `validate_priced_mana_input()` (`artifacts/cost.rs:1029-1066`), or missing
/// enum variants on `ManaSpendRestriction` / `CounterKind` / `ActivationRequirements`.
#[allow(dead_code)]
pub(super) fn diagnose_blocked_w8_mana_condition(spec: &W8ManaConditionSpec) -> LoweringError {
    if let Some(placement) = &spec.source_counter_placement_cost {
        return err(format!(
            "mana condition `source_counter_placement_cost` (`{}`) requires a matching \
             CounterKind variant (e.g. `-0/-1`) and counter-placement cost field on ActivationRequirements",
            placement.counter_name
        ));
    }
    if spec.fixed_mana_result.is_some() {
        return err(
            "mana condition `fixed_mana_result` (`sacrifice_if_no_counters`) requires a \
             post-payment self-sacrifice rider on ActivationSpec / ActivationRequirements",
        );
    }
    if let Some(restriction) = &spec.mana_spend_restriction {
        let missing = match restriction {
            W8ManaSpendRestrictionSpec::ArtifactSpellOrAbility => "artifact_spell_or_ability",
            W8ManaSpendRestrictionSpec::KickedSpellOnly => "kicked_spell_only",
            W8ManaSpendRestrictionSpec::AbilityAny => "ability_any",
            W8ManaSpendRestrictionSpec::SpellSubtypesAny { .. } => "spell_subtypes_any",
        };
        return err(format!(
            "mana condition `mana_spend_restriction` (`{missing}`) has no matching variant on \
             artifacts/activation.rs::ManaSpendRestriction"
        ));
    }
    if !spec.choices.is_empty() {
        return err(
            "mana condition supplemental `choices` cost is rejected on ActivationResult::Mana by \
             ActivationSpec::validate() (artifacts/activation.rs:514-525)",
        );
    }
    if spec.source_counter_removal_cost.is_some() {
        return err(
            "mana condition `source_counter_removal_cost` converts to SourceCounterCost, but \
             ActivationSpec::validate() (artifacts/activation.rs:514-525) rejects non-empty \
             requirements on ActivationResult::Mana",
        );
    }
    if spec.activation_limit.is_some() {
        return err(
            "mana condition `activation_limit` converts to ActivationUseLimit, but \
             ActivationSpec::validate() (artifacts/activation.rs:514-525) rejects non-empty \
             requirements on ActivationResult::Mana",
        );
    }
    if !spec.mana_cost_options.is_empty() {
        return err(
            "mana condition `mana_cost_options` converts to ActivationPriceOption, but \
             ActivationSpec::validate() (artifacts/activation.rs:514-525) rejects non-empty \
             requirements on ActivationResult::Mana",
        );
    }
    if spec.life_payment > 0 {
        return err(
            "mana condition `life_payment` on tap-free non-sacrifice mana is rejected by \
             artifacts/cost.rs::validate_priced_mana_input",
        );
    }
    if spec.sacrifice_source {
        return err(
            "mana condition `sacrifice_source` requires the closed v6 non-token sacrifice mana \
             path without supplemental costs or non-empty requirements",
        );
    }
    err("mana condition spec is not expressible on ActivationResult::Mana")
}

/// Schema-v6-gated entry point for `w8_mana_conditions` candidates.
///
/// Returns:
/// - `None` when `raw` carries no Wave 8F mana condition/price fields.
/// - `Some(Err(...))` after strict schema-v6 validation with an exact
///   missing-variant/runtime-gate diagnostic (none of the 95 W8F mana
///   activations are currently admitted on `ActivationResult::Mana` by
///   `ActivationSpec::validate()`).
#[allow(dead_code)]
pub(super) fn try_lower_w8_mana_condition(
    schema_version: u16,
    raw: &Map<String, Value>,
) -> Option<LoweringResult<ActivationSpec>> {
    if !is_w8_mana_condition_candidate(raw) {
        return None;
    }
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Some(Err(err(format!(
            "mana condition lowering requires schema_version >= {MIN_W8_SCHEMA_VERSION}, got {schema_version}"
        ))));
    }
    let spec = match lower_w8_mana_condition(raw) {
        Ok(spec) => spec,
        Err(error) => return Some(Err(error)),
    };
    Some(Err(diagnose_blocked_w8_mana_condition(&spec)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx(schema_version: u16) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "card-1:trigger:front:n1".to_string(),
            ability_id: "card-1:trigger:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "step.begin".to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Permanent".to_string(),
            layout: "normal".to_string(),
            type_line: "Enchantment".to_string(),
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

    fn run(
        schema_version: u16,
        effect: Value,
        targets: &[TargetRequirement],
    ) -> Option<LoweringResult<Operation>> {
        let (record, program) = make_ctx(schema_version);
        let ctx = LoweringContext::new(&record, &program, schema_version)
            .for_ability(&program.abilities[0])
            .expect("for_ability should succeed");
        let map = effect.as_object().expect("effect must be object");
        try_lower_unconditional_source_sacrifice(&ctx, map, targets)
    }

    #[test]
    fn lowers_underworld_breach_unconditional_source_sacrifice() {
        let effect = json!({
            "op": "offer_optional_mana_payment",
            "payment": null,
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object"
        });
        let op = run(6, effect, &[])
            .expect("should match unconditional source sacrifice")
            .expect("Underworld Breach shape should lower");
        assert_eq!(op, Operation::SacrificeSource);
    }

    #[test]
    fn rejects_adjacent_invalid_unconditional_source_sacrifice_shapes() {
        let base = json!({
            "op": "offer_optional_mana_payment",
            "payment": null,
            "player": "$controller",
            "schema_version": 3,
            "source": "$source.zone_object"
        });
        // Schema v5 rejected
        assert!(run(5, base.clone(), &[]).unwrap().is_err());
        // Non-empty targets rejected
        assert!(run(6, base, &[TargetRequirement::Player]).unwrap().is_err());

        // Wrong schema_version
        let bad_ver = json!({
            "op": "offer_optional_mana_payment",
            "payment": null,
            "player": "$controller",
            "schema_version": 2,
            "source": "$source.zone_object"
        });
        assert!(run(6, bad_ver, &[]).unwrap().is_err());

        // Wrong player
        let bad_player = json!({
            "op": "offer_optional_mana_payment",
            "payment": null,
            "player": "$context.player",
            "schema_version": 3,
            "source": "$source.zone_object"
        });
        assert!(run(6, bad_player, &[]).unwrap().is_err());

        // Wrong source
        let bad_source = json!({
            "op": "offer_optional_mana_payment",
            "payment": null,
            "player": "$controller",
            "schema_version": 3,
            "source": "$target.0"
        });
        assert!(run(6, bad_source, &[]).unwrap().is_err());

        // Extra field (e.g. cumulative_payment / alternative_mana_price / energy_cost)
        let extra = json!({
            "op": "offer_optional_mana_payment",
            "payment": null,
            "player": "$controller",
            "schema_version": 9,
            "source": "$source.zone_object",
            "alternative_mana_price": { "GENERIC": 2 }
        });
        assert!(run(6, extra, &[]).unwrap().is_err());
    }

    #[test]
    fn leaves_mana_upkeep_to_fail_closed_diagnostic_and_never_inverts_branches() {
        let phantasmal_forces = json!({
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
        assert!(run(6, phantasmal_forces.clone(), &[]).is_none());
        let diag = diagnose_blocked_optional_mana_payment(phantasmal_forces.as_object().unwrap());
        assert!(diag.message.contains("artifacts/instruction.rs:1357"));
    }

    #[test]
    fn diagnoses_blocked_wave7m_optional_payment_variants() {
        let cases = [
            (json!({ "op": "offer_optional_mana_payment", "reflexive_program": {} }), "reflexive_program"),
            (json!({ "op": "offer_optional_mana_payment", "action": "etb_discard_draw_nonland_tokens" }), "action"),
            (json!({ "op": "offer_optional_mana_payment", "energy_result": {} }), "energy"),
            (json!({ "op": "offer_optional_mana_payment", "target_value_energy": {} }), "energy"),
            (json!({ "op": "offer_optional_mana_payment", "beneficiary": "$controller" }), "beneficiary"),
            (json!({ "op": "offer_optional_mana_payment", "player": "$context.player" }), "ContextPlayer"),
            (json!({ "op": "offer_optional_mana_payment", "payment": { "kind": "hybrid_mana" } }), "hybrid_mana"),
            (
                json!({
                    "op": "offer_optional_mana_payment",
                    "source": "$source.zone_object",
                    "payment": { "kind": "sacrifice" }
                }),
                "artifacts/instruction.rs:1448",
            ),
        ];
        for (val, expected_substr) in cases {
            let err = diagnose_blocked_optional_mana_payment(val.as_object().unwrap());
            assert!(
                err.message.contains(expected_substr),
                "expected `{expected_substr}` in `{}`",
                err.message
            );
        }
    }

    fn base_tap_free_pinned(
        mana: Value,
        cost_text: &str,
        sacrifice_source: bool,
        life_payment: u32,
        fixed_mana_outputs: Value,
    ) -> Map<String, Value> {
        json!({
            "ability_id": "ab1",
            "activation_conditions": [],
            "activation_limit": null,
            "builtin_semantic_key": "00000000-0000-0000-0000-000000000000:ability:ab1",
            "choices": [],
            "color_set_mana_output": null,
            "complex_symbols": [],
            "cost_text": cost_text,
            "crew_threshold": null,
            "discard_source": false,
            "dynamic_mana_output": null,
            "effect_text": "test",
            "energy_payment": 0,
            "exile_source": false,
            "fixed_mana_outputs": fixed_mana_outputs,
            "generic_reduction_per_legendary_creature": 0,
            "library_search_types": [],
            "life_payment": life_payment,
            "line_index": 0,
            "loyalty_delta": null,
            "mana": mana,
            "mana_ability": true,
            "mana_spend_restriction": null,
            "oracle_line": "test",
            "sacrifice_source": sacrifice_source,
            "schema_version": 1,
            "sorcery_speed": false,
            "tap_source": false,
            "target_schema": null,
            "uncompiled_costs": [],
            "untap_source": false,
            "zones": ["battlefield"]
        })
        .as_object()
        .expect("object")
        .clone()
    }

    fn zero_mana_json() -> Value {
        json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 })
    }

    fn any_color_outputs_json(amount: u32) -> Value {
        json!([
            { "bundle": { "W": amount, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": amount, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": amount, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": amount, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": amount, "C": 0 } }
        ])
    }

    #[test]
    fn tap_free_sacrifice_fixed_bundle_lowers_and_validates() {
        let pinned = base_tap_free_pinned(
            zero_mana_json(),
            "Sacrifice this creature",
            true,
            0,
            json!([{ "bundle": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0 } }]),
        );
        let spec = lower_tap_free_mana_activation(6, &pinned, &[])
            .expect("sac-only FixedBundle should lower losslessly");
        assert!(spec.cost.sacrifice_source);
        assert!(!spec.cost.tap_source);
        assert_eq!(spec.result, ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 1, 0, 0, 0])));
        assert!(spec.validate(None).is_ok());

        // Pre-v6 must fail closed.
        assert!(lower_tap_free_mana_activation(5, &pinned, &[]).is_err());
    }

    #[test]
    fn tap_free_sacrifice_five_color_wild_cantor_lowers_and_validates() {
        use crate::game::artifacts::{ManaColor, ManaColorDomain};
        let pinned = base_tap_free_pinned(
            zero_mana_json(),
            "Sacrifice this creature",
            true,
            0,
            any_color_outputs_json(1),
        );
        let spec = lower_tap_free_mana_activation(6, &pinned, &[])
            .expect("Wild Cantor 5-color sacrifice should lower losslessly");
        assert_eq!(
            spec.result,
            ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
                ManaColor::ALL[..5].to_vec(),
            )))
        );
        assert!(spec.validate(None).is_ok());
    }

    #[test]
    fn tap_free_sacrifice_multiple_of_one_color_fails_closed() {
        let verdant = base_tap_free_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0, "GENERIC": 0 }),
            "{G}, Sacrifice this creature",
            true,
            0,
            any_color_outputs_json(3),
        );
        let err = lower_tap_free_mana_activation(6, &verdant, &[])
            .expect_err("Verdant Eidolon triple-color output must fail closed");
        assert!(err.message.contains("MultipleOfOneColor"));
    }

    #[test]
    fn tap_free_filter_life_paid_and_limit_eot_fail_closed() {
        let nomadic = base_tap_free_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0, "GENERIC": 1 }),
            "{1}{G}",
            false,
            0,
            any_color_outputs_json(1),
        );
        let err = lower_tap_free_mana_activation(6, &nomadic, &[])
            .expect_err("Filter mana must fail closed until validate_priced_mana_input admits it");
        assert!(err.message.contains("validate_priced_mana_input"));

        let ogre = base_tap_free_pinned(
            zero_mana_json(),
            "Pay 3 life",
            false,
            3,
            json!([{ "bundle": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0 } }]),
        );
        let err = lower_tap_free_mana_activation(6, &ogre, &[])
            .expect_err("Life-paid mana must fail closed until validate_priced_mana_input admits it");
        assert!(err.message.contains("validate_priced_mana_input"));

        let initiates = base_tap_free_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 1 }),
            "{1}",
            false,
            0,
            json!([]),
        );
        let eot_effect = vec![json!({
            "cost_text": "{1}",
            "mana_activation_limit_eot_sacrifice_version": 1,
            "mana_color": "B",
            "op": "mana_activation_limit_eot_sacrifice",
            "threshold": 4
        })];
        let err = lower_tap_free_mana_activation(6, &initiates, &eot_effect)
            .expect_err("limit_eot_sacrifice must fail closed");
        assert!(err.message.contains("mana_activation_limit_eot_sacrifice"));
    }

    #[test]
    fn w8_mana_condition_converters_and_fail_closed_diagnostics() {
        use crate::game::artifacts::CounterKind;

        // Non-candidate returns None.
        let empty = json!({}).as_object().unwrap().clone();
        assert!(try_lower_w8_mana_condition(6, &empty).is_none());

        // Strict v6 converter checks.
        let counter = lower_w8_source_counter_cost(
            6,
            &W8ManaSourceCounterRemovalCost {
                amount: 1,
                counter_name: "charge".to_string(),
            },
        )
        .expect("charge counter should convert");
        assert_eq!(counter.counter, CounterKind::Charge);
        assert_eq!(counter.amount, 1);
        assert!(lower_w8_source_counter_cost(
            5,
            &W8ManaSourceCounterRemovalCost {
                amount: 1,
                counter_name: "charge".to_string(),
            },
        )
        .is_err());

        assert_eq!(
            lower_w8_mana_activation_limit(W8ManaActivationLimit::OncePerTurn),
            ActivationUseLimit::OncePerTurn
        );
        assert_eq!(
            lower_w8_mana_activation_limit(W8ManaActivationLimit::ExhaustOnce),
            ActivationUseLimit::ExhaustOnce
        );

        let opts = lower_w8_mana_price_options(&[
            W8ManaCostOption {
                id: "u".to_string(),
                life_payment: 0,
                snow_payment: 0,
                requirements: W8ManaPrice {
                    u: 1,
                    ..W8ManaPrice::default()
                },
            },
            W8ManaCostOption {
                id: "r".to_string(),
                life_payment: 0,
                snow_payment: 0,
                requirements: W8ManaPrice {
                    r: 1,
                    ..W8ManaPrice::default()
                },
            },
        ])
        .expect("price options should convert");
        assert_eq!(opts.len(), 2);
        assert_eq!(opts[0].id, PriceOptionId(0));
        assert_eq!(opts[1].id, PriceOptionId(1));

        // Raw candidate pre-v6 and v6 fail closed with exact diagnostics.
        let counter_raw = json!({
            "source_counter_removal_cost": {
                "amount": 1,
                "counter_name": "charge",
                "schema_version": 1
            }
        })
        .as_object()
        .unwrap()
        .clone();
        assert!(try_lower_w8_mana_condition(5, &counter_raw).unwrap().is_err());
        let err = try_lower_w8_mana_condition(6, &counter_raw)
            .unwrap()
            .expect_err("source_counter_removal_cost not yet admitted on Mana");
        assert!(err.message.contains("ActivationSpec::validate()"));

        let placement_raw = json!({
            "source_counter_placement_cost": {
                "counter_name": "-0/-1",
                "recipient_scope": "source",
                "schema_version": 1
            }
        })
        .as_object()
        .unwrap()
        .clone();
        let err = try_lower_w8_mana_condition(6, &placement_raw)
            .unwrap()
            .expect_err("Wall of Roots -0/-1 placement must fail closed");
        assert!(err.message.contains("-0/-1"));

        let restriction_raw = json!({
            "mana_spend_restriction": "kicked_spell_only"
        })
        .as_object()
        .unwrap()
        .clone();
        let err = try_lower_w8_mana_condition(6, &restriction_raw)
            .unwrap()
            .expect_err("kicked_spell_only must fail closed");
        assert!(err.message.contains("kicked_spell_only"));
    }
}
