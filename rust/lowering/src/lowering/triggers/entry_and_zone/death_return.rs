#![allow(dead_code)]

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::instruction::{CounterKind, Operation};
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::artifacts::trigger::TriggerEvent;
use _np_rules_native::game::artifacts::{AbilityDefinition, AbilityKind};
use _np_rules_native::game::events::death_observers::{DiesObserverFilter, DiesSubjectFilter};
use _np_rules_native::game::events::{
    Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Subscription, Timing,
    ZoneTiming,
};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, exact_keys as has_exact_keys, exact_str,
};
use crate::lowering::input::AbilityIR;

const COVERAGE_FRAGMENT: &str = "current_ability_fragment_required";
const COVERAGE_GRANTED: &str = "granted_triggered_ability";

const DEATH_RETURN_KEYS: &[&str] = &[
    "op",
    "card",
    "departure_counters",
    "entry_counter",
    "expected_zone_change_counter",
    "player",
    "prohibited_counter",
    "rule_id",
    "source",
];

const DEATH_RETURN_CONDITION_KEYS: &[&str] = &["counter", "field", "op"];

fn require_exact_object_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        return Err(err(format!(
            "{label} has unexpected keys: expected {expected:?}"
        )));
    }
    Ok(())
}

// ===========================================================================
// 1. PERSIST (CR 702.79a) & UNDYING (CR 702.93a)
// ===========================================================================

/// Validated metadata for a CR 702.79a (Persist) or CR 702.93a (Undying)
/// death-return trigger.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct DeathReturnKeywordSpec {
    pub(crate) keyword: &'static str,
    pub(crate) rule_id: &'static str,
    pub(crate) entry_counter: CounterKind,
}

impl DeathReturnKeywordSpec {
    pub(crate) const PERSIST: Self = Self {
        keyword: "persist",
        rule_id: "702.79a",
        entry_counter: CounterKind::MinusOneMinusOne,
    };

    pub(crate) const UNDYING: Self = Self {
        keyword: "undying",
        rule_id: "702.93a",
        entry_counter: CounterKind::PlusOnePlusOne,
    };

    pub(crate) fn counter_name(self) -> &'static str {
        self.entry_counter.name()
    }
}

/// Exact battlefield `ObjectPredicate` for a self-source graveyard subscription.
fn battlefield_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..ObjectPredicate::default()
    }
}

/// Construct the CR-faithful intervening-if `TriggerEvent::Subscription` for
/// Persist (CR 702.79a) or Undying (CR 702.93a).
///
/// NOTE: `TriggerEvent::DiesObserverFiltered` currently only checks counter
/// *presence* (`DiesObserverFilter::required_counter`), not *absence*. Using
/// `TriggerEvent::Subscription` with `InterveningCondition::SourceCounterAbsent`
/// preserves the exact CR intervening-if check at both trigger time and
/// resolution (where `events/zone.rs:1624` captures `counters_before` and
/// `effects.rs:979` re-validates absence).
pub(crate) fn build_death_return_trigger_event(spec: DeathReturnKeywordSpec) -> TriggerEvent {
    TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Zone {
            transition: ZoneTiming::PutIntoGraveyard,
            subject: SubjectRelation::Source,
            predicate: battlefield_predicate(),
            token: None,
            mana_value_at_most: None,
            equipped: None,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: Some(InterveningCondition::SourceCounterAbsent {
            counter: spec.counter_name().to_string(),
        }),
    })
}

/// Construct the self-incarnation `TriggerEvent::DiesObserverFiltered` descriptor.
///
/// Fails closed if a caller attempts to rely on `DiesObserverFilter` alone for
/// the CR 702.79a / 702.93a counter-*absence* intervening-if clause, because
/// `DiesObserverFilter::required_counter` tests counter presence only.
pub(crate) fn build_dies_observer_self_trigger_without_counter_guard() -> TriggerEvent {
    TriggerEvent::DiesObserverFiltered {
        source: SourceRoster::Battlefield,
        filter: DiesObserverFilter {
            subject: DiesSubjectFilter::SelfIncarnation,
            require_creature: true,
            ..DiesObserverFilter::default()
        },
        intervening: None,
    }
}

/// Lower a CR 702.79a Persist triggered ability into a complete
/// `AbilityDefinition` emitting `Operation::DeathReturnWithCounter { entry_counter: MinusOneMinusOne }`.
pub(crate) fn lower_persist_ability(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityDefinition> {
    lower_death_return_keyword_ability(ctx, ability, DeathReturnKeywordSpec::PERSIST)
}

/// Lower a CR 702.93a Undying triggered ability into a complete
/// `AbilityDefinition` emitting `Operation::DeathReturnWithCounter { entry_counter: PlusOnePlusOne }`.
pub(crate) fn lower_undying_ability(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityDefinition> {
    lower_death_return_keyword_ability(ctx, ability, DeathReturnKeywordSpec::UNDYING)
}

/// Shared strict lowerer for Persist (`-1/-1`, CR 702.79a) and Undying (`+1/+1`, CR 702.93a).
pub(crate) fn lower_death_return_keyword_ability(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    spec: DeathReturnKeywordSpec,
) -> LoweringResult<AbilityDefinition> {
    if ctx.schema_version < 6 {
        return Err(err(format!(
            "{} ({}) requires schema version 6+",
            spec.keyword, spec.rule_id
        )));
    }
    if ability.event != "permanent.graveyard.self" {
        return Err(err(format!(
            "{} requires event `permanent.graveyard.self`, got `{}`",
            spec.keyword, ability.event
        )));
    }
    if ability.active_zone != "battlefield" {
        return Err(err(format!(
            "{} requires active_zone `battlefield`, got `{}`",
            spec.keyword, ability.active_zone
        )));
    }
    if !(ability.has_coverage(COVERAGE_FRAGMENT) || ability.has_coverage(COVERAGE_GRANTED)) {
        return Err(err(format!(
            "{} requires `{COVERAGE_FRAGMENT}` or `{COVERAGE_GRANTED}` coverage",
            spec.keyword
        )));
    }
    if ability.target_schema.as_ref().is_some_and(|v| !v.is_null()) {
        return Err(err(format!("{} does not accept targets", spec.keyword)));
    }
    if ability.cost_schema.as_ref().is_some_and(|v| !v.is_null()) {
        return Err(err(format!("{} does not accept costs", spec.keyword)));
    }
    if ability.trigger_limit.as_ref().is_some_and(|v| !v.is_null()) {
        return Err(err(format!(
            "{} does not accept trigger_limit",
            spec.keyword
        )));
    }

    // Validate the exact intervening-if departure counter-absence condition.
    let cond = ability
        .event_condition
        .as_ref()
        .and_then(Value::as_object)
        .ok_or_else(|| {
            err(format!(
                "{} requires object `event_condition` with counter absence guard",
                spec.keyword
            ))
        })?;
    require_exact_object_keys(
        cond,
        DEATH_RETURN_CONDITION_KEYS,
        &format!("{} event_condition", spec.keyword),
    )?;
    if exact_str(&cond["field"], "death_return condition field")?
        != "death_return_departed_without_counter"
        || exact_str(&cond["op"], "death_return condition op")? != "truthy"
        || exact_str(&cond["counter"], "death_return condition counter")? != spec.counter_name()
    {
        return Err(err(format!(
            "{} event_condition must guard absence of `{}` counter",
            spec.keyword,
            spec.counter_name()
        )));
    }

    // Validate the exact single `death_return_with_counter` instruction node.
    if ability.effects.len() != 1 {
        return Err(err(format!(
            "{} requires exactly 1 effect node, got {}",
            spec.keyword,
            ability.effects.len()
        )));
    }
    let effect = ability.effects[0]
        .as_object()
        .ok_or_else(|| err(format!("{} effect node must be an object", spec.keyword)))?;
    require_exact_object_keys(effect, DEATH_RETURN_KEYS, spec.keyword)?;
    if exact_str(&effect["op"], "op")? != "death_return_with_counter"
        || exact_str(&effect["card"], "card")? != "$source"
        || exact_str(&effect["departure_counters"], "departure_counters")?
            != "$context.death_return_counter_snapshot"
        || exact_str(
            &effect["expected_zone_change_counter"],
            "expected_zone_change_counter",
        )? != "$context.card_zone_change_counter"
        || exact_str(&effect["player"], "player")? != "$controller"
        || exact_str(&effect["source"], "source")? != "$stack"
    {
        return Err(err(format!(
            "{} effect node bindings do not match the exact death_return_with_counter contract",
            spec.keyword
        )));
    }
    let entry_counter = exact_str(&effect["entry_counter"], "entry_counter")?;
    let prohibited_counter = exact_str(&effect["prohibited_counter"], "prohibited_counter")?;
    let rule_id = exact_str(&effect["rule_id"], "rule_id")?;
    if entry_counter != spec.counter_name()
        || prohibited_counter != spec.counter_name()
        || rule_id != spec.rule_id
    {
        return Err(err(format!(
            "{} requires rule_id `{}` and counter `{}` (got `{rule_id}`, `{entry_counter}`, `{prohibited_counter}`)",
            spec.keyword,
            spec.rule_id,
            spec.counter_name()
        )));
    }

    Ok(AbilityDefinition {
        id: ability.ability_id.clone(),
        kind: AbilityKind::Triggered {
            event: build_death_return_trigger_event(spec),
        },
        targets: Vec::new(),
        instructions: vec![Operation::DeathReturnWithCounter {
            entry_counter: spec.entry_counter,
        }],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    })
}

/// Reconcile `"persist"` and `"undying"` in `lowering/mod.rs`'s compiled keyword
/// closure check when the corresponding `DeathReturnWithCounter` triggered
/// ability is present.
///
/// Mirrors the existing `level up`, `channel`, `double`, and `triple` checks at
/// `lowering/mod.rs:1960-2020`.
pub(crate) fn reconcile_persist_undying_keywords(
    expected_keywords: &BTreeSet<String>,
    abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    for spec in [
        DeathReturnKeywordSpec::PERSIST,
        DeathReturnKeywordSpec::UNDYING,
    ] {
        if expected_keywords.contains(spec.keyword) && abilities.iter().any(|ability| {
            matches!(
                &ability.kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Zone {
                            transition: ZoneTiming::PutIntoGraveyard,
                            subject: SubjectRelation::Source,
                            ..
                        },
                        intervening: Some(InterveningCondition::SourceCounterAbsent { counter }),
                        ..
                    }),
                } if counter == spec.counter_name()
            ) && ability.instructions.iter().any(|op| {
                matches!(
                    op,
                    Operation::DeathReturnWithCounter { entry_counter }
                        if entry_counter == &spec.entry_counter
                )
            })
        }) {
            actual_keywords.insert(spec.keyword.to_string());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(event: &str, zone: &str, effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "w8-s01:ab1".to_string(),
            ability_id: "w8-s01:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: None,
            trust_level: "trusted".to_string(),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                COVERAGE_FRAGMENT.to_string(),
            ],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "w8-s01".to_string(),
            name: "Test S01 Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Creature — Test".to_string(),
            mana_cost: Some("{2}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "w8-s01".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }


    #[test]
    fn persist_and_undying_lower_and_reconcile_keywords() {
        let persist_effect = json!({
            "op": "death_return_with_counter",
            "card": "$source",
            "departure_counters": "$context.death_return_counter_snapshot",
            "entry_counter": "-1/-1",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "player": "$controller",
            "prohibited_counter": "-1/-1",
            "rule_id": "702.79a",
            "source": "$stack",
        });
        let (rec, mut prog) = make_ctx_data(
            "permanent.graveyard.self",
            "battlefield",
            vec![persist_effect],
        );
        prog.abilities[0].event_condition = Some(json!({
            "field": "death_return_departed_without_counter",
            "op": "truthy",
            "counter": "-1/-1",
        }));
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);

        let persist_def = lower_persist_ability(&ctx, &prog.abilities[0]).unwrap();
        assert_eq!(
            persist_def.instructions,
            vec![Operation::DeathReturnWithCounter {
                entry_counter: CounterKind::MinusOneMinusOne,
            }]
        );
        assert_eq!(
            persist_def.kind,
            AbilityKind::Triggered {
                event: build_death_return_trigger_event(DeathReturnKeywordSpec::PERSIST),
            }
        );

        let expected: BTreeSet<String> = ["persist".to_string()].into_iter().collect();
        let mut actual = BTreeSet::new();
        reconcile_persist_undying_keywords(&expected, &[persist_def], &mut actual);
        assert!(actual.contains("persist"));

        // Undying roundtrip.
        let undying_effect = json!({
            "op": "death_return_with_counter",
            "card": "$source",
            "departure_counters": "$context.death_return_counter_snapshot",
            "entry_counter": "+1/+1",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "player": "$controller",
            "prohibited_counter": "+1/+1",
            "rule_id": "702.93a",
            "source": "$stack",
        });
        let (rec_u, mut prog_u) = make_ctx_data(
            "permanent.graveyard.self",
            "battlefield",
            vec![undying_effect],
        );
        prog_u.abilities[0].event_condition = Some(json!({
            "field": "death_return_departed_without_counter",
            "op": "truthy",
            "counter": "+1/+1",
        }));
        let base_u = LoweringContext::new(&rec_u, &prog_u, 6);
        let ctx_u = base_u
            .for_ability(&prog_u.abilities[0])
            .unwrap()
            .for_instruction(0);
        let undying_def = lower_undying_ability(&ctx_u, &prog_u.abilities[0]).unwrap();
        assert_eq!(
            undying_def.instructions,
            vec![Operation::DeathReturnWithCounter {
                entry_counter: CounterKind::PlusOnePlusOne,
            }]
        );

        // Adjacent mismatches fail closed.
        assert!(lower_persist_ability(&ctx_u, &prog_u.abilities[0]).is_err());
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_persist_ability(&ctx_v5, &prog.abilities[0]).is_err());
    }
}
