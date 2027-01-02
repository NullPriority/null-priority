//! Thin adapter forwarding `instructions::helpers::*` into `np-lower-inst-helpers`.

pub use np_lower_inst_helpers::helpers::*;

use np_card_program::artifacts::{TargetRequirement, quantity::AmountExpr};
use serde_json::{Map, Value};
use crate::lowering::context::{LoweringContext, LoweringResult};

pub(crate) const INST_HELPER_HOOKS: np_lower_inst_helpers::InstHelperHooks =
    np_lower_inst_helpers::InstHelperHooks {
        spell_creature_stat: crate::lowering::quantities::spell_creature_stat,
        paid_sacrifice_mana_value: crate::lowering::quantities::paid_sacrifice_mana_value,
        lower_spell_cost: crate::lowering::costs::lower_spell_cost,
        lower_trigger: crate::lowering::triggers::lower_trigger,
        lower_day_night_toggle: |ctx, ab| {
            crate::lowering::triggers::steps_and_draw::lower_day_night_toggle(ctx, ab).map(|_| ())
        },
    };

pub(super) fn lower_batch_amount(
    ctx: &LoweringContext<'_>,
    val: &Value,
    field: &str,
) -> LoweringResult<AmountExpr> {
    np_lower_inst_helpers::helpers::lower_batch_amount(ctx, val, field, &INST_HELPER_HOOKS)
}

pub(super) fn lower_life_amount(
    ctx: &LoweringContext<'_>,
    val: &Value,
) -> LoweringResult<AmountExpr> {
    np_lower_inst_helpers::helpers::lower_life_amount(ctx, val, &INST_HELPER_HOOKS)
}

pub(super) fn lower_unbound_positive_amount(
    ctx: &LoweringContext<'_>,
    val: &Value,
    label: &str,
) -> LoweringResult<AmountExpr> {
    np_lower_inst_helpers::helpers::lower_unbound_positive_amount(
        ctx,
        val,
        label,
        &INST_HELPER_HOOKS,
    )
}

pub(super) fn require_announced_x(ctx: &LoweringContext<'_>) -> LoweringResult<()> {
    np_lower_inst_helpers::helpers::require_announced_x(ctx, &INST_HELPER_HOOKS)
}

pub(super) fn is_single_expend_source(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<bool> {
    np_lower_inst_helpers::helpers::is_single_expend_source(ctx, map, targets, &INST_HELPER_HOOKS)
}

pub(super) fn require_resolving_source(
    ctx: &LoweringContext<'_>,
    allow_self_entry: bool,
    allow_activated: bool,
) -> LoweringResult<()> {
    np_lower_inst_helpers::helpers::require_resolving_source(
        ctx,
        allow_self_entry,
        allow_activated,
        &INST_HELPER_HOOKS,
    )
}
