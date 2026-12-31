//! W8_HOOKLIST:
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      `mod w8_inst_scoped_damage;`
//! 2. In `rust/rules-runtime/src/game/lowering/instructions.rs` (`lower_damage_batch`):
//!      When `lower_damage_batch_base` and `w9_damage_modifiers::lower_damage_batch_w9`
//!      both reject with `"scoped damage lacks its checked source or has extra targets"`
//!      and `ctx.schema_version >= 6`, dispatch through:
//!      `crate::lowering::w8_inst_scoped_damage::parse_scoped_damage_v6(ctx.schema_version, map, ctx.has_capability("damage.source.stack_current_or_lki"))`
//!      and convert each returned `ScopedDamageV6Spec` variant into the corresponding
//!      multi-target / split-amount / event-source `Operation` once runtime support lands:
//!      - `ScopedDamageV6Spec::FixedTargetRole` (31 findings incl. 2 modal: *Conduct Electricity*, *Arc Trail*, *Drakuseth, Maw of Flames*, *Punish the Enemy*, *Summon: Kujata*, *Cast into the Fire*, *Prismari Charm*, *Wrap in Flames*, *Explosive Welcome*)
//!      - `ScopedDamageV6Spec::FixedTargetController` (19 findings: *Granger Guildmage*, *Goblin Artillery*, *Fireslinger*, *Neonate's Rush*, *Chandra's Outrage*)
//!      - `ScopedDamageV6Spec::TargetAndControlledCreatures` (3 findings: *Bonfire of the Damned*, *Lavalanche*, *Radiating Lightning*)
//!      - `ScopedDamageV6Spec::GroupedScoped` (12 findings incl. 1 modal: *Chandra, Bold Pyromancer*, *Simoon*, *Chandra's Flame Wave*, *Star of Extinction*, *Extinguisher Battleship*, *Explosive Getaway*, *Ashling's Command*)
//!      - `ScopedDamageV6Spec::EventSourceEachOpponent` (8 findings: *Amarant Coral*, *Grenzo's Ruffians*, *Hydra Omnivore*, *U.S.S. Prometheus, Prototype*, *Super State*, *Kediss, Emberclaw Familiar*, *Reaver Titan*, *Ingris Stingerquill*)
//!      - `ScopedDamageV6Spec::SiblingTargetedEachOpponent` (1 finding: *Thundering Raiju*)
//! 3. In `rust/rules-runtime/src/game/lowering/w9_damage_modifiers.rs` (`lower_damage_batch_w9`):
//!      Delegate `fixed_target_role_damage`, `fixed_target_controller_damage`,
//!      `target_and_controlled_creatures_version`, `groups` with `target_player` or
//!      sibling-targeted sequences, and `event_damage_source` `damage_each_opponent`
//!      to `crate::lowering::w8_inst_scoped_damage` before emitting the fallback error.
//!
//! Wave 8E additive zero-compile submodule for `"scoped damage lacks its checked source or has extra targets"`.
//!
//! Strictness guarantees:
//! - Every typed spec carries `#[serde(deny_unknown_fields)]`.
//! - Every public parser entrypoint enforces `schema_version >= 6` (`MIN_W8_SCHEMA_VERSION`).
//! - Zero `todo!`, zero `unimplemented!`, zero card-name dispatch, zero no-op fallbacks.
//! - Mined from `np_project_v6_wave7_final/results.jsonl` (73 cards / 74 findings) joined
//!   with `corpus_enriched_jsonl` (0 missing abilities).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_bool, exact_nonempty_str, exact_str, exact_u32,
    exact_keys as has_exact_keys,
};

fn require_keys(map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    for key in expected {
        if !map.contains_key(*key) {
            return Err(LoweringError::native(format!(
                "missing required key `{key}`"
            )));
        }
    }
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(LoweringError::native(format!("unexpected key `{key}`")));
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Constants & gating
// ---------------------------------------------------------------------------

pub(crate) const MIN_W8_SCHEMA_VERSION: u16 = 6;
pub(crate) const STACK_SOURCE_CAPABILITY: &str = "damage.source.stack_current_or_lki";
pub(crate) const SOURCE_SELF_TOKEN: &str = "$source";
pub(crate) const TARGET_0_TOKEN: &str = "$target.0";

fn require_schema_v6(schema_version: u16, feature: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{feature} requires schema version {MIN_W8_SCHEMA_VERSION}+ (got {schema_version})"
        )));
    }
    Ok(())
}

fn require_stack_source_cap(has_cap: bool, feature: &str) -> LoweringResult<()> {
    if !has_cap {
        return Err(LoweringError::native(format!(
            "{feature} requires capability `{STACK_SOURCE_CAPABILITY}`"
        )));
    }
    Ok(())
}

fn require_source_token(map: &Map<String, Value>, feature: &str) -> LoweringResult<String> {
    let val = map
        .get("source")
        .ok_or_else(|| LoweringError::native(format!("{feature} missing `source`")))?;
    let src = exact_str(val, "source")?;
    if src != SOURCE_SELF_TOKEN {
        return Err(LoweringError::native(format!(
            "{feature} expected source `{SOURCE_SELF_TOKEN}`, got `{src}`"
        )));
    }
    Ok(src.to_owned())
}

fn parse_u32_vec(value: &Value, label: &str) -> LoweringResult<Vec<u32>> {
    let arr = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array of integers")))?;
    if arr.is_empty() {
        return Err(LoweringError::native(format!("{label} must be non-empty")));
    }
    let mut out = Vec::with_capacity(arr.len());
    for (idx, item) in arr.iter().enumerate() {
        out.push(exact_u32(item, &format!("{label}[{idx}]"))?);
    }
    Ok(out)
}

fn parse_optional_nonempty_str(
    map: &Map<String, Value>,
    key: &str,
) -> LoweringResult<Option<String>> {
    match map.get(key) {
        None | Some(Value::Null) => Ok(None),
        Some(v) => Ok(Some(exact_nonempty_str(v, key)?.to_owned())),
    }
}

fn require_optional_bool_true(map: &Map<String, Value>, key: &str) -> LoweringResult<bool> {
    match map.get(key) {
        None => Ok(false),
        Some(v) => {
            let b = exact_bool(v, key)?;
            if !b {
                return Err(LoweringError::native(format!(
                    "`{key}` when present must be `true`"
                )));
            }
            Ok(true)
        }
    }
}

// ---------------------------------------------------------------------------
// Shared amount representation
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum ScopedDamageAmount {
    FixedPositive(u32),
    CastXEffectAmount {
        schema_version: u32,
        coefficient: u32,
    },
    CommittedEventAmount {
        schema_version: u32,
        coefficient: u32,
    },
    PublicQueryEffectAmount {
        schema_version: Option<u32>,
        binding_id: Option<String>,
        coefficient: u32,
        quantity: Value,
    },
}

fn parse_scoped_damage_amount(value: &Value, label: &str) -> LoweringResult<ScopedDamageAmount> {
    if value.is_u64() {
        let amount = exact_u32(value, label)?;
        if amount == 0 {
            return Err(LoweringError::native(format!("{label} must be positive")));
        }
        return Ok(ScopedDamageAmount::FixedPositive(amount));
    }
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be integer or object")))?;
    let kind = exact_str(
        obj.get("kind")
            .ok_or_else(|| LoweringError::native(format!("{label}.kind is required")))?,
        &format!("{label}.kind"),
    )?;
    match kind {
        "cast_x_effect_amount" => {
            require_keys(obj, &["schema_version", "kind", "coefficient"])?;
            let schema_version =
                exact_u32(obj.get("schema_version").unwrap(), "amount.schema_version")?;
            if schema_version != 1 {
                return Err(LoweringError::native(format!(
                    "{label}.schema_version must be 1 for cast_x_effect_amount"
                )));
            }
            let coefficient = exact_u32(obj.get("coefficient").unwrap(), "amount.coefficient")?;
            if coefficient == 0 {
                return Err(LoweringError::native(format!(
                    "{label}.coefficient must be positive"
                )));
            }
            Ok(ScopedDamageAmount::CastXEffectAmount {
                schema_version,
                coefficient,
            })
        }
        "scalar_effect_amount" => {
            require_keys(
                obj,
                &[
                    "schema_version",
                    "kind",
                    "origin",
                    "coefficient",
                    "binding_id",
                    "characteristic",
                    "history_fact",
                ],
            )?;
            let schema_version =
                exact_u32(obj.get("schema_version").unwrap(), "amount.schema_version")?;
            if schema_version != 1 {
                return Err(LoweringError::native(format!(
                    "{label}.schema_version must be 1 for scalar_effect_amount"
                )));
            }
            let origin = exact_str(obj.get("origin").unwrap(), "amount.origin")?;
            if origin != "committed_event_amount" {
                return Err(LoweringError::native(format!(
                    "{label}.origin must be `committed_event_amount`, got `{origin}`"
                )));
            }
            for null_key in ["binding_id", "characteristic", "history_fact"] {
                if !obj.get(null_key).unwrap().is_null() {
                    return Err(LoweringError::native(format!(
                        "{label}.{null_key} must be null for committed_event_amount"
                    )));
                }
            }
            let coefficient = exact_u32(obj.get("coefficient").unwrap(), "amount.coefficient")?;
            if coefficient == 0 {
                return Err(LoweringError::native(format!(
                    "{label}.coefficient must be positive"
                )));
            }
            Ok(ScopedDamageAmount::CommittedEventAmount {
                schema_version,
                coefficient,
            })
        }
        "public_query_effect_amount" => {
            let schema_version = if obj.contains_key("schema_version") {
                if obj.contains_key("binding_id") {
                    require_keys(
                        obj,
                        &[
                            "schema_version",
                            "binding_id",
                            "coefficient",
                            "kind",
                            "quantity",
                        ],
                    )?;
                } else {
                    require_keys(obj, &["schema_version", "coefficient", "kind", "quantity"])?;
                }
                let sv = exact_u32(obj.get("schema_version").unwrap(), "amount.schema_version")?;
                if !matches!(sv, 1 | 2) {
                    return Err(LoweringError::native(format!(
                        "{label}.schema_version must be 1 or 2 for public_query_effect_amount (got {sv})"
                    )));
                }
                Some(sv)
            } else {
                require_keys(obj, &["binding_id", "coefficient", "kind", "quantity"])?;
                None
            };
            let binding_id = obj
                .get("binding_id")
                .map(|v| exact_nonempty_str(v, "amount.binding_id").map(str::to_owned))
                .transpose()?;
            let coefficient = exact_u32(obj.get("coefficient").unwrap(), "amount.coefficient")?;
            if coefficient == 0 {
                return Err(LoweringError::native(format!(
                    "{label}.coefficient must be positive"
                )));
            }
            let quantity = obj.get("quantity").unwrap().clone();
            if !quantity.is_object() {
                return Err(LoweringError::native(format!(
                    "{label}.quantity must be an object"
                )));
            }
            Ok(ScopedDamageAmount::PublicQueryEffectAmount {
                schema_version,
                binding_id,
                coefficient,
                quantity,
            })
        }
        other => Err(LoweringError::native(format!(
            "{label}.kind `{other}` is unsupported in scoped damage v6"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Family 1: fixed_target_role_damage (31 findings incl. 2 modal)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct FixedTargetRoleDamageRider {
    pub(crate) schema_version: u32,
    pub(crate) amounts: Vec<u32>,
    pub(crate) minimums: Vec<u32>,
    pub(crate) maximums: Vec<u32>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct FixedTargetRoleDamageSpec {
    pub(crate) source: String,
    pub(crate) total_amount: u32,
    pub(crate) rider: FixedTargetRoleDamageRider,
}

impl FixedTargetRoleDamageSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.source != SOURCE_SELF_TOKEN {
            return Err(LoweringError::native(
                "fixed_target_role_damage source must be `$source`",
            ));
        }
        let r = &self.rider;
        let len = r.amounts.len();
        if len == 0 || r.minimums.len() != len || r.maximums.len() != len {
            return Err(LoweringError::native(
                "fixed_target_role_damage arrays must be non-empty and equal length",
            ));
        }
        match r.schema_version {
            1 if len < 2 => {
                return Err(LoweringError::native(
                    "fixed_target_role_damage schema_version 1 requires at least 2 roles",
                ));
            }
            2 if len != 1 => {
                return Err(LoweringError::native(
                    "fixed_target_role_damage schema_version 2 requires exactly 1 role",
                ));
            }
            1 | 2 => {}
            v => {
                return Err(LoweringError::native(format!(
                    "fixed_target_role_damage unsupported schema_version {v}"
                )));
            }
        }
        let mut computed_total: u64 = 0;
        for i in 0..len {
            let amt = r.amounts[i];
            let min = r.minimums[i];
            let max = r.maximums[i];
            if amt == 0 {
                return Err(LoweringError::native(format!(
                    "fixed_target_role_damage amounts[{i}] must be positive"
                )));
            }
            if max == 0 || min > max {
                return Err(LoweringError::native(format!(
                    "fixed_target_role_damage role {i} has invalid bounds [{min}, {max}]"
                )));
            }
            computed_total = computed_total
                .checked_add((amt as u64) * (max as u64))
                .ok_or_else(|| LoweringError::native("fixed_target_role_damage total overflow"))?;
        }
        if computed_total != self.total_amount as u64 {
            return Err(LoweringError::native(format!(
                "fixed_target_role_damage total_amount {} does not match sum(amounts[i]*maximums[i]) = {computed_total}",
                self.total_amount
            )));
        }
        Ok(())
    }
}

pub(crate) fn parse_fixed_target_role_damage(
    schema_version: u16,
    map: &Map<String, Value>,
    has_stack_source_cap: bool,
) -> LoweringResult<FixedTargetRoleDamageSpec> {
    require_schema_v6(schema_version, "fixed_target_role_damage")?;
    require_stack_source_cap(has_stack_source_cap, "fixed_target_role_damage")?;
    require_keys(map, &["op", "source", "amount", "fixed_target_role_damage"])?;
    if exact_str(map.get("op").unwrap(), "op")? != "damage_fixed_set" {
        return Err(LoweringError::native(
            "fixed_target_role_damage requires op `damage_fixed_set`",
        ));
    }
    let source = require_source_token(map, "fixed_target_role_damage")?;
    let total_amount = exact_u32(map.get("amount").unwrap(), "amount")?;
    let rider_obj = map
        .get("fixed_target_role_damage")
        .unwrap()
        .as_object()
        .ok_or_else(|| LoweringError::native("fixed_target_role_damage must be an object"))?;
    require_keys(
        rider_obj,
        &["schema_version", "amounts", "minimums", "maximums"],
    )?;
    let rider = FixedTargetRoleDamageRider {
        schema_version: exact_u32(
            rider_obj.get("schema_version").unwrap(),
            "fixed_target_role_damage.schema_version",
        )?,
        amounts: parse_u32_vec(
            rider_obj.get("amounts").unwrap(),
            "fixed_target_role_damage.amounts",
        )?,
        minimums: parse_u32_vec(
            rider_obj.get("minimums").unwrap(),
            "fixed_target_role_damage.minimums",
        )?,
        maximums: parse_u32_vec(
            rider_obj.get("maximums").unwrap(),
            "fixed_target_role_damage.maximums",
        )?,
    };
    let spec = FixedTargetRoleDamageSpec {
        source,
        total_amount,
        rider,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Family 2: fixed_target_controller_damage (19 findings)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum ControllerDamageRecipient {
    TargetController,
    DamagedCreatureController,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct FixedTargetControllerDamageRider {
    pub(crate) schema_version: u32,
    pub(crate) target_amount: u32,
    pub(crate) controller_amount: u32,
    pub(crate) recipient: Option<ControllerDamageRecipient>,
    pub(crate) damaged_object: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct FixedTargetControllerDamageSpec {
    pub(crate) source: String,
    pub(crate) total_amount: u32,
    pub(crate) rider: FixedTargetControllerDamageRider,
}

impl FixedTargetControllerDamageSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.source != SOURCE_SELF_TOKEN {
            return Err(LoweringError::native(
                "fixed_target_controller_damage source must be `$source`",
            ));
        }
        let r = &self.rider;
        if r.target_amount == 0 || r.controller_amount == 0 {
            return Err(LoweringError::native(
                "fixed_target_controller_damage target_amount and controller_amount must be positive",
            ));
        }
        let sum = (r.target_amount as u64) + (r.controller_amount as u64);
        if sum != self.total_amount as u64 {
            return Err(LoweringError::native(format!(
                "fixed_target_controller_damage total_amount {} != target_amount {} + controller_amount {}",
                self.total_amount, r.target_amount, r.controller_amount
            )));
        }
        match (r.schema_version, r.recipient, r.damaged_object.as_deref()) {
            (1, None, None) => Ok(()),
            (2, Some(ControllerDamageRecipient::TargetController), None) => Ok(()),
            (
                3,
                Some(ControllerDamageRecipient::DamagedCreatureController),
                Some("$event.damaged_permanent"),
            ) => Ok(()),
            (v, rec, obj) => Err(LoweringError::native(format!(
                "fixed_target_controller_damage invalid (schema_version={v}, recipient={rec:?}, damaged_object={obj:?})"
            ))),
        }
    }
}

pub(crate) fn parse_fixed_target_controller_damage(
    schema_version: u16,
    map: &Map<String, Value>,
    has_stack_source_cap: bool,
) -> LoweringResult<FixedTargetControllerDamageSpec> {
    require_schema_v6(schema_version, "fixed_target_controller_damage")?;
    require_stack_source_cap(has_stack_source_cap, "fixed_target_controller_damage")?;
    require_keys(
        map,
        &["op", "source", "amount", "fixed_target_controller_damage"],
    )?;
    if exact_str(map.get("op").unwrap(), "op")? != "damage_fixed_set" {
        return Err(LoweringError::native(
            "fixed_target_controller_damage requires op `damage_fixed_set`",
        ));
    }
    let source = require_source_token(map, "fixed_target_controller_damage")?;
    let total_amount = exact_u32(map.get("amount").unwrap(), "amount")?;
    let rider_obj = map
        .get("fixed_target_controller_damage")
        .unwrap()
        .as_object()
        .ok_or_else(|| LoweringError::native("fixed_target_controller_damage must be an object"))?;
    let rider_sv = exact_u32(
        rider_obj
            .get("schema_version")
            .ok_or_else(|| LoweringError::native("rider.schema_version missing"))?,
        "fixed_target_controller_damage.schema_version",
    )?;
    let (recipient, damaged_object) = match rider_sv {
        1 => {
            require_keys(
                rider_obj,
                &["schema_version", "target_amount", "controller_amount"],
            )?;
            (None, None)
        }
        2 => {
            require_keys(
                rider_obj,
                &[
                    "schema_version",
                    "target_amount",
                    "controller_amount",
                    "recipient",
                ],
            )?;
            let raw = exact_str(
                rider_obj.get("recipient").unwrap(),
                "fixed_target_controller_damage.recipient",
            )?;
            if raw != "target_controller" {
                return Err(LoweringError::native(format!(
                    "fixed_target_controller_damage.recipient unsupported value `{raw}`"
                )));
            }
            (Some(ControllerDamageRecipient::TargetController), None)
        }
        3 => {
            require_keys(
                rider_obj,
                &[
                    "schema_version",
                    "target_amount",
                    "controller_amount",
                    "recipient",
                    "damaged_object",
                ],
            )?;
            let raw = exact_str(
                rider_obj.get("recipient").unwrap(),
                "fixed_target_controller_damage.recipient",
            )?;
            if raw != "damaged_creature_controller" {
                return Err(LoweringError::native(format!(
                    "fixed_target_controller_damage.recipient unsupported value `{raw}`"
                )));
            }
            let obj = exact_str(
                rider_obj.get("damaged_object").unwrap(),
                "fixed_target_controller_damage.damaged_object",
            )?;
            if obj != "$event.damaged_permanent" {
                return Err(LoweringError::native(format!(
                    "fixed_target_controller_damage.damaged_object unsupported value `{obj}`"
                )));
            }
            (
                Some(ControllerDamageRecipient::DamagedCreatureController),
                Some(obj.to_owned()),
            )
        }
        other => {
            return Err(LoweringError::native(format!(
                "fixed_target_controller_damage unsupported schema_version {other}"
            )));
        }
    };
    let spec = FixedTargetControllerDamageSpec {
        source,
        total_amount,
        rider: FixedTargetControllerDamageRider {
            schema_version: rider_sv,
            target_amount: exact_u32(
                rider_obj.get("target_amount").unwrap(),
                "fixed_target_controller_damage.target_amount",
            )?,
            controller_amount: exact_u32(
                rider_obj.get("controller_amount").unwrap(),
                "fixed_target_controller_damage.controller_amount",
            )?,
            recipient,
            damaged_object,
        },
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Family 3: target_and_controlled_creatures_version (3 findings)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct TargetAndControlledCreaturesSpec {
    pub(crate) source: String,
    pub(crate) version: u32,
    pub(crate) primary_amount: ScopedDamageAmount,
    pub(crate) creature_amount: Option<u32>,
}

impl TargetAndControlledCreaturesSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.source != SOURCE_SELF_TOKEN {
            return Err(LoweringError::native(
                "target_and_controlled_creatures source must be `$source`",
            ));
        }
        match self.version {
            1 => {
                if self.creature_amount.is_some() {
                    return Err(LoweringError::native(
                        "target_and_controlled_creatures v1 forbids `creature_amount`",
                    ));
                }
                match self.primary_amount {
                    ScopedDamageAmount::CastXEffectAmount { .. }
                    | ScopedDamageAmount::FixedPositive(_) => Ok(()),
                    _ => Err(LoweringError::native(
                        "target_and_controlled_creatures v1 requires fixed or cast_x_effect_amount",
                    )),
                }
            }
            2 => {
                match self.creature_amount {
                    Some(c) if c > 0 => {}
                    _ => {
                        return Err(LoweringError::native(
                            "target_and_controlled_creatures v2 requires positive `creature_amount`",
                        ));
                    }
                }
                match self.primary_amount {
                    ScopedDamageAmount::FixedPositive(_) => Ok(()),
                    _ => Err(LoweringError::native(
                        "target_and_controlled_creatures v2 requires positive integer `amount`",
                    )),
                }
            }
            other => Err(LoweringError::native(format!(
                "target_and_controlled_creatures unsupported version {other}"
            ))),
        }
    }
}

pub(crate) fn parse_target_and_controlled_creatures(
    schema_version: u16,
    map: &Map<String, Value>,
    has_stack_source_cap: bool,
) -> LoweringResult<TargetAndControlledCreaturesSpec> {
    require_schema_v6(schema_version, "target_and_controlled_creatures")?;
    require_stack_source_cap(has_stack_source_cap, "target_and_controlled_creatures")?;
    if exact_str(
        map.get("op")
            .ok_or_else(|| LoweringError::native("op missing"))?,
        "op",
    )? != "damage_fixed_set"
    {
        return Err(LoweringError::native(
            "target_and_controlled_creatures requires op `damage_fixed_set`",
        ));
    }
    let version = exact_u32(
        map.get("target_and_controlled_creatures_version")
            .ok_or_else(|| {
                LoweringError::native("target_and_controlled_creatures_version missing")
            })?,
        "target_and_controlled_creatures_version",
    )?;
    let creature_amount = match version {
        1 => {
            require_keys(
                map,
                &[
                    "op",
                    "source",
                    "amount",
                    "target_and_controlled_creatures_version",
                ],
            )?;
            None
        }
        2 => {
            require_keys(
                map,
                &[
                    "op",
                    "source",
                    "amount",
                    "creature_amount",
                    "target_and_controlled_creatures_version",
                ],
            )?;
            Some(exact_u32(
                map.get("creature_amount").unwrap(),
                "creature_amount",
            )?)
        }
        other => {
            return Err(LoweringError::native(format!(
                "target_and_controlled_creatures unsupported version {other}"
            )));
        }
    };
    let spec = TargetAndControlledCreaturesSpec {
        source: require_source_token(map, "target_and_controlled_creatures")?,
        version,
        primary_amount: parse_scoped_damage_amount(map.get("amount").unwrap(), "amount")?,
        creature_amount,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Family 4: damage_fixed_set with groups alongside targets (12 findings)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum DamageGroupRecipient {
    TargetPlayer {
        schema_version: u32,
        target: String,
    },
    Players {
        relation: String,
    },
    Permanents {
        controller_relation: String,
        target_controller: Option<String>,
        query: Value,
    },
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct GroupedScopedDamageSpec {
    pub(crate) source: String,
    pub(crate) amount: ScopedDamageAmount,
    pub(crate) groups: Vec<DamageGroupRecipient>,
}

impl GroupedScopedDamageSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.source != SOURCE_SELF_TOKEN {
            return Err(LoweringError::native(
                "grouped scoped damage source must be `$source`",
            ));
        }
        if self.groups.is_empty() || self.groups.len() > 2 {
            return Err(LoweringError::native(
                "grouped scoped damage requires 1 or 2 groups",
            ));
        }
        for group in &self.groups {
            match group {
                DamageGroupRecipient::TargetPlayer {
                    schema_version,
                    target,
                } => {
                    if *schema_version != 1 || target != TARGET_0_TOKEN {
                        return Err(LoweringError::native(
                            "target_player group requires schema_version=1 and target=`$target.0`",
                        ));
                    }
                }
                DamageGroupRecipient::Players { relation } => {
                    if relation.is_empty() {
                        return Err(LoweringError::native(
                            "players group relation must be non-empty",
                        ));
                    }
                }
                DamageGroupRecipient::Permanents {
                    controller_relation,
                    target_controller,
                    query,
                } => {
                    if !query.is_object() {
                        return Err(LoweringError::native(
                            "permanents group query must be an object",
                        ));
                    }
                    match controller_relation.as_str() {
                        "any" if target_controller.is_none() => {}
                        "target_player"
                            if target_controller.is_none()
                                || target_controller.as_deref() == Some(TARGET_0_TOKEN) => {}
                        other => {
                            return Err(LoweringError::native(format!(
                                "permanents group unsupported controller_relation `{other}` with target_controller={target_controller:?}"
                            )));
                        }
                    }
                }
            }
        }
        Ok(())
    }
}

pub(crate) fn parse_grouped_scoped_damage(
    schema_version: u16,
    map: &Map<String, Value>,
    has_stack_source_cap: bool,
) -> LoweringResult<GroupedScopedDamageSpec> {
    require_schema_v6(schema_version, "grouped_scoped_damage")?;
    require_stack_source_cap(has_stack_source_cap, "grouped_scoped_damage")?;
    require_keys(map, &["op", "source", "amount", "groups"])?;
    if exact_str(map.get("op").unwrap(), "op")? != "damage_fixed_set" {
        return Err(LoweringError::native(
            "grouped_scoped_damage requires op `damage_fixed_set`",
        ));
    }
    let raw_groups =
        map.get("groups").unwrap().as_array().ok_or_else(|| {
            LoweringError::native("grouped_scoped_damage.groups must be an array")
        })?;
    let mut groups = Vec::with_capacity(raw_groups.len());
    for (idx, item) in raw_groups.iter().enumerate() {
        let g = item
            .as_object()
            .ok_or_else(|| LoweringError::native(format!("groups[{idx}] must be an object")))?;
        let kind = exact_str(
            g.get("kind")
                .ok_or_else(|| LoweringError::native(format!("groups[{idx}].kind missing")))?,
            &format!("groups[{idx}].kind"),
        )?;
        match kind {
            "target_player" => {
                require_keys(g, &["kind", "schema_version", "target"])?;
                groups.push(DamageGroupRecipient::TargetPlayer {
                    schema_version: exact_u32(
                        g.get("schema_version").unwrap(),
                        &format!("groups[{idx}].schema_version"),
                    )?,
                    target: exact_str(g.get("target").unwrap(), &format!("groups[{idx}].target"))?
                        .to_owned(),
                });
            }
            "players" => {
                require_keys(g, &["kind", "relation"])?;
                groups.push(DamageGroupRecipient::Players {
                    relation: exact_nonempty_str(
                        g.get("relation").unwrap(),
                        &format!("groups[{idx}].relation"),
                    )?
                    .to_owned(),
                });
            }
            "permanents" => {
                require_keys(
                    g,
                    &["kind", "controller_relation", "target_controller", "query"],
                )?;
                groups.push(DamageGroupRecipient::Permanents {
                    controller_relation: exact_nonempty_str(
                        g.get("controller_relation").unwrap(),
                        &format!("groups[{idx}].controller_relation"),
                    )?
                    .to_owned(),
                    target_controller: parse_optional_nonempty_str(g, "target_controller")?,
                    query: g.get("query").unwrap().clone(),
                });
            }
            other => {
                return Err(LoweringError::native(format!(
                    "groups[{idx}].kind `{other}` is unsupported in grouped_scoped_damage"
                )));
            }
        }
    }
    let spec = GroupedScopedDamageSpec {
        source: require_source_token(map, "grouped_scoped_damage")?,
        amount: parse_scoped_damage_amount(map.get("amount").unwrap(), "amount")?,
        groups,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Family 5: damage_each_opponent with event_damage_source (8 findings)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) enum EventDamageSourceKind {
    #[serde(rename = "damage.dealt")]
    DamageDealt,
    #[serde(rename = "damage.received")]
    DamageReceived,
    #[serde(rename = "creature.attacks")]
    CreatureAttacks,
    #[serde(rename = "permanent.tap")]
    PermanentTap,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct EventDamageSourceSpec {
    pub(crate) schema_version: u32,
    pub(crate) kind: String,
    pub(crate) event: EventDamageSourceKind,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum CombatDealerScope {
    OriginalSelf,
    EnchantedCreature,
    Commander,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct EventSourceEachOpponentDamageSpec {
    pub(crate) source: EventDamageSourceSpec,
    pub(crate) amount: ScopedDamageAmount,
    pub(crate) exclude_original_damaged_player: bool,
    pub(crate) combat_dealer_scope: Option<CombatDealerScope>,
}

impl EventSourceEachOpponentDamageSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.source.schema_version != 1 || self.source.kind != "event_damage_source" {
            return Err(LoweringError::native(
                "event_damage_source requires schema_version=1 and kind=`event_damage_source`",
            ));
        }
        match self.source.event {
            EventDamageSourceKind::DamageDealt => {
                if !self.exclude_original_damaged_player {
                    return Err(LoweringError::native(
                        "damage.dealt event_damage_source requires exclude_original_damaged_player=true",
                    ));
                }
                if !matches!(self.amount, ScopedDamageAmount::CommittedEventAmount { .. }) {
                    return Err(LoweringError::native(
                        "damage.dealt event_damage_source requires committed_event_amount",
                    ));
                }
                if self.combat_dealer_scope.is_none() {
                    return Err(LoweringError::native(
                        "damage.dealt event_damage_source requires combat_dealer_scope",
                    ));
                }
                Ok(())
            }
            EventDamageSourceKind::DamageReceived => {
                if self.exclude_original_damaged_player || self.combat_dealer_scope.is_some() {
                    return Err(LoweringError::native(
                        "damage.received event_damage_source forbids combat damage dealer flags",
                    ));
                }
                if !matches!(self.amount, ScopedDamageAmount::CommittedEventAmount { .. }) {
                    return Err(LoweringError::native(
                        "damage.received event_damage_source requires committed_event_amount",
                    ));
                }
                Ok(())
            }
            EventDamageSourceKind::CreatureAttacks | EventDamageSourceKind::PermanentTap => {
                if self.exclude_original_damaged_player || self.combat_dealer_scope.is_some() {
                    return Err(LoweringError::native(
                        "creature.attacks/permanent.tap event_damage_source forbids combat damage dealer flags",
                    ));
                }
                if !matches!(self.amount, ScopedDamageAmount::FixedPositive(_)) {
                    return Err(LoweringError::native(
                        "creature.attacks/permanent.tap event_damage_source requires fixed positive amount",
                    ));
                }
                Ok(())
            }
        }
    }
}

pub(crate) fn parse_event_source_each_opponent_damage(
    schema_version: u16,
    map: &Map<String, Value>,
    has_stack_source_cap: bool,
) -> LoweringResult<EventSourceEachOpponentDamageSpec> {
    require_schema_v6(schema_version, "event_source_each_opponent_damage")?;
    require_stack_source_cap(has_stack_source_cap, "event_source_each_opponent_damage")?;
    if exact_str(
        map.get("op")
            .ok_or_else(|| LoweringError::native("op missing"))?,
        "op",
    )? != "damage_each_opponent"
    {
        return Err(LoweringError::native(
            "event_source_each_opponent_damage requires op `damage_each_opponent`",
        ));
    }
    let src_obj = map
        .get("source")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native("source must be an event_damage_source object"))?;
    require_keys(src_obj, &["schema_version", "kind", "event"])?;
    let event = match exact_str(src_obj.get("event").unwrap(), "source.event")? {
        "damage.dealt" => EventDamageSourceKind::DamageDealt,
        "damage.received" => EventDamageSourceKind::DamageReceived,
        "creature.attacks" => EventDamageSourceKind::CreatureAttacks,
        "permanent.tap" => EventDamageSourceKind::PermanentTap,
        other => {
            return Err(LoweringError::native(format!(
                "source.event `{other}` is unsupported in event_damage_source"
            )));
        }
    };
    let source = EventDamageSourceSpec {
        schema_version: exact_u32(
            src_obj.get("schema_version").unwrap(),
            "source.schema_version",
        )?,
        kind: exact_str(src_obj.get("kind").unwrap(), "source.kind")?.to_owned(),
        event,
    };
    let amount = parse_scoped_damage_amount(
        map.get("amount")
            .ok_or_else(|| LoweringError::native("amount missing"))?,
        "amount",
    )?;
    let (exclude_original_damaged_player, combat_dealer_scope) = match source.event {
        EventDamageSourceKind::DamageDealt => {
            let orig_self = require_optional_bool_true(map, "original_self_combat_dealer")?;
            let enchanted = require_optional_bool_true(map, "enchanted_combat_dealer")?;
            let exclude = require_optional_bool_true(map, "exclude_original_damaged_player")?;
            if orig_self && enchanted {
                return Err(LoweringError::native(
                    "damage.dealt cannot set both original_self_combat_dealer and enchanted_combat_dealer",
                ));
            }
            if orig_self {
                require_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "amount",
                        "exclude_original_damaged_player",
                        "original_self_combat_dealer",
                    ],
                )?;
                (exclude, Some(CombatDealerScope::OriginalSelf))
            } else if enchanted {
                require_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "amount",
                        "exclude_original_damaged_player",
                        "enchanted_combat_dealer",
                    ],
                )?;
                (exclude, Some(CombatDealerScope::EnchantedCreature))
            } else {
                require_keys(
                    map,
                    &["op", "source", "amount", "exclude_original_damaged_player"],
                )?;
                (exclude, Some(CombatDealerScope::Commander))
            }
        }
        EventDamageSourceKind::DamageReceived
        | EventDamageSourceKind::CreatureAttacks
        | EventDamageSourceKind::PermanentTap => {
            require_keys(map, &["op", "source", "amount"])?;
            (false, None)
        }
    };
    let spec = EventSourceEachOpponentDamageSpec {
        source,
        amount,
        exclude_original_damaged_player,
        combat_dealer_scope,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Family 6: damage_each_opponent with $source & sibling target (1 finding)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SiblingTargetedEachOpponentDamageSpec {
    pub(crate) source: String,
    pub(crate) amount: ScopedDamageAmount,
}

impl SiblingTargetedEachOpponentDamageSpec {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.source != SOURCE_SELF_TOKEN {
            return Err(LoweringError::native(
                "sibling_targeted_each_opponent source must be `$source`",
            ));
        }
        match &self.amount {
            ScopedDamageAmount::PublicQueryEffectAmount {
                schema_version,
                binding_id,
                coefficient,
                quantity,
            } if schema_version.is_none_or(|sv| matches!(sv, 1 | 2))
                && binding_id.as_deref().is_none_or(|b| !b.is_empty())
                && *coefficient > 0
                && quantity.is_object() =>
            {
                Ok(())
            }
            _ => Err(LoweringError::native(
                "sibling_targeted_each_opponent requires public_query_effect_amount with positive coefficient",
            )),
        }
    }
}

pub(crate) fn parse_sibling_targeted_each_opponent_damage(
    schema_version: u16,
    map: &Map<String, Value>,
    has_stack_source_cap: bool,
) -> LoweringResult<SiblingTargetedEachOpponentDamageSpec> {
    require_schema_v6(schema_version, "sibling_targeted_each_opponent")?;
    require_stack_source_cap(has_stack_source_cap, "sibling_targeted_each_opponent")?;
    require_keys(map, &["op", "source", "amount"])?;
    if exact_str(map.get("op").unwrap(), "op")? != "damage_each_opponent" {
        return Err(LoweringError::native(
            "sibling_targeted_each_opponent requires op `damage_each_opponent`",
        ));
    }
    let spec = SiblingTargetedEachOpponentDamageSpec {
        source: require_source_token(map, "sibling_targeted_each_opponent")?,
        amount: parse_scoped_damage_amount(map.get("amount").unwrap(), "amount")?,
    };
    spec.validate()?;
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Unified v6 dispatcher
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub(crate) enum ScopedDamageV6Spec {
    FixedTargetRole(FixedTargetRoleDamageSpec),
    FixedTargetController(FixedTargetControllerDamageSpec),
    TargetAndControlledCreatures(TargetAndControlledCreaturesSpec),
    GroupedScoped(GroupedScopedDamageSpec),
    EventSourceEachOpponent(EventSourceEachOpponentDamageSpec),
    SiblingTargetedEachOpponent(SiblingTargetedEachOpponentDamageSpec),
}

pub(crate) fn parse_scoped_damage_v6(
    schema_version: u16,
    map: &Map<String, Value>,
    has_stack_source_cap: bool,
) -> LoweringResult<ScopedDamageV6Spec> {
    require_schema_v6(schema_version, "scoped_damage_v6")?;
    require_stack_source_cap(has_stack_source_cap, "scoped_damage_v6")?;
    let op = exact_str(
        map.get("op")
            .ok_or_else(|| LoweringError::native("scoped_damage_v6 missing `op`"))?,
        "op",
    )?;
    match op {
        "damage_fixed_set" => {
            if map.contains_key("fixed_target_role_damage") {
                Ok(ScopedDamageV6Spec::FixedTargetRole(
                    parse_fixed_target_role_damage(schema_version, map, has_stack_source_cap)?,
                ))
            } else if map.contains_key("fixed_target_controller_damage") {
                Ok(ScopedDamageV6Spec::FixedTargetController(
                    parse_fixed_target_controller_damage(
                        schema_version,
                        map,
                        has_stack_source_cap,
                    )?,
                ))
            } else if map.contains_key("target_and_controlled_creatures_version") {
                Ok(ScopedDamageV6Spec::TargetAndControlledCreatures(
                    parse_target_and_controlled_creatures(
                        schema_version,
                        map,
                        has_stack_source_cap,
                    )?,
                ))
            } else if map.contains_key("groups") {
                Ok(ScopedDamageV6Spec::GroupedScoped(
                    parse_grouped_scoped_damage(schema_version, map, has_stack_source_cap)?,
                ))
            } else {
                Err(LoweringError::native(
                    "damage_fixed_set has no recognized v6 scoped damage shape",
                ))
            }
        }
        "damage_each_opponent" => {
            if map.get("source").is_some_and(Value::is_object) {
                Ok(ScopedDamageV6Spec::EventSourceEachOpponent(
                    parse_event_source_each_opponent_damage(
                        schema_version,
                        map,
                        has_stack_source_cap,
                    )?,
                ))
            } else if has_exact_keys(map, &["op", "source", "amount"]) {
                Ok(ScopedDamageV6Spec::SiblingTargetedEachOpponent(
                    parse_sibling_targeted_each_opponent_damage(
                        schema_version,
                        map,
                        has_stack_source_cap,
                    )?,
                ))
            } else {
                Err(LoweringError::native(
                    "damage_each_opponent has unexpected keys for scoped_damage_v6",
                ))
            }
        }
        other => Err(LoweringError::native(format!(
            "scoped_damage_v6 unsupported op `{other}`"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(value: Value) -> Map<String, Value> {
        value.as_object().cloned().expect("expected object")
    }

    #[test]
    fn parses_fixed_target_role_damage_v1_and_v2_and_rejects_bad_totals() {
        // Conduct Electricity shape (v1, 2 roles, optional second target)
        let conduct = as_map(json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 8,
            "fixed_target_role_damage": {
                "schema_version": 1,
                "amounts": [6, 2],
                "minimums": [1, 0],
                "maximums": [1, 1]
            }
        }));
        let parsed = parse_scoped_damage_v6(6, &conduct, true).expect("conduct should parse");
        assert!(matches!(parsed, ScopedDamageV6Spec::FixedTargetRole(_)));

        // Drakuseth shape (v1, 2 roles, max=2 on second role => 4*1 + 3*2 = 10)
        let drakuseth = as_map(json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 10,
            "fixed_target_role_damage": {
                "schema_version": 1,
                "amounts": [4, 3],
                "minimums": [1, 0],
                "maximums": [1, 2]
            }
        }));
        assert!(parse_fixed_target_role_damage(6, &drakuseth, true).is_ok());

        // Summon: Kujata shape (v2, 1 role, max=2 => 3*2 = 6)
        let kujata = as_map(json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 6,
            "fixed_target_role_damage": {
                "schema_version": 2,
                "amounts": [3],
                "minimums": [0],
                "maximums": [2]
            }
        }));
        assert!(parse_fixed_target_role_damage(6, &kujata, true).is_ok());

        // Mismatched total rejected
        let bad_sum = as_map(json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 9,
            "fixed_target_role_damage": {
                "schema_version": 1,
                "amounts": [6, 2],
                "minimums": [1, 0],
                "maximums": [1, 1]
            }
        }));
        assert!(parse_fixed_target_role_damage(6, &bad_sum, true).is_err());
    }

    #[test]
    fn parses_fixed_target_controller_damage_v1_and_v2() {
        // Granger Guildmage shape (v1)
        let granger = as_map(json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 2,
            "fixed_target_controller_damage": {
                "schema_version": 1,
                "target_amount": 1,
                "controller_amount": 1
            }
        }));
        let spec = parse_fixed_target_controller_damage(6, &granger, true).expect("granger");
        assert_eq!(spec.rider.recipient, None);

        // Neonate's Rush shape (v2 with target_controller recipient)
        let neonate = as_map(json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 2,
            "fixed_target_controller_damage": {
                "schema_version": 2,
                "target_amount": 1,
                "controller_amount": 1,
                "recipient": "target_controller"
            }
        }));
        let spec2 = parse_fixed_target_controller_damage(6, &neonate, true).expect("neonate");
        assert_eq!(
            spec2.rider.recipient,
            Some(ControllerDamageRecipient::TargetController)
        );
    }

    #[test]
    fn parses_target_and_controlled_creatures_v1_and_v2() {
        let bonfire = as_map(json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": { "schema_version": 1, "kind": "cast_x_effect_amount", "coefficient": 1 },
            "target_and_controlled_creatures_version": 1
        }));
        assert!(parse_target_and_controlled_creatures(6, &bonfire, true).is_ok());

        let radiating = as_map(json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 3,
            "creature_amount": 1,
            "target_and_controlled_creatures_version": 2
        }));
        assert!(parse_target_and_controlled_creatures(6, &radiating, true).is_ok());
    }

    #[test]
    fn parses_grouped_and_event_source_and_sibling_targeted_variants() {
        // Chandra, Bold Pyromancer grouped shape
        let chandra = as_map(json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 10,
            "groups": [
                { "kind": "target_player", "schema_version": 1, "target": "$target.0" },
                { "kind": "permanents", "controller_relation": "target_player", "target_controller": "$target.0", "query": { "zones": ["battlefield"] } }
            ]
        }));
        assert!(matches!(
            parse_scoped_damage_v6(6, &chandra, true).expect("chandra"),
            ScopedDamageV6Spec::GroupedScoped(_)
        ));

        // Amarant Coral combat damage event source
        let amarant = as_map(json!({
            "op": "damage_each_opponent",
            "source": { "schema_version": 1, "kind": "event_damage_source", "event": "damage.dealt" },
            "amount": {
                "schema_version": 1,
                "kind": "scalar_effect_amount",
                "origin": "committed_event_amount",
                "coefficient": 1,
                "binding_id": null,
                "characteristic": null,
                "history_fact": null
            },
            "exclude_original_damaged_player": true,
            "original_self_combat_dealer": true
        }));
        let parsed = parse_event_source_each_opponent_damage(6, &amarant, true).expect("amarant");
        assert_eq!(
            parsed.combat_dealer_scope,
            Some(CombatDealerScope::OriginalSelf)
        );

        // Reaver Titan attack event source
        let reaver = as_map(json!({
            "op": "damage_each_opponent",
            "source": { "schema_version": 1, "kind": "event_damage_source", "event": "creature.attacks" },
            "amount": 5
        }));
        assert!(parse_event_source_each_opponent_damage(6, &reaver, true).is_ok());

        // Thundering Raiju sibling-targeted public query amount (legacy without schema_version)
        let raiju = as_map(json!({
            "op": "damage_each_opponent",
            "source": "$source",
            "amount": {
                "kind": "public_query_effect_amount",
                "binding_id": "front:front:n2:x:4fe2bc93bb9866f0fdfe770c",
                "coefficient": 1,
                "quantity": { "kind": "live_battlefield_quantity" }
            }
        }));
        assert!(parse_sibling_targeted_each_opponent_damage(6, &raiju, true).is_ok());

        // Thundering Raiju corpus v2 shape (with schema_version: 2)
        let raiju_v2 = as_map(json!({
            "op": "damage_each_opponent",
            "source": "$source",
            "amount": {
                "schema_version": 2,
                "kind": "public_query_effect_amount",
                "binding_id": "front:front:n2:x:4fe2bc93bb9866f0fdfe770c",
                "coefficient": 1,
                "quantity": { "schema_version": 2, "kind": "live_battlefield_quantity" }
            }
        }));
        assert!(parse_sibling_targeted_each_opponent_damage(6, &raiju_v2, true).is_ok());

        // Reject unsupported schema_version on public_query_effect_amount
        let raiju_bad_sv = as_map(json!({
            "op": "damage_each_opponent",
            "source": "$source",
            "amount": {
                "schema_version": 3,
                "kind": "public_query_effect_amount",
                "binding_id": "front:front:n2:x:4fe2bc93bb9866f0fdfe770c",
                "coefficient": 1,
                "quantity": { "schema_version": 2, "kind": "live_battlefield_quantity" }
            }
        }));
        assert!(parse_sibling_targeted_each_opponent_damage(6, &raiju_bad_sv, true).is_err());
    }

    #[test]
    fn enforces_schema_v6_gate_capability_and_unknown_key_rejection() {
        let valid = as_map(json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 2,
            "fixed_target_controller_damage": {
                "schema_version": 1,
                "target_amount": 1,
                "controller_amount": 1
            }
        }));
        assert!(parse_scoped_damage_v6(5, &valid, true).is_err());
        assert!(parse_scoped_damage_v6(6, &valid, false).is_err());

        let mut extra_key = valid.clone();
        extra_key.insert("unexpected".to_owned(), json!(true));
        assert!(parse_scoped_damage_v6(6, &extra_key, true).is_err());
    }
}
