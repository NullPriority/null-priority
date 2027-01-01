//! CR 509.1h: "Whenever this creature attacks and isn't blocked" trigger lowering.
//!
//! Distinct from CR 508.3a attack triggers (`Timing::Attack`) and combat damage triggers
//! (`Timing::SelfCombatDamage`): unblocked triggers fire when the defending players finish
//! declaring blockers and the source attacker has no blockers assigned
//! (`CombatEvent::AttackersUnblocked`). Because their cause event is `AttackersUnblocked`
//! rather than `AttackersDeclared`, attack-trigger multipliers such as
//! `TriggerMultiplierPredicateV2::CreatureAttacks` do not double them.
//!
//! Covers all 12 Commander-legal `solo_native` cards on event `creature.unblocked`:
//! - *Abyssal Nightstalker*, *Mindstab Thrull*, *Dauthi Mindripper* (defending player discard)
//! - *Crypt Cobra*, *Swamp Mosquito*, *Suq'Ata Assassin* (defending player poison counter)
//! - *Merchant Ship* (controller gains 2 life)
//! - *Goblin Grenadiers* (optional self-sacrifice, destroy target creature and target land)
//! - *Thalakos Deceiver* (optional self-sacrifice, gain control of target creature)
//! - *Cybermat* (+X/+0 until end of turn where X is attacking artifact creatures)
//! - *Frenzy Sliver* (granted `frenzy 1`: +1/+0 until end of turn)
//! - *Necrite* (optional self-sacrifice, destroy target creature defending player controls, can't regenerate)

use _np_rules_native::game::artifacts::AbilityKind;
use _np_rules_native::game::events::{AttackSubject, SourceRoster, Timing};
use serde_json::{Value, json};

use super::super::super::context::{LoweringError, LoweringResult};
use super::super::super::input::AbilityIR;
use super::super::common::{all_exact, build_subscription, condition_opt, conjuncts, non_null_opt, source_object_clause};

const EVENT_CREATURE_UNBLOCKED: &str = "creature.unblocked";

fn source_logical_identity_clause() -> Value {
    json!({"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"})
}

/// Lower a CR 509.1h `creature.unblocked` trigger envelope into
/// `Timing::Unblocked { subject: AttackSubject::Source }`.
///
/// Strictly gated on `schema_version >= 6`, `active_zone == "battlefield"`,
/// no `trigger_limit`, and the exact self-identity conjunction
/// `[card == $source.ref, card_object_identity == $source.logical_object_id]`.
/// Never drops unknown or extra conjuncts.
pub(crate) fn is_legacy_unblocked_optional_draw(ability: &AbilityIR) -> bool {
    ability.event == "attacks_and_isnt_blocked"
        && ability.active_zone == "battlefield"
        && non_null_opt(&ability.trigger_limit).is_none()
        && condition_opt(ability).is_none()
        && ability.target_schema.is_none() && ability.modes.is_empty()
        && ability.has_capability("trigger.unblocked_optional_draw_suppress_combat_damage")
        && ability.effects.as_slice() == [json!({
            "op":"ophidian_unblocked_optional_draw_no_combat_damage","player":"$controller","version":1,
        })]
}

pub(crate) fn lower_unblocked_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if schema_version >= 6 && is_legacy_unblocked_optional_draw(ability) {
        return build_subscription(
            SourceRoster::Battlefield, Timing::Unblocked { subject: AttackSubject::Source },
            false, None, None,
        ).map(Some);
    }
    if ability.event != EVENT_CREATURE_UNBLOCKED {
        return Ok(None);
    }
    if schema_version < 6 {
        return Err(LoweringError::native(
            "creature.unblocked trigger requires schema_version >= 6",
        ));
    }
    if ability.active_zone != "battlefield" {
        return Err(LoweringError::native(
            "creature.unblocked trigger requires active_zone == battlefield",
        ));
    }
    if non_null_opt(&ability.trigger_limit).is_some() {
        return Err(LoweringError::native(
            "creature.unblocked trigger does not support trigger_limit",
        ));
    }
    let Some(condition) = condition_opt(ability) else {
        return Err(LoweringError::native(
            "creature.unblocked trigger requires explicit self-identity event_condition",
        ));
    };
    let clauses = conjuncts(Some(condition));
    let expected = [source_object_clause(), source_logical_identity_clause()];
    if !all_exact(&clauses, &expected) {
        return Err(LoweringError::native(
            "creature.unblocked trigger requires exact [card == $source.ref, card_object_identity == $source.logical_object_id]",
        ));
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Unblocked {
            subject: AttackSubject::Source,
        },
        false,
        None,
        None,
    )
    .map(Some)
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::trigger::TriggerEvent;
    use _np_rules_native::game::events::Cardinality;

    fn sample_unblocked_ability(event: &str, active_zone: &str, condition: Option<Value>) -> AbilityIR {
        AbilityIR {
            key: "k".to_string(),
            ability_id: "trigger:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            destination: None,
            trust_level: "trusted".to_string(),
            requires_arbiter: false,
            coverage: vec!["generated_oracle_ir".to_string(), "triggered_ability".to_string()],
            capability_dependencies: vec!["trigger.event.unblocked_attacker".to_string()],
            effects: vec![json!({"op": "life", "player": "$controller", "delta": 2})],
            modes: Vec::new(),
            handlers: Vec::new(),
            target_schema: None,
            cost_schema: None,
            event_condition: condition,
            trigger_limit: None,
            provenance: json!({"template_id": "fixed-typed-effect-public-attack-trigger-v1"}),
        }
    }

    fn exact_self_unblocked_condition() -> Value {
        json!({
            "all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"}
            ]
        })
    }

    #[test]
    fn lowers_exact_self_unblocked_trigger_distinct_from_attack() {
        let ab = sample_unblocked_ability(
            "creature.unblocked",
            "battlefield",
            Some(exact_self_unblocked_condition()),
        );
        let lowered = lower_unblocked_subscription(6, &ab)
            .expect("valid v6 unblocked trigger should lower")
            .expect("should produce AbilityKind");
        match lowered {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(subscription),
            } => {
                assert_eq!(subscription.source, SourceRoster::Battlefield);
                assert_eq!(subscription.cardinality, Cardinality::EachMember);
                assert_eq!(subscription.limit, None);
                assert_eq!(subscription.intervening, None);
                assert_eq!(
                    subscription.timing,
                    Timing::Unblocked {
                        subject: AttackSubject::Source
                    }
                );
                assert!(subscription.requires_v6());
            }
            other => panic!("unexpected lowered kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_frenzy_granted_unblocked_trigger() {
        let mut ab = sample_unblocked_ability(
            "creature.unblocked",
            "battlefield",
            Some(exact_self_unblocked_condition()),
        );
        ab.ability_id = "trigger:front:n1:granted".to_string();
        ab.provenance = json!({"template_id": "fixed-keyword-frenzy-event-effect-v1"});
        ab.effects = vec![json!({
            "card": "$source.zone_object",
            "op": "modify_stats_until_end_of_turn",
            "power": 1,
            "toughness": 0
        })];
        let lowered = lower_unblocked_subscription(6, &ab)
            .expect("frenzy unblocked trigger should lower")
            .expect("should produce AbilityKind");
        assert!(matches!(
            lowered,
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(subscription),
            } if subscription.timing == Timing::Unblocked { subject: AttackSubject::Source }
        ));
    }

    #[test]
    fn ignores_non_unblocked_events() {
        let ab = sample_unblocked_ability(
            "creature.attacks",
            "battlefield",
            Some(exact_self_unblocked_condition()),
        );
        assert_eq!(lower_unblocked_subscription(6, &ab).unwrap(), None);
    }

    #[test]
    fn rejects_pre_v6_schema() {
        let ab = sample_unblocked_ability(
            "creature.unblocked",
            "battlefield",
            Some(exact_self_unblocked_condition()),
        );
        assert!(lower_unblocked_subscription(5, &ab).is_err());
    }

    #[test]
    fn rejects_non_battlefield_zone_and_trigger_limit() {
        let wrong_zone = sample_unblocked_ability(
            "creature.unblocked",
            "graveyard",
            Some(exact_self_unblocked_condition()),
        );
        assert!(lower_unblocked_subscription(6, &wrong_zone).is_err());

        let mut with_limit = sample_unblocked_ability(
            "creature.unblocked",
            "battlefield",
            Some(exact_self_unblocked_condition()),
        );
        with_limit.trigger_limit = Some(json!({"kind": "once_per_turn"}));
        assert!(lower_unblocked_subscription(6, &with_limit).is_err());
    }

    #[test]
    fn rejects_missing_or_extra_condition_clauses() {
        let missing = sample_unblocked_ability("creature.unblocked", "battlefield", None);
        assert!(lower_unblocked_subscription(6, &missing).is_err());

        let only_ref = sample_unblocked_ability(
            "creature.unblocked",
            "battlefield",
            Some(json!({"field": "card", "op": "eq", "value": "$source.ref"})),
        );
        assert!(lower_unblocked_subscription(6, &only_ref).is_err());

        let extra_clause = sample_unblocked_ability(
            "creature.unblocked",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
                    {"field": "controller", "op": "eq", "value": "$source.controller"}
                ]
            })),
        );
        assert!(lower_unblocked_subscription(6, &extra_clause).is_err());
    }
}
