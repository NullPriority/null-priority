//! Impulsive-exile cast-until-filter validators split verbatim from `w7_inst_exile_phase.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, require_exact_fields_labeled as require_exact_keys,
    require_v6, str_field,
};


fn u64_field(map: &Map<String, Value>, key: &str) -> Option<u64> {
    map.get(key).and_then(Value::as_u64)
}


fn require_allowed_keys(
    map: &Map<String, Value>,
    allowed: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("{label} has unsupported field `{key}`")));
        }
    }
    Ok(())
}


fn fail_missing(op: &str, variant: &str) -> LoweringResult<Operation> {
    Err(err(format!("{op} missing artifact variant: {variant}")))
}


/// Verified fail-closed validator for `exile_until_nonland_then_cast` (7 corpus occ).
pub(crate) fn lower_exile_until_nonland_then_cast(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "exile_until_nonland_then_cast")?;
    if !targets.is_empty() {
        return Err(err("exile_until_nonland_then_cast does not accept targets"));
    }
    require_allowed_keys(
        map,
        &["op", "player", "schema_version", "nonland_cast_limit"],
        "exile_until_nonland_then_cast",
    )?;
    if str_field(map, "player") != Some("$controller") || u64_field(map, "schema_version").is_none()
    {
        return Err(err(
            "exile_until_nonland_then_cast requires `player: \"$controller\"` and integer `schema_version`",
        ));
    }
    fail_missing(
        "exile_until_nonland_then_cast",
        "Operation::ExileUntilFilterThenCast { filter: Nonland, supplier: Controller, return_rest_bottom_random: bool }",
    )
}


/// Verified fail-closed validator for `exile_until_instant_or_sorcery` (3 corpus occ).
pub(crate) fn lower_exile_until_instant_or_sorcery(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "exile_until_instant_or_sorcery")?;
    if !targets.is_empty() {
        return Err(err(
            "exile_until_instant_or_sorcery does not accept targets",
        ));
    }
    require_exact_keys(
        map,
        &["op", "player", "schema_version", "supplier"],
        "exile_until_instant_or_sorcery",
    )?;
    if str_field(map, "player") != Some("$controller")
        || str_field(map, "supplier").unwrap_or("").is_empty()
        || u64_field(map, "schema_version").is_none()
    {
        return Err(err(
            "exile_until_instant_or_sorcery requires `player: \"$controller\"`, non-empty `supplier`, and integer `schema_version`",
        ));
    }
    fail_missing(
        "exile_until_instant_or_sorcery",
        "Operation::ExileUntilFilterThenCast { filter: InstantOrSorcery, supplier: EventTarget, return_rest_bottom_random: true }",
    )
}
