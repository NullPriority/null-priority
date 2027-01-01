//! Lossless `discard_hands_then_draw` lowering split from `w7_inst_draw_hand`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::recipient::RecipientRef;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, err};

fn exact_wheel_before_cipher(
    ctx: &LoweringContext<'_>, ability: &crate::lowering::input::AbilityIR,
    wheel: &Map<String, Value>,
) -> bool {
    let [first, terminal] = ability.effects.as_slice() else { return false };
    ability.event == "resolve" && ability.active_zone == "stack"
        && ctx.current_instruction_index == Some(0) && !ctx.has_instruction_children()
        && first.as_object() == Some(wheel)
        && terminal.as_object().is_some_and(|node|
            crate::lowering::cast_permissions::cipher::lower_encode_cipher(
                &ctx.for_instruction(1), node, &[], &mut vec![],
            ).is_ok())
}

/// Lower schema-v6 `discard_hands_then_draw` strictly via `discard_lib_impulsive::parse_discard_hands_then_draw`.
///
/// - `Standard { reduction: WheelReduction::None, offset: 0 }` maps to the existing
///   `Operation::DiscardHands { players, random_count: None }` variant (e.g. `Myojin of Night's Reach`).
/// - `Standard { reduction: WheelReduction::Own, offset }` maps to
///   `Operation::DiscardHandsThenDraw { players, draw_offset: offset }` (e.g. `Heartwarming Redemption`,
///   `Tolarian Winds`, `Incendiary Command`, `Robber Fly`, `Shocker`, `Barbed Shocker`).
/// - Greatest captures the greatest committed discard count for all players.
/// - Non-zero offsets with `reduction: None`,
///   prompted-count variants, and unsupported player selectors fail closed.
pub(crate) fn lower_discard_hands_then_draw_none(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use crate::lowering::instructions::library_hand::discard_lib_impulsive::{DiscardHandsThenDrawSpec, WheelPlayers, WheelReduction, parse_discard_hands_then_draw};

    let spec = parse_discard_hands_then_draw(map, ctx.schema_version)?;
    let (players_spec, reduction, offset) = match spec {
        DiscardHandsThenDrawSpec::Standard {
            players,
            reduction,
            offset,
            ..
        } => (players, reduction, offset),
        DiscardHandsThenDrawSpec::PromptedCount { .. } => {
            return Err(err(
                "discard_hands_then_draw prompted-count variant has no existing Operation representation",
            ));
        }
    };
    match reduction {
        WheelReduction::None if offset == 0 => {
            let players = match players_spec {
                WheelPlayers::Opponents if targets.is_empty() => RecipientRef::Opponents,
                WheelPlayers::All if targets.is_empty() => RecipientRef::AllPlayers,
                WheelPlayers::Explicit(refs)
                    if targets.is_empty() && refs.len() == 1 && refs[0] == "$controller" =>
                {
                    RecipientRef::Controller
                }
                WheelPlayers::Explicit(refs)
                    if refs.len() == 1
                        && refs[0] == "$target.0"
                        && targets.len() == 1
                        && matches!(
                            targets[0],
                            TargetRequirement::Player | TargetRequirement::OpponentPlayer
                        ) =>
                {
                    RecipientRef::AnnouncedTarget { slot: 0 }
                }
                other => {
                    return Err(err(format!(
                        "discard_hands_then_draw unsupported player selector/target combination: {other:?}, targets={targets:?}"
                    )));
                }
            };
            Ok(Operation::DiscardHands {
                players,
                random_count: None,
            })
        }
        WheelReduction::Greatest if matches!(players_spec, WheelPlayers::All)
            && offset == 0 && targets.is_empty() && map["schema_version"] == 1
            && ctx.current_ability.is_some_and(|ability| {
                matches!((ability.event.as_str(), ability.active_zone.as_str()),
                    ("resolve", "stack") | ("activate", "battlefield"))
                    && ability.has_capability("zone.discard.whole_hand_result")
                    && ability.target_schema.is_none() && (ability.effects.len() == 1
                        || exact_wheel_before_cipher(ctx, ability, map))
            }) => Ok(Operation::DiscardHandsDrawGreatest),
        WheelReduction::Own => {
            let players = match players_spec {
                WheelPlayers::Opponents => RecipientRef::Opponents,
                WheelPlayers::All => RecipientRef::AllPlayers,
                WheelPlayers::Explicit(refs) if refs.len() == 1 && refs[0] == "$controller" => {
                    RecipientRef::Controller
                }
                WheelPlayers::Explicit(refs)
                    if refs.len() == 1
                        && matches!(refs[0].as_str(), "$context.player" | "$context.target") =>
                {
                    RecipientRef::ContextPlayer
                }
                WheelPlayers::Explicit(refs)
                    if refs.len() == 1 && refs[0] == "$context.defending_player" =>
                {
                    RecipientRef::DeclaredAttack
                }
                WheelPlayers::Explicit(refs)
                    if refs.len() == 1
                        && refs[0] == "$target.0"
                        && targets.len() == 1
                        && matches!(
                            targets[0],
                            TargetRequirement::Player | TargetRequirement::OpponentPlayer
                        ) =>
                {
                    RecipientRef::AnnouncedTarget { slot: 0 }
                }
                other => {
                    return Err(err(format!(
                        "discard_hands_then_draw (reduction=Own) unsupported player selector/target combination: {other:?}, targets={targets:?}"
                    )));
                }
            };
            Ok(Operation::DiscardHandsThenDraw {
                players,
                draw_offset: offset,
            })
        }
        other => Err(err(format!(
            "discard_hands_then_draw (reduction={other:?}, offset={offset}) requires a wheel draw-with-count-capture Operation variant"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;

    fn test_record() -> CardRecord {
        serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Test Spell",
            "layout": "normal",
            "mana_cost": "{1}{U}",
            "type_line": "Instant",
            "colors": ["U"],
            "color_identity": ["U"],
            "keywords": [],
            "faces": []
        }))
        .expect("valid CardRecord fixture")
    }

    fn test_program() -> CardProgram {
        serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "trust_level": "trusted",
            "requires_arbiter": false,
            "faces": [{
                "face_id": "front",
                "name": "Test Spell",
                "type_line": "Instant",
                "mana_cost": "{1}{U}"
            }],
            "abilities": [],
            "residuals": []
        }))
        .expect("valid CardProgram fixture")
    }

    fn spell_ability(_kicked: bool) -> AbilityIR {
        let val = json!({
            "key": "spell:front",
            "ability_id": "spell:front",
            "face_id": "front",
            "kind": "spell",
            "label": "Test Spell",
            "active_zone": "stack",
            "event": "resolve",
            "effects": [],
            "handlers": [],
            "capability_dependencies": [],
            "coverage": [],
            "provenance": { "face_id": "front" }
        });
        serde_json::from_value(val).expect("valid AbilityIR fixture")
    }

    fn obj(v: Value) -> Map<String, Value> {
        v.as_object().expect("json object").clone()
    }

    #[test]
    fn greatest_wheel_admits_only_the_terminal_same_face_cipher_companion() {
        let wheel = json!({
            "op":"discard_hands_then_draw","actor":"$controller","players":"all",
            "reduction":"greatest","offset":0,"schema_version":1
        });
        let mut spell = AbilityIR {
            event:"resolve".into(),active_zone:"stack".into(),face_id:Some("front".into()),
            effects:vec![wheel.clone(),json!({"op":"encode_cipher"})],
            capability_dependencies:vec!["casting.lifecycle.cipher".into(),"zone.discard.whole_hand_result".into()],
            handlers:vec![json!({"event":"resolve","handler_id":"casting.lifecycle.cipher.v1","schema_version":1})],
            ..Default::default()
        };
        let mut companion = AbilityIR {
            event:"characteristics.evaluate".into(),active_zone:"exile".into(),face_id:Some("front".into()),
            capability_dependencies:vec!["casting.lifecycle.cipher".into(),
                "continuous.ability.fixed_query_grant".into()],
            handlers:vec![json!({"event":"characteristics.evaluate",
                "handler_id":"continuous.ability.cipher-encoding.v1","schema_version":1})],
            ..Default::default()
        };
        let record = CardRecord::default();
        let check = |spell: &AbilityIR, companion: &AbilityIR| {
            let program = CardProgram { abilities:vec![spell.clone(),companion.clone()], ..Default::default() };
            let mut ctx = LoweringContext::new(&record,&program,6).for_instruction(0);
            ctx.current_ability = Some(&program.abilities[0]);
            lower_discard_hands_then_draw_none(&ctx,wheel.as_object().unwrap(),&[],&mut vec![])
        };
        assert_eq!(check(&spell,&companion).unwrap(), Operation::DiscardHandsDrawGreatest);
        companion.face_id = Some("back".into());
        assert!(check(&spell,&companion).is_err());
        companion.face_id = Some("front".into());
        spell.effects.push(json!({"op":"draw","count":1,"player":"$controller","private":true}));
        assert!(check(&spell,&companion).is_err());
    }

    #[test]
    fn discard_hands_then_draw_none_lowers_lossless_and_rejects_adjacent() {
        let rec = test_record();
        let prog = test_program();
        let ab = spell_ability(false);
        let mut ctx = LoweringContext::new(&rec, &prog, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        // Accept: Myojin of Night's Reach (`players: "opponents", reduction: "none", offset: 0`).
        let myojin = lower_discard_hands_then_draw_none(
            &ctx,
            &obj(json!({
                "op": "discard_hands_then_draw",
                "actor": "$controller",
                "players": "opponents",
                "reduction": "none",
                "offset": 0,
                "schema_version": 7
            })),
            &[],
            &mut derivs,
        )
        .expect("Myojin lossless DiscardHands should lower");
        assert_eq!(
            myojin,
            Operation::DiscardHands {
                players: RecipientRef::Opponents,
                random_count: None,
            }
        );

        // Accept: targeted `$target.0` with `Player | OpponentPlayer`.
        let targeted = lower_discard_hands_then_draw_none(
            &ctx,
            &obj(json!({
                "op": "discard_hands_then_draw",
                "actor": "$controller",
                "players": ["$target.0"],
                "reduction": "none",
                "offset": 0,
                "schema_version": 7
            })),
            &[TargetRequirement::OpponentPlayer],
            &mut derivs,
        )
        .expect("targeted lossless DiscardHands should lower");
        assert_eq!(
            targeted,
            Operation::DiscardHands {
                players: RecipientRef::AnnouncedTarget { slot: 0 },
                random_count: None,
            }
        );

        // Reject: schema version < 6.
        let mut ctx_v5 = ctx;
        ctx_v5.schema_version = 5;
        assert!(
            lower_discard_hands_then_draw_none(
                &ctx_v5,
                &obj(json!({
                    "op": "discard_hands_then_draw",
                    "actor": "$controller",
                    "players": "opponents",
                    "reduction": "none",
                    "offset": 0,
                    "schema_version": 7
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        let wheel = json!({
            "op":"discard_hands_then_draw", "actor":"$controller", "players":"all",
            "reduction":"greatest", "offset":0, "schema_version":1
        });
        let mut whole = ab.clone();
        whole.effects = vec![wheel.clone()];
        whole.capability_dependencies.push("zone.discard.whole_hand_result".into());
        let mut wheel_ctx = ctx;
        wheel_ctx.current_ability = Some(&whole);
        assert_eq!(lower_discard_hands_then_draw_none(
            &wheel_ctx, &obj(wheel.clone()), &[], &mut derivs,
        ).unwrap(), Operation::DiscardHandsDrawGreatest);
        for (key, value) in [("offset", json!(1)), ("players", json!("opponents")),
                             ("schema_version", json!(2)), ("extra", json!(true))] {
            let mut wrong = wheel.clone();
            wrong[key] = value;
            assert!(lower_discard_hands_then_draw_none(
                &wheel_ctx, &obj(wrong), &[], &mut derivs,
            ).is_err());
        }

        // Reject: non-zero offset.
        assert!(
            lower_discard_hands_then_draw_none(
                &ctx,
                &obj(json!({
                    "op": "discard_hands_then_draw",
                    "actor": "$controller",
                    "players": "opponents",
                    "reduction": "none",
                    "offset": 1,
                    "schema_version": 7
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // Reject: prompted count variant (Occult Epiphany).
        assert!(lower_discard_hands_then_draw_none(
            &ctx,
            &obj(json!({
                "op": "discard_hands_then_draw",
                "actor": "$controller",
                "players": ["$controller"],
                "count": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 },
                "prompt": "Choose cards to discard.",
                "schema_version": 10
            })),
            &[],
            &mut derivs,
        )
        .is_err());

        // Reject: targeted `$target.0` with missing target requirement.
        assert!(
            lower_discard_hands_then_draw_none(
                &ctx,
                &obj(json!({
                    "op": "discard_hands_then_draw",
                    "actor": "$controller",
                    "players": ["$target.0"],
                    "reduction": "none",
                    "offset": 0,
                    "schema_version": 7
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // Accept: Heartwarming Redemption (`players: ["$controller"], reduction: "own", offset: 1`).
        let heartwarming = lower_discard_hands_then_draw_none(
            &ctx,
            &obj(json!({
                "op": "discard_hands_then_draw",
                "actor": "$controller",
                "players": ["$controller"],
                "reduction": "own",
                "offset": 1,
                "schema_version": 1
            })),
            &[],
            &mut derivs,
        )
        .expect("Heartwarming Redemption wheel should lower");
        assert_eq!(
            heartwarming,
            Operation::DiscardHandsThenDraw {
                players: RecipientRef::Controller,
                draw_offset: 1,
            }
        );

        // Accept: Tolarian Winds (`players: ["$controller"], reduction: "own", offset: 0`).
        let tolarian = lower_discard_hands_then_draw_none(
            &ctx,
            &obj(json!({
                "op": "discard_hands_then_draw",
                "actor": "$controller",
                "players": ["$controller"],
                "reduction": "own",
                "offset": 0,
                "schema_version": 1
            })),
            &[],
            &mut derivs,
        )
        .expect("Tolarian Winds wheel should lower");
        assert_eq!(
            tolarian,
            Operation::DiscardHandsThenDraw {
                players: RecipientRef::Controller,
                draw_offset: 0,
            }
        );

        // Accept: Fateful Showdown (non-empty targets alongside `$controller` wheel).
        let fateful = lower_discard_hands_then_draw_none(
            &ctx,
            &obj(json!({
                "op": "discard_hands_then_draw",
                "actor": "$controller",
                "players": ["$controller"],
                "reduction": "own",
                "offset": 0,
                "schema_version": 1
            })),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .expect("Fateful Showdown wheel should lower with spell target present");
        assert_eq!(
            fateful,
            Operation::DiscardHandsThenDraw {
                players: RecipientRef::Controller,
                draw_offset: 0,
            }
        );

        // Accept: Incendiary Command (`players: "all", reduction: "own", offset: 0`).
        let incendiary = lower_discard_hands_then_draw_none(
            &ctx,
            &obj(json!({
                "op": "discard_hands_then_draw",
                "actor": "$controller",
                "players": "all",
                "reduction": "own",
                "offset": 0,
                "schema_version": 1
            })),
            &[],
            &mut derivs,
        )
        .expect("Incendiary Command wheel should lower");
        assert_eq!(
            incendiary,
            Operation::DiscardHandsThenDraw {
                players: RecipientRef::AllPlayers,
                draw_offset: 0,
            }
        );

        // Accept: Robber Fly (`$context.defending_player`, `reduction: "own", offset: 0`).
        let robber_fly = lower_discard_hands_then_draw_none(
            &ctx,
            &obj(json!({
                "op": "discard_hands_then_draw",
                "actor": "$controller",
                "players": ["$context.defending_player"],
                "reduction": "own",
                "offset": 0,
                "schema_version": 3
            })),
            &[],
            &mut derivs,
        )
        .expect("Robber Fly wheel should lower");
        assert_eq!(
            robber_fly,
            Operation::DiscardHandsThenDraw {
                players: RecipientRef::DeclaredAttack,
                draw_offset: 0,
            }
        );

        // Accept: Shocker / Barbed Shocker (`$context.target`, `reduction: "own", offset: 0`).
        let shocker = lower_discard_hands_then_draw_none(
            &ctx,
            &obj(json!({
                "op": "discard_hands_then_draw",
                "actor": "$controller",
                "players": ["$context.target"],
                "reduction": "own",
                "offset": 0,
                "schema_version": 3
            })),
            &[],
            &mut derivs,
        )
        .expect("Shocker wheel should lower");
        assert_eq!(
            shocker,
            Operation::DiscardHandsThenDraw {
                players: RecipientRef::ContextPlayer,
                draw_offset: 0,
            }
        );
    }

    #[test]
    fn wave5_library_and_impulse_opcodes_gate_v6_and_fail_closed_on_ast_gaps() {
        use crate::lowering::instructions::library_hand::{selection, top_order};

        let rec = test_record();
        let prog = test_program();
        let ab = spell_ability(false);
        let mut ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        ctx_v6.current_ability = Some(&ab);
        let mut ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        ctx_v5.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        // 1. variable_library_selection (Worldly Counsel base shape).
        let var_sel = obj(json!({
            "op": "variable_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "look_count": {
                "kind": "cast_x_effect_amount",
                "coefficient": 1,
                "schema_version": 1
            },
            "minimum": 0,
            "maximum": 2,
            "predicate_groups": [],
            "public_reveal": false,
            "selected_reveal": false,
            "selection_policy": "up_to_any",
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        }));
        assert!(selection::lower_variable_library_selection(&ctx_v5, &var_sel, &[], &mut derivs).is_err());
        assert!(matches!(
            selection::lower_variable_library_selection(&ctx_v6, &var_sel, &[], &mut derivs)
                .expect("variable_library_selection lowers closed cast_x shape in v6"),
            _np_rules_native::game::artifacts::instruction::Operation::Library {
                instruction: _np_rules_native::game::artifacts::LibraryInstruction::VariableSelection { .. },
            }
        ));

        // 2. exile_fixed_library_tops_and_cast (Party Thrasher chosen-impulse shape).
        let exile_tops = obj(json!({
            "op": "exile_fixed_library_tops_and_cast",
            "schema_version": 2,
            "player": "$controller",
            "scope": "controller_chosen_impulse",
            "count": 2,
            "duration": "until_end_of_turn"
        }));
        assert!(
            selection::lower_exile_fixed_library_tops_and_cast(&ctx_v5, &exile_tops, &[], &mut derivs)
                .is_err()
        );
        let lowered =
            selection::lower_exile_fixed_library_tops_and_cast(&ctx_v6, &exile_tops, &[], &mut derivs)
                .expect("controller_chosen_impulse lowers to ExileTopAndChooseForPlay on v6");
        assert_eq!(
            lowered,
            _np_rules_native::game::artifacts::instruction::Operation::ExileTopAndChooseForPlay {
                count: 2,
                duration: _np_rules_native::game::artifacts::ImpulseDuration::ThisTurn,
            }
        );
        let unrepresented = obj(json!({
            "op": "exile_fixed_library_tops_and_cast",
            "schema_version": 1,
            "player": "$controller",
            "scope": "each_library",
            "supplier": null,
            "decline": null
        }));
        let err = selection::lower_exile_fixed_library_tops_and_cast(
            &ctx_v6,
            &unrepresented,
            &[],
            &mut derivs,
        )
        .expect_err("each_library must remain fail-closed");
        assert!(format!("{err:?}").contains("each_library"));

        // 3. reveal_until_library_selection (Standard matching shape).
        let reveal_until = obj(json!({
            "op": "reveal_until_library_selection",
            "schema_version": 1,
            "player": "$controller",
            "predicate_groups": [[{"types_any": ["land"]}]],
            "selection": "matching",
            "stop_count": 1,
            "selected_destination": "hand",
            "entry_tapped": false,
            "remainder_destination": "library_bottom",
            "remainder_order": "random"
        }));
        assert!(selection::lower_reveal_until(&ctx_v5, &reveal_until, &[], &mut derivs).is_err());
        let op = selection::lower_reveal_until(&ctx_v6, &reveal_until, &[], &mut derivs)
            .expect("standard reveal_until_library_selection should lower to LibraryInstruction::RevealUntil");
        assert!(matches!(
            op,
            _np_rules_native::game::artifacts::instruction::Operation::Library {
                instruction: _np_rules_native::game::artifacts::LibraryInstruction::RevealUntil { .. }
            }
        ));

        // 4. choose_owner_library_position (canonical single corpus shape).
        let choose_pos = obj(json!({
            "op": "choose_owner_library_position",
            "schema_version": 1,
            "card": "$target.0",
            "player": {
                "schema_version": 1,
                "kind": "target_owner_information",
                "index": 0
            }
        }));
        assert!(
            top_order::lower_choose_owner_library_position(&ctx_v5, &choose_pos, &[], &mut derivs)
                .is_err()
        );
        let op = top_order::lower_choose_owner_library_position(&ctx_v6, &choose_pos, &[], &mut derivs)
            .expect("choose_owner_library_position must lower to ChooseOption in v6");
        assert_eq!(
            op,
            _np_rules_native::game::artifacts::instruction::Operation::ChooseOption {
                player: _np_rules_native::game::artifacts::instruction::RecipientRef::TargetOwner {
                    slot: 0,
                },
                target: Some(0),
                options: vec![
                    vec![
                        _np_rules_native::game::artifacts::instruction::Operation::MoveToOwnerLibrary {
                            target: 0,
                            position: _np_rules_native::game::state::LibraryPosition::Top,
                        },
                    ],
                    vec![
                        _np_rules_native::game::artifacts::instruction::Operation::MoveToOwnerLibrary {
                            target: 0,
                            position: _np_rules_native::game::state::LibraryPosition::Bottom,
                        },
                    ],
                ],
            }
        );

        // 5. exile_top_library_card (plain controller & ingest shapes).
        let exile_top = obj(json!({
            "op": "exile_top_library_card",
            "player": "$context.target"
        }));
        let lowered = selection::lower_exile_top(&ctx_v6, &exile_top, &[], &mut derivs)
            .expect("exile_top_library_card plain shape lowers in v6");
        assert_eq!(
            lowered,
            Operation::Library {
                instruction: _np_rules_native::game::artifacts::LibraryInstruction::ExileTop {
                    count: 1,
                    player: _np_rules_native::game::artifacts::MillPlayer::EventRecipient,
                    face_down: false,
                },
            }
        );
        let err_v5 = selection::lower_exile_top(&ctx_v5, &exile_top, &[], &mut derivs)
            .expect_err("exile_top_library_card must fail closed in v5");
        assert!(format!("{err_v5:?}").contains("LibraryInstruction::ExileTop"));
    }
}
