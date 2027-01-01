//! Closed source and controlled-creature renowned observers.

use super::super::common::{
    all_exact, build_subscription, condition_opt, conjuncts, controller_clause, non_null_opt,
    source_object_clause,
};
use super::super::{COVERAGE_BATCH, COVERAGE_INTERVENING, COVERAGE_MULTI_EVENT};
use crate::lowering::{context::LoweringResult, input::AbilityIR};
use _np_rules_native::game::artifacts::AbilityKind;
use _np_rules_native::game::events::{SourceRoster, Timing};
use serde_json::json;

pub(in crate::lowering::triggers) fn lower(
    v: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if v < 6
        || ability.active_zone != "battlefield"
        || !ability.has_capability("permanent.designation.renowned")
        || !ability.has_capability("trigger.event.normalized_permanent_designation")
        || ability.has_coverage(COVERAGE_BATCH)
        || ability.has_coverage(COVERAGE_INTERVENING)
        || ability.has_coverage(COVERAGE_MULTI_EVENT)
        || non_null_opt(&ability.trigger_limit).is_some()
        || non_null_opt(&ability.cost_schema).is_some()
        || non_null_opt(&ability.target_schema).is_some()
        || ability.destination.is_some()
        || !ability.modes.is_empty()
        || !ability.handlers.is_empty()
        || ability.effects.is_empty()
    {
        return Ok(None);
    }
    let clauses = conjuncts(condition_opt(ability));
    let self_only = match ability.event.as_str() {
        "permanent.designated_renowned.self" if all_exact(&clauses, &[source_object_clause()]) => {
            true
        }
        "permanent.designated_renowned"
            if all_exact(
                &clauses,
                &[
                    controller_clause(),
                    json!({"field":"types","op":"contains_any","value":["creature"]}),
                ],
            ) =>
        {
            false
        }
        _ => return Ok(None),
    };
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Renowned { self_only },
        false,
        None,
        None,
    )
    .map(Some)
}
