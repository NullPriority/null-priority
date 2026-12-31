//! Explicit fail-closed classifier for `apply_if_public_condition` extensions
//! from Wave 7M modal/choice lowering.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::choose_option::modes::missing_variant;
use crate::lowering::context::{LoweringContext, LoweringResult, err};

/// Explicit fail-closed classifier for `apply_if_public_condition` extensions
/// not yet representable on `EffectCondition::PublicCondition`.
pub(crate) fn lower_apply_if_public_condition_w7(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("target_binding") {
        return missing_variant(
            "apply_if_public_condition `target_binding`",
            "EffectCondition::TargetBindingCondition",
        );
    }
    if map.contains_key("condition_target") {
        return missing_variant(
            "apply_if_public_condition `condition_target`",
            "EffectCondition::ConditionTargetPredicate",
        );
    }
    Err(err(
        "apply_if_public_condition unsupported sub-shape in w7_inst_modal_choice",
    ))
}
