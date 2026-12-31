//! Split from `w8_inst_damage_ext.rs`: controller damage non-self-tap subscriptions.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{LoweringError, LoweringResult, exact_str};
use crate::lowering::instructions::damage_life::targeted_damage_damage_ext::{
    DamageAmountExtSpec, parse_positive_u32_or_object, require_exact_key_set, require_schema_v6,
    require_source_self,
};

pub(crate) const CONTROLLER_TOKEN: &str = "$controller";

pub(crate) const REQUIRED_CONTROLLER_DAMAGE_CAPS: [&str; 3] = [
    "damage.amount.positive",
    "damage.result.player_life",
    "damage.source.stack_current_or_lki",
];

// ---------------------------------------------------------------------------
// 3. Controller damage non-self-tap subscription (33 cards in phase6_b5b3d_5c_clean)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) enum ControllerDamageEventKind {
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
pub(crate) struct ControllerDamageSubscriptionSpec {
    pub(crate) event: ControllerDamageEventKind,
    pub(crate) active_zone: String,
    pub(crate) source: String,
    pub(crate) amount: DamageAmountExtSpec,
}

pub(crate) fn parse_controller_damage_subscription_v6(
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
// Unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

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
}
