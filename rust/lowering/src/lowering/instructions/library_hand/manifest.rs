//! Manifest and cloak opcode lowerers (CR 701.34/701.58/701.59).

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation};
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err, exact_keys, str_field};

fn require_exact_keys(op: &str, map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    if exact_keys(map, expected) {
        Ok(())
    } else {
        Err(err(format!(
            "{op} has unexpected fields: got {:?}, expected {:?}",
            map.keys().collect::<BTreeSet<_>>(),
            expected
        )))
    }
}

/// Lower plain `manifest` / `manifest_card` (CR 701.34) into
/// [`Operation::ManifestTop`].
///
/// Admits schema v6+, `mode == "top"`, `player == "$controller"`, and no
/// targets. Keeps `dread`, `death_counter_count`, and attachment/aura/counter
/// riders failing closed.
pub(crate) fn lower_manifest(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("manifest_attachment_version") {
        return Err(err(
            "manifest_card with `manifest_attachment_version` is outside the closed Operation::ManifestTop contract (CR 701.34/701.58)",
        ));
    }
    if map.contains_key("manifest_aura_version") {
        return Err(err(
            "manifest_card with `manifest_aura_version` is outside the closed Operation::ManifestTop contract (CR 701.34)",
        ));
    }
    if map.contains_key("manifest_result_counters") {
        return Err(err(
            "manifest_card with `manifest_result_counters` is outside the closed Operation::ManifestTop contract (CR 701.34)",
        ));
    }
    match str_field(map, "mode") {
        Some("dread") => {
            return Err(err(
                "manifest_dread (`manifest_card` mode=\"dread\") is outside the closed Operation::ManifestTop contract (CR 701.58)",
            ));
        }
        Some("death_counter_count") => {
            return Err(err(
                "manifest_card mode=\"death_counter_count\" is outside the closed Operation::ManifestTop contract (CR 701.34)",
            ));
        }
        Some("top") => {}
        _ => {
            return Err(err(
                "manifest requires `mode: \"top\"` for Operation::ManifestTop (CR 701.34)",
            ));
        }
    }
    if ctx.schema_version < 6 {
        return Err(err("manifest requires schema version 6+"));
    }
    require_exact_keys("manifest", map, &["op", "mode", "player"])?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err("manifest requires `player: \"$controller\"`"));
    }
    if !targets.is_empty() {
        return Err(err(format!(
            "manifest expects 0 target requirements, got {}",
            targets.len()
        )));
    }
    Ok(Operation::ManifestTop)
}

/// `manifest_dread` (CR 701.58) — fails closed until a native
/// `Operation::ManifestDread` variant exists.
pub(crate) fn lower_manifest_dread(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "manifest_dread has no native Operation variant (CR 701.58)",
    ))
}

/// `cloak` (CR 701.59) — fails closed until a native `Operation::Cloak`
/// instruction variant exists.
pub(crate) fn lower_cloak(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "cloak instruction has no native Operation variant (requires face-down 2/2 with ward {2}, CR 701.59)",
    ))
}
