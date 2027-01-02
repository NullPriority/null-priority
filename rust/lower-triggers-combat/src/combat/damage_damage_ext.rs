//! Split from `w8_inst_damage_ext.rs`: controller damage non-self-tap subscriptions.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use np_lowering_input::context::{LoweringError, LoweringResult, exact_str};

pub const CONTROLLER_TOKEN: &str = "$controller";

pub const REQUIRED_CONTROLLER_DAMAGE_CAPS: [&str; 3] = [
    "damage.amount.positive",
    "damage.result.player_life",
    "damage.source.stack_current_or_lki",
];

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
pub struct ControllerDamageSubscriptionSpec<A> {
    pub event: ControllerDamageEventKind,
    pub active_zone: String,
    pub source: String,
    pub amount: A,
}

#[allow(clippy::too_many_arguments)]
pub fn parse_controller_damage_subscription_v6<A>(
    schema_version: u16,
    event: &str,
    active_zone: &str,
    map: &Map<String, Value>,
    capabilities: &[&str],
    require_schema_v6: impl Fn(u16, &str) -> LoweringResult<()>,
    require_exact_key_set: impl Fn(&Map<String, Value>, &[&str], &str) -> LoweringResult<()>,
    require_source_self: impl Fn(&Map<String, Value>, &str) -> LoweringResult<String>,
    parse_positive_u32_or_object: impl Fn(&Value, &str) -> LoweringResult<A>,
) -> LoweringResult<ControllerDamageSubscriptionSpec<A>> {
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
// Unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::context::{exact_nonempty_str, exact_u32, has_exact_keys};
    use serde_json::json;

    #[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
    #[serde(deny_unknown_fields)]
    enum TestDamageAmount {
        Fixed(u32),
        Structured { kind: String, raw: Value },
    }

    fn test_require_schema_v6(schema_version: u16, feature: &str) -> LoweringResult<()> {
        if schema_version < 6 {
            return Err(LoweringError::native(format!(
                "{feature} requires schema version 6+ (got {schema_version})"
            )));
        }
        Ok(())
    }

    fn test_require_exact_key_set(
        map: &Map<String, Value>,
        expected: &[&str],
        feature: &str,
    ) -> LoweringResult<()> {
        if !expected.iter().all(|k| map.contains_key(*k)) || map.len() != expected.len() {
            return Err(LoweringError::native(format!(
                "{feature} requires exact keys {expected:?}"
            )));
        }
        let _ = has_exact_keys;
        Ok(())
    }

    fn test_require_source_self(map: &Map<String, Value>, feature: &str) -> LoweringResult<String> {
        let val = map
            .get("source")
            .ok_or_else(|| LoweringError::native(format!("{feature} missing `source`")))?;
        let src = exact_str(val, "source")?;
        if src != "$source" {
            return Err(LoweringError::native(format!(
                "{feature} expected source `$source`, got `{src}`"
            )));
        }
        Ok(src.to_owned())
    }

    fn test_parse_amount(value: &Value, label: &str) -> LoweringResult<TestDamageAmount> {
        if value.is_u64() || value.is_i64() {
            let amount = exact_u32(value, label)?;
            if amount == 0 {
                return Err(LoweringError::native(format!("{label} must be positive")));
            }
            return Ok(TestDamageAmount::Fixed(amount));
        }
        if let Some(obj) = value.as_object() {
            let kind = exact_nonempty_str(obj.get("kind").unwrap_or(&Value::Null), "amount.kind")?;
            return Ok(TestDamageAmount::Structured {
                kind: kind.to_owned(),
                raw: value.clone(),
            });
        }
        Err(LoweringError::native(format!(
            "{label} must be a positive integer or structured amount object"
        )))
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
            test_require_schema_v6,
            test_require_exact_key_set,
            test_require_source_self,
            test_parse_amount,
        )
        .unwrap();
        assert_eq!(spec.event, ControllerDamageEventKind::StepBegin);

        let spec_gy = parse_controller_damage_subscription_v6(
            6,
            "permanent.graveyard",
            "battlefield",
            dmg.as_object().unwrap(),
            &REQUIRED_CONTROLLER_DAMAGE_CAPS,
            test_require_schema_v6,
            test_require_exact_key_set,
            test_require_source_self,
            test_parse_amount,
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
                test_require_schema_v6,
                test_require_exact_key_set,
                test_require_source_self,
                test_parse_amount,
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
                test_require_schema_v6,
                test_require_exact_key_set,
                test_require_source_self,
                test_parse_amount,
            )
            .is_err()
        );
    }
}
