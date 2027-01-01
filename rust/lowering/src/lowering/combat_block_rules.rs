//! Lowering for `event == "combat.block"` static self-counter block prohibitions.
//!
//! Currently closes the ordinary printed Unleash block restriction
//! (`unleash-self-counter-block-prohibition-v1` /
//! `combat.block.self-counter-prohibition.v1`, CR 509.1b / 702.98a) by reusing
//! the existing runtime `AbilityKind::QualifiedContinuous` pipeline:
//!
//! - `condition`: `PublicCondition::SourceCounterAtLeast { counter: CounterKind::PlusOnePlusOne, minimum: 1 }`
//! - `declaration_rules`: `vec![DeclarationRestriction::CantBlock]`
//! - `recipients`: `RecipientBinding::SourceObject` (battlefield creature)
//!
//! No new `DeclarationRestriction` variant or admission schema change is needed:
//! `layers/quantities.rs` already evaluates `PublicCondition::SourceCounterAtLeast`,
//! `layers/modifiers.rs` already applies `DeclarationRestriction::CantBlock` when the
//! condition holds, and `combat/declaration_rules.rs` already rejects blocking in
//! both `blocker_allows_own_declaration` and `block_evasion_rejection`.

use _np_rules_native::game::artifacts::continuous::{
    ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
};
use _np_rules_native::game::artifacts::instruction::CounterKind;
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::artifacts::quantity::PublicCondition;
use _np_rules_native::game::artifacts::{AbilityKind, CardType};
use _np_rules_native::game::combat::declaration_rules::DeclarationRestriction;
use _np_rules_native::game::layers::Modifier;
use _np_rules_native::game::state::Zone;
use serde_json::Value;

use super::context::{
    LoweringContext, LoweringError, LoweringResult, has_exact_keys, is_version_one,
};
use super::input::AbilityIR;

pub const COMBAT_BLOCK_EVENT: &str = "combat.block";
pub const SELF_COUNTER_BLOCK_PROHIBITION_HANDLER_ID: &str =
    "combat.block.self-counter-prohibition.v1";
pub const UNLEASH_BLOCK_TEMPLATE_ID: &str = "unleash-self-counter-block-prohibition-v1";
pub const SELF_COUNTER_BLOCK_PROHIBITION_CAPABILITY: &str =
    "combat.block.self_counter_prohibition";

const UNLEASH_BLOCK_RULE_ID: &str = "702.98a";
const UNLEASH_COUNTER_NAME: &str = "+1/+1";
const UNLEASH_BLOCK_COVERAGE: &[&str] = &["counter_conditional_block_restriction", "unleash"];
const SELF_COUNTER_BLOCK_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "counter_name",
    "minimum",
    "rule_id",
];

fn has_all_coverage(ability: &AbilityIR, required: &[&str]) -> bool {
    required.iter().all(|tag| ability.has_coverage(tag))
}

fn empty_modifier() -> Modifier {
    Modifier {
        granted_abilities: Vec::new(),
        power: 0,
        toughness: 0,
        keywords: Vec::new(),
        remove_keywords: Vec::new(),
        protection: Vec::new(),
    }
}

fn battlefield_creature_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    }
}

fn is_self_counter_block_handler(handler: &Value) -> bool {
    handler
        .get("handler_id")
        .and_then(Value::as_str)
        == Some(SELF_COUNTER_BLOCK_PROHIBITION_HANDLER_ID)
}

/// Lower a `combat.block` static ability envelope into an `AbilityKind`.
///
/// Returns `Ok(None)` when the ability does not carry a recognized `combat.block`
/// handler so the caller fails closed with the standard unsupported-envelope error.
/// Returns `Err(...)` when a recognized handler violates its closed descriptor,
/// capability, coverage, or envelope invariants.
pub fn lower_combat_block_rule(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != COMBAT_BLOCK_EVENT || ability.active_zone != "battlefield" {
        return Ok(None);
    }
    if ctx.schema_version < 5 {
        return Ok(None);
    }
    if ability.handlers.len() != 1 || !is_self_counter_block_handler(&ability.handlers[0]) {
        return Ok(None);
    }

    if ability.requires_arbiter || ability.trust_level != "trusted" {
        return Err(LoweringError::native(
            "self-counter block prohibition must be trusted without arbiter",
        ));
    }
    if !ability.effects.is_empty()
        || !ability.modes.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
    {
        return Err(LoweringError::native(
            "self-counter block prohibition envelope must have no effects, modes, targets, costs, conditions, limits, or destination",
        ));
    }
    if ability.template_id() != Some(UNLEASH_BLOCK_TEMPLATE_ID) {
        return Err(LoweringError::native(format!(
            "self-counter block prohibition requires template {UNLEASH_BLOCK_TEMPLATE_ID:?}"
        )));
    }
    if !has_all_coverage(ability, UNLEASH_BLOCK_COVERAGE) {
        return Err(LoweringError::native(
            "self-counter block prohibition is missing required unleash coverage tags",
        ));
    }
    if !ability.has_capability(SELF_COUNTER_BLOCK_PROHIBITION_CAPABILITY) {
        return Err(LoweringError::native(format!(
            "self-counter block prohibition requires capability {SELF_COUNTER_BLOCK_PROHIBITION_CAPABILITY:?}"
        )));
    }

    let handler = has_exact_keys(
        &ability.handlers[0],
        SELF_COUNTER_BLOCK_KEYS,
        "self-counter block prohibition handler",
    )?;
    if !is_version_one(&handler["schema_version"]) {
        return Err(LoweringError::native(
            "self-counter block prohibition handler must be schema version 1",
        ));
    }
    if handler["event"].as_str() != Some(COMBAT_BLOCK_EVENT) {
        return Err(LoweringError::native(
            "self-counter block prohibition handler event must be \"combat.block\"",
        ));
    }
    if handler["counter_name"].as_str() != Some(UNLEASH_COUNTER_NAME) {
        return Err(LoweringError::native(
            "unleash self-counter block prohibition requires \"+1/+1\" counter",
        ));
    }
    let minimum = handler["minimum"]
        .as_u64()
        .and_then(|value| u32::try_from(value).ok())
        .ok_or_else(|| {
            LoweringError::native(
                "self-counter block prohibition minimum must be a positive integer",
            )
        })?;
    if minimum != 1 {
        return Err(LoweringError::native(
            "unleash self-counter block prohibition requires minimum 1",
        ));
    }
    if handler["rule_id"].as_str() != Some(UNLEASH_BLOCK_RULE_ID) {
        return Err(LoweringError::native(
            "unleash self-counter block prohibition requires rule_id \"702.98a\"",
        ));
    }

    let modifier = QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients: RecipientBinding::SourceObject {
                predicate: battlefield_creature_predicate(),
            },
            modifier: empty_modifier(),
        },
        condition: Some(PublicCondition::SourceCounterAtLeast {
            counter: CounterKind::PlusOnePlusOne,
            minimum,
        }),
        quantity: None,
        exclude_recipient_from_quantity: false,
        recipient_quantity: None,
        protection: Vec::new(),
        declaration_rules: vec![DeclarationRestriction::CantBlock],
        form: None,
        form_changes: Vec::new(),
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        granted_abilities: Vec::new(),
        all_creature_types: false,
        leveler_bands: None,
        control_change: None,
        station_symbols: None,
    };
    modifier
        .validate(ctx.schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;

    Ok(Some(AbilityKind::QualifiedContinuous { modifier }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn unleash_block_ability() -> AbilityIR {
        AbilityIR {
            key: "0715167b-00b1-45a4-94a0-60d4097a1428:static:front:n2:unleash-block".to_string(),
            ability_id: "static:front:n2:unleash-block".to_string(),
            face_id: Some("front".to_string()),
            event: COMBAT_BLOCK_EVENT.to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            requires_arbiter: false,
            coverage: vec![
                "generated_oracle_ir".to_string(),
                "runtime_static_handler".to_string(),
                "counter_conditional_block_restriction".to_string(),
                "unleash".to_string(),
            ],
            capability_dependencies: vec![SELF_COUNTER_BLOCK_PROHIBITION_CAPABILITY.to_string()],
            handlers: vec![json!({
                "counter_name": "+1/+1",
                "event": "combat.block",
                "handler_id": "combat.block.self-counter-prohibition.v1",
                "minimum": 1,
                "rule_id": "702.98a",
                "schema_version": 1
            })],
            provenance: json!({
                "template_id": "unleash-self-counter-block-prohibition-v1"
            }),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn lowers_unleash_self_counter_block_prohibition_in_v5_and_v6() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ability = unleash_block_ability();

        for schema_version in [5u16, 6u16] {
            let ctx = LoweringContext::new(&record, &program, schema_version);
            let kind = lower_combat_block_rule(&ctx, &ability)
                .unwrap()
                .expect("expected unleash combat.block rule to lower");
            match kind {
                AbilityKind::QualifiedContinuous { modifier } => {
                    assert!(modifier.validate(schema_version).is_ok());
                    assert_eq!(
                        modifier.condition,
                        Some(PublicCondition::SourceCounterAtLeast {
                            counter: CounterKind::PlusOnePlusOne,
                            minimum: 1,
                        })
                    );
                    assert_eq!(
                        modifier.declaration_rules,
                        vec![DeclarationRestriction::CantBlock]
                    );
                    assert_eq!(
                        modifier.base.recipients,
                        RecipientBinding::SourceObject {
                            predicate: battlefield_creature_predicate(),
                        }
                    );
                }
                other => panic!("unexpected AbilityKind: {other:?}"),
            }
        }
    }

    #[test]
    fn rejects_schema_v4_and_unrecognized_handlers() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ability = unleash_block_ability();

        let ctx_v4 = LoweringContext::new(&record, &program, 4);
        assert_eq!(lower_combat_block_rule(&ctx_v4, &ability).unwrap(), None);

        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let mut wrong_handler = ability.clone();
        wrong_handler.handlers[0]["handler_id"] = json!("combat.block.other.v1");
        assert_eq!(
            lower_combat_block_rule(&ctx_v6, &wrong_handler).unwrap(),
            None
        );

        let mut wrong_zone = ability.clone();
        wrong_zone.active_zone = "graveyard".to_string();
        assert_eq!(lower_combat_block_rule(&ctx_v6, &wrong_zone).unwrap(), None);
    }

    #[test]
    fn fails_closed_on_invalid_unleash_envelope_or_descriptor() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let base = unleash_block_ability();

        let mut extra_key = base.clone();
        extra_key.handlers[0]["extra"] = json!(true);
        assert!(lower_combat_block_rule(&ctx, &extra_key).is_err());

        let mut wrong_counter = base.clone();
        wrong_counter.handlers[0]["counter_name"] = json!("-1/-1");
        assert!(lower_combat_block_rule(&ctx, &wrong_counter).is_err());

        let mut wrong_min = base.clone();
        wrong_min.handlers[0]["minimum"] = json!(2);
        assert!(lower_combat_block_rule(&ctx, &wrong_min).is_err());

        let mut zero_min = base.clone();
        zero_min.handlers[0]["minimum"] = json!(0);
        assert!(lower_combat_block_rule(&ctx, &zero_min).is_err());

        let mut wrong_rule = base.clone();
        wrong_rule.handlers[0]["rule_id"] = json!("702.99a");
        assert!(lower_combat_block_rule(&ctx, &wrong_rule).is_err());

        let mut missing_cap = base.clone();
        missing_cap.capability_dependencies.clear();
        assert!(lower_combat_block_rule(&ctx, &missing_cap).is_err());

        let mut missing_cov = base.clone();
        missing_cov.coverage = vec!["unleash".to_string()];
        assert!(lower_combat_block_rule(&ctx, &missing_cov).is_err());

        let mut wrong_template = base.clone();
        wrong_template.provenance = json!({"template_id": "other-template-v1"});
        assert!(lower_combat_block_rule(&ctx, &wrong_template).is_err());

        let mut with_effect = base.clone();
        with_effect.effects.push(json!({"op": "noop"}));
        assert!(lower_combat_block_rule(&ctx, &with_effect).is_err());

        let mut arbiter = base;
        arbiter.requires_arbiter = true;
        assert!(lower_combat_block_rule(&ctx, &arbiter).is_err());
    }
}
