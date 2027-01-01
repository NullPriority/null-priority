//! Closed lowerer for `"put_graveyard_targets_in_library"`.
//!
//! Corpus shape (12 cards: 11 solo + Misinformation):
//! `{"op": "put_graveyard_targets_in_library", "cards": "$targets", "position": "top"|"bottom"|"shuffle", "scope": "own"|"opponent"}`

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{GraveyardTargetScope, Operation};
use _np_rules_native::game::state::{LibraryPosition, Zone};

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::instructions::zone_moves::graveyard_return_gy_exact_ops::{
    require_exact_keys, require_str,
};

fn is_graveyard_target(target: &TargetRequirement) -> bool {
    matches!(
        target,
        TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }
    ) || matches!(target, TargetRequirement::Object { predicate } if predicate.zones == [Zone::Graveyard])
}

pub(crate) fn lower_put_graveyard_targets_in_library(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const OP: &str = "put_graveyard_targets_in_library";
    if ctx.schema_version < 6 {
        return Err(err(format!(
            "`{OP}` requires schema-v6+ (got v{})",
            ctx.schema_version
        )));
    }
    require_exact_keys(map, &["op", "cards", "position", "scope"], OP)?;
    let cards = require_str(map, "cards", OP)?;
    if cards != "$targets" {
        return Err(err(format!(
            "`{OP}` unsupported cards binding `{cards}` (expected `\"$targets\"`)"
        )));
    }
    let position = match require_str(map, "position", OP)? {
        "top" => LibraryPosition::Top,
        "bottom" => LibraryPosition::Bottom,
        "shuffle" => LibraryPosition::Shuffle,
        other => {
            return Err(err(format!(
                "`{OP}` unsupported position `{other}` (expected `top`, `bottom`, or `shuffle`)"
            )));
        }
    };
    let scope = match require_str(map, "scope", OP)? {
        "own" => GraveyardTargetScope::Own,
        "opponent" => GraveyardTargetScope::Opponent,
        other => {
            return Err(err(format!(
                "`{OP}` unsupported scope `{other}` (expected `own` or `opponent`)"
            )));
        }
    };
    if !targets.is_empty() && !targets.iter().all(is_graveyard_target) {
        return Err(err(format!(
            "`{OP}` requires exclusively graveyard card target slots"
        )));
    }
    Ok(Operation::PutGraveyardTargetsInLibrary { position, scope })
}

/// Lower the exact player role and its separately optional graveyard-card role.
pub(crate) fn lower_shuffle_target_player(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::action_targets::TargetGroup;
    use serde_json::json;

    let ability = ctx.current_ability.ok_or_else(|| err("missing shuffle source"))?;
    let [_, cards] = groups else {
        return Err(err("shuffle requires a player and their graveyard"));
    };
    let maximum = cards.count.fixed_maximum().filter(|n| (2..=4).contains(n))
        .ok_or_else(|| err("shuffle requires a bounded optional graveyard group"))?;
    let schema = json!({
        "groups":[
            {"id":"player","categories":["player"],"count":1,"zones":["player"]},
            {"id":"cards","categories":["card"],"min":0,"max":maximum,
             "predicate":"target_player_graveyard_cards_v1","same_owner":true,"zones":["graveyard"]}
        ],
        "same_player_groups":[["player","cards"]]
    });
    let mut expected = json!({
        "op":"shuffle_target_player_selected_graveyard","schema_version":1,
        "player":"$target_group.player.0","cards":"$target_group.cards"
    });
    if effect.get("card_limit").is_some() {
        expected["card_limit"] = json!(maximum);
    }
    let ordered_body = match ability.effects.as_slice() {
        [shuffle] => shuffle == effect,
        [shuffle, draw] => shuffle == effect && draw == &json!({
            "op":"draw","player":"$controller","count":1,"private":true
        }),
        _ => false,
    };
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.current_mode.is_some()
        || ctx.current_instruction_index != Some(0) || ctx.instruction_child_depth != 0
        || (ability.event.as_str(), ability.active_zone.as_str()) != ("resolve", "stack")
        || !ordered_body || ability.target_schema.as_ref() != Some(&schema)
        || groups != TargetGroup::player_and_graveyard_cards(maximum)
        || effect != &expected
        || !ability.has_capability("library.shuffle.target_player_selected_graveyard_cards")
        || !ability.has_capability("target.revalidate_resolution")
    {
        return Err(err("shuffle requires the exact player and optional owned graveyard cards"));
    }
    Ok(Operation::PutGraveyardTargetsInLibrary {
        position: LibraryPosition::Shuffle,
        scope: GraveyardTargetScope::AnnouncedPlayer,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use serde_json::json;

    fn make_ctx() -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            ability_id: "spell".to_string(),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Footbottom Feast".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{2}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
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

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().unwrap()
    }

    fn own_gy() -> TargetRequirement {
        TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }
    }

    #[test]
    fn targeted_shuffle_checks_roles_limit_and_independent_followup() {
        let (record, mut program) = make_ctx();
        let ability = &mut program.abilities[0];
        ability.capability_dependencies = vec![
            "library.shuffle.target_player_selected_graveyard_cards".into(),
            "target.revalidate_resolution".into(),
        ];
        ability.target_schema = Some(json!({
            "groups":[
                {"id":"player","categories":["player"],"count":1,"zones":["player"]},
                {"id":"cards","categories":["card"],"min":0,"max":4,
                 "predicate":"target_player_graveyard_cards_v1","same_owner":true,"zones":["graveyard"]}
            ],
            "same_player_groups":[["player","cards"]]
        }));
        ability.effects = vec![json!({
            "op":"shuffle_target_player_selected_graveyard","player":"$target_group.player.0",
            "cards":"$target_group.cards","schema_version":1,"card_limit":4
        }), json!({"op":"draw","count":1,"player":"$controller","private":true})];
        let lower = |program: &CardProgram| {
            let ability = &program.abilities[0];
            let root = LoweringContext::new(&record, program, 6);
            let ctx = root.for_ability(ability).unwrap().for_instruction(0);
            let groups = crate::lowering::targets::lower_target_groups(
                &ctx, ability.target_schema.as_ref().unwrap(),
            ).unwrap();
            lower_shuffle_target_player(&ctx, &ability.effects[0], &[], &groups)
        };
        assert_eq!(lower(&program).unwrap(), Operation::PutGraveyardTargetsInLibrary {
            scope: GraveyardTargetScope::AnnouncedPlayer, position: LibraryPosition::Shuffle,
        });
        program.abilities[0].effects[0]["card_limit"] = json!(3);
        assert!(lower(&program).is_err());
        program.abilities[0].effects[0]["card_limit"] = json!(4);
        program.abilities[0].effects[1]["player"] = json!("$target_group.player.0");
        assert!(lower(&program).is_err());
    }

    #[test]
    fn lowers_top_bottom_shuffle_and_scopes() {
        let (rec, prog) = make_ctx();
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();
        let gy = own_gy();

        let top = json!({
            "op": "put_graveyard_targets_in_library",
            "cards": "$targets",
            "position": "top",
            "scope": "own"
        });
        assert_eq!(
            lower_put_graveyard_targets_in_library(&ctx, as_map(&top), &[gy.clone()], &mut derivs)
                .unwrap(),
            Operation::PutGraveyardTargetsInLibrary {
                position: LibraryPosition::Top,
                scope: GraveyardTargetScope::Own,
            }
        );

        let bottom = json!({
            "op": "put_graveyard_targets_in_library",
            "cards": "$targets",
            "position": "bottom",
            "scope": "own"
        });
        assert_eq!(
            lower_put_graveyard_targets_in_library(&ctx, as_map(&bottom), &[], &mut derivs)
                .unwrap(),
            Operation::PutGraveyardTargetsInLibrary {
                position: LibraryPosition::Bottom,
                scope: GraveyardTargetScope::Own,
            }
        );

        let shuffle = json!({
            "op": "put_graveyard_targets_in_library",
            "cards": "$targets",
            "position": "shuffle",
            "scope": "own"
        });
        assert_eq!(
            lower_put_graveyard_targets_in_library(&ctx, as_map(&shuffle), &[], &mut derivs)
                .unwrap(),
            Operation::PutGraveyardTargetsInLibrary {
                position: LibraryPosition::Shuffle,
                scope: GraveyardTargetScope::Own,
            }
        );

        let opp = json!({
            "op": "put_graveyard_targets_in_library",
            "cards": "$targets",
            "position": "top",
            "scope": "opponent"
        });
        assert_eq!(
            lower_put_graveyard_targets_in_library(&ctx, as_map(&opp), &[], &mut derivs).unwrap(),
            Operation::PutGraveyardTargetsInLibrary {
                position: LibraryPosition::Top,
                scope: GraveyardTargetScope::Opponent,
            }
        );
    }

    #[test]
    fn rejects_invalid_version_position_scope_and_non_graveyard_targets() {
        let mut derivs = Vec::new();
        let top = json!({
            "op": "put_graveyard_targets_in_library",
            "cards": "$targets",
            "position": "top",
            "scope": "own"
        });
        let (rec, prog) = make_ctx();
        let v5 = LoweringContext::new(&rec, &prog, 5);
        assert!(lower_put_graveyard_targets_in_library(
            &v5,
            as_map(&top),
            &[],
            &mut derivs
        )
        .is_err());

        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        assert!(lower_put_graveyard_targets_in_library(
            &ctx,
            as_map(&top),
            &[TargetRequirement::Creature],
            &mut derivs
        )
        .is_err());

        let bad_pos = json!({
            "op": "put_graveyard_targets_in_library",
            "cards": "$targets",
            "position": "middle",
            "scope": "own"
        });
        assert!(
            lower_put_graveyard_targets_in_library(&ctx, as_map(&bad_pos), &[], &mut derivs)
                .is_err()
        );

        let bad_scope = json!({
            "op": "put_graveyard_targets_in_library",
            "cards": "$targets",
            "position": "top",
            "scope": "any"
        });
        assert!(
            lower_put_graveyard_targets_in_library(&ctx, as_map(&bad_scope), &[], &mut derivs)
                .is_err()
        );
    }
}
