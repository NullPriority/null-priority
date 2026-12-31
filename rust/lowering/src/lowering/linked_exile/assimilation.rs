//! Linked Borg assimilation validator split verbatim from `w7_inst_exile_phase.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringResult, err, require_v6, str_field};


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


/// Verified fail-closed validator for `linked_borg_assimilation` (3 corpus occ).
pub(crate) fn lower_linked_borg_assimilation(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "linked_borg_assimilation")?;
    require_allowed_keys(
        map,
        &[
            "op",
            "binding_id",
            "cards",
            "player",
            "schema_version",
            "supplier",
        ],
        "linked_borg_assimilation",
    )?;
    if str_field(map, "binding_id").unwrap_or("").is_empty()
        || str_field(map, "player") != Some("$controller")
        || u64_field(map, "schema_version").is_none()
    {
        return Err(err(
            "linked_borg_assimilation requires non-empty `binding_id`, `player: \"$controller\"`, and integer `schema_version`",
        ));
    }
    fail_missing(
        "linked_borg_assimilation",
        "Operation::LinkedBorgAssimilation { binding_id: String, add_plus_one_counter: true, set_borg_artifact_creature: true }",
    )
}
