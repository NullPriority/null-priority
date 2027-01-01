//! Turn-skip scheduling lowering (`schedule_turn_skip`).
//!
//! Moved verbatim from `lowering/w7_inst_control_attach.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::{TargetGroup, TargetRequirement};
use _np_rules_native::game::artifacts::instruction::{Operation, RecipientRef, TurnSkipScope};
use _np_rules_native::game::scheduler::SkippableBoundary;

use crate::lowering::context::{
    LoweringContext, LoweringResult, as_u16, err, is_spell_source, str_field,
};
use crate::lowering::continuous::attachment::type_changes::require_exact_keys;

pub(crate) fn has_targeted_untap_skip_and_tap(ability: &crate::lowering::input::AbilityIR) -> bool {
    let schema = serde_json::json!({
        "groups":[
            {"categories":["player"],"count":1,"id":"target_0","player_relation":"any","zones":["player"]},
            {"categories":["permanent"],"id":"target_1","up_to":5,"zones":["battlefield"]}
        ],
        "same_player_groups":[["target_0","target_1"]]
    });
    let body = [
        serde_json::json!({"op":"schedule_turn_skip","player":"$target_group.target_0.0",
            "spec":{"boundary":"untap","count":1,"scope":"next"}}),
        serde_json::json!({"op":"tap_targets","cards":"$target_group.target_1","maximum_targets":5}),
    ];
    (ability.event.as_str(), ability.active_zone.as_str()) == ("creature.dies.self", "battlefield")
        && ability.target_schema.as_ref() == Some(&schema)
        && ability.effects == body
        && ["turn.boundary.scheduled_skip", "turn.boundary.target_player_untap_skip_and_tap",
            "permanent.tap.effect", "target.revalidate_resolution"]
            .into_iter().all(|capability| ability.has_capability(capability))
}

pub(crate) fn lower_targeted_untap_skip_and_tap(
    ctx: &LoweringContext<'_>,
    node: &Value,
    targets: &[TargetRequirement],
    groups: &[TargetGroup],
) -> LoweringResult<Operation> {
    let ability = ctx.current_ability.ok_or_else(|| err("missing grouped untap skip source"))?;
    let slot = ctx.current_instruction_index.ok_or_else(|| err("missing grouped untap skip instruction"))?;
    if ctx.schema_version < 6 || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || !targets.is_empty() || groups != TargetGroup::player_and_permanents_for_untap_skip()
        || !has_targeted_untap_skip_and_tap(ability) || ability.effects.get(slot) != Some(node)
    {
        return Err(err("grouped untap skip requires its exact player and controlled permanent roles"));
    }
    match slot {
        0 => Ok(Operation::ScheduleTurnSkip {
            recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            boundary: SkippableBoundary::UntapStep, count: 1, scope: TurnSkipScope::Next,
        }),
        1 => Ok(Operation::TapAnnouncedPermanentsOfTargetPlayer),
        _ => Err(err("grouped untap skip has no instruction for this slot")),
    }
}

/// Strictly lowers `schedule_turn_skip` onto [`Operation::SkipNextTurn`] or
/// [`Operation::ScheduleTurnSkip`].
///
/// Matches the authority contract enforced by `effects/admission/result_operands.rs`.
pub(crate) fn lower_schedule_turn_skip(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("schedule_turn_skip") {
        return Err(err("expected `schedule_turn_skip` opcode"));
    }
    let has_player = map.contains_key("player");
    let has_players = map.contains_key("players");
    if has_player == has_players {
        return Err(err(
            "schedule_turn_skip requires exactly one of `player` or `players`",
        ));
    }
    let recipient_key = if has_player { "player" } else { "players" };
    require_exact_keys(
        map,
        &["op", recipient_key, "spec"],
        "schedule_turn_skip",
    )?;
    let spec = map["spec"]
        .as_object()
        .ok_or_else(|| err("schedule_turn_skip spec must be an object"))?;
    require_exact_keys(
        spec,
        &["boundary", "count", "scope"],
        "schedule_turn_skip.spec",
    )?;

    let boundary_str = str_field(spec, "boundary").unwrap_or("");
    let scope_str = str_field(spec, "scope").unwrap_or("");
    let Some(count) = as_u16(&spec["count"]) else {
        return Err(err(
            "schedule_turn_skip requires integer count in 1..=10",
        ));
    };
    if !(1..=10).contains(&count) {
        return Err(err(
            "schedule_turn_skip requires exact count in 1..=10",
        ));
    }
    let boundary = match boundary_str {
        "turn" => SkippableBoundary::NextTurn,
        "untap" => SkippableBoundary::UntapStep,
        "upkeep" => SkippableBoundary::UpkeepStep,
        "draw" => SkippableBoundary::DrawStep,
        "combat" => SkippableBoundary::CombatPhase,
        other => {
            return Err(err(format!(
                "schedule_turn_skip boundary `{other}` is unsupported"
            )));
        }
    };
    let scope = match scope_str {
        "next" => TurnSkipScope::Next,
        "this_turn" => TurnSkipScope::ThisTurn,
        "all_of_next_turn" => TurnSkipScope::AllOfNextTurn,
        "all_of_this_turn" => TurnSkipScope::AllOfThisTurn,
        other => {
            return Err(err(format!(
                "schedule_turn_skip scope `{other}` is unsupported"
            )));
        }
    };
    if boundary != SkippableBoundary::NextTurn && count != 1 {
        return Err(err(
            "schedule_turn_skip step/phase skips require count 1",
        ));
    }
    if scope != TurnSkipScope::Next && boundary != SkippableBoundary::CombatPhase {
        return Err(err(
            "schedule_turn_skip turn-scoped skips require boundary `combat`",
        ));
    }
    if !ctx.has_capability("turn.boundary.scheduled_skip") {
        return Err(err(
            "schedule_turn_skip lacks its exact ordered controller body",
        ));
    }

    let recipient = if has_player {
        match str_field(map, "player").unwrap_or("") {
            "$controller" => {
                if !targets.is_empty() {
                    return Err(err(
                        "schedule_turn_skip `$controller` requires empty targets",
                    ));
                }
                RecipientRef::Controller
            }
            "$target.0" => {
                if !matches!(
                    targets.first(),
                    Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
                ) {
                    return Err(err(
                        "schedule_turn_skip `$target.0` requires a player target slot 0",
                    ));
                }
                RecipientRef::AnnouncedTarget { slot: 0 }
            }
            "$context.target" => {
                if !targets.is_empty()
                    || ctx.current_ability.is_none_or(|ab| {
                        ab.event != "damage.dealt.self"
                            || ab.active_zone != "battlefield"
                            || ab.target_schema.is_some()
                    })
                {
                    return Err(err(
                        "schedule_turn_skip `$context.target` requires an untargeted battlefield damage.dealt.self trigger",
                    ));
                }
                RecipientRef::ContextPlayer
            }
            other => {
                return Err(err(format!(
                    "schedule_turn_skip player `{other}` is unsupported"
                )));
            }
        }
    } else {
        match str_field(map, "players").unwrap_or("") {
            "opponents" => {
                if !targets.is_empty() {
                    return Err(err(
                        "schedule_turn_skip `players: opponents` requires empty targets",
                    ));
                }
                RecipientRef::Opponents
            }
            other => {
                return Err(err(format!(
                    "schedule_turn_skip players `{other}` is unsupported"
                )));
            }
        }
    };

    if ctx.schema_version >= 5
        && is_spell_source(ctx)
        && targets.is_empty()
        && ctx.current_instruction_index == Some(1)
        && recipient == RecipientRef::Controller
        && boundary == SkippableBoundary::NextTurn
        && count == 1
        && scope == TurnSkipScope::Next
    {
        return Ok(Operation::SkipNextTurn {
            recipient: RecipientRef::Controller,
        });
    }
    // A spell skipping its controller's next turn must use the ordered body above.
    if ctx.schema_version >= 6
        && !(is_spell_source(ctx)
            && recipient == RecipientRef::Controller
            && boundary == SkippableBoundary::NextTurn)
    {
        return Ok(Operation::ScheduleTurnSkip {
            recipient,
            boundary,
            count,
            scope,
        });
    }
    Err(err(
        "schedule_turn_skip lacks its exact ordered controller body",
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    #[test]
    fn untap_skip_binds_required_player_and_optional_permanents_independently() {
        let skip = json!({"op":"schedule_turn_skip","player":"$target_group.target_0.0",
            "spec":{"boundary":"untap","count":1,"scope":"next"}});
        let tap = json!({"op":"tap_targets","cards":"$target_group.target_1","maximum_targets":5});
        let (record, mut program) = make_ctx_data("creature.dies.self", "battlefield", &[
            "turn.boundary.scheduled_skip", "turn.boundary.target_player_untap_skip_and_tap",
            "permanent.tap.effect", "target.revalidate_resolution",
        ], vec![skip.clone(), tap.clone()]);
        program.abilities[0].target_schema = Some(json!({
            "groups":[
                {"categories":["player"],"count":1,"id":"target_0","player_relation":"any","zones":["player"]},
                {"categories":["permanent"],"id":"target_1","up_to":5,"zones":["battlefield"]}
            ],
            "same_player_groups":[["target_0","target_1"]]
        }));
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap();
        let mut groups = crate::lowering::targets::lower_target_groups(
            &ctx, program.abilities[0].target_schema.as_ref().unwrap(),
        ).unwrap();
        assert_eq!(lower_targeted_untap_skip_and_tap(&ctx.for_instruction(0), &skip, &[], &groups).unwrap(),
            Operation::ScheduleTurnSkip {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                boundary: SkippableBoundary::UntapStep, count: 1, scope: TurnSkipScope::Next,
            });
        assert_eq!(lower_targeted_untap_skip_and_tap(&ctx.for_instruction(1), &tap, &[], &groups).unwrap(),
            Operation::TapAnnouncedPermanentsOfTargetPlayer);
        groups[1].same_player_group = None;
        assert!(lower_targeted_untap_skip_and_tap(&ctx.for_instruction(1), &tap, &[], &groups).is_err());
    }

    fn make_ctx_data(
        event: &str,
        active_zone: &str,
        capabilities: &[&str],
        effects: Vec<Value>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            ability_id: "test:0".to_string(),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            capability_dependencies: capabilities.iter().map(|s| (*s).to_string()).collect(),
            effects,
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "w7m-test".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{1}{U}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "w7m-test".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test json must be object")
    }

    #[test]
    fn schedule_turn_skip_accepts_controller_turn_and_rejects_adjacent() {
        let ok = json!({
            "op": "schedule_turn_skip",
            "player": "$controller",
            "spec": { "boundary": "turn", "count": 1, "scope": "next" }
        });
        let (rec, prog) = make_ctx_data(
            "resolve",
            "stack",
            &["turn.boundary.scheduled_skip"],
            vec![json!({"op": "draw", "count": 4}), ok.clone()],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(1);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_schedule_turn_skip(&ctx, as_map(&ok), &[], &mut derivs).unwrap(),
            Operation::SkipNextTurn {
                recipient: RecipientRef::Controller
            }
        );

        // Fatigue (`boundary: "draw"`, `$target.0`) lowers cleanly on schema v6.
        let fatigue = json!({
            "op": "schedule_turn_skip",
            "player": "$target.0",
            "spec": { "boundary": "draw", "count": 1, "scope": "next" }
        });
        assert_eq!(
            lower_schedule_turn_skip(
                &ctx,
                as_map(&fatigue),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
            Operation::ScheduleTurnSkip {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                boundary: SkippableBoundary::DrawStep,
                count: 1,
                scope: TurnSkipScope::Next,
            }
        );

        // Unknown boundary fails closed.
        let bad_boundary = json!({
            "op": "schedule_turn_skip",
            "player": "$target.0",
            "spec": { "boundary": "end", "count": 1, "scope": "next" }
        });
        assert!(
            lower_schedule_turn_skip(
                &ctx,
                as_map(&bad_boundary),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );

        // Wrong instruction index fails closed.
        let ctx_idx0 = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_schedule_turn_skip(&ctx_idx0, as_map(&ok), &[], &mut derivs).is_err());

        // Stray target fails closed.
        assert!(
            lower_schedule_turn_skip(&ctx, as_map(&ok), &[TargetRequirement::Player], &mut derivs)
                .is_err()
        );
    }

    #[test]
    fn schedule_turn_skip_binds_damage_player_only_on_damage_trigger() {
        let skip = json!({
            "op": "schedule_turn_skip",
            "player": "$context.target",
            "spec": { "boundary": "untap", "count": 1, "scope": "next" }
        });
        for event in ["damage.dealt.self", "permanent.enter.self"] {
            let (rec, prog) = make_ctx_data(
                event,
                "battlefield",
                &["turn.boundary.scheduled_skip"],
                vec![skip.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            let lowered = lower_schedule_turn_skip(&ctx, as_map(&skip), &[], &mut Vec::new());
            if event == "damage.dealt.self" {
                assert_eq!(
                    lowered.unwrap(),
                    Operation::ScheduleTurnSkip {
                        recipient: RecipientRef::ContextPlayer,
                        boundary: SkippableBoundary::UntapStep,
                        count: 1,
                        scope: TurnSkipScope::Next,
                    }
                );
            } else {
                assert!(lowered.is_err());
            }
        }
    }

    #[test]
    fn schedule_turn_skip_v6_admits_permanent_whole_turn_skips() {
        let one = json!({
            "op": "schedule_turn_skip",
            "player": "$controller",
            "spec": { "boundary": "turn", "count": 1, "scope": "next" }
        });
        let two = json!({
            "op": "schedule_turn_skip",
            "player": "$controller",
            "spec": { "boundary": "turn", "count": 2, "scope": "next" }
        });
        let (rec, prog) = make_ctx_data(
            "permanent.enter.self",
            "battlefield",
            &["turn.boundary.scheduled_skip"],
            vec![one.clone()],
        );
        let mut perm_rec = rec;
        perm_rec.type_line = "Creature — Leviathan".to_string();
        let base = LoweringContext::new(&perm_rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_schedule_turn_skip(&ctx, as_map(&one), &[], &mut derivs).unwrap(),
            Operation::ScheduleTurnSkip {
                recipient: RecipientRef::Controller,
                boundary: SkippableBoundary::NextTurn,
                count: 1,
                scope: TurnSkipScope::Next,
            }
        );
        assert_eq!(
            lower_schedule_turn_skip(&ctx, as_map(&two), &[], &mut derivs).unwrap(),
            Operation::ScheduleTurnSkip {
                recipient: RecipientRef::Controller,
                boundary: SkippableBoundary::NextTurn,
                count: 2,
                scope: TurnSkipScope::Next,
            }
        );

        // Untap-step skips lower on schema v6 with BoundarySkipQueue mounted on TurnAgenda.
        let untap = json!({
            "op": "schedule_turn_skip",
            "player": "$controller",
            "spec": { "boundary": "untap", "count": 1, "scope": "next" }
        });
        assert_eq!(
            lower_schedule_turn_skip(&ctx, as_map(&untap), &[], &mut derivs).unwrap(),
            Operation::ScheduleTurnSkip {
                recipient: RecipientRef::Controller,
                boundary: SkippableBoundary::UntapStep,
                count: 1,
                scope: TurnSkipScope::Next,
            }
        );

        // Grouped target bindings fail closed until target-group lowering lands.
        let grouped = json!({
            "op": "schedule_turn_skip",
            "player": "$target_group.target_0.0",
            "spec": { "boundary": "untap", "count": 1, "scope": "next" }
        });
        assert!(lower_schedule_turn_skip(&ctx, as_map(&grouped), &[], &mut derivs).is_err());

        // Count > 10 fails closed.
        let too_many = json!({
            "op": "schedule_turn_skip",
            "player": "$controller",
            "spec": { "boundary": "turn", "count": 11, "scope": "next" }
        });
        assert!(lower_schedule_turn_skip(&ctx, as_map(&too_many), &[], &mut derivs).is_err());
    }
}
