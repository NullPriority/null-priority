//! Combat block trigger classifiers (`creature.blocks` / `creature.becomes_blocked_by`).
//!
//! Covers CR 509.1 / 509.3 declared-blocker trigger shapes:
//! - Controlled blocker filtered by keyword (e.g. "Whenever a creature you control with defender blocks").
//! - Self-blocks trigger with explicit targets (e.g. "Whenever this creature blocks, it deals 1 damage to target attacking creature").
//! - Bidirectional block-pair multi-event (`creature.blocks` + `creature.becomes_blocked_by`)
//!   with strict separation between blocker and attacker facts and optional identical
//!   `block_counterpart_matches` predicate on both branches.

use _np_rules_native::game::artifacts::AbilityKind;
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::events::{BlockSubject, SourceRoster, Timing};
use _np_rules_native::game::state::Zone;
use serde_json::{Value, json};

use crate::lowering::context::{LoweringResult, exact_keys as has_exact_keys};
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::{lower_object_predicate_ext, parse_keyword};
use crate::lowering::triggers::common::{
    build_subscription, condition_opt, conjuncts, controller_clause, eligible_shell, is_atom,
    json_exact_eq, non_null_opt, source_object_clause,
};
use crate::lowering::triggers::{COVERAGE_BATCH, COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT};

/// Match `Whenever a creature you control with <keyword> blocks` (`creature.blocks`).
///
/// Requires exact 2-clause conjunction:
/// - `controller == "$source.controller"`
/// - `keywords contains_any [<single keyword>]`
pub(super) fn classify_controlled_keyword_blocks(ability: &AbilityIR) -> Option<Timing> {
    if ability.event != "creature.blocks" || ability.has_coverage(COVERAGE_BATCH) {
        return None;
    }
    let condition = condition_opt(ability)?;
    let clauses = conjuncts(Some(condition));
    if clauses.len() != 2 {
        return None;
    }
    let ctrl = controller_clause();
    let mut saw_controller = false;
    let mut keyword = None;
    for clause in clauses {
        if json_exact_eq(clause, &ctrl) {
            if saw_controller {
                return None;
            }
            saw_controller = true;
            continue;
        }
        if let Some(val) = is_atom(clause, "keywords", "contains_any") {
            if keyword.is_some() {
                return None;
            }
            let arr = val.as_array()?;
            if arr.len() != 1 {
                return None;
            }
            let kw_raw = arr[0].as_str()?;
            keyword = Some(parse_keyword(kw_raw).ok()?);
            continue;
        }
        return None;
    }
    if !saw_controller {
        return None;
    }
    Some(Timing::Block {
        subject: BlockSubject::ControlledWithKeyword { keyword: keyword? },
    })
}

/// Match `Whenever this creature blocks, ...` (`creature.blocks`) when `target_schema`
/// is present (CR 509.1 / 603.3d — targeted self-block trigger).
pub(super) fn classify_self_block_targeted(ability: &AbilityIR) -> Option<Timing> {
    if ability.event != "creature.blocks" || ability.has_coverage(COVERAGE_BATCH) {
        return None;
    }
    let condition = condition_opt(ability)?;
    if !json_exact_eq(condition, &source_object_clause()) {
        return None;
    }
    Some(Timing::Block {
        subject: BlockSubject::Source,
    })
}

/// Parse one branch condition from a bidirectional block-pair multi-event subscription.
///
/// Enforces strict separation between blocker and attacker branches:
/// - `creature.blocks` branch MUST include `card == "$source.ref"` AND `blocked_attacker` truthy,
///   plus at most one `block_counterpart_matches` query.
/// - `creature.becomes_blocked_by` branch MUST include `card == "$source.ref"` and MUST NOT
///   include `blocked_attacker`, plus at most one `block_counterpart_matches` query.
///
/// Returns the raw query JSON (if present) so the caller can verify both branches carry the
/// exact same counterpart predicate before lowering it once.
pub(super) fn parse_block_pair_branch_query<'a>(
    schema_version: u16,
    event: &str,
    condition: &'a Value,
) -> LoweringResult<Option<Option<&'a Value>>> {
    let src = source_object_clause();
    let blocked_attacker_clause = json!({
        "field": "blocked_attacker",
        "op": "truthy",
        "value": true,
    });
    let clauses = conjuncts(Some(condition));
    if clauses.is_empty() {
        return Ok(None);
    }

    let mut saw_src = false;
    let mut saw_blocked_attacker = false;
    let mut query_val: Option<&'a Value> = None;

    for clause in clauses {
        if json_exact_eq(clause, &src) {
            if saw_src {
                return Ok(None);
            }
            saw_src = true;
            continue;
        }
        if json_exact_eq(clause, &blocked_attacker_clause) {
            if saw_blocked_attacker || event != "creature.blocks" {
                return Ok(None);
            }
            saw_blocked_attacker = true;
            continue;
        }
        if let Some(map) = clause.as_object()
            && has_exact_keys(map, &["field", "op", "value", "query"])
            && map.get("field").and_then(Value::as_str) == Some("block_counterpart_matches")
            && map.get("op").and_then(Value::as_str) == Some("eq")
            && map.get("value").and_then(Value::as_bool) == Some(true)
        {
            if query_val.is_some() {
                return Ok(None);
            }
            let q = &map["query"];
            // Validate predicate parses cleanly under strict v6 rules.
            let _ = lower_object_predicate_ext(
                q,
                Some(&[Zone::Battlefield]),
                None,
                None,
                schema_version,
                false,
                true,
                false,
            )?;
            query_val = Some(q);
            continue;
        }
        return Ok(None);
    }

    if !saw_src {
        return Ok(None);
    }
    match event {
        "creature.blocks" => {
            if !saw_blocked_attacker {
                return Ok(None);
            }
        }
        "creature.becomes_blocked_by" => {
            if saw_blocked_attacker {
                return Ok(None);
            }
        }
        _ => return Ok(None),
    }

    Ok(Some(query_val))
}

/// Match `Whenever this creature blocks or becomes blocked by <creature predicate>`
/// (`fixed-source-block-pair-trigger-v1`).
///
/// Fires per `(attacker, blocker)` pair with strict role separation:
/// - When source is blocker (`creature.blocks`), counterpart predicate matches attacker.
/// - When source is attacker (`creature.becomes_blocked_by`), counterpart predicate matches blocker.
pub(super) fn classify_self_block_counterpart_pair_multi(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<Timing>> {
    if schema_version < 6
        || !matches!(
            ability.event.as_str(),
            "creature.blocks" | "creature.becomes_blocked_by"
        )
        || ability.has_coverage(COVERAGE_BATCH)
        || !(ability.has_coverage(COVERAGE_MULTI_EVENT) || ability.has_coverage(COVERAGE_FRAGMENT))
    {
        return Ok(None);
    }
    let Some(map) = condition_opt(ability).and_then(Value::as_object) else {
        return Ok(None);
    };
    if !has_exact_keys(map, &["event_subscriptions"]) {
        return Ok(None);
    }
    let Some(entries) = map.get("event_subscriptions").and_then(Value::as_array) else {
        return Ok(None);
    };
    if entries.len() != 2 {
        return Ok(None);
    }

    let mut blocks_query: Option<Option<&Value>> = None;
    let mut blocked_by_query: Option<Option<&Value>> = None;

    for entry in entries {
        let Some(entry_map) = entry.as_object() else {
            return Ok(None);
        };
        if !has_exact_keys(entry_map, &["event", "condition"]) {
            return Ok(None);
        }
        let Some(event) = entry_map["event"].as_str() else {
            return Ok(None);
        };
        let Some(parsed_query) =
            parse_block_pair_branch_query(schema_version, event, &entry_map["condition"])?
        else {
            return Ok(None);
        };
        match event {
            "creature.blocks" if blocks_query.is_none() => blocks_query = Some(parsed_query),
            "creature.becomes_blocked_by" if blocked_by_query.is_none() => {
                blocked_by_query = Some(parsed_query);
            }
            _ => return Ok(None),
        }
    }

    let (Some(q_blocks), Some(q_blocked_by)) = (blocks_query, blocked_by_query) else {
        return Ok(None);
    };

    let counterpart: Option<ObjectPredicate> = match (q_blocks, q_blocked_by) {
        (None, None) => None,
        (Some(a), Some(b)) if json_exact_eq(a, b) => Some(lower_object_predicate_ext(
            a,
            Some(&[Zone::Battlefield]),
            None,
            None,
            schema_version,
            false,
            true,
            false,
        )?),
        _ => return Ok(None),
    };

    Ok(Some(Timing::BlockCounterpartPair { counterpart }))
}

/// Entrypoint called from `combat::lower_combat_trigger_extension` for Wave 6B block triggers.
pub(super) fn lower_block_trigger_leaf(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if schema_version < 6 {
        return Ok(None);
    }
    if non_null_opt(&ability.trigger_limit).is_some() {
        return Ok(None);
    }
    let has_targets = non_null_opt(&ability.target_schema).is_some();
    if !has_targets
        && let Some(timing) = classify_controlled_keyword_blocks(ability)
    {
        return build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some);
    }
    if !has_targets
        && let Some(timing) = classify_self_block_counterpart_pair_multi(schema_version, ability)?
    {
        return build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some);
    }
    if has_targets
        && eligible_shell(
            ability,
            &["battlefield"],
            true,
            true,
            true,
            true,
            true,
            false,
        )
        && let Some(timing) = classify_self_block_targeted(ability)
    {
        return build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some);
    }
    Ok(None)
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::Keyword;
    use _np_rules_native::game::events::Cardinality;

    fn make_block_ability(
        event: &str,
        event_condition: Option<Value>,
        target_schema: Option<Value>,
        coverage: &[&str],
    ) -> AbilityIR {
        AbilityIR {
            key: "front:n1".to_string(),
            ability_id: "n1".to_string(),
            event: event.to_string(),
            active_zone: "battlefield".to_string(),
            trust_level: "trusted".to_string(),
            coverage: coverage.iter().map(|s| (*s).to_string()).collect(),
            effects: vec![json!({"op": "life", "player": "$controller", "delta": 2})],
            event_condition,
            target_schema,
            trigger_limit: None,
            modes: Vec::new(),
            requires_arbiter: false,
            ..Default::default()
        }
    }

    fn pair_condition(query: Option<Value>) -> Value {
        let mut blocks_clauses = vec![
            source_object_clause(),
            json!({"field": "blocked_attacker", "op": "truthy", "value": true}),
        ];
        let mut blocked_by_clauses = vec![source_object_clause()];
        if let Some(q) = query {
            let clause = json!({
                "field": "block_counterpart_matches",
                "op": "eq",
                "value": true,
                "query": q,
            });
            blocks_clauses.push(clause.clone());
            blocked_by_clauses.push(clause);
        }
        let blocked_by_cond = if blocked_by_clauses.len() == 1 {
            blocked_by_clauses.pop().unwrap()
        } else {
            json!({"all": blocked_by_clauses})
        };
        json!({
            "event_subscriptions": [
                {"event": "creature.blocks", "condition": {"all": blocks_clauses}},
                {"event": "creature.becomes_blocked_by", "condition": blocked_by_cond},
            ]
        })
    }

    #[test]
    fn perimeter_captain_controlled_defender_blocks() {
        let cond = json!({
            "all": [
                controller_clause(),
                {"field": "keywords", "op": "contains_any", "value": ["defender"]},
            ]
        });
        let ab = make_block_ability("creature.blocks", Some(cond), None, &[]);
        let timing = classify_controlled_keyword_blocks(&ab).expect("should match");
        assert_eq!(
            timing,
            Timing::Block {
                subject: BlockSubject::ControlledWithKeyword {
                    keyword: Keyword::Defender,
                },
            }
        );
    }

    #[test]
    fn controlled_keyword_rejects_wrong_event_or_multiple_keywords() {
        let cond = json!({
            "all": [
                controller_clause(),
                {"field": "keywords", "op": "contains_any", "value": ["defender", "reach"]},
            ]
        });
        let ab = make_block_ability("creature.blocks", Some(cond), None, &[]);
        assert!(classify_controlled_keyword_blocks(&ab).is_none());

        let single_kw = json!({
            "all": [
                controller_clause(),
                {"field": "keywords", "op": "contains_any", "value": ["defender"]},
            ]
        });
        let wrong_ev =
            make_block_ability("creature.becomes_blocked_by", Some(single_kw), None, &[]);
        assert!(classify_controlled_keyword_blocks(&wrong_ev).is_none());
    }

    #[test]
    fn elite_javelineer_targeted_self_block() {
        let target = json!({
            "categories": ["permanent"],
            "combat_state": "attacking",
            "count": 1,
            "types_any": ["creature"],
            "zones": ["battlefield"],
        });
        let ab = make_block_ability(
            "creature.blocks",
            Some(source_object_clause()),
            Some(target),
            &[],
        );
        let lowered = lower_block_trigger_leaf(6, &ab)
            .expect("lowering ok")
            .expect("should lower");
        match lowered {
            AbilityKind::Triggered { event } => {
                let subs = event.subscriptions();
                assert_eq!(subs.len(), 1);
                assert_eq!(
                    subs[0].timing,
                    Timing::Block {
                        subject: BlockSubject::Source,
                    }
                );
                assert_eq!(subs[0].cardinality, Cardinality::EachMember);
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }
    }

    #[test]
    fn unfiltered_self_block_counterpart_pair_lowers() {
        let ab = make_block_ability(
            "creature.blocks",
            Some(pair_condition(None)),
            None,
            &[COVERAGE_MULTI_EVENT],
        );
        let timing = classify_self_block_counterpart_pair_multi(6, &ab)
            .expect("ok")
            .expect("should match");
        assert_eq!(timing, Timing::BlockCounterpartPair { counterpart: None });
    }

    #[test]
    fn filtered_self_block_counterpart_pair_color_and_subtype() {
        let gw_query = json!({
            "colors_all": [],
            "colors_any": ["G", "W"],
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
        });
        let ab_gw = make_block_ability(
            "creature.blocks",
            Some(pair_condition(Some(gw_query))),
            None,
            &[COVERAGE_MULTI_EVENT],
        );
        let timing_gw = classify_self_block_counterpart_pair_multi(6, &ab_gw)
            .expect("ok")
            .expect("should match G/W filter");
        assert!(matches!(
            timing_gw,
            Timing::BlockCounterpartPair { counterpart: Some(_) }
        ));

        let non_wall_query = json!({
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
        });
        let ab_wall = make_block_ability(
            "creature.blocks",
            Some(pair_condition(Some(non_wall_query))),
            None,
            &[COVERAGE_MULTI_EVENT],
        );
        let timing_wall = classify_self_block_counterpart_pair_multi(6, &ab_wall)
            .expect("ok")
            .expect("should match non-Wall filter");
        assert!(matches!(
            timing_wall,
            Timing::BlockCounterpartPair { counterpart: Some(_) }
        ));
    }

    #[test]
    fn block_counterpart_pair_rejects_missing_blocked_attacker_guard() {
        let cond = json!({
            "event_subscriptions": [
                {"event": "creature.blocks", "condition": source_object_clause()},
                {"event": "creature.becomes_blocked_by", "condition": source_object_clause()},
            ]
        });
        let ab = make_block_ability("creature.blocks", Some(cond), None, &[COVERAGE_MULTI_EVENT]);
        assert!(
            classify_self_block_counterpart_pair_multi(6, &ab)
                .expect("ok")
                .is_none()
        );
    }

    #[test]
    fn block_counterpart_pair_rejects_blocked_attacker_on_becomes_blocked_by() {
        let cond = json!({
            "event_subscriptions": [
                {"event": "creature.blocks", "condition": {"all": [
                    source_object_clause(),
                    {"field": "blocked_attacker", "op": "truthy", "value": true},
                ]}},
                {"event": "creature.becomes_blocked_by", "condition": {"all": [
                    source_object_clause(),
                    {"field": "blocked_attacker", "op": "truthy", "value": true},
                ]}},
            ]
        });
        let ab = make_block_ability("creature.blocks", Some(cond), None, &[COVERAGE_MULTI_EVENT]);
        assert!(
            classify_self_block_counterpart_pair_multi(6, &ab)
                .expect("ok")
                .is_none()
        );
    }

    #[test]
    fn block_counterpart_pair_rejects_mismatched_queries() {
        let q1 = json!({
            "colors_all": [], "colors_any": ["W"], "controller": null, "exclude_ref": null,
            "excluded_types": [], "include_phased_out": false, "keywords_all": [],
            "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
            "tapped": null, "token": null, "types_all": ["creature"], "types_any": [],
            "zones": ["battlefield"],
        });
        let q2 = json!({
            "colors_all": [], "colors_any": ["G"], "controller": null, "exclude_ref": null,
            "excluded_types": [], "include_phased_out": false, "keywords_all": [],
            "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
            "tapped": null, "token": null, "types_all": ["creature"], "types_any": [],
            "zones": ["battlefield"],
        });
        let cond = json!({
            "event_subscriptions": [
                {"event": "creature.blocks", "condition": {"all": [
                    source_object_clause(),
                    {"field": "blocked_attacker", "op": "truthy", "value": true},
                    {"field": "block_counterpart_matches", "op": "eq", "value": true, "query": q1},
                ]}},
                {"event": "creature.becomes_blocked_by", "condition": {"all": [
                    source_object_clause(),
                    {"field": "block_counterpart_matches", "op": "eq", "value": true, "query": q2},
                ]}},
            ]
        });
        let ab = make_block_ability("creature.blocks", Some(cond), None, &[COVERAGE_MULTI_EVENT]);
        assert!(
            classify_self_block_counterpart_pair_multi(6, &ab)
                .expect("ok")
                .is_none()
        );
    }
}
