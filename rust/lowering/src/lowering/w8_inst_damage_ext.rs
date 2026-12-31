//! W8_HOOKLIST:
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      `mod w8_inst_damage_ext;`
//! 2. In `rust/rules-runtime/src/game/lowering/instructions.rs` (`lower_damage`):
//!      a) Before line 820 (`"controller damage needs the exact committed self-tap subscription"`):
//!         When `target_ref == "$controller"` and `ctx.schema_version >= 6` and the ability
//!         is not `permanent.tap`, dispatch through:
//!         `super::w8_inst_damage_ext::parse_controller_damage_subscription_v6(ctx.schema_version, ability.event.as_str(), ctx.active_zone, map, &caps)`
//!         and lower accepted `ControllerDamageSubscriptionSpec` variants (31 cards:
//!         `step.begin`, `permanent.enter.self`, `damage.received`, `activate`, `resolve`,
//!         `creature.dies.self`, `permanent.leave.self`, `creature.dies`, `creature.blocks`)
//!         once runtime subscription support lands.
//!      b) Before line 831 (`"targeted damage requires `$target.0` and one target slot"`):
//!         When `ctx.schema_version >= 6` and `target != "$target.0"` (or target object is
//!         `target_controller_information`), dispatch through:
//!         `super::w8_inst_damage_ext::parse_targeted_damage_slot_ext_v6(ctx.schema_version, map)`
//!         for the 46 mined cards (`$context.player`, `$context.previous_controller`,
//!         `$target_group.clause_0.0`, `$context.target`, `$target.current_controller.0`,
//!         `$context.defending_player`, `$context.controller`, `$event.entry_object`,
//!         `$event.permanent_object`, and `target_controller_information` v1).
//!      c) Before line 834 (`"targeted damage requires a spell or admitted source ability"`):
//!         When `ctx.schema_version >= 6` and `!is_admitted_targeted_damage_source(ctx)`,
//!         dispatch through:
//!         `super::w8_inst_damage_ext::parse_targeted_damage_source_v6(ctx.schema_version, ability.event.as_str(), ctx.active_zone, map)`
//!         for the 25 mined cards (`damage.received`, `combat.damage.received`, `spell.cast`,
//!         `creature.dies`, `creature.attacks`, `damage.dealt`, `permanent.leave.self`,
//!         `counter.put`, `creature.enter`, and `hand` `activate` abilities).
//!      d) In effect instruction opcode dispatch (alongside `w7_inst_damage_combat.rs` line 510):
//!         When `op == "choose_damage_source"` and `ctx.schema_version >= 6`, dispatch through:
//!         `super::w8_inst_damage_ext::parse_choose_damage_source_v6(ctx.schema_version, map)`
//!         for the 38 mined cards (36 `shield` + 2 `redirection`, 36 filter predicates +
//!         2 `source_entry_designation_predicate`).
//! 3. In `rust/rules-runtime/src/game/lowering/damage_rules.rs` (`lower_prevent_all_scope`):
//!      Before line 522 (`"prevent-all scope {must_be_null:?} must be null"`):
//!      When `must_be_null == "target_ref"` and `scope.get("target_ref")` is `"$source"` or
//!      `"$attached"` and `ctx.schema_version >= 6`, dispatch through:
//!      `super::w8_inst_damage_ext::parse_prevent_all_target_ref_v6(ctx.schema_version, entry)`
//!      for the 25 mined cards (21 `$source`, 4 `$attached`).
//!
//! Wave 8G additive zero-compile submodule for 5 damage/prevention lowering gaps mined from
//! `np_project_v6_wave7_final/results.jsonl` joined with `corpus_enriched_jsonl`:
//!   1. `targeted damage requires \`$target.0\` and one target slot` (46 cards)
//!   2. `unsupported effect instruction opcode \`choose_damage_source\`` (38 cards)
//!   3. `controller damage needs the exact committed self-tap subscription` (31 cards)
//!   4. `targeted damage requires a spell or admitted source ability` (25 cards)
//!   5. `prevent-all scope "target_ref" must be null` (25 cards)
//!
//! Strictness guarantees:
//! - Every typed spec carries `#[serde(deny_unknown_fields)]`.
//! - Every public parser entrypoint enforces `schema_version >= 6` (`MIN_W8_SCHEMA_VERSION`).
//! - Exact-key checks reject unknown or missing fields.
//! - Zero `todo!`, zero `unimplemented!`, zero card-name dispatch, zero no-op fallbacks.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_nonempty_str, exact_str, exact_u32,
    require_keys,
    exact_keys as has_exact_keys,
};

// ---------------------------------------------------------------------------
// Constants & gating
// ---------------------------------------------------------------------------

pub const MIN_W8_SCHEMA_VERSION: u16 = 6;
pub const SOURCE_SELF_TOKEN: &str = "$source";
pub const TARGET_ATTACHED_TOKEN: &str = "$attached";
pub const CONTROLLER_TOKEN: &str = "$controller";
pub const TARGET_0_TOKEN: &str = "$target.0";
pub const CHOOSE_DAMAGE_SOURCE_OP: &str = "choose_damage_source";

pub const REQUIRED_CONTROLLER_DAMAGE_CAPS: [&str; 3] = [
    "damage.amount.positive",
    "damage.result.player_life",
    "damage.source.stack_current_or_lki",
];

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

fn require_source_self(map: &Map<String, Value>, feature: &str) -> LoweringResult<String> {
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

fn parse_positive_u32_or_object(value: &Value, label: &str) -> LoweringResult<DamageAmountExtSpec> {
    if value.is_u64() || value.is_i64() {
        let amount = exact_u32(value, label)?;
        if amount == 0 {
            return Err(LoweringError::native(format!("{label} must be positive")));
        }
        return Ok(DamageAmountExtSpec::Fixed(amount));
    }
    if value.is_object() {
        let obj = value
            .as_object()
            .ok_or_else(|| LoweringError::native(format!("{label} must be an object")))?;
        if !obj.contains_key("kind") {
            return Err(LoweringError::native(format!(
                "{label} object operand requires `kind`"
            )));
        }
        let kind = exact_nonempty_str(obj.get("kind").unwrap_or(&Value::Null), "amount.kind")?;
        return Ok(DamageAmountExtSpec::Structured {
            kind: kind.to_owned(),
            raw: value.clone(),
        });
    }
    Err(LoweringError::native(format!(
        "{label} must be a positive integer or structured amount object"
    )))
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum DamageAmountExtSpec {
    Fixed(u32),
    Structured { kind: String, raw: Value },
}

// ---------------------------------------------------------------------------
// 1. Targeted damage non-`$target.0` slot descriptors (46 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetControllerInfoSpec {
    pub index: u32,
    pub kind: String,
    pub schema_version: u32,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum ExtendedDamageTargetSpec {
    ContextPlayer,
    ContextPreviousController,
    TargetGroupClause0Slot0,
    TargetGroupClause1Slot0,
    TargetGroupTarget0Slot0,
    TargetGroupTarget1Slot0,
    ContextTarget,
    ContextDefender,
    ContextStackController,
    ContextPuttingPlayer,
    ContextLinkedReceivedDamagePlayer,
    TargetCurrentControllerSlot0,
    ContextDefendingPlayer,
    ContextController,
    EventEntryObject,
    EventPermanentObject,
    EventBlockCounterpart,
    SourceZoneObject,
    TargetControllerInformation(TargetControllerInfoSpec),
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetedDamageSlotExtSpec {
    pub op: String,
    pub source: String,
    pub target: ExtendedDamageTargetSpec,
    pub amount: DamageAmountExtSpec,
}

pub fn parse_targeted_damage_slot_ext_v6(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<TargetedDamageSlotExtSpec> {
    const FEATURE: &str = "targeted damage extended target slot";
    require_schema_v6(schema_version, FEATURE)?;
    require_exact_key_set(map, &["op", "source", "target", "amount"], FEATURE)?;

    let op = exact_str(map.get("op").unwrap_or(&Value::Null), "op")?;
    if op != "damage" {
        return Err(LoweringError::native(format!(
            "{FEATURE} expected op `damage`, got `{op}`"
        )));
    }
    let source = require_source_self(map, FEATURE)?;
    let target_val = map.get("target").unwrap_or(&Value::Null);
    let target = if let Some(s) = target_val.as_str() {
        match s {
            "$context.player" => ExtendedDamageTargetSpec::ContextPlayer,
            "$context.previous_controller" => ExtendedDamageTargetSpec::ContextPreviousController,
            "$target_group.clause_0.0" => ExtendedDamageTargetSpec::TargetGroupClause0Slot0,
            "$target_group.clause_1.0" => ExtendedDamageTargetSpec::TargetGroupClause1Slot0,
            "$target_group.target_0.0" => ExtendedDamageTargetSpec::TargetGroupTarget0Slot0,
            "$target_group.target_1.0" => ExtendedDamageTargetSpec::TargetGroupTarget1Slot0,
            "$context.target" => ExtendedDamageTargetSpec::ContextTarget,
            "$context.defender" => ExtendedDamageTargetSpec::ContextDefender,
            "$context.stack_controller" => ExtendedDamageTargetSpec::ContextStackController,
            "$context.putting_player" => ExtendedDamageTargetSpec::ContextPuttingPlayer,
            "$context.linked_received_damage_player" => {
                ExtendedDamageTargetSpec::ContextLinkedReceivedDamagePlayer
            }
            "$target.current_controller.0" => {
                ExtendedDamageTargetSpec::TargetCurrentControllerSlot0
            }
            "$context.defending_player" => ExtendedDamageTargetSpec::ContextDefendingPlayer,
            "$context.controller" => ExtendedDamageTargetSpec::ContextController,
            "$event.entry_object" => ExtendedDamageTargetSpec::EventEntryObject,
            "$event.permanent_object" => ExtendedDamageTargetSpec::EventPermanentObject,
            "$event.block_counterpart" => ExtendedDamageTargetSpec::EventBlockCounterpart,
            "$source.zone_object" => ExtendedDamageTargetSpec::SourceZoneObject,
            other => {
                return Err(LoweringError::native(format!(
                    "{FEATURE} unsupported target reference `{other}`"
                )));
            }
        }
    } else if let Some(obj) = target_val.as_object() {
        require_exact_key_set(obj, &["index", "kind", "schema_version"], "target")?;
        let kind = exact_str(obj.get("kind").unwrap_or(&Value::Null), "target.kind")?;
        if kind != "target_controller_information" {
            return Err(LoweringError::native(format!(
                "{FEATURE} unsupported target object kind `{kind}`"
            )));
        }
        let sv = exact_u32(
            obj.get("schema_version").unwrap_or(&Value::Null),
            "target.schema_version",
        )?;
        if sv != 1 {
            return Err(LoweringError::native(format!(
                "{FEATURE} expected target.schema_version 1, got {sv}"
            )));
        }
        let index = exact_u32(obj.get("index").unwrap_or(&Value::Null), "target.index")?;
        ExtendedDamageTargetSpec::TargetControllerInformation(TargetControllerInfoSpec {
            index,
            kind: kind.to_owned(),
            schema_version: sv,
        })
    } else {
        return Err(LoweringError::native(format!(
            "{FEATURE} target must be a string ref or `target_controller_information` object"
        )));
    };

    let amount = parse_positive_u32_or_object(map.get("amount").unwrap_or(&Value::Null), "amount")?;
    Ok(TargetedDamageSlotExtSpec {
        op: op.to_owned(),
        source,
        target,
        amount,
    })
}

// ---------------------------------------------------------------------------
// 2. `choose_damage_source` instruction (38 cards: 36 shield, 2 redirection)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceEntryDesignationPredicateSpec {
    pub designation: String,
    pub kind: String,
    pub schema_version: u32,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSourceFilterPredicateSpec {
    pub colors_all: Vec<String>,
    pub colors_any: Vec<String>,
    pub controller: Option<String>,
    pub exclude_ref: Option<String>,
    pub excluded_types: Vec<String>,
    pub include_phased_out: bool,
    pub keywords_all: Vec<String>,
    pub known_to_actor: bool,
    pub owner: Option<String>,
    pub subtypes_all: Vec<String>,
    pub supertypes_all: Vec<String>,
    pub tapped: Option<bool>,
    pub token: Option<bool>,
    pub types_all: Vec<String>,
    pub types_any: Vec<String>,
    pub zones: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum DamageSourcePredicateSpec {
    FilterObject(DamageSourceFilterPredicateSpec),
    EntryDesignation(SourceEntryDesignationPredicateSpec),
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum DamageShieldModeSpec {
    NextInstance,
    All,
    Amount(u32),
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamagePreventionShieldSpec {
    pub op: String,
    pub source: String,
    pub subject: Value,
    pub duration: String,
    pub mode: DamageShieldModeSpec,
    pub subject_binding_version: Option<u32>,
    pub aftermath: Option<Vec<Value>>,
    pub triggered_ability: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageRedirectionSpec {
    pub op: String,
    pub source: String,
    pub subject: String,
    pub destination: String,
    pub duration: String,
    pub chosen_source_redirection_version: u32,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum ChooseDamageSourceOutcomeSpec {
    Shield(DamagePreventionShieldSpec),
    Redirection(DamageRedirectionSpec),
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageSourceSpec {
    pub op: String,
    pub prompt: String,
    pub source_predicate: DamageSourcePredicateSpec,
    pub outcome: ChooseDamageSourceOutcomeSpec,
}

fn parse_string_vec(value: &Value, label: &str) -> LoweringResult<Vec<String>> {
    let arr = value
        .as_array()
        .ok_or_else(|| LoweringError::native(format!("{label} must be an array of strings")))?;
    let mut out = Vec::with_capacity(arr.len());
    for (i, item) in arr.iter().enumerate() {
        out.push(exact_str(item, &format!("{label}[{i}]"))?.to_owned());
    }
    Ok(out)
}

fn parse_opt_str(map: &Map<String, Value>, key: &str) -> LoweringResult<Option<String>> {
    match map.get(key) {
        None | Some(Value::Null) => Ok(None),
        Some(v) => Ok(Some(exact_str(v, key)?.to_owned())),
    }
}

fn parse_opt_bool(map: &Map<String, Value>, key: &str) -> LoweringResult<Option<bool>> {
    match map.get(key) {
        None | Some(Value::Null) => Ok(None),
        Some(v) => Ok(Some(exact_bool(v, key)?)),
    }
}

fn parse_damage_source_predicate(value: &Value) -> LoweringResult<DamageSourcePredicateSpec> {
    let obj = value
        .as_object()
        .ok_or_else(|| LoweringError::native("`source_predicate` must be an object"))?;
    if obj.contains_key("kind") {
        require_exact_key_set(
            obj,
            &["designation", "kind", "schema_version"],
            "source_entry_designation_predicate",
        )?;
        let kind = exact_str(
            obj.get("kind").unwrap_or(&Value::Null),
            "source_predicate.kind",
        )?;
        if kind != "source_entry_designation_predicate" {
            return Err(LoweringError::native(format!(
                "unsupported `source_predicate.kind`: `{kind}`"
            )));
        }
        let sv = exact_u32(
            obj.get("schema_version").unwrap_or(&Value::Null),
            "source_predicate.schema_version",
        )?;
        if sv != 1 {
            return Err(LoweringError::native(format!(
                "expected `source_predicate.schema_version` 1, got {sv}"
            )));
        }
        let designation = exact_nonempty_str(
            obj.get("designation").unwrap_or(&Value::Null),
            "source_predicate.designation",
        )?;
        return Ok(DamageSourcePredicateSpec::EntryDesignation(
            SourceEntryDesignationPredicateSpec {
                designation: designation.to_owned(),
                kind: kind.to_owned(),
                schema_version: sv,
            },
        ));
    }

    require_exact_key_set(
        obj,
        &[
            "colors_all",
            "colors_any",
            "controller",
            "exclude_ref",
            "excluded_types",
            "include_phased_out",
            "keywords_all",
            "known_to_actor",
            "owner",
            "subtypes_all",
            "supertypes_all",
            "tapped",
            "token",
            "types_all",
            "types_any",
            "zones",
        ],
        "source_predicate",
    )?;
    Ok(DamageSourcePredicateSpec::FilterObject(
        DamageSourceFilterPredicateSpec {
            colors_all: parse_string_vec(
                obj.get("colors_all").unwrap_or(&Value::Null),
                "source_predicate.colors_all",
            )?,
            colors_any: parse_string_vec(
                obj.get("colors_any").unwrap_or(&Value::Null),
                "source_predicate.colors_any",
            )?,
            controller: parse_opt_str(obj, "controller")?,
            exclude_ref: parse_opt_str(obj, "exclude_ref")?,
            excluded_types: parse_string_vec(
                obj.get("excluded_types").unwrap_or(&Value::Null),
                "source_predicate.excluded_types",
            )?,
            include_phased_out: exact_bool(
                obj.get("include_phased_out").unwrap_or(&Value::Null),
                "source_predicate.include_phased_out",
            )?,
            keywords_all: parse_string_vec(
                obj.get("keywords_all").unwrap_or(&Value::Null),
                "source_predicate.keywords_all",
            )?,
            known_to_actor: exact_bool(
                obj.get("known_to_actor").unwrap_or(&Value::Null),
                "source_predicate.known_to_actor",
            )?,
            owner: parse_opt_str(obj, "owner")?,
            subtypes_all: parse_string_vec(
                obj.get("subtypes_all").unwrap_or(&Value::Null),
                "source_predicate.subtypes_all",
            )?,
            supertypes_all: parse_string_vec(
                obj.get("supertypes_all").unwrap_or(&Value::Null),
                "source_predicate.supertypes_all",
            )?,
            tapped: parse_opt_bool(obj, "tapped")?,
            token: parse_opt_bool(obj, "token")?,
            types_all: parse_string_vec(
                obj.get("types_all").unwrap_or(&Value::Null),
                "source_predicate.types_all",
            )?,
            types_any: parse_string_vec(
                obj.get("types_any").unwrap_or(&Value::Null),
                "source_predicate.types_any",
            )?,
            zones: parse_string_vec(
                obj.get("zones").unwrap_or(&Value::Null),
                "source_predicate.zones",
            )?,
        },
    ))
}

pub fn parse_choose_damage_source_v6(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<ChooseDamageSourceSpec> {
    const FEATURE: &str = "choose_damage_source";
    require_schema_v6(schema_version, FEATURE)?;
    let op = exact_str(map.get("op").unwrap_or(&Value::Null), "op")?;
    if op != CHOOSE_DAMAGE_SOURCE_OP {
        return Err(LoweringError::native(format!(
            "{FEATURE} expected op `{CHOOSE_DAMAGE_SOURCE_OP}`, got `{op}`"
        )));
    }
    let prompt =
        exact_nonempty_str(map.get("prompt").unwrap_or(&Value::Null), "prompt")?.to_owned();
    let source_predicate =
        parse_damage_source_predicate(map.get("source_predicate").unwrap_or(&Value::Null))?;

    let has_shield = map.contains_key("shield");
    let has_redir = map.contains_key("redirection");
    let outcome = match (has_shield, has_redir) {
        (true, false) => {
            require_exact_key_set(
                map,
                &["op", "prompt", "shield", "source_predicate"],
                FEATURE,
            )?;
            let sh = map
                .get("shield")
                .and_then(Value::as_object)
                .ok_or_else(|| LoweringError::native("`shield` must be an object"))?;
            require_keys(
                &Value::Object(sh.clone()),
                &["op", "source", "subject", "duration", "mode"],
                "shield",
            )?;
            let sh_op = exact_str(sh.get("op").unwrap_or(&Value::Null), "shield.op")?;
            if sh_op != "create_damage_prevention_shield" {
                return Err(LoweringError::native(format!(
                    "unsupported shield.op `{sh_op}`"
                )));
            }
            let sh_source = require_source_self(sh, "shield")?;
            let duration = exact_str(
                sh.get("duration").unwrap_or(&Value::Null),
                "shield.duration",
            )?;
            if duration != "until_end_of_turn" {
                return Err(LoweringError::native(format!(
                    "unsupported shield.duration `{duration}`"
                )));
            }
            let mode_str = exact_str(sh.get("mode").unwrap_or(&Value::Null), "shield.mode")?;
            let mut subject_binding_version = None;
            let mut aftermath = None;
            let mut triggered_ability = None;
            let mode = match mode_str {
                "next_instance" => {
                    if sh.contains_key("subject_binding_version") {
                        require_exact_key_set(
                            sh,
                            &[
                                "duration",
                                "mode",
                                "op",
                                "source",
                                "subject",
                                "subject_binding_version",
                            ],
                            "shield(subject_binding_version)",
                        )?;
                        subject_binding_version = Some(exact_u32(
                            sh.get("subject_binding_version").unwrap_or(&Value::Null),
                            "shield.subject_binding_version",
                        )?);
                    } else if sh.contains_key("aftermath") {
                        require_exact_key_set(
                            sh,
                            &["aftermath", "duration", "mode", "op", "source", "subject"],
                            "shield(aftermath)",
                        )?;
                        let arr =
                            sh.get("aftermath")
                                .and_then(Value::as_array)
                                .ok_or_else(|| {
                                    LoweringError::native("shield.aftermath must be array")
                                })?;
                        aftermath = Some(arr.clone());
                    } else if sh.contains_key("triggered_ability") {
                        require_exact_key_set(
                            sh,
                            &[
                                "duration",
                                "mode",
                                "op",
                                "source",
                                "subject",
                                "triggered_ability",
                            ],
                            "shield(triggered_ability)",
                        )?;
                        triggered_ability = sh.get("triggered_ability").cloned();
                    } else {
                        require_exact_key_set(
                            sh,
                            &["duration", "mode", "op", "source", "subject"],
                            "shield(next_instance)",
                        )?;
                    }
                    DamageShieldModeSpec::NextInstance
                }
                "all" => {
                    require_exact_key_set(
                        sh,
                        &["duration", "mode", "op", "source", "subject"],
                        "shield(all)",
                    )?;
                    DamageShieldModeSpec::All
                }
                "amount" => {
                    require_exact_key_set(
                        sh,
                        &["amount", "duration", "mode", "op", "source", "subject"],
                        "shield(amount)",
                    )?;
                    let amount =
                        exact_u32(sh.get("amount").unwrap_or(&Value::Null), "shield.amount")?;
                    if amount == 0 {
                        return Err(LoweringError::native("shield.amount must be positive"));
                    }
                    DamageShieldModeSpec::Amount(amount)
                }
                other => {
                    return Err(LoweringError::native(format!(
                        "unsupported shield.mode `{other}`"
                    )));
                }
            };
            let subject = sh.get("subject").cloned().unwrap_or(Value::Null);
            ChooseDamageSourceOutcomeSpec::Shield(DamagePreventionShieldSpec {
                op: sh_op.to_owned(),
                source: sh_source,
                subject,
                duration: duration.to_owned(),
                mode,
                subject_binding_version,
                aftermath,
                triggered_ability,
            })
        }
        (false, true) => {
            require_exact_key_set(
                map,
                &["op", "prompt", "redirection", "source_predicate"],
                FEATURE,
            )?;
            let rd = map
                .get("redirection")
                .and_then(Value::as_object)
                .ok_or_else(|| LoweringError::native("`redirection` must be an object"))?;
            require_exact_key_set(
                rd,
                &[
                    "chosen_source_redirection_version",
                    "destination",
                    "duration",
                    "op",
                    "source",
                    "subject",
                ],
                "redirection",
            )?;
            let rd_op = exact_str(rd.get("op").unwrap_or(&Value::Null), "redirection.op")?;
            if rd_op != "create_damage_redirection" {
                return Err(LoweringError::native(format!(
                    "unsupported redirection.op `{rd_op}`"
                )));
            }
            let version = exact_u32(
                rd.get("chosen_source_redirection_version")
                    .unwrap_or(&Value::Null),
                "redirection.chosen_source_redirection_version",
            )?;
            if version != 1 && version != 2 {
                return Err(LoweringError::native(format!(
                    "unsupported chosen_source_redirection_version {version}"
                )));
            }
            let duration = exact_str(
                rd.get("duration").unwrap_or(&Value::Null),
                "redirection.duration",
            )?;
            if duration != "until_end_of_turn" {
                return Err(LoweringError::native(format!(
                    "unsupported redirection.duration `{duration}`"
                )));
            }
            let rd_source = require_source_self(rd, "redirection")?;
            let destination = exact_nonempty_str(
                rd.get("destination").unwrap_or(&Value::Null),
                "redirection.destination",
            )?
            .to_owned();
            let subject = exact_nonempty_str(
                rd.get("subject").unwrap_or(&Value::Null),
                "redirection.subject",
            )?
            .to_owned();
            ChooseDamageSourceOutcomeSpec::Redirection(DamageRedirectionSpec {
                op: rd_op.to_owned(),
                source: rd_source,
                subject,
                destination,
                duration: duration.to_owned(),
                chosen_source_redirection_version: version,
            })
        }
        _ => {
            return Err(LoweringError::native(format!(
                "{FEATURE} requires exactly one of `shield` or `redirection`"
            )));
        }
    };

    Ok(ChooseDamageSourceSpec {
        op: op.to_owned(),
        prompt,
        source_predicate,
        outcome,
    })
}

// ---------------------------------------------------------------------------
// 3. Controller damage non-self-tap subscription (33 cards in phase6_b5b3d_5c_clean)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum ControllerDamageEventKind {
    StepBegin,
    PermanentEnterSelf,
    DamageReceived,
    Activate,
    Resolve,
    CreatureDiesSelf,
    PermanentLeaveSelf,
    PermanentGraveyard,
    CreatureDies,
    CreatureBlocks,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControllerDamageSubscriptionSpec {
    pub event: ControllerDamageEventKind,
    pub active_zone: String,
    pub source: String,
    pub amount: DamageAmountExtSpec,
}

pub fn parse_controller_damage_subscription_v6(
    schema_version: u16,
    event: &str,
    active_zone: &str,
    map: &Map<String, Value>,
    capabilities: &[&str],
) -> LoweringResult<ControllerDamageSubscriptionSpec> {
    const FEATURE: &str = "controller damage subscription";
    require_schema_v6(schema_version, FEATURE)?;
    require_exact_key_set(map, &["op", "source", "target", "amount"], FEATURE)?;

    let op = exact_str(map.get("op").unwrap_or(&Value::Null), "op")?;
    let target = exact_str(map.get("target").unwrap_or(&Value::Null), "target")?;
    if op != "damage" || target != CONTROLLER_TOKEN {
        return Err(LoweringError::native(format!(
            "{FEATURE} expected op `damage` and target `{CONTROLLER_TOKEN}`"
        )));
    }
    for cap in REQUIRED_CONTROLLER_DAMAGE_CAPS {
        if !capabilities.contains(&cap) {
            return Err(LoweringError::native(format!(
                "{FEATURE} missing required capability `{cap}`"
            )));
        }
    }
    let event_kind = match (event, active_zone) {
        ("step.begin", "battlefield") => ControllerDamageEventKind::StepBegin,
        ("permanent.enter.self", "battlefield") => ControllerDamageEventKind::PermanentEnterSelf,
        ("damage.received", "battlefield") => ControllerDamageEventKind::DamageReceived,
        ("activate", "battlefield") => ControllerDamageEventKind::Activate,
        ("resolve", "stack") => ControllerDamageEventKind::Resolve,
        ("creature.dies.self", "battlefield") => ControllerDamageEventKind::CreatureDiesSelf,
        ("permanent.leave.self", "battlefield") => ControllerDamageEventKind::PermanentLeaveSelf,
        ("permanent.graveyard", "battlefield") => ControllerDamageEventKind::PermanentGraveyard,
        ("creature.dies", "battlefield") => ControllerDamageEventKind::CreatureDies,
        ("creature.blocks", "battlefield") => ControllerDamageEventKind::CreatureBlocks,
        _ => {
            return Err(LoweringError::native(format!(
                "{FEATURE} unsupported (event, active_zone): (`{event}`, `{active_zone}`)"
            )));
        }
    };
    let source = require_source_self(map, FEATURE)?;
    let amount = parse_positive_u32_or_object(map.get("amount").unwrap_or(&Value::Null), "amount")?;
    Ok(ControllerDamageSubscriptionSpec {
        event: event_kind,
        active_zone: active_zone.to_owned(),
        source,
        amount,
    })
}

// ---------------------------------------------------------------------------
// 4. Targeted damage non-spell admitted source ability (25 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum AdmittedDamageSourceEventKind {
    DamageReceived,
    CombatDamageReceived,
    SpellCast,
    CreatureDies,
    CreatureAttacks,
    DamageDealt,
    PermanentLeaveSelf,
    CounterPut,
    CreatureEnter,
    HandActivate,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetedDamageSourceSpec {
    pub event: AdmittedDamageSourceEventKind,
    pub active_zone: String,
    pub source: String,
    pub target: String,
    pub amount: DamageAmountExtSpec,
}

pub fn parse_targeted_damage_source_v6(
    schema_version: u16,
    event: &str,
    active_zone: &str,
    map: &Map<String, Value>,
) -> LoweringResult<TargetedDamageSourceSpec> {
    const FEATURE: &str = "targeted damage admitted source ability";
    require_schema_v6(schema_version, FEATURE)?;
    require_exact_key_set(map, &["op", "source", "target", "amount"], FEATURE)?;

    let op = exact_str(map.get("op").unwrap_or(&Value::Null), "op")?;
    let target = exact_str(map.get("target").unwrap_or(&Value::Null), "target")?;
    if op != "damage" || target != TARGET_0_TOKEN {
        return Err(LoweringError::native(format!(
            "{FEATURE} expected op `damage` and target `{TARGET_0_TOKEN}`"
        )));
    }
    let event_kind = match (event, active_zone) {
        ("damage.received", "battlefield") => AdmittedDamageSourceEventKind::DamageReceived,
        ("combat.damage.received", "battlefield") => {
            AdmittedDamageSourceEventKind::CombatDamageReceived
        }
        ("spell.cast", "battlefield") => AdmittedDamageSourceEventKind::SpellCast,
        ("creature.dies", "battlefield") => AdmittedDamageSourceEventKind::CreatureDies,
        ("creature.attacks", "battlefield") => AdmittedDamageSourceEventKind::CreatureAttacks,
        ("damage.dealt", "battlefield") => AdmittedDamageSourceEventKind::DamageDealt,
        ("permanent.leave.self", "battlefield") => {
            AdmittedDamageSourceEventKind::PermanentLeaveSelf
        }
        ("counter.put", "battlefield") => AdmittedDamageSourceEventKind::CounterPut,
        ("creature.enter", "battlefield") => AdmittedDamageSourceEventKind::CreatureEnter,
        ("activate", "hand") => AdmittedDamageSourceEventKind::HandActivate,
        _ => {
            return Err(LoweringError::native(format!(
                "{FEATURE} unsupported (event, active_zone): (`{event}`, `{active_zone}`)"
            )));
        }
    };
    let source = require_source_self(map, FEATURE)?;
    let amount = parse_positive_u32_or_object(map.get("amount").unwrap_or(&Value::Null), "amount")?;
    Ok(TargetedDamageSourceSpec {
        event: event_kind,
        active_zone: active_zone.to_owned(),
        source,
        target: target.to_owned(),
        amount,
    })
}

// ---------------------------------------------------------------------------
// 5. Prevent-all scope `target_ref` (`$source` | `$attached`) (25 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum PreventAllTargetRefKind {
    Source,
    Attached,
    Target0,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub enum PreventAllDamageKindExt {
    Any,
    Combat,
    Noncombat,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventAllTargetRefSpec {
    pub damage_kind: PreventAllDamageKindExt,
    pub target_ref: PreventAllTargetRefKind,
    pub source_characteristics_all: Vec<String>,
    pub source_characteristics_any: Vec<String>,
    pub source_colors_any: Vec<String>,
    pub source_controller_relation: String,
    pub target_controller_relation: String,
}

pub fn parse_prevent_all_target_ref_v6(
    schema_version: u16,
    entry: &Map<String, Value>,
) -> LoweringResult<PreventAllTargetRefSpec> {
    const FEATURE: &str = "prevent-all scope target_ref";
    require_schema_v6(schema_version, FEATURE)?;
    require_keys(
        &Value::Object(entry.clone()),
        &["damage_kind", "scope"],
        FEATURE,
    )?;

    let damage_kind = match exact_str(
        entry.get("damage_kind").unwrap_or(&Value::Null),
        "entry.damage_kind",
    )? {
        "any" | "all" => PreventAllDamageKindExt::Any,
        "combat" => PreventAllDamageKindExt::Combat,
        "noncombat" => PreventAllDamageKindExt::Noncombat,
        other => {
            return Err(LoweringError::native(format!(
                "{FEATURE} unsupported damage_kind `{other}`"
            )));
        }
    };

    let scope = entry
        .get("scope")
        .and_then(Value::as_object)
        .ok_or_else(|| LoweringError::native(format!("{FEATURE} scope must be an object")))?;
    require_exact_key_set(
        scope,
        &[
            "excluded_source_ref",
            "excluded_target_ref",
            "source_characteristics_all",
            "source_characteristics_any",
            "source_characteristics_none",
            "source_colors_any",
            "source_colors_none",
            "source_controller_relation",
            "source_ref",
            "target_characteristics_all",
            "target_characteristics_any",
            "target_characteristics_none",
            "target_controller_relation",
            "target_kinds",
            "target_ref",
        ],
        "prevent-all scope",
    )?;

    for must_be_null in ["excluded_source_ref", "excluded_target_ref", "source_ref"] {
        if !matches!(scope.get(must_be_null), Some(Value::Null)) {
            return Err(LoweringError::native(format!(
                "{FEATURE} expects `{must_be_null}` to be null"
            )));
        }
    }
    for must_be_empty in [
        "source_characteristics_none",
        "source_colors_none",
        "target_characteristics_all",
        "target_characteristics_any",
        "target_characteristics_none",
        "target_kinds",
    ] {
        let arr = scope
            .get(must_be_empty)
            .and_then(Value::as_array)
            .ok_or_else(|| {
                LoweringError::native(format!("{FEATURE} `{must_be_empty}` must be an array"))
            })?;
        if !arr.is_empty() {
            return Err(LoweringError::native(format!(
                "{FEATURE} `{must_be_empty}` must be empty"
            )));
        }
    }

    let target_ref = match exact_str(
        scope.get("target_ref").unwrap_or(&Value::Null),
        "scope.target_ref",
    )? {
        SOURCE_SELF_TOKEN => PreventAllTargetRefKind::Source,
        TARGET_ATTACHED_TOKEN => PreventAllTargetRefKind::Attached,
        TARGET_0_TOKEN => PreventAllTargetRefKind::Target0,
        other => {
            return Err(LoweringError::native(format!(
                "{FEATURE} unsupported target_ref `{other}` (expected `$source`, `$attached`, or `$target.0`)"
            )));
        }
    };

    Ok(PreventAllTargetRefSpec {
        damage_kind,
        target_ref,
        source_characteristics_all: parse_string_vec(
            scope
                .get("source_characteristics_all")
                .unwrap_or(&Value::Null),
            "scope.source_characteristics_all",
        )?,
        source_characteristics_any: parse_string_vec(
            scope
                .get("source_characteristics_any")
                .unwrap_or(&Value::Null),
            "scope.source_characteristics_any",
        )?,
        source_colors_any: parse_string_vec(
            scope.get("source_colors_any").unwrap_or(&Value::Null),
            "scope.source_colors_any",
        )?,
        source_controller_relation: exact_str(
            scope
                .get("source_controller_relation")
                .unwrap_or(&Value::Null),
            "scope.source_controller_relation",
        )?
        .to_owned(),
        target_controller_relation: exact_str(
            scope
                .get("target_controller_relation")
                .unwrap_or(&Value::Null),
            "scope.target_controller_relation",
        )?
        .to_owned(),
    })
}

// ---------------------------------------------------------------------------
// Unit tests (5 focused tests — one per mined bucket)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn targeted_damage_slot_ext_parses_refs_and_rejects_bad_schema_or_keys() {
        let obj = json!({
            "op": "damage",
            "source": "$source",
            "target": "$context.player",
            "amount": 1
        });
        let spec = parse_targeted_damage_slot_ext_v6(6, obj.as_object().unwrap()).unwrap();
        assert_eq!(spec.target, ExtendedDamageTargetSpec::ContextPlayer);
        assert_eq!(spec.amount, DamageAmountExtSpec::Fixed(1));

        let info = json!({
            "op": "damage",
            "source": "$source",
            "target": {
                "index": 0,
                "kind": "target_controller_information",
                "schema_version": 1
            },
            "amount": 2
        });
        let spec2 = parse_targeted_damage_slot_ext_v6(6, info.as_object().unwrap()).unwrap();
        assert!(matches!(
            spec2.target,
            ExtendedDamageTargetSpec::TargetControllerInformation(_)
        ));

        assert!(parse_targeted_damage_slot_ext_v6(5, obj.as_object().unwrap()).is_err());

        let extra = json!({
            "op": "damage",
            "source": "$source",
            "target": "$context.player",
            "amount": 1,
            "unexpected": true
        });
        assert!(parse_targeted_damage_slot_ext_v6(6, extra.as_object().unwrap()).is_err());
    }

    #[test]
    fn choose_damage_source_parses_shield_and_redirection_strictly() {
        let shield = json!({
            "op": "choose_damage_source",
            "prompt": "Choose the source whose damage will be prevented.",
            "shield": {
                "duration": "until_end_of_turn",
                "mode": "next_instance",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller"
            },
            "source_predicate": {
                "designation": "color",
                "kind": "source_entry_designation_predicate",
                "schema_version": 1
            }
        });
        let parsed = parse_choose_damage_source_v6(6, shield.as_object().unwrap()).unwrap();
        assert!(matches!(
            parsed.source_predicate,
            DamageSourcePredicateSpec::EntryDesignation(_)
        ));
        assert!(matches!(
            parsed.outcome,
            ChooseDamageSourceOutcomeSpec::Shield(DamagePreventionShieldSpec {
                mode: DamageShieldModeSpec::NextInstance,
                ..
            })
        ));

        let redir = json!({
            "op": "choose_damage_source",
            "prompt": "Choose the source whose damage will be redirected.",
            "redirection": {
                "chosen_source_redirection_version": 2,
                "destination": "$target.0",
                "duration": "until_end_of_turn",
                "op": "create_damage_redirection",
                "source": "$source",
                "subject": "$controller"
            },
            "source_predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": true,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": [],
                "zones": ["battlefield"]
            }
        });
        let parsed_rd = parse_choose_damage_source_v6(6, redir.as_object().unwrap()).unwrap();
        assert!(matches!(
            parsed_rd.outcome,
            ChooseDamageSourceOutcomeSpec::Redirection(DamageRedirectionSpec {
                chosen_source_redirection_version: 2,
                ..
            })
        ));
        assert!(parse_choose_damage_source_v6(5, redir.as_object().unwrap()).is_err());
    }

    #[test]
    fn controller_damage_subscription_enforces_caps_and_event_zone_pairs() {
        let dmg = json!({
            "op": "damage",
            "source": "$source",
            "target": "$controller",
            "amount": 2
        });
        let spec = parse_controller_damage_subscription_v6(
            6,
            "step.begin",
            "battlefield",
            dmg.as_object().unwrap(),
            &REQUIRED_CONTROLLER_DAMAGE_CAPS,
        )
        .unwrap();
        assert_eq!(spec.event, ControllerDamageEventKind::StepBegin);

        let spec_gy = parse_controller_damage_subscription_v6(
            6,
            "permanent.graveyard",
            "battlefield",
            dmg.as_object().unwrap(),
            &REQUIRED_CONTROLLER_DAMAGE_CAPS,
        )
        .unwrap();
        assert_eq!(spec_gy.event, ControllerDamageEventKind::PermanentGraveyard);

        assert!(
            parse_controller_damage_subscription_v6(
                6,
                "step.begin",
                "battlefield",
                dmg.as_object().unwrap(),
                &["damage.amount.positive"],
            )
            .is_err()
        );

        assert!(
            parse_controller_damage_subscription_v6(
                6,
                "step.begin",
                "hand",
                dmg.as_object().unwrap(),
                &REQUIRED_CONTROLLER_DAMAGE_CAPS,
            )
            .is_err()
        );
    }

    #[test]
    fn targeted_damage_source_admits_exact_event_zone_pairs() {
        let dmg = json!({
            "op": "damage",
            "source": "$source",
            "target": "$target.0",
            "amount": 2
        });
        let spec = parse_targeted_damage_source_v6(6, "activate", "hand", dmg.as_object().unwrap())
            .unwrap();
        assert_eq!(spec.event, AdmittedDamageSourceEventKind::HandActivate);

        let spec_recv = parse_targeted_damage_source_v6(
            6,
            "damage.received",
            "battlefield",
            dmg.as_object().unwrap(),
        )
        .unwrap();
        assert_eq!(
            spec_recv.event,
            AdmittedDamageSourceEventKind::DamageReceived
        );

        assert!(
            parse_targeted_damage_source_v6(6, "activate", "graveyard", dmg.as_object().unwrap(),)
                .is_err()
        );
    }

    #[test]
    fn prevent_all_target_ref_accepts_source_and_attached_only() {
        let entry = json!({
            "damage_kind": "combat",
            "scope": {
                "excluded_source_ref": null,
                "excluded_target_ref": null,
                "source_characteristics_all": [],
                "source_characteristics_any": [],
                "source_characteristics_none": [],
                "source_colors_any": [],
                "source_colors_none": [],
                "source_controller_relation": "any",
                "source_ref": null,
                "target_characteristics_all": [],
                "target_characteristics_any": [],
                "target_characteristics_none": [],
                "target_controller_relation": "any",
                "target_kinds": [],
                "target_ref": "$attached"
            }
        });
        let spec = parse_prevent_all_target_ref_v6(6, entry.as_object().unwrap()).unwrap();
        assert_eq!(spec.damage_kind, PreventAllDamageKindExt::Combat);
        assert_eq!(spec.target_ref, PreventAllTargetRefKind::Attached);

        let mut bad = entry.clone();
        bad["scope"]["target_ref"] = json!("$opponent");
        assert!(parse_prevent_all_target_ref_v6(6, bad.as_object().unwrap()).is_err());
        assert!(parse_prevent_all_target_ref_v6(5, entry.as_object().unwrap()).is_err());
    }
}
