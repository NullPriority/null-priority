//! Wave 7M (`w7_inst_mana`) + Wave 8K mana & optional-payment lowering handlers.
//!
//! Covers:
//! 1. The 48-item `w7_inst_mana.json` packet (`dist=436`), including the closed
//!    v3 unconditional source-sacrifice lowering (`Operation::SacrificeSource`).
//! 2. Wave 8K schema-v6-gated integration bridges for:
//!    - `lowering/w8_mana_tap_free.rs` (72 `blocked_native` tap-free mana cards):
//!      * `TapFreeManaSpec::Sacrifice` with `FixedBundle` (54 cards) or five-color
//!        WUBRG `OneFrom` (1 card, *Wild Cantor*) lowers losslessly into a
//!        validated `ActivationSpec`.
//!      * `TapFreeManaSpec::Filter` (12 cards) and `TapFreeManaSpec::LifePaid`
//!        (2 cards) lower losslessly into validated `ActivationSpec`s (admitted
//!        by `artifacts/cost.rs::validate_priced_mana_input`).
//!        Note: `lowering/activations.rs::lower_mana_result` must also admit
//!        `!tap_source && !sacrifice_source` for end-to-end catalog lowering.
//!      * `TapFreeManaSpec::Sacrifice` with `MultipleOfOneColor` (1 card,
//!        *Verdant Eidolon*): `w8_mana_tap_free.rs` now maps this variant to
//!        `ManaOutput::MultipleOfOneColor` (comment/test mismatch noted).
//!      * `TapFreeManaSpec::LimitEotSacrifice` (2 cards) fails closed: no
//!        turn-threshold delayed-sacrifice rider exists on `ActivationSpec` /
//!        `ActivationRequirements`.
//!    - `lowering/w8_mana_conditions.rs` (95 `blocked_native` mana activations):
//!      * Provides strict, lossless v6 field converters for types that already
//!        exist in `artifacts/` (`ManaCost`, `SourceCounterCost`,
//!        `ActivationUseLimit::{OncePerTurn, ExhaustOnce}`,
//!        `ActivationPriceOption`, and
//!        `ManaSpendRestriction::{AbilityAny, KickedSpellOnly, SpellSubtypesAny}`).
//!      * `try_lower_w8_mana_condition` lowers and validates full
//!        `activation.catalog.pinned.v1` candidates carrying those admitted
//!        fields (and `life_payment`) while failing closed on
//!        `source_counter_placement_cost`, `fixed_mana_result`, `choices`,
//!        `sacrifice_source`, `artifact_spell_or_ability`, and any unknown or
//!        disallowed sibling fields.
//!        Note: `lowering/activations.rs:5368-5383` must corroborate and emit
//!        the returned `ActivationSpec` for end-to-end catalog lowering.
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

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::activation_requirements::{
    ActivationPriceOption, ActivationUseLimit, PriceOptionId, SourceCounterCost,
};
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::{
    ActivationAccess, ActivationCost, ActivationRequirements, ActivationResult, ActivationSpec,
    ActivationTiming, ManaBundle, ManaColor, ManaColorDomain, ManaCost, ManaOutput,
    ManaSpendRestriction, TokenDefinition,
};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, err, exact_bool, exact_keys, exact_str,
    exact_u16, exact_u32,
};
use super::quantities::lower_counter_kind;
use super::w8_mana_conditions::{
    W8ManaActivationLimit, W8ManaConditionSpec, W8ManaCostOption, W8ManaPrice,
    W8ManaSourceCounterRemovalCost, W8ManaSpendRestrictionSpec, is_w8_mana_condition_candidate,
    lower_w8_mana_condition,
};
use super::w8_mana_tap_free::{
    MIN_W8_SCHEMA_VERSION, TapFreeManaOutput, TapFreeManaSpec, parse_tap_free_mana_ability,
};

const UNCONDITIONAL_SACRIFICE_KEYS: &[&str] =
    &["op", "payment", "player", "schema_version", "source"];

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
    let sv = exact_u32(
        &map["schema_version"],
        "offer_optional_mana_payment.schema_version",
    )?;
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
    op.validate().map_err(|e| {
        err(format!(
            "invalid unconditional source sacrifice operation: {e}"
        ))
    })?;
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
                None => {
                    err("offer_optional_mana_payment with `source` requires string `payment.kind`")
                }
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
/// Losslessly admitted paths (verified against `ActivationSpec::validate(None)`
/// and `artifacts/cost.rs::validate_priced_mana_input`):
/// - `TapFreeManaSpec::Sacrifice` with `FixedBundle` (54 cards) or five-color
///   WUBRG `OneFrom` (1 card, *Wild Cantor*).
///   Runtime note: `events/mana_production.rs::prepare_mana_production`
///   additionally enforces `ObjectKind::Card`, non-Land Artifact/Creature types,
///   and empty requirements for `is_v6_non_token_sacrifice`.
/// - `TapFreeManaSpec::Filter` (12 cards): `!tap_source && !sacrifice_source`
///   with nonzero mana cost (admitted by `artifacts/cost.rs:1057-1065`).
/// - `TapFreeManaSpec::LifePaid` (2 cards): `!tap_source && !sacrifice_source`
///   with nonzero `life_payment` (admitted by `artifacts/cost.rs:1057-1065`).
///
/// Fail-closed paths:
/// - `TapFreeManaSpec::LimitEotSacrifice` (2 cards): no turn-threshold delayed
///   sacrifice rider exists on `ActivationSpec` or `ActivationRequirements`.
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
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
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
            let output = lower_tap_free_mana_output(&spec.output)?;
            let activation = ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: spec.mana_cost,
                    tap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Mana(output),
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            };
            activation.validate(None).map_err(|reason| {
                err(format!(
                    "tap-free mana filter activation rejected by ActivationSpec::validate: {reason}"
                ))
            })?;
            Ok(activation)
        }
        TapFreeManaSpec::LifePaid(spec) => {
            let output = lower_tap_free_mana_output(&spec.output)?;
            let activation = ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: spec.mana_cost,
                    tap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    life_payment: spec.life_payment,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Mana(output),
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            };
            activation.validate(None).map_err(|reason| {
                err(format!(
                    "tap-free life-paid mana activation rejected by ActivationSpec::validate: {reason}"
                ))
            })?;
            Ok(activation)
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
        u16::try_from(val).map_err(|_| {
            err(format!(
                "mana condition price field `{field}` overflows u16: {val}"
            ))
        })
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
        any_kind: false,
    })
}

/// Losslessly convert `W8ManaActivationLimit` into `ActivationUseLimit`.
pub(super) const fn lower_w8_mana_activation_limit(
    limit: W8ManaActivationLimit,
) -> ActivationUseLimit {
    match limit {
        W8ManaActivationLimit::OncePerTurn => ActivationUseLimit::OncePerTurn,
        W8ManaActivationLimit::ExhaustOnce => ActivationUseLimit::ExhaustOnce,
    }
}

/// Losslessly convert `W8ManaCostOption` entries into ordinal-indexed `ActivationPriceOption`s.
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
        class_level_equals: None,
        ..ActivationRequirements::default()
    };
    reqs.validate_price_options()
        .map_err(|e| err(format!("invalid mana_cost_options: {e}")))?;
    Ok(out)
}

/// Losslessly convert supported `W8ManaSpendRestrictionSpec` variants into
/// `artifacts::ManaSpendRestriction` and validate strictly.
///
/// Fails closed for `ArtifactSpellOrAbility` (no single direct variant on
/// `artifacts/activation.rs::ManaSpendRestriction`).
pub(super) fn lower_w8_spend_restriction(
    restriction: &W8ManaSpendRestrictionSpec,
) -> LoweringResult<ManaSpendRestriction> {
    let converted = match restriction {
        W8ManaSpendRestrictionSpec::AbilityAny => ManaSpendRestriction::AbilityAny,
        W8ManaSpendRestrictionSpec::KickedSpellOnly => ManaSpendRestriction::KickedSpellOnly,
        W8ManaSpendRestrictionSpec::SpellSubtypesAny { subtypes } => {
            ManaSpendRestriction::SpellSubtypesAny(subtypes.clone())
        }
        W8ManaSpendRestrictionSpec::ArtifactSpellOrAbility => {
            return Err(err(
                "mana condition `mana_spend_restriction` (`artifact_spell_or_ability`) has no \
                 matching variant on artifacts/activation.rs::ManaSpendRestriction",
            ));
        }
    };
    converted.validate().map_err(err)?;
    Ok(converted)
}

const W8_MANA_COST_KEYS: [&str; 7] = ["B", "C", "G", "GENERIC", "R", "U", "W"];
const W8_MANA_BUNDLE_KEYS: [&str; 6] = ["B", "C", "G", "R", "U", "W"];
const W8_FIXED_OUTPUT_ENTRY_KEYS: [&str; 1] = ["bundle"];
const W8_ALLOWED_RAW_KEYS: &[&str] = &[
    "ability_id",
    "activation_conditions",
    "activation_limit",
    "builtin_semantic_key",
    "choices",
    "color_set_mana_output",
    "complex_symbols",
    "cost_text",
    "crew_threshold",
    "discard_source",
    "dynamic_mana_output",
    "effect_text",
    "energy_payment",
    "exile_source",
    "fixed_mana_outputs",
    "fixed_mana_result",
    "generic_reduction_per_legendary_creature",
    "library_search_types",
    "life_payment",
    "line_index",
    "loyalty_delta",
    "mana",
    "mana_ability",
    "mana_cost_options",
    "mana_spend_restriction",
    "oracle_line",
    "sacrifice_source",
    "schema_version",
    "sorcery_speed",
    "source_counter_placement_cost",
    "source_counter_removal_cost",
    "tap_source",
    "target_schema",
    "uncompiled_costs",
    "untap_source",
    "zones",
];

fn parse_w8_mana_cost(value: &Value, label: &str) -> LoweringResult<ManaCost> {
    let obj = value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))?;
    if !exact_keys(obj, &W8_MANA_COST_KEYS) {
        return Err(err(format!(
            "{label} must contain exact keys {W8_MANA_COST_KEYS:?}"
        )));
    }
    Ok(ManaCost {
        generic: exact_u16(&obj["GENERIC"], &format!("{label}.GENERIC"))?,
        colored: [
            exact_u16(&obj["W"], &format!("{label}.W"))?,
            exact_u16(&obj["U"], &format!("{label}.U"))?,
            exact_u16(&obj["B"], &format!("{label}.B"))?,
            exact_u16(&obj["R"], &format!("{label}.R"))?,
            exact_u16(&obj["G"], &format!("{label}.G"))?,
            exact_u16(&obj["C"], &format!("{label}.C"))?,
        ],
    })
}

fn parse_w8_mana_bundle(value: &Value, label: &str) -> LoweringResult<ManaBundle> {
    let obj = value
        .as_object()
        .ok_or_else(|| err(format!("{label} must be a JSON object")))?;
    if !exact_keys(obj, &W8_MANA_BUNDLE_KEYS) {
        return Err(err(format!(
            "{label} must contain exact keys {W8_MANA_BUNDLE_KEYS:?}"
        )));
    }
    let bundle: ManaBundle = [
        exact_u32(&obj["W"], &format!("{label}.W"))?,
        exact_u32(&obj["U"], &format!("{label}.U"))?,
        exact_u32(&obj["B"], &format!("{label}.B"))?,
        exact_u32(&obj["R"], &format!("{label}.R"))?,
        exact_u32(&obj["G"], &format!("{label}.G"))?,
        exact_u32(&obj["C"], &format!("{label}.C"))?,
    ];
    let total: u64 = bundle.iter().copied().map(u64::from).sum();
    if total < 1 {
        return Err(err(format!("{label} must produce at least 1 mana")));
    }
    Ok(bundle)
}

fn w8_single_color_and_amount(bundle: &ManaBundle) -> Option<(ManaColor, u32)> {
    let mut found: Option<(ManaColor, u32)> = None;
    for (idx, &amount) in bundle.iter().enumerate() {
        if amount == 0 {
            continue;
        }
        if found.is_some() {
            return None;
        }
        found = Some((ManaColor::ALL[idx], amount));
    }
    found
}

fn parse_w8_fixed_mana_outputs(value: &Value, label: &str) -> LoweringResult<ManaOutput> {
    let entries = value
        .as_array()
        .ok_or_else(|| err(format!("{label} must be a JSON array")))?;
    if entries.is_empty() {
        return Err(err(format!("{label} must be non-empty")));
    }
    let mut bundles = Vec::with_capacity(entries.len());
    for (idx, entry) in entries.iter().enumerate() {
        let entry_label = format!("{label}[{idx}]");
        let obj = entry
            .as_object()
            .ok_or_else(|| err(format!("{entry_label} must be a JSON object")))?;
        if !exact_keys(obj, &W8_FIXED_OUTPUT_ENTRY_KEYS) {
            return Err(err(format!(
                "{entry_label} must contain exact key 'bundle'"
            )));
        }
        bundles.push(parse_w8_mana_bundle(
            &obj["bundle"],
            &format!("{entry_label}.bundle"),
        )?);
    }

    let output = if bundles.len() == 1 {
        ManaOutput::FixedBundle(bundles[0])
    } else {
        let mut uniform_amount: Option<u32> = None;
        let mut colors = BTreeSet::new();
        for (idx, bundle) in bundles.iter().enumerate() {
            let (color, amount) = w8_single_color_and_amount(bundle).ok_or_else(|| {
                err(format!(
                    "{label}[{idx}] multi-option output must contain exactly one color per bundle"
                ))
            })?;
            match uniform_amount {
                None => uniform_amount = Some(amount),
                Some(expected) if expected != amount => {
                    return Err(err(format!(
                        "{label}[{idx}] multi-option output has mismatched mana amounts ({amount} vs {expected})"
                    )));
                }
                Some(_) => {}
            }
            if !colors.insert(color) {
                return Err(err(format!(
                    "{label}[{idx}] duplicate color {color:?} in multi-option output"
                )));
            }
        }
        let amount = uniform_amount.unwrap_or(0);
        let fixed_colors: Vec<ManaColor> = colors.into_iter().collect();
        if amount == 1 && fixed_colors.len() == 1 {
            let mut bundle: ManaBundle = [0; 6];
            bundle[fixed_colors[0].index()] = 1;
            ManaOutput::FixedBundle(bundle)
        } else if amount == 1 {
            ManaOutput::OneFrom(ManaColorDomain::FixedColors(fixed_colors))
        } else {
            ManaOutput::MultipleOfOneColor {
                amount,
                domain: ManaColorDomain::FixedColors(fixed_colors),
            }
        }
    };
    output.validate().map_err(err)?;
    Ok(output)
}

fn validate_w8_raw_siblings(
    raw: &Map<String, Value>,
    allow_complex_symbols: bool,
) -> LoweringResult<()> {
    for key in raw.keys() {
        if !W8_ALLOWED_RAW_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "mana condition raw activation contains unsupported field `{key}`"
            )));
        }
    }
    if let Some(val) = raw.get("mana_ability") {
        if !exact_bool(val, "mana_ability")? {
            return Err(err("mana condition requires `mana_ability: true`"));
        }
    }
    for bool_key in [
        "sorcery_speed",
        "exile_source",
        "discard_source",
        "untap_source",
    ] {
        if let Some(val) = raw.get(bool_key).filter(|v| !v.is_null()) {
            if exact_bool(val, bool_key)? {
                return Err(err(format!(
                    "mana condition does not admit `{bool_key}: true`"
                )));
            }
        }
    }
    for zero_key in ["energy_payment", "generic_reduction_per_legendary_creature"] {
        if let Some(val) = raw.get(zero_key).filter(|v| !v.is_null()) {
            if exact_u32(val, zero_key)? != 0 {
                return Err(err(format!("mana condition requires `{zero_key} == 0`")));
            }
        }
    }
    for null_key in [
        "loyalty_delta",
        "crew_threshold",
        "target_schema",
        "color_set_mana_output",
        "dynamic_mana_output",
    ] {
        if let Some(val) = raw.get(null_key) {
            if !val.is_null() {
                return Err(err(format!("mana condition requires `{null_key}: null`")));
            }
        }
    }
    for empty_key in [
        "activation_conditions",
        "uncompiled_costs",
        "library_search_types",
    ] {
        if let Some(val) = raw.get(empty_key).filter(|v| !v.is_null()) {
            let is_empty = val.as_array().is_some_and(Vec::is_empty);
            if !is_empty {
                return Err(err(format!(
                    "mana condition requires empty `{empty_key}` array"
                )));
            }
        }
    }
    if !allow_complex_symbols {
        if let Some(val) = raw.get("complex_symbols").filter(|v| !v.is_null()) {
            let is_empty = val.as_array().is_some_and(Vec::is_empty);
            if !is_empty {
                return Err(err(
                    "mana condition requires empty `complex_symbols` unless `mana_cost_options` is present",
                ));
            }
        }
    }
    if let Some(zones) = raw.get("zones").filter(|v| !v.is_null()) {
        let arr = zones
            .as_array()
            .ok_or_else(|| err("mana condition `zones` must be an array"))?;
        if arr.len() != 1 || arr[0].as_str() != Some("battlefield") {
            return Err(err("mana condition requires `zones: [\"battlefield\"]`"));
        }
    }
    Ok(())
}

/// Produce precise fail-closed diagnostics for unsupported fields on a validated
/// `W8ManaConditionSpec`.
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
    if matches!(
        spec.mana_spend_restriction,
        Some(W8ManaSpendRestrictionSpec::ArtifactSpellOrAbility)
    ) {
        return err(
            "mana condition `mana_spend_restriction` (`artifact_spell_or_ability`) has no \
             matching variant on artifacts/activation.rs::ManaSpendRestriction",
        );
    }
    if !spec.choices.is_empty() {
        return err(
            "mana condition supplemental `choices` cost is rejected on ActivationResult::Mana by \
             ActivationSpec::validate() (artifacts/activation.rs:581-614)",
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
/// - `Some(Ok(spec))` when the candidate carries only admitted fields
///   (`source_counter_removal_cost`, `activation_limit`, `mana_cost_options`,
///   `life_payment`, and `mana_spend_restriction` in
///   `{ability_any, kicked_spell_only, spell_subtypes_any}`), all sibling keys
///   pass strict validation, and `ActivationSpec::validate(None)` succeeds.
/// - `Some(Err(...))` when pre-v6, malformed, missing required `mana` /
///   `tap_source` / `fixed_mana_outputs`, or carrying a still-blocked field.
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
    if spec.source_counter_placement_cost.is_some()
        || spec.fixed_mana_result.is_some()
        || !spec.choices.is_empty()
        || spec.sacrifice_source
        || matches!(
            spec.mana_spend_restriction,
            Some(W8ManaSpendRestrictionSpec::ArtifactSpellOrAbility)
        )
    {
        return Some(Err(diagnose_blocked_w8_mana_condition(&spec)));
    }
    let result = (|| -> LoweringResult<ActivationSpec> {
        let allow_complex_symbols = !spec.mana_cost_options.is_empty();
        validate_w8_raw_siblings(raw, allow_complex_symbols)?;

        let mana = parse_w8_mana_cost(
            raw.get("mana")
                .ok_or_else(|| err("mana condition activation missing required `mana` field"))?,
            "mana_condition.mana",
        )?;
        let tap_source = exact_bool(
            raw.get("tap_source").ok_or_else(|| {
                err("mana condition activation missing required `tap_source` field")
            })?,
            "mana_condition.tap_source",
        )?;
        let output = parse_w8_fixed_mana_outputs(
            raw.get("fixed_mana_outputs").ok_or_else(|| {
                err("mana condition activation missing required `fixed_mana_outputs` field")
            })?,
            "mana_condition.fixed_mana_outputs",
        )?;

        let source_counter = match &spec.source_counter_removal_cost {
            Some(removal) => Some(lower_w8_source_counter_cost(schema_version, removal)?),
            None => None,
        };
        let limit = spec.activation_limit.map(lower_w8_mana_activation_limit);
        let price_options = if spec.mana_cost_options.is_empty() {
            Vec::new()
        } else {
            lower_w8_mana_price_options(&spec.mana_cost_options)?
        };
        let spend_restriction = match &spec.mana_spend_restriction {
            Some(restriction) => Some(lower_w8_spend_restriction(restriction)?),
            None => None,
        };

        let requirements = ActivationRequirements {
            condition: None,
            source_counter,
            limit,
            extra_limits: Vec::new(),
            price_options,
            attachment: None,
            mana_self_damage: None,
            class_level_equals: None,
            local_mana_adjustment: None,
        };
        requirements
            .validate()
            .map_err(|e| err(format!("invalid mana condition requirements: {e}")))?;

        let activation = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                mana,
                tap_source,
                sacrifice_source: false,
                exile_source: false,
                life_payment: spec.life_payment,
                loyalty_delta: None,
                crew_power: None,
                energy_payment: 0,
                selected_cost: None,
                station: None,
            },
            result: ActivationResult::Mana(output),
            spend_restriction,
            requirements,
        };
        activation.validate(None).map_err(|reason| {
            err(format!(
                "mana condition activation rejected by ActivationSpec::validate: {reason}"
            ))
        })?;
        Ok(activation)
    })();
    Some(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx(_schema_version: u16) -> (CardRecord, CardProgram) {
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
            (
                json!({ "op": "offer_optional_mana_payment", "reflexive_program": {} }),
                "reflexive_program",
            ),
            (
                json!({ "op": "offer_optional_mana_payment", "action": "etb_discard_draw_nonland_tokens" }),
                "action",
            ),
            (
                json!({ "op": "offer_optional_mana_payment", "energy_result": {} }),
                "energy",
            ),
            (
                json!({ "op": "offer_optional_mana_payment", "target_value_energy": {} }),
                "energy",
            ),
            (
                json!({ "op": "offer_optional_mana_payment", "beneficiary": "$controller" }),
                "beneficiary",
            ),
            (
                json!({ "op": "offer_optional_mana_payment", "player": "$context.player" }),
                "ContextPlayer",
            ),
            (
                json!({ "op": "offer_optional_mana_payment", "payment": { "kind": "hybrid_mana" } }),
                "hybrid_mana",
            ),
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
        assert_eq!(
            spec.result,
            ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 1, 0, 0, 0]))
        );
        assert!(spec.validate(None).is_ok());

        // Pre-v6 must fail closed.
        assert!(lower_tap_free_mana_activation(5, &pinned, &[]).is_err());
    }

    #[test]
    fn tap_free_sacrifice_five_color_wild_cantor_lowers_and_validates() {
        use _np_rules_native::game::artifacts::{ManaColor, ManaColorDomain};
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
        let spec = lower_tap_free_mana_activation(6, &verdant, &[])
            .expect("Verdant Eidolon triple-color output should lower via ManaOutput::MultipleOfOneColor");
        assert!(!spec.cost.tap_source);
        assert!(spec.cost.sacrifice_source);
        assert_eq!(spec.cost.mana.generic, 0);
        assert_eq!(spec.cost.mana.colored, [0, 0, 0, 0, 1, 0]);
        assert_eq!(
            spec.result,
            ActivationResult::Mana(ManaOutput::MultipleOfOneColor {
                amount: 3,
                domain: ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()),
            })
        );
        assert!(spec.validate(None).is_ok());
    }

    #[test]
    fn tap_free_filter_and_life_paid_lower_and_limit_eot_fails_closed() {
        let nomadic = base_tap_free_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0, "GENERIC": 1 }),
            "{1}{G}",
            false,
            0,
            any_color_outputs_json(1),
        );
        let filter_spec = lower_tap_free_mana_activation(6, &nomadic, &[])
            .expect("Filter mana should lower and pass validate_priced_mana_input");
        assert!(!filter_spec.cost.tap_source);
        assert!(!filter_spec.cost.sacrifice_source);
        assert_eq!(filter_spec.cost.mana.generic, 1);
        assert_eq!(filter_spec.cost.mana.colored, [0, 0, 0, 0, 1, 0]);
        assert_eq!(filter_spec.cost.life_payment, 0);
        assert!(filter_spec.validate(None).is_ok());
        assert!(lower_tap_free_mana_activation(5, &nomadic, &[]).is_err());

        let ogre = base_tap_free_pinned(
            zero_mana_json(),
            "Pay 3 life",
            false,
            3,
            json!([{ "bundle": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0 } }]),
        );
        let life_spec = lower_tap_free_mana_activation(6, &ogre, &[])
            .expect("Life-paid mana should lower and pass validate_priced_mana_input");
        assert!(!life_spec.cost.tap_source);
        assert!(!life_spec.cost.sacrifice_source);
        assert_eq!(life_spec.cost.life_payment, 3);
        assert_eq!(
            life_spec.result,
            ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0]))
        );
        assert!(life_spec.validate(None).is_ok());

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
    fn w8_mana_condition_admitted_lowering_and_fail_closed_diagnostics() {
        use _np_rules_native::game::artifacts::{CounterKind, ManaColor, ManaColorDomain};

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
        assert!(
            lower_w8_source_counter_cost(
                5,
                &W8ManaSourceCounterRemovalCost {
                    amount: 1,
                    counter_name: "charge".to_string(),
                },
            )
            .is_err()
        );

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

        // 1. source_counter_removal_cost (Vivid land shape) lowers and validates.
        let mut counter_raw = base_tap_free_pinned(
            zero_mana_json(),
            "{T}, Remove a charge counter",
            false,
            0,
            any_color_outputs_json(1),
        );
        counter_raw.insert("tap_source".to_string(), json!(true));
        counter_raw.insert(
            "source_counter_removal_cost".to_string(),
            json!({
                "amount": 1,
                "counter_name": "charge",
                "schema_version": 1
            }),
        );
        assert!(
            try_lower_w8_mana_condition(5, &counter_raw)
                .unwrap()
                .is_err()
        );
        let counter_spec = try_lower_w8_mana_condition(6, &counter_raw)
            .unwrap()
            .expect("source_counter_removal_cost should lower and validate");
        assert_eq!(
            counter_spec.requirements.source_counter,
            Some(SourceCounterCost {
                counter: CounterKind::Charge,
                amount: 1,
                any_kind: false,
            })
        );
        assert_eq!(
            counter_spec.result,
            ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
                ManaColor::ALL[..5].to_vec(),
            )))
        );
        assert!(counter_spec.validate(None).is_ok());

        // 2. activation_limit (Mardu Devotee / Shire Scarecrow shape) lowers and validates.
        let mut limit_raw = base_tap_free_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 1 }),
            "{1}",
            false,
            0,
            any_color_outputs_json(1),
        );
        limit_raw.insert("activation_limit".to_string(), json!("once_per_turn"));
        let limit_spec = try_lower_w8_mana_condition(6, &limit_raw)
            .unwrap()
            .expect("activation_limit should lower and validate");
        assert_eq!(
            limit_spec.requirements.limit,
            Some(ActivationUseLimit::OncePerTurn)
        );
        assert!(limit_spec.validate(None).is_ok());

        // 4. mana_cost_options (Fetid Heath / Graven Cairns shape) lowers and validates.
        let mut options_raw = base_tap_free_pinned(
            zero_mana_json(),
            "{B/W}, {T}",
            false,
            0,
            json!([{ "bundle": { "W": 2, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } }]),
        );
        options_raw.insert("tap_source".to_string(), json!(true));
        options_raw.insert("complex_symbols".to_string(), json!(["W/B"]));
        options_raw.insert(
            "mana_cost_options".to_string(),
            json!([
                {
                    "id": "complex-1",
                    "life_payment": 0,
                    "requirements": { "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 },
                    "schema_version": 1,
                    "snow_payment": 0
                },
                {
                    "id": "complex-2",
                    "life_payment": 0,
                    "requirements": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0, "GENERIC": 0 },
                    "schema_version": 1,
                    "snow_payment": 0
                }
            ]),
        );
        let options_spec = try_lower_w8_mana_condition(6, &options_raw)
            .unwrap()
            .expect("mana_cost_options should lower and validate");
        assert_eq!(options_spec.requirements.price_options.len(), 2);
        assert!(options_spec.validate(None).is_ok());

        // 6. Supported ManaSpendRestriction variants lower and validate.
        for (wire, expected) in [
            ("kicked_spell_only", ManaSpendRestriction::KickedSpellOnly),
            (
                "mana-restriction-v1|ability.any=*",
                ManaSpendRestriction::AbilityAny,
            ),
            (
                "mana-restriction-v1|spell.subtypes_any=cleric,demon,vampire",
                ManaSpendRestriction::SpellSubtypesAny(vec![
                    "cleric".to_string(),
                    "demon".to_string(),
                    "vampire".to_string(),
                ]),
            ),
        ] {
            let mut restriction_raw = counter_raw.clone();
            restriction_raw.insert("mana_spend_restriction".to_string(), json!(wire));
            let spec = try_lower_w8_mana_condition(6, &restriction_raw)
                .unwrap()
                .expect("supported mana_spend_restriction should lower");
            assert_eq!(spec.spend_restriction, Some(expected));
            assert!(spec.validate(None).is_ok());
        }

        // Still-blocked cases fail closed with exact diagnostics.
        let partial_counter_raw = json!({
            "source_counter_removal_cost": {
                "amount": 1,
                "counter_name": "charge",
                "schema_version": 1
            }
        })
        .as_object()
        .unwrap()
        .clone();
        let err = try_lower_w8_mana_condition(6, &partial_counter_raw)
            .unwrap()
            .expect_err("missing required mana/tap_source/fixed_mana_outputs must fail closed");
        assert!(err.message.contains("missing required `mana` field"));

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

        let artifact_restriction_raw = json!({
            "mana_spend_restriction": "artifact_spell_or_ability"
        })
        .as_object()
        .unwrap()
        .clone();
        let err = try_lower_w8_mana_condition(6, &artifact_restriction_raw)
            .unwrap()
            .expect_err("artifact_spell_or_ability must fail closed");
        assert!(err.message.contains("artifact_spell_or_ability"));
    }
}
