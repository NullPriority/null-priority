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
