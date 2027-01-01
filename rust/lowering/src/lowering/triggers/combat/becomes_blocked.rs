//! Lowering classifier for `creature.becomes_blocked` triggers (CR 509.1h).
//!
//! `creature.becomes_blocked` fires at most once per blocked attacker per combat
//! (even if multiple blockers are declared against it), distinct from
//! `creature.blocks` / `Timing::Block` which matches blockers and may share
//! `(observer, ability)` deduplication.

use _np_rules_native::game::artifacts::AbilityKind;
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::events::{BecomesBlockedSubject, SourceRoster, Timing};
use _np_rules_native::game::state::Zone;
use serde_json::json;

use crate::lowering::context::LoweringResult;
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::lower_object_predicate_ext;
use super::blocks::parse_block_pair_branch_query;
use super::super::common::{
    build_subscription, condition_opt, controller_clause, eligible_shell, has_modal_body,
    json_exact_eq, non_null_opt, source_object_clause,
};
use super::super::{COVERAGE_BATCH, COVERAGE_FRAGMENT};

fn attached_creature_clause() -> serde_json::Value {
    json!({
        "field": "source_attachment_target_ref",
        "op": "eq",
        "value": "$context.card",
    })
}

/// Classify a v6+ `creature.becomes_blocked` trigger into `Timing::BecomesBlocked`.
///
/// No-target `source_object_clause()` triggers are intentionally left to
/// `classify_v6_block` (`Timing::Block { subject: BlockSubject::SourceBecomesBlocked }`)
/// to preserve existing compatibility with legacy v6 self-becomes-blocked tests.
/// `null` conditions fail closed because unconditioned block triggers require an
/// explicit subject clause (e.g. Battle-Scarred Goblin's `p2_b5_10` template).
pub(crate) fn classify_becomes_blocked(
    schema_version: u16,
    ability: &AbilityIR,
) -> Option<Timing> {
    if schema_version < 6
        || ability.event != "creature.becomes_blocked"
        || ability.has_coverage(COVERAGE_BATCH)
        || !ability.has_coverage(COVERAGE_FRAGMENT)
    {
        return None;
    }
    let condition = condition_opt(ability)?;
    let has_targets = non_null_opt(&ability.target_schema).is_some();

    let subject = if json_exact_eq(condition, &source_object_clause()) {
        if !has_targets {
            return None;
        }
        BecomesBlockedSubject::Source
    } else if json_exact_eq(condition, &controller_clause()) {
        BecomesBlockedSubject::Controlled
    } else if json_exact_eq(condition, &attached_creature_clause()) {
        BecomesBlockedSubject::AttachedCreature
    } else {
        return None;
    };

    Some(Timing::BecomesBlocked { subject })
}

/// Classify a v6+ single-event `creature.becomes_blocked_by` trigger into
/// `Timing::BecomesBlockedBy` (CR 509.1h per-blocker trigger).
///
/// Reuses `blocks::parse_block_pair_branch_query` so `card == "$source.ref"`,
/// rejection of `blocked_attacker`, and optional `block_counterpart_matches`
/// predicate validation stay aligned with bidirectional block-pair triggers.
/// Leaves `source_attachment_target_ref` (Infiltration Lens) to
/// `Timing::EquippedBlockedByCreature` and fails closed on targets, trigger
/// limits, batch coverage, and unknown clauses (e.g. `new_block_by_creature`).
pub(crate) fn classify_becomes_blocked_by(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<Timing>> {
    if schema_version < 6
        || ability.event != "creature.becomes_blocked_by"
        || ability.has_coverage(COVERAGE_BATCH)
        || !ability.has_coverage(COVERAGE_FRAGMENT)
        || non_null_opt(&ability.target_schema).is_some()
        || non_null_opt(&ability.trigger_limit).is_some()
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    let Some(query_opt) =
        parse_block_pair_branch_query(schema_version, "creature.becomes_blocked_by", condition)?
    else {
        return Ok(None);
    };
    let blocker: Option<ObjectPredicate> = match query_opt {
        None => None,
        Some(q) => Some(lower_object_predicate_ext(
            q,
            Some(&[Zone::Battlefield]),
            None,
            None,
            schema_version,
            false,
            true,
            false,
        )?),
    };
    Ok(Some(Timing::BecomesBlockedBy { blocker }))
}

pub(crate) fn lower_becomes_blocked_trigger(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let allow_modal = has_modal_body(ability, schema_version);
    if !eligible_shell(
        ability,
        &["battlefield"],
        !allow_modal,
        true,
        true,
        true,
        true,
        false,
    ) || non_null_opt(&ability.trigger_limit).is_some()
    {
        return Ok(None);
    }
    if let Some(timing) = classify_becomes_blocked(schema_version, ability) {
        return build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some);
    }
    if let Some(timing) = classify_becomes_blocked_by(schema_version, ability)? {
        return build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some);
    }
    Ok(None)
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::trigger::TriggerEvent;
    use _np_rules_native::game::events::{Cardinality, Subscription};
    use serde_json::Value;

    fn make_ability(
        event: &str,
        active_zone: &str,
        event_condition: Option<Value>,
        target_schema: Option<Value>,
        coverage: &[&str],
    ) -> AbilityIR {
        AbilityIR {
            key: "front:n1".to_string(),
            ability_id: "n1".to_string(),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            trust_level: "trusted".to_string(),
            coverage: coverage.iter().map(|s| (*s).to_string()).collect(),
            effects: vec![json!({"op": "damage", "amount": 1, "source": "$source", "target": "$target.0"})],
            event_condition,
            target_schema,
            ..AbilityIR::default()
        }
    }

    fn expected(subject: BecomesBlockedSubject) -> AbilityKind {
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::BecomesBlocked { subject },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        }
    }

    #[test]
    fn lowers_self_with_target_controlled_and_attached_subjects() {
        let target = json!({
            "categories": ["permanent"],
            "count": 1,
            "types_any": ["creature"],
            "zones": ["battlefield"],
        });

        let self_targeted = make_ability(
            "creature.becomes_blocked",
            "battlefield",
            Some(source_object_clause()),
            Some(target.clone()),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_becomes_blocked_trigger(6, &self_targeted)
                .unwrap()
                .unwrap(),
            expected(BecomesBlockedSubject::Source)
        );

        let controlled_no_target = make_ability(
            "creature.becomes_blocked",
            "battlefield",
            Some(controller_clause()),
            None,
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_becomes_blocked_trigger(6, &controlled_no_target)
                .unwrap()
                .unwrap(),
            expected(BecomesBlockedSubject::Controlled)
        );

        let controlled_targeted = make_ability(
            "creature.becomes_blocked",
            "battlefield",
            Some(controller_clause()),
            Some(target.clone()),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_becomes_blocked_trigger(6, &controlled_targeted)
                .unwrap()
                .unwrap(),
            expected(BecomesBlockedSubject::Controlled)
        );

        let attached_targeted = make_ability(
            "creature.becomes_blocked",
            "battlefield",
            Some(attached_creature_clause()),
            Some(target),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            lower_becomes_blocked_trigger(6, &attached_targeted)
                .unwrap()
                .unwrap(),
            expected(BecomesBlockedSubject::AttachedCreature)
        );
    }

    #[test]
    fn fails_closed_for_invalid_envelopes_and_leaves_untargeted_self_to_legacy_path() {
        // Untargeted self stays on Timing::Block { SourceBecomesBlocked }.
        let self_untargeted = make_ability(
            "creature.becomes_blocked",
            "battlefield",
            Some(source_object_clause()),
            None,
            &[COVERAGE_FRAGMENT],
        );
        assert!(
            lower_becomes_blocked_trigger(6, &self_untargeted)
                .unwrap()
                .is_none()
        );

        // Null condition fails closed.
        let null_cond = make_ability(
            "creature.becomes_blocked",
            "battlefield",
            None,
            None,
            &[COVERAGE_FRAGMENT],
        );
        assert!(
            lower_becomes_blocked_trigger(6, &null_cond)
                .unwrap()
                .is_none()
        );

        // Schema version < 6 fails closed.
        let controlled = make_ability(
            "creature.becomes_blocked",
            "battlefield",
            Some(controller_clause()),
            None,
            &[COVERAGE_FRAGMENT],
        );
        assert!(
            lower_becomes_blocked_trigger(5, &controlled)
                .unwrap()
                .is_none()
        );

        // Batch coverage fails closed.
        let batched = make_ability(
            "creature.becomes_blocked",
            "battlefield",
            Some(controller_clause()),
            None,
            &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
        );
        assert!(
            lower_becomes_blocked_trigger(6, &batched)
                .unwrap()
                .is_none()
        );

        // Trigger limit fails closed.
        let mut limited = controlled.clone();
        limited.trigger_limit = Some(json!({"kind": "once_per_turn"}));
        assert!(
            lower_becomes_blocked_trigger(6, &limited)
                .unwrap()
                .is_none()
        );

        // Non-battlefield zone fails closed.
        let gy = make_ability(
            "creature.becomes_blocked",
            "graveyard",
            Some(controller_clause()),
            None,
            &[COVERAGE_FRAGMENT],
        );
        assert!(lower_becomes_blocked_trigger(6, &gy).unwrap().is_none());

        // Wrong event fails closed.
        let blocks = make_ability(
            "creature.blocks",
            "battlefield",
            Some(controller_clause()),
            None,
            &[COVERAGE_FRAGMENT],
        );
        assert!(
            lower_becomes_blocked_trigger(6, &blocks)
                .unwrap()
                .is_none()
        );

        // Unknown condition shape fails closed.
        let unknown = make_ability(
            "creature.becomes_blocked",
            "battlefield",
            Some(json!({"field": "power", "op": "gte", "value": 4})),
            None,
            &[COVERAGE_FRAGMENT],
        );
        assert!(
            lower_becomes_blocked_trigger(6, &unknown)
                .unwrap()
                .is_none()
        );
    }

    #[test]
    fn lowers_becomes_blocked_by_filters_and_fails_closed_on_invalid_shapes() {
        let blocked_by_with_query = |query: Value| {
            make_ability(
                "creature.becomes_blocked_by",
                "battlefield",
                Some(json!({
                    "all": [
                        source_object_clause(),
                        {
                            "field": "block_counterpart_matches",
                            "op": "eq",
                            "value": true,
                            "query": query,
                        }
                    ]
                })),
                None,
                &[COVERAGE_FRAGMENT],
            )
        };

        // Green creature filter (Phyrexian Reaper shape).
        let green_ab = blocked_by_with_query(json!({
            "colors_all": [],
            "colors_any": ["G"],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["creature"],
            "types_any": [],
            "zones": ["battlefield"],
        }));
        match lower_becomes_blocked_trigger(6, &green_ab).unwrap().unwrap() {
            AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) } => {
                assert!(matches!(sub.timing, Timing::BecomesBlockedBy { blocker: Some(_) }));
                assert!(TriggerEvent::Subscription(sub).is_closed());
            }
            other => panic!("unexpected lowered kind: {other:?}"),
        }

        // Non-Wall creature filter (Infernal Medusa shape).
        let non_wall_ab = blocked_by_with_query(json!({
            "colorless": null,
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_subtypes": ["wall"],
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "state_predicate": null,
            "subtypes_all": [],
            "subtypes_any": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["creature"],
            "types_any": [],
            "zones": ["battlefield"],
        }));
        match lower_becomes_blocked_trigger(6, &non_wall_ab).unwrap().unwrap() {
            AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) } => {
                assert!(matches!(sub.timing, Timing::BecomesBlockedBy { blocker: Some(_) }));
            }
            other => panic!("unexpected lowered kind: {other:?}"),
        }

        // Rejects blocked_attacker guard on becomes_blocked_by.
        let bad_guard = make_ability(
            "creature.becomes_blocked_by",
            "battlefield",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {"field": "blocked_attacker", "op": "truthy", "value": true},
                ]
            })),
            None,
            &[COVERAGE_FRAGMENT],
        );
        assert!(lower_becomes_blocked_trigger(6, &bad_guard).unwrap().is_none());

        // Leaves Infiltration Lens equipped shape to Timing::EquippedBlockedByCreature.
        let equipped = make_ability(
            "creature.becomes_blocked_by",
            "battlefield",
            Some(attached_creature_clause()),
            None,
            &[COVERAGE_FRAGMENT],
        );
        assert!(lower_becomes_blocked_trigger(6, &equipped).unwrap().is_none());

        // Fails closed on Extraction Integrant new_block_by_creature.
        let granted = make_ability(
            "creature.becomes_blocked_by",
            "battlefield",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {"field": "new_block_by_creature", "op": "eq", "value": true},
                ]
            })),
            None,
            &[COVERAGE_FRAGMENT],
        );
        assert!(lower_becomes_blocked_trigger(6, &granted).unwrap().is_none());

        // Fails closed on schema version < 6.
        assert!(lower_becomes_blocked_trigger(5, &green_ab).unwrap().is_none());
    }
}
