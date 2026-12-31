//! Optional life payment delegation split from `w7_inst_life.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err};

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_str()
        .ok_or_else(|| err(format!("{label}.{key} must be a string")))
}

fn req_field<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))
}

/// Strict Wave 7M delegation helper for `offer_optional_payment` /
/// `offer_optional_mana_payment` with `payment.kind` in `["life", "pay_life"]`
/// (e.g. Arrogant Poet -> `OptionalPaymentCost::PayLife`).
pub(crate) fn lower_offer_optional_life_payment_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let payment = req_field(map, "payment", "offer_optional_life_payment")?
        .as_object()
        .ok_or_else(|| err("offer_optional_life_payment `payment` must be an object"))?;
    let kind = req_str(payment, "kind", "offer_optional_life_payment.payment")?;
    if !matches!(kind, "life" | "pay_life") {
        return Err(err(format!(
            "offer_optional_life_payment expected payment kind `life` or `pay_life`, got `{kind}`"
        )));
    }
    crate::lowering::batch_ops::lower_offer_optional_payment(ctx, map, targets, derivatives)
}
