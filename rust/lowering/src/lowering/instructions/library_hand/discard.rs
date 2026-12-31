//! Wave 9 lowering helpers for discard-hands and loot/rummage gap opcodes.
//!
//! Split verbatim from `w9_life_discard_draw.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::recipient::RecipientRef;

use crate::lowering::context::{LoweringContext, LoweringResult, err};

use crate::lowering::instructions::damage_life::life_changes::{
    is_single_player_target, req_str,
};

/// Lower `discard_whole_hands` / `discard_hands` into [`Operation::DiscardHands`].
pub(crate) fn lower_discard_whole_hands_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("discard_whole_hands requires schema version 6+"));
    }
    let op = req_str(map, "op", "discard_whole_hands")?;
    if op != "discard_whole_hands" && op != "discard_hands" {
        return Err(err(format!("unexpected discard opcode `{op}`")));
    }

    for key in map.keys() {
        if !matches!(
            key.as_str(),
            "op" | "players" | "player" | "random_count" | "actor"
        ) {
            return Err(err(format!(
                "discard_whole_hands field `{key}` is not supported by Operation::DiscardHands"
            )));
        }
    }
    if let Some(actor_val) = map.get("actor") {
        if actor_val.as_str() != Some("$controller") {
            return Err(err(
                "discard_whole_hands requires `actor: \"$controller\"` when specified",
            ));
        }
    }

    let scope_val = map
        .get("players")
        .or_else(|| map.get("player"))
        .ok_or_else(|| err("discard_whole_hands requires `players` or `player`"))?;
    let players = match scope_val {
        Value::String(s) => match s.as_str() {
            "all" | "each_player" => {
                if !targets.is_empty() {
                    return Err(err("each-player discard_whole_hands cannot bind targets"));
                }
                RecipientRef::AllPlayers
            }
            "opponents" | "each_opponent" => {
                if !targets.is_empty() {
                    return Err(err("opponents discard_whole_hands cannot bind targets"));
                }
                RecipientRef::Opponents
            }
            "$controller" => {
                if !targets.is_empty() {
                    return Err(err("controller discard_whole_hands cannot bind targets"));
                }
                RecipientRef::Controller
            }
            "$target.0" => {
                if !is_single_player_target(targets) {
                    return Err(err(
                        "targeted discard_whole_hands requires one announced player or opponent target",
                    ));
                }
                RecipientRef::AnnouncedTarget { slot: 0 }
            }
            "$targets" => {
                return Err(err(
                    "discard_whole_hands does not yet support multi-target `$targets` players",
                ));
            }
            other => {
                return Err(err(format!(
                    "discard_whole_hands player scope `{other}` is not supported"
                )));
            }
        },
        Value::Array(arr) => match arr
            .iter()
            .map(Value::as_str)
            .collect::<Option<Vec<_>>>()
            .as_deref()
        {
            Some(["$controller"]) => {
                if !targets.is_empty() {
                    return Err(err("controller discard_whole_hands cannot bind targets"));
                }
                RecipientRef::Controller
            }
            Some(["$target.0"]) => {
                if !is_single_player_target(targets) {
                    return Err(err(
                        "targeted discard_whole_hands requires one announced player or opponent target",
                    ));
                }
                RecipientRef::AnnouncedTarget { slot: 0 }
            }
            _ => {
                return Err(err(format!(
                    "discard_whole_hands player array `{arr:?}` is not supported"
                )));
            }
        },
        other => {
            return Err(err(format!(
                "discard_whole_hands player scope `{other:?}` is not supported"
            )));
        }
    };

    let random_count = match map.get("random_count") {
        None | Some(Value::Null) => None,
        Some(v) => {
            let n = v
                .as_u64()
                .ok_or_else(|| err("discard_whole_hands.random_count must be a positive u8"))?;
            if n == 0 || n > u64::from(u8::MAX) {
                return Err(err("discard_whole_hands.random_count must be in 1..=255"));
            }
            Some(n as u8)
        }
    };

    Ok(Operation::DiscardHands {
        players,
        random_count,
    })
}

// ============================================================================
// 7. Explicit fail-closed gap handlers for unrepresented wave5 opcodes
// ============================================================================

/// Gap handler for `discard_hands_then_draw` (18 wave6 cards / 20 corpus occ).
/// Requires atomic hand-size capture + wheel draw (no existing single `Operation` variant).
///
/// Minimal spec:
/// ```ignore
/// Operation::DiscardHandsThenDraw {
///     players: RecipientRef,      // Controller [12] | AllPlayers [4] | Opponents [1]
///                                 // (context: $context.defending_player [1], $context.target [2])
///     reduction: HandDrawCount,   // Own [15] | Greatest [3] | None [1] | Fixed(AmountExpr) [1]
///     offset: i8,                 // -1 [1] | 0 [15] | +1 [3]
/// }
/// ```
/// Corpus keys:
/// - `["actor", "offset", "op", "players", "reduction", "schema_version"]` (19 occ; `actor: "$controller"`)
/// - `["actor", "count", "op", "players", "prompt", "schema_version"]` (1 occ; `cast_x_effect_amount`)
pub(crate) fn lower_discard_hands_then_draw_gap(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let reduction = map
        .get("reduction")
        .and_then(Value::as_str)
        .unwrap_or("unknown");
    Err(err(format!(
        "discard_hands_then_draw (reduction=`{reduction}`) requires a new wheel/hand-count capture Operation variant"
    )))
}

/// Gap handler for `loot` / `rummage` composite opcodes.
/// Decompose upstream into `draw` + `discard` (or add a dedicated composite `Operation`).
pub(crate) fn lower_loot_rummage_gap(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = map.get("op").and_then(Value::as_str).unwrap_or("loot");
    Err(err(format!(
        "{op} has no single Operation variant; emit sequential draw/discard instructions or add Operation::Loot/Rummage"
    )))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;
    use crate::lowering::instructions::damage_life::life_changes::{
        lower_exchange_life_gap, lower_lose_life_w9, lower_set_life_total_gap,
    };

    fn test_record(mana_cost: Option<&str>) -> CardRecord {
        let mut val = json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Test Card",
            "layout": "normal",
            "type_line": "Sorcery",
            "colors": ["U"],
            "color_identity": ["U"],
            "keywords": [],
            "faces": []
        });
        if let Some(mc) = mana_cost {
            val["mana_cost"] = json!(mc);
        }
        serde_json::from_value(val).expect("valid CardRecord fixture")
    }

    fn test_program() -> CardProgram {
        serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "trust_level": "trusted",
            "requires_arbiter": false,
            "faces": [],
            "abilities": [],
            "residuals": []
        }))
        .expect("valid CardProgram fixture")
    }

    fn obj(v: Value) -> Map<String, Value> {
        v.as_object().expect("json object").clone()
    }

    #[test]
    fn discard_whole_hands_and_gap_handlers() {
        let rec = test_record(Some("{2}{R}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        let dh = lower_discard_whole_hands_w9(
            &ctx,
            &obj(json!({"op": "discard_whole_hands", "players": "all"})),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            dh,
            Operation::DiscardHands {
                players: RecipientRef::AllPlayers,
                random_count: None,
            }
        );

        assert!(
            lower_set_life_total_gap(
                &ctx,
                &obj(json!({"op": "set_life_total", "value": {"kind": "fixed", "total": 10}})),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("SetLifeTotal")
        );

        assert!(
            lower_discard_hands_then_draw_gap(
                &ctx,
                &obj(json!({"op": "discard_hands_then_draw", "reduction": "greatest"})),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("greatest")
        );

        assert!(
            lower_exchange_life_gap(
                &ctx,
                &obj(json!({"op": "exchange_two_life_totals"})),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("ExchangeLifeTotals")
        );

        assert!(
            lower_loot_rummage_gap(&ctx, &obj(json!({"op": "loot"})), &[], &mut derivs,)
                .unwrap_err()
                .message
                .contains("loot")
        );
    }

    #[test]
    fn lose_life_context_gaps_and_discard_array_players() {
        let rec = test_record(Some("{1}{B}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        for binding in [
            "$context.player",
            "$context.defending_player",
            "$context.previous_controller",
            "$context.controller",
        ] {
            let err_msg = lower_lose_life_w9(
                &ctx,
                &obj(json!({"op": "lose_life", "player": binding, "amount": 2})),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message;
            assert!(
                err_msg.contains(binding),
                "expected `{binding}` in `{err_msg}`"
            );
        }

        let arr_target = lower_discard_whole_hands_w9(
            &ctx,
            &obj(json!({
                "op": "discard_whole_hands",
                "actor": "$controller",
                "players": ["$target.0"],
                "random_count": 2
            })),
            &[TargetRequirement::OpponentPlayer],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            arr_target,
            Operation::DiscardHands {
                players: RecipientRef::AnnouncedTarget { slot: 0 },
                random_count: Some(2),
            }
        );

        let arr_ctrl = lower_discard_whole_hands_w9(
            &ctx,
            &obj(json!({
                "op": "discard_whole_hands",
                "players": ["$controller"]
            })),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            arr_ctrl,
            Operation::DiscardHands {
                players: RecipientRef::Controller,
                random_count: None,
            }
        );

        let multi_err = lower_discard_whole_hands_w9(
            &ctx,
            &obj(json!({"op": "discard_whole_hands", "players": "$targets"})),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(multi_err.contains("$targets"));
    }
}
