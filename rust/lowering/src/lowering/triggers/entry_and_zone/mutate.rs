//! CR 702.140: Strict lowering for `permanent.mutated.self` triggered abilities.
//!
//! Reuses `crate::lowering::layouts_extra::EVENT_MUTATED_SELF` and
//! `crate::lowering::layouts_extra::validate_mutate_trigger` so the mutate
//! trigger envelope has one authoritative validation path and lowers onto the
//! existing V6 `TriggerEvent::SelfMutated` variant.

use _np_rules_native::game::artifacts::{AbilityKind, TriggerEvent};

use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult};
use crate::lowering::input::AbilityIR;
use crate::lowering::layouts_extra::{EVENT_MUTATED_SELF, validate_mutate_trigger};

/// Strictly lower a `permanent.mutated.self` trigger envelope onto
/// `AbilityKind::Triggered { event: TriggerEvent::SelfMutated }`.
///
/// Returns `Ok(None)` when `ability.event != EVENT_MUTATED_SELF`.
/// Fails closed when `schema_version < 6`, the source layout lacks an admitted trigger,
/// `active_zone != "battlefield"`, `event_condition` is present, or
/// `trigger_limit` is present.
pub(crate) fn lower_self_mutated(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != EVENT_MUTATED_SELF {
        return Ok(None);
    }
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "permanent.mutated.self trigger (TriggerEvent::SelfMutated) requires schema-v6",
        ));
    }
    validate_mutate_trigger(ctx, ability)?;
    if ability.trigger_limit.is_some() {
        return Err(LoweringError::native(
            "permanent.mutated.self trigger does not accept trigger_limit",
        ));
    }
    Ok(Some(AbilityKind::Triggered {
        event: TriggerEvent::SelfMutated,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn mutate_fixture(layout: &str) -> (CardRecord, CardProgram) {
        let record = CardRecord {
            oracle_id: "11d0c8a4-1dd0-4707-9c1d-19ed27d1934e".to_string(),
            name: "Vulpikeet".to_string(),
            layout: layout.to_string(),
            type_line: "Creature — Fox Bird".to_string(),
            mana_cost: Some("{3}{W}".to_string()),
            power: Some("2".to_string()),
            toughness: Some("3".to_string()),
            commander_legal: true,
            ..CardRecord::default()
        };
        let program = CardProgram {
            oracle_id: record.oracle_id.clone(),
            ..CardProgram::default()
        };
        (record, program)
    }

    fn mutate_trigger_ir() -> AbilityIR {
        AbilityIR {
            key: "trigger:front:n3".to_string(),
            ability_id: "trigger:front:n3".to_string(),
            face_id: Some("front".to_string()),
            event: EVENT_MUTATED_SELF.to_string(),
            active_zone: "battlefield".to_string(),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn lowers_valid_v6_self_mutated_trigger_and_ignores_other_events() {
        let (record, program) = mutate_fixture("mutate");
        let ctx = LoweringContext::new(&record, &program, 6);
        let trigger = mutate_trigger_ir();

        assert_eq!(
            lower_self_mutated(&ctx, &trigger).unwrap(),
            Some(AbilityKind::Triggered {
                event: TriggerEvent::SelfMutated,
            })
        );

        let mut other = trigger;
        other.event = "damage.dealt.self".to_string();
        assert_eq!(lower_self_mutated(&ctx, &other).unwrap(), None);
    }

    #[test]
    fn normal_creature_can_observe_its_own_mutation_without_a_cast_permission() {
        let (record, program) = mutate_fixture("normal");
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut ab = mutate_trigger_ir();
        ab.coverage = vec!["current_ability_fragment_required".into(),"trigger-event-normalized-public-action".into()];
        ab.capability_dependencies = ["trigger.event.normalized_public_action","trigger.placement.apnap",
            "counter.producer.fixed_event_trigger"].into_iter().map(str::to_owned).collect();
        ab.effects = vec![json!({"op":"place_counters","source":"$source","card":"$source.zone_object",
            "counter":"+1/+1","amount":1})];
        assert!(matches!(lower_self_mutated(&ctx, &ab),
            Ok(Some(AbilityKind::Triggered { event: TriggerEvent::SelfMutated }))));
        ab.cost_schema = Some(json!({}));
        assert!(lower_self_mutated(&ctx, &ab).is_err());
    }

    #[test]
    fn rejects_invalid_schema_layout_zone_condition_and_limit() {
        let (mutate_rec, mutate_prog) = mutate_fixture("mutate");
        let (normal_rec, normal_prog) = mutate_fixture("normal");
        let trigger = mutate_trigger_ir();

        let v5_ctx = LoweringContext::new(&mutate_rec, &mutate_prog, 5);
        assert!(lower_self_mutated(&v5_ctx, &trigger).is_err());

        let normal_ctx = LoweringContext::new(&normal_rec, &normal_prog, 6);
        assert!(lower_self_mutated(&normal_ctx, &trigger).is_err());

        let v6_ctx = LoweringContext::new(&mutate_rec, &mutate_prog, 6);
        let mut bad_zone = trigger.clone();
        bad_zone.active_zone = "graveyard".to_string();
        assert!(lower_self_mutated(&v6_ctx, &bad_zone).is_err());

        let mut hand_zone = trigger.clone();
        hand_zone.active_zone = "hand".to_string();
        assert!(lower_self_mutated(&v6_ctx, &hand_zone).is_err());

        let mut with_cond = trigger.clone();
        with_cond.event_condition = Some(json!({"field": "source", "op": "eq", "value": "self"}));
        assert!(lower_self_mutated(&v6_ctx, &with_cond).is_err());

        let mut with_limit = trigger;
        with_limit.trigger_limit = Some(json!({"per_turn": 1}));
        assert!(lower_self_mutated(&v6_ctx, &with_limit).is_err());
    }

    #[test]
    fn self_mutated_trigger_event_contract_and_serde_roundtrip() {
        let event = TriggerEvent::SelfMutated;
        assert!(event.is_closed());
        assert!(event.requires_v6());
        assert!(!event.requires_v5());
        assert!(!event.requires_v4());

        let encoded = serde_json::to_value(&event).expect("serialize SelfMutated");
        let decoded: TriggerEvent =
            serde_json::from_value(encoded).expect("deserialize SelfMutated");
        assert_eq!(decoded, event);
    }
}
