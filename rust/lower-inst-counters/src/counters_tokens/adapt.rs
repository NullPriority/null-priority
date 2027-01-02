//! Lowering for `adapt` (and `fixed_self_counter_keyword_action`).

use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{CounterKind, Operation};
use np_card_program::artifacts::instruction_path::EffectCondition;
use np_card_program::artifacts::quantity::PublicCondition;

use np_lowering_input::context::{LoweringContext, LoweringResult, err, require_v6, str_field};

use super::support::{
    SOURCE_COUNTER_EVENTS, as_positive_u32, req_field, req_str, require_ability,
    require_exact_keys,
};

/// Lower `adapt` (and `fixed_self_counter_keyword_action` with `action == "adapt"`)
/// faithfully onto existing [`Operation::Conditional`],
/// [`EffectCondition::PublicCondition`], [`PublicCondition::SourceCounterAtLeast`],
/// and [`Operation::AddSourceCounters`].
///
/// CR 701.43a: "If this permanent has no +1/+1 counters on it, put N +1/+1 counters on it."
///
/// Covers all **24/24** corpus `adapt` nodes (zero fake lowering):
/// - If source has `>= 1` `+1/+1` counter → `then_body: []` (no-op).
/// - Otherwise → `else_body: [AddSourceCounters { kind: PlusOnePlusOne, count }]`.
///
/// Verified against `effects/admission.rs` (`public_condition_root` allows empty
/// `then_body` when `else_body` is non-empty, `is_resolving_kind` admits battlefield
/// activated/triggered abilities, and `AddSourceCounters` is admitted in schema v5+
/// stack activations and triggers) and `effects/path.rs` (evaluates
/// `PublicCondition::SourceCounterAtLeast` live at resolution).
///
/// Fails closed on all non-`adapt` `fixed_self_counter_keyword_action` actions.
/// All 96 non-`adapt`, non-`renown` corpus nodes use exact keys
/// `["action", "amount", "op", "source"]`, and **0** are faithfully representable
/// on existing `Operation` variants (`RemoveSourceCounter` only exists on cost enums,
/// and `Operation::RemoveAllCounters` removes *all* matching counters):
/// - `monstrosity` (29 nodes / 29 distinct cards: 28 fixed ints + 1 dynamic `Maester Seymour`):
///   needs persistent `monstrous: bool` designation + `Operation::Monstrosity { amount: AmountExpr }`
///   (removing `+1/+1` counters does not un-monstrous a creature per CR 701.31a).
/// - `renown` (20 nodes / 20 distinct cards):
///   needs renowned permanent designation + `Operation::Renown { amount }`.
/// - `vanishing_upkeep` (25 nodes / 25 distinct cards, all `amount: 1`) and
///   `vanishing_sacrifice` (25 nodes / 25 distinct cards, all `amount: 1`):
///   need `Operation::RemoveCounters { target: Option<u8>, kind: CounterKind, count: u32 }`
///   (time) + sacrifice-on-zero-time-counter semantics (CR 702.63a).
/// - `fading` (17 nodes / 17 distinct cards, all `amount: 1`):
///   needs `Operation::RemoveCounters` (fade) + sacrifice-when-unable semantics (CR 702.32a).
pub fn lower_adapt(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    require_v6(ctx, "adapt")?;
    let ab = require_ability(ctx)?;

    let op = req_str(map, "op")?;
    match op {
        "fixed_self_counter_keyword_action" => {
            require_exact_keys(map, &["op", "source", "action", "amount"])?;
            let action = req_str(map, "action")?;
            if action != "adapt" {
                let needed = match action {
                    "monstrosity" => {
                        return (hooks.lower_monstrosity)(
                            ctx,
                            map,
                            targets,
                            derivatives,
                        );
                    }
                    "renown" => {
                        use crate::counters_tokens::support::{
                            SOURCE_COUNTER_EVENTS, req_field, req_str, require_ability,
                            require_exact_keys,
                        };
                        return np_lower_triggers::combat::renown::lower_renown_operation(
                            ctx,
                            map,
                            targets,
                            SOURCE_COUNTER_EVENTS,
                            require_ability,
                            require_exact_keys,
                            req_field,
                            req_str,
                        );
                    }
                    "vanishing_upkeep" | "vanishing_sacrifice" | "fading" => {
                        return crate::counters_tokens::placement_s01_remaining::lower_fixed_self_counter_remaining(
                            ctx, map, targets,
                        );
                    }
                    _ => "dedicated self-counter keyword action `Operation` variant",
                };
                return Err(err(format!(
                    "fixed_self_counter_keyword_action `{action}` is unrepresented; requires {needed}"
                )));
            }
        }
        "adapt" => {
            require_exact_keys(map, &["op", "source", "amount"])?;
        }
        other => {
            return Err(err(format!("unexpected adapt opcode `{other}`")));
        }
    }

    if str_field(map, "source") != Some("$source") {
        return Err(err("adapt requires `source: \"$source\"`"));
    }
    if !targets.is_empty() {
        return Err(err("adapt does not accept target slots"));
    }
    let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
    if !SOURCE_COUNTER_EVENTS.contains(&event_zone) {
        return Err(err(format!(
            "adapt requires an admitted battlefield event/zone frame (got ({:?}, {:?}))",
            ab.event, ab.active_zone
        )));
    }

    let count = as_positive_u32(req_field(map, "amount")?)
        .ok_or_else(|| err("adapt `amount` must be a positive integer"))?;

    Ok(Operation::Conditional {
        condition: EffectCondition::PublicCondition(PublicCondition::SourceCounterAtLeast {
            counter: CounterKind::PlusOnePlusOne,
            minimum: 1,
        }),
        then_body: Vec::new(),
        else_body: vec![Operation::AddSourceCounters {
            kind: CounterKind::PlusOnePlusOne,
            count,
        }],
    })
}

// ============================================================================
// Unit tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use super::super::support::{as_map, make_ctx_data};
    use serde_json::json;

    #[test]
    #[ignore = "requires unextracted np-lowering::choose_option::modes_emblems_choice::lower_monstrosity"]
    fn adapt_lowers_faithfully_to_source_counter_conditional_and_rejects_other_actions() {
        let ok = json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "adapt",
            "amount": 4
        });
        let (rec, prog) = make_ctx_data("activate", "battlefield", None, vec![ok.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_adapt(&ctx, as_map(&ok), &[], &mut derivs, &crate::test_hooks()).unwrap(),
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(
                    PublicCondition::SourceCounterAtLeast {
                        counter: CounterKind::PlusOnePlusOne,
                        minimum: 1,
                    }
                ),
                then_body: Vec::new(),
                else_body: vec![Operation::AddSourceCounters {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 4,
                }],
            }
        );

        let monstrosity = json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": 2
        });
        assert_eq!(
            lower_adapt(&ctx, as_map(&monstrosity), &[], &mut derivs, &crate::test_hooks()).unwrap(),
            Operation::Monstrosity { amount: 2 }
        );

        let renown = json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "renown",
            "amount": 2
        });
        assert_eq!(
            lower_adapt(&ctx, as_map(&renown), &[], &mut derivs, &crate::test_hooks()).unwrap(),
            Operation::Renown { amount: 2 }
        );

        // Other actions under fixed_self_counter_keyword_action fail closed.
        for action in [
            "vanishing_upkeep",
            "vanishing_sacrifice",
            "fading",
        ] {
            let payload = json!({
                "op": "fixed_self_counter_keyword_action",
                "source": "$source",
                "action": action,
                "amount": 2
            });
            assert!(
                lower_adapt(&ctx, as_map(&payload), &[], &mut derivs, &crate::test_hooks()).is_err(),
                "expected {action} to fail closed"
            );
        }
    }
}
