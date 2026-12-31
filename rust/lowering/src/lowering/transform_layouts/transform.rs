//! Verbatim split of `flip_source_permanent` lowering from `w9_exact_copy_phase_ops.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, require_exact_fields_labeled as require_exact_keys,
    require_v6, str_field,
};

/// Closed validator + fail-closed handler for `flip_source_permanent` (5 corpus rows).
///
/// All 5 Kamigawa flip cards emit identically:
/// `{"op": "flip_source_permanent", "card": "$source.zone_object"}`.
///
/// Must NOT lower to [`Operation::Transform`]: CR 710.1 flipping is distinct
/// from CR 712.1 double-faced transformation.
pub(crate) fn lower_flip_source_permanent(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "flip_source_permanent")?;
    require_exact_keys(map, &["op", "card"], "flip_source_permanent")?;
    if str_field(map, "card") != Some("$source.zone_object") {
        return Err(err(
            "flip_source_permanent requires `card: \"$source.zone_object\"`",
        ));
    }
    Err(err(
        "flip_source_permanent missing artifact variant: Operation::FlipSourcePermanent (CR 710.1; do NOT alias to Operation::Transform)",
    ))
}
