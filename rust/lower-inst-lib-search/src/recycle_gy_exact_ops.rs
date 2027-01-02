//! Closed lowerer for `"recycle_graveyards_into_libraries"` (split verbatim from
//! `w9_gy_exact_ops.rs`).

use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{
    Operation, RecipientRef, RecycleLibraryPlacement,
};

use np_lowering_input::context::{LoweringContext, LoweringResult, err};
fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    op: &str,
) -> LoweringResult<()> {
    let mut unexpected = false;
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            unexpected = true;
            break;
        }
    }
    let mut missing = false;
    for &key in expected {
        if !map.contains_key(key) {
            missing = true;
            break;
        }
    }
    if unexpected || missing {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(err(format!(
            "`{op}` has unexpected instruction fields: got {got:?}, expected {expected:?}"
        )));
    }
    Ok(())
}

fn require_str<'a>(map: &'a Map<String, Value>, key: &str, op: &str) -> LoweringResult<&'a str> {
    np_lowering_input::context::str_field(map, key)
        .ok_or_else(|| err(format!("`{op}` requires string field `{key}`")))
}

/// Closed lowerer for `"recycle_graveyards_into_libraries"` (32 corpus occ, 29 blocked).
///
/// Lowers schema versions 1..=5 and 7 onto `Operation::RecycleGraveyardsIntoLibraries` (V6+):
/// - `sv = 1`: plain graveyard shuffle (`controller`, `target_player`, `all_players`)
/// - `sv = 2`: `include_hand: true` (`controller`, `all_players`)
/// - `sv = 3`: `include_source: true` (`controller`)
/// - `sv = 4`: `random_bottom: true` (`target_player`, `RecycleLibraryPlacement::RandomBottom`)
/// - `sv = 5`: `arrival_owner` (`$context.owner` -> `RecipientRef::ContextPlayer`)
/// - `sv = 7`: `return_owned_commanders: true` (`controller`)
///
/// Schema 6 shuffles the caster's nonland graveyard cards, then gains life from actual arrivals.
pub fn lower_recycle_graveyards_into_libraries(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "recycle_graveyards_into_libraries";

    require_exact_keys(map, &["op", "player", "recycling"], OP)?;
    if ctx.schema_version < 6 {
        return Err(err(format!(
            "`{OP}` requires schema_version >= 6 (got {})",
            ctx.schema_version
        )));
    }

    let player = require_str(map, "player", OP)?;
    let recycling = map
        .get("recycling")
        .and_then(Value::as_object)
        .ok_or_else(|| err(format!("`{OP}` requires object field `recycling`")))?;
    let scope = recycling
        .get("scope")
        .and_then(Value::as_str)
        .ok_or_else(|| err(format!("`{OP}` recycling requires string field `scope`")))?;
    let sv = recycling
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| {
            err(format!(
                "`{OP}` recycling requires integer `schema_version`"
            ))
        })?;

    let mut include_hand = false;
    let mut include_source = false;
    let mut return_owned_commanders = false;
    let mut nonland_only = false;
    let mut placement = RecycleLibraryPlacement::Shuffle;

    match sv {
        1 => {
            require_exact_keys(recycling, &["schema_version", "scope"], OP)?;
            if !matches!(
                (scope, player),
                ("controller", "$controller")
                    | ("target_player", "$target.0")
                    | ("all_players", "all")
            ) {
                return Err(err(format!(
                    "`{OP}` v1 unsupported `(scope={scope:?}, player={player:?})` pair"
                )));
            }
        }
        2 => {
            require_exact_keys(recycling, &["schema_version", "scope", "include_hand"], OP)?;
            if recycling.get("include_hand").and_then(Value::as_bool) != Some(true) {
                return Err(err(format!(
                    "`{OP}` v2 requires `recycling.include_hand: true`"
                )));
            }
            if !matches!(
                (scope, player),
                ("controller", "$controller") | ("all_players", "all")
            ) {
                return Err(err(format!(
                    "`{OP}` v2 `include_hand` unsupported `(scope={scope:?}, player={player:?})` pair"
                )));
            }
            include_hand = true;
        }
        3 => {
            require_exact_keys(
                recycling,
                &["schema_version", "scope", "include_source"],
                OP,
            )?;
            if recycling.get("include_source").and_then(Value::as_bool) != Some(true) {
                return Err(err(format!(
                    "`{OP}` v3 requires `recycling.include_source: true`"
                )));
            }
            if (scope, player) != ("controller", "$controller") {
                return Err(err(format!(
                    "`{OP}` v3 `include_source` requires `(scope=\"controller\", player=\"$controller\")`"
                )));
            }
            include_source = true;
        }
        4 => {
            require_exact_keys(
                recycling,
                &["schema_version", "scope", "random_bottom"],
                OP,
            )?;
            if recycling.get("random_bottom").and_then(Value::as_bool) != Some(true) {
                return Err(err(format!(
                    "`{OP}` v4 requires `recycling.random_bottom: true`"
                )));
            }
            if (scope, player) != ("target_player", "$target.0") {
                return Err(err(format!(
                    "`{OP}` v4 `random_bottom` requires `(scope=\"target_player\", player=\"$target.0\")`"
                )));
            }
            placement = RecycleLibraryPlacement::RandomBottom;
        }
        5 => {
            require_exact_keys(recycling, &["schema_version", "scope"], OP)?;
            if (scope, player) != ("arrival_owner", "$context.owner") {
                return Err(err(format!(
                    "`{OP}` v5 requires `(scope=\"arrival_owner\", player=\"$context.owner\")`"
                )));
            }
        }
        6 => {
            require_exact_keys(
                recycling,
                &["schema_version", "scope", "nonland_and_gain_life"],
                OP,
            )?;
            if recycling
                .get("nonland_and_gain_life")
                .and_then(Value::as_bool)
                != Some(true)
            {
                return Err(err(format!(
                    "`{OP}` v6 requires `recycling.nonland_and_gain_life: true`"
                )));
            }
            if (scope, player) != ("controller", "$controller") {
                return Err(err(format!(
                    "`{OP}` v6 `nonland_and_gain_life` requires `(scope=\"controller\", player=\"$controller\")`"
                )));
            }
            let valid = ctx.current_ability.is_some_and(|ability| {
                ability.event == "activate" && ability.active_zone == "battlefield"
                    && ability.cost_schema.as_ref().is_some_and(|cost| cost["exile_source"] == true)
                    && matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
                    && ["activation.source_zone_change.fixed", "life.change.effect",
                        "zone.change.destination_replacement", "zone.shuffle.nonland_graveyard_life",
                        "zone.shuffle.whole_graveyard"].iter().all(|cap| ability.has_capability(cap))
            });
            if !valid || !targets.is_empty() || ctx.has_instruction_children() {
                return Err(err("nonland graveyard redraw requires its paid exile-source activation"));
            }
            nonland_only = true;
            placement = RecycleLibraryPlacement::ShuffleGainLifePerArrival;
        }
        7 => {
            require_exact_keys(
                recycling,
                &["schema_version", "scope", "return_owned_commanders"],
                OP,
            )?;
            if recycling
                .get("return_owned_commanders")
                .and_then(Value::as_bool)
                != Some(true)
            {
                return Err(err(format!(
                    "`{OP}` v7 requires `recycling.return_owned_commanders: true`"
                )));
            }
            if (scope, player) != ("controller", "$controller") {
                return Err(err(format!(
                    "`{OP}` v7 `return_owned_commanders` requires `(scope=\"controller\", player=\"$controller\")`"
                )));
            }
            return_owned_commanders = true;
        }
        _ => {
            return Err(err(format!(
                "`{OP}` unsupported recycling `schema_version={sv}` (expected 1..=7)"
            )));
        }
    }

    let players = match (scope, player) {
        ("controller", "$controller") => RecipientRef::Controller,
        ("all_players", "all") => RecipientRef::AllPlayers,
        ("arrival_owner", "$context.owner")
            if ctx.current_ability.is_some_and(|ability| {
                np_lower_triggers::arrival_is_library_self(ctx.schema_version, ability)
            }) => RecipientRef::OccurrenceOwner,
        ("arrival_owner", "$context.owner") => RecipientRef::ContextPlayer,
        ("target_player", "$target.0") => match targets {
            [TargetRequirement::Player | TargetRequirement::OpponentPlayer] => {
                RecipientRef::AnnouncedTarget { slot: 0 }
            }
            [TargetRequirement::TargetController] => RecipientRef::TargetController { slot: 0 },
            _ => {
                return Err(err(format!(
                    "`{OP}` scope `target_player` requires `$target.0` bound to a single player target"
                )));
            }
        },
        _ => {
            return Err(err(format!(
                "`{OP}` unsupported `(scope={scope:?}, player={player:?})` pair"
            )));
        }
    };

    Ok(Operation::RecycleGraveyardsIntoLibraries {
        players,
        include_hand,
        include_source,
        nonland_only,
        return_owned_commanders,
        placement,
    })
}
