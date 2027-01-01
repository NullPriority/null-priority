//! Optional source return after a permanent went into its owner's graveyard.

use _np_rules_native::game::artifacts::quantity::PublicCondition;
use _np_rules_native::game::artifacts::trigger::PlayerRelation;
use _np_rules_native::game::artifacts::{AbilityKind, CardType};
use _np_rules_native::game::events::{InterveningCondition, SourceRoster, StepPlayer, Timing};
use _np_rules_native::game::scheduler::Step;
use serde_json::json;

use crate::lowering::context::LoweringResult;
use crate::lowering::input::AbilityIR;

use super::{COVERAGE_INTERVENING, build_subscription, condition_opt, json_exact_eq, non_null_opt};

pub(super) fn lower_end_step(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if !ability.has_coverage(COVERAGE_INTERVENING)
        || !ability.has_coverage("fixed_public_state_intervening_condition")
        || !ability.has_capability("condition.history.public_movement")
        || !ability.has_capability("zone.return.triggered_self_graveyard_hand")
        || non_null_opt(&ability.trigger_limit).is_some()
        || non_null_opt(&ability.cost_schema).is_some()
        || non_null_opt(&ability.target_schema).is_some()
        || !ability.modes.is_empty()
        || !ability.handlers.is_empty()
        || ability.destination.is_some()
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    if !json_exact_eq(
        condition,
        &json!({
            "all": [
                {"all": [{"field": "step", "op": "eq", "value": "end_step"}]},
                {
                    "condition": {
                        "amount": 1, "counter_name": null,
                        "history_query": {
                            "event": "permanent_arrived_graveyard", "excluded_types": [],
                            "reduction": "count", "relation": "controller", "schema_version": 1,
                            "types_all": ["enchantment"], "types_any": [],
                        },
                        "kind": "history_count_at_least", "schema_version": 8,
                    },
                    "field": "fixed_public_state_condition", "op": "truthy", "value": true,
                },
            ],
        }),
    ) || ability.effects.as_slice()
        != [json!({
            "op": "offer_optional_effect", "player": "$controller",
            "effects": [{
                "destination": "hand", "op": "self_zone_move", "origin": "graveyard",
                "source_form": "card", "tapped": false, "triggered_graveyard_hand_version": 1,
            }],
        })]
    {
        return Ok(None);
    }

    build_subscription(
        SourceRoster::Graveyard,
        Timing::Step {
            step: Step::End,
            player: StepPlayer::Controller(PlayerRelation::Any),
            only_first_postcombat_main: false,
        },
        false,
        None,
        Some(InterveningCondition::Public {
            condition: PublicCondition::ControllerGraveyardReceivedPermanentTypeThisTurn {
                card_type: CardType::Enchantment,
            },
        }),
    )
    .map(Some)
}
