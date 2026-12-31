//! Split from `w8_inst_damage_ext.rs`: targeted damage extended target slot descriptors,
//! admitted non-spell damage source abilities, and shared damage-ext parsing helpers.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_keys as has_exact_keys, exact_nonempty_str, exact_str,
    exact_u32,
};

// ---------------------------------------------------------------------------
// Constants & gating
// ---------------------------------------------------------------------------

pub(crate) const MIN_W8_SCHEMA_VERSION: u16 = 6;
pub(crate) const SOURCE_SELF_TOKEN: &str = "$source";
pub(crate) const TARGET_0_TOKEN: &str = "$target.0";

pub(crate) fn require_schema_v6(schema_version: u16, feature: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{feature} requires schema version {MIN_W8_SCHEMA_VERSION}+ (got {schema_version})"
        )));
    }
    Ok(())
}

pub(crate) fn require_exact_key_set(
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

pub(crate) fn require_source_self(map: &Map<String, Value>, feature: &str) -> LoweringResult<String> {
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

pub(crate) fn parse_positive_u32_or_object(value: &Value, label: &str) -> LoweringResult<DamageAmountExtSpec> {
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
pub(crate) enum DamageAmountExtSpec {
    Fixed(u32),
    Structured { kind: String, raw: Value },
}

// ---------------------------------------------------------------------------
// 1. Targeted damage non-`$target.0` slot descriptors (46 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct TargetControllerInfoSpec {
    pub(crate) index: u32,
    pub(crate) kind: String,
    pub(crate) schema_version: u32,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum ExtendedDamageTargetSpec {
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
pub(crate) struct TargetedDamageSlotExtSpec {
    pub(crate) op: String,
    pub(crate) source: String,
    pub(crate) target: ExtendedDamageTargetSpec,
    pub(crate) amount: DamageAmountExtSpec,
}

pub(crate) fn parse_targeted_damage_slot_ext_v6(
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
// 4. Targeted damage non-spell admitted source ability (25 cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum AdmittedDamageSourceEventKind {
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
pub(crate) struct TargetedDamageSourceSpec {
    pub(crate) event: AdmittedDamageSourceEventKind,
    pub(crate) active_zone: String,
    pub(crate) source: String,
    pub(crate) target: String,
    pub(crate) amount: DamageAmountExtSpec,
}

pub(crate) fn parse_targeted_damage_source_v6(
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
// Unit tests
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
}
