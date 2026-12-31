//! Graveyard-exile lowering handlers extracted verbatim from `w9_reanimate_gy.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    Operation, PublicZoneRelationAxis, PublicZoneSeatScope, PublicZoneSelection,
};
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::instructions::zone_moves::reanimation_reanimate_gy::{
    is_graveyard_target, require_exact_keys, require_str,
};

fn is_player_target(target: &TargetRequirement) -> bool {
    matches!(
        target,
        TargetRequirement::Player | TargetRequirement::OpponentPlayer
    )
}

fn graveyard_all_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Graveyard],
        ..ObjectPredicate::default()
    }
}

/// Closed lowering handler for `"exile_graveyard"`.
///
/// Lowers whole-graveyard exiles onto `Operation::MovePublicZoneSet`.
pub(crate) fn lower_exile_graveyard(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("`exile_graveyard` requires schema version 6+"));
    }
    const ALLOWED: &[&str] = &["op", "scope", "players", "player"];
    for key in map.keys() {
        if !ALLOWED.contains(&key.as_str()) {
            return Err(err(format!(
                "unsupported field `{key}` in `exile_graveyard`"
            )));
        }
    }

    let raw_scope = map
        .get("scope")
        .or_else(|| map.get("players"))
        .or_else(|| map.get("player"))
        .and_then(Value::as_str)
        .ok_or_else(|| {
            err("`exile_graveyard` requires string `scope`, `players`, or `player` field")
        })?;

    match raw_scope {
        "opponents" => {
            if !targets.is_empty() {
                return Err(err(
                    "`exile_graveyard` with scope `opponents` must not declare targets",
                ));
            }
            Ok(Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::OpponentsGraveyardsToExile,
            })
        }
        "all" => {
            if !targets.is_empty() {
                return Err(err(
                    "`exile_graveyard` with scope `all` must not declare targets",
                ));
            }
            Ok(Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Exile,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::Any,
                    exclude_source: false,
                    predicate: graveyard_all_predicate(),
                    battlefield_controller: None,
                    battlefield_tapped: false,
                },
            })
        }
        "controller" | "$controller" => {
            if !targets.is_empty() {
                return Err(err(
                    "`exile_graveyard` with scope `controller` must not declare targets",
                ));
            }
            Ok(Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Exile,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::Actor,
                    exclude_source: false,
                    predicate: graveyard_all_predicate(),
                    battlefield_controller: None,
                    battlefield_tapped: false,
                },
            })
        }
        "$target.0" => {
            if targets.len() != 1 || !is_player_target(&targets[0]) {
                return Err(err(
                    "`exile_graveyard` with `$target.0` requires a single player target",
                ));
            }
            Ok(Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Exile,
                    axis: PublicZoneRelationAxis::Owner,
                    scope: PublicZoneSeatScope::TargetPlayer { slot: 0 },
                    exclude_source: false,
                    predicate: graveyard_all_predicate(),
                    battlefield_controller: None,
                    battlefield_tapped: false,
                },
            })
        }
        other => Err(err(format!(
            "`exile_graveyard` does not support scope `{other}`"
        ))),
    }
}

/// Closed lowering handler for `"exile_from_graveyard"`.
///
/// Lowers targeted single/multi graveyard card exiles onto `Operation::Exile` /
/// `Operation::ExileTargets`. Fails closed on untargeted filters or extra fields.
pub(crate) fn lower_exile_from_graveyard(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("`exile_from_graveyard` requires schema version 4+"));
    }

    if map.contains_key("cards") {
        require_exact_keys(map, &["op", "cards"], "exile_from_graveyard")?;
        if require_str(map, "cards", "exile_from_graveyard")? != "$targets" {
            return Err(err(
                "`exile_from_graveyard` requires `cards` to be `$targets`",
            ));
        }
        if targets.is_empty() || !targets.iter().all(is_graveyard_target) {
            return Err(err(
                "`exile_from_graveyard` with `$targets` requires one or more graveyard targets",
            ));
        }
        if ctx.schema_version < 6 {
            return Err(err(
                "`exile_from_graveyard` multi-target form requires schema version 6+",
            ));
        }
        return Ok(Operation::ExileTargets {
            targets: (0..targets.len() as u8).collect(),
        });
    }

    require_exact_keys(map, &["op", "card"], "exile_from_graveyard")?;
    if require_str(map, "card", "exile_from_graveyard")? != "$target.0" {
        return Err(err(
            "`exile_from_graveyard` requires `card` to be `$target.0`",
        ));
    }
    if targets.len() != 1 || !is_graveyard_target(&targets[0]) {
        return Err(err(
            "`exile_from_graveyard` requires a single graveyard target",
        ));
    }
    Ok(Operation::Exile { target: 0 })
}
