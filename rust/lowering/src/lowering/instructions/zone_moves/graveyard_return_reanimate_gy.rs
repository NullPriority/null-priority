//! Graveyard-return, mill-and-return, and shuffle-graveyard lowering handlers
//! extracted verbatim from `w9_reanimate_gy.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::{LibraryInstruction, MillPlayer, TokenDefinition};
use _np_rules_native::game::state::LibraryPosition;

use crate::lowering::context::{LoweringContext, LoweringResult, err, is_spell_source};
use crate::lowering::instructions::zone_moves::reanimation_reanimate_gy::{
    CAP_REANIMATE_FIXED_TARGET, is_graveyard_target, require_exact_keys, require_positive_u32,
    require_str,
};

fn parse_library_position(value: &Value, op: &str) -> LoweringResult<LibraryPosition> {
    match value {
        Value::String(s) if s == "top" => Ok(LibraryPosition::Top),
        Value::String(s) if s == "bottom" => Ok(LibraryPosition::Bottom),
        Value::Number(n) => {
            let ordinal = n
                .as_u64()
                .ok_or_else(|| err(format!("`{op}` library position must be an integer")))?;
            if (2..=4).contains(&ordinal) {
                Ok(LibraryPosition::FromTop(ordinal as usize))
            } else {
                Err(err(format!(
                    "`{op}` library ordinal position `{ordinal}` is outside supported range 2..=4"
                )))
            }
        }
        _ => Err(err(format!(
            "`{op}` requires library position `top`, `bottom`, or integer 2..=4"
        ))),
    }
}

/// Closed lowering handler for `"return_from_graveyard"`.
///
/// Lowers targeted hand, library, and battlefield returns onto existing
/// `Operation::ReturnToHand`, `Operation::MoveToOwnerLibrary`, and `Operation::Reanimate*`.
/// Fails closed on untargeted/random/choice selections and unsupported destinations.
pub(crate) fn lower_return_from_graveyard(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    const ALLOWED: &[&str] = &[
        "op",
        "card",
        "destination",
        "position",
        "controller",
        "tapped",
    ];
    for key in map.keys() {
        if !ALLOWED.contains(&key.as_str()) {
            return Err(err(format!(
                "unsupported field `{key}` in `return_from_graveyard`"
            )));
        }
    }

    if require_str(map, "card", "return_from_graveyard")? != "$target.0" {
        return Err(err(
            "`return_from_graveyard` requires `card` to be `$target.0`",
        ));
    }
    if targets.len() != 1 || !is_graveyard_target(&targets[0]) {
        return Err(err(
            "`return_from_graveyard` requires a single graveyard target",
        ));
    }

    let destination = map
        .get("destination")
        .and_then(Value::as_str)
        .unwrap_or("hand");

    match destination {
        "hand" => {
            if map.contains_key("position")
                || map.contains_key("controller")
                || map.contains_key("tapped")
            {
                return Err(err(
                    "`return_from_graveyard` to `hand` must not specify `position`, `controller`, or `tapped`",
                ));
            }
            if ctx.schema_version < 3 {
                return Err(err(
                    "`return_from_graveyard` to `hand` requires schema version 3+",
                ));
            }
            if !matches!(targets[0], TargetRequirement::OwnGraveyard { .. })
                && ctx.schema_version < 6
            {
                return Err(err(
                    "`return_from_graveyard` to `hand` with non-own-graveyard target requires schema version 6+",
                ));
            }
            Ok(Operation::ReturnToHand { target: 0 })
        }
        "library" => {
            if map.contains_key("controller") || map.contains_key("tapped") {
                return Err(err(
                    "`return_from_graveyard` to `library` must not specify `controller` or `tapped`",
                ));
            }
            let pos_val = map
                .get("position")
                .ok_or_else(|| err("`return_from_graveyard` to `library` requires `position`"))?;
            let position = parse_library_position(pos_val, "return_from_graveyard")?;
            Ok(Operation::MoveToOwnerLibrary {
                target: 0,
                position,
            })
        }
        "battlefield" => {
            if map.contains_key("position") {
                return Err(err(
                    "`return_from_graveyard` to `battlefield` must not specify `position`",
                ));
            }
            if ctx.schema_version < 4 {
                return Err(err(
                    "`return_from_graveyard` to `battlefield` requires schema version 4+",
                ));
            }
            if let Some(ctrl) = map.get("controller") {
                if ctrl.as_str() != Some("$controller") {
                    return Err(err(
                        "`return_from_graveyard` to `battlefield` requires `controller` to be `$controller`",
                    ));
                }
            }
            if !ctx.has_capability(CAP_REANIMATE_FIXED_TARGET) {
                return Err(err(
                    "`return_from_graveyard` to `battlefield` requires capability `zone.reanimate.fixed_target`",
                ));
            }
            let tapped = match map.get("tapped") {
                Some(v) => v.as_bool().ok_or_else(|| {
                    err("`return_from_graveyard` field `tapped` must be a boolean")
                })?,
                None => false,
            };
            if tapped
                || !is_spell_source(ctx)
                || !matches!(targets, [TargetRequirement::OwnGraveyard { .. }])
            {
                if ctx.schema_version < 6 {
                    return Err(err(
                        "`return_from_graveyard` with tapped=true or non-own-graveyard target requires schema version 6+",
                    ));
                }
                Ok(Operation::ReanimateTargets {
                    targets: vec![0],
                    tapped,
                    entry_counter: None,
                })
            } else {
                Ok(Operation::Reanimate {
                    target: 0,
                    entry_counter: None,
                })
            }
        }
        other => Err(err(format!(
            "`return_from_graveyard` does not support destination `{other}`"
        ))),
    }
}

/// Closed lowering handler for `"mill_and_return"`.
///
/// Lowers only the exact pre-targeted 2-step sequence
/// (`mill` controller N + `return_to_hand` `$target.0`).
/// Fails closed on milled-batch selection/filter shapes (no milled-batch binding in `Operation::*`).
pub(crate) fn lower_mill_and_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("filter")
        || map.contains_key("predicate")
        || map.contains_key("select")
        || map.contains_key("return_from_milled")
    {
        return Err(err(
            "`mill_and_return` selecting from milled cards requires missing milled-batch binding in Operation::*",
        ));
    }
    if ctx.schema_version < 3 {
        return Err(err("`mill_and_return` requires schema version 3+"));
    }
    require_exact_keys(map, &["op", "player", "count", "card"], "mill_and_return")?;
    if require_str(map, "player", "mill_and_return")? != "$controller" {
        return Err(err(
            "`mill_and_return` requires `player` to be `$controller`",
        ));
    }
    if require_str(map, "card", "mill_and_return")? != "$target.0" {
        return Err(err(
            "`mill_and_return` requires pre-targeted `card: \"$target.0\"` (milled-card choice is unrepresented)",
        ));
    }
    if targets.len() != 1 || !matches!(targets[0], TargetRequirement::OwnGraveyard { .. }) {
        return Err(err(
            "`mill_and_return` requires a single own-graveyard target",
        ));
    }
    let count_u32 = require_positive_u32(map, "count", "mill_and_return")?;
    let count = u16::try_from(count_u32)
        .map_err(|_| err("`mill_and_return` field `count` exceeds u16 range"))?;

    Ok(Operation::Sequence {
        body: vec![
            Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count,
                    player: MillPlayer::Controller,
                },
            },
            Operation::ReturnToHand { target: 0 },
        ],
    })
}

/// Fail-closed handler for `"shuffle_graveyard_into_library"`.
///
/// `PublicZoneSelection::Filtered` only validates destinations `Hand`, `Exile`,
/// and `Command` (rejecting `Zone::Library`), and `LibraryInstruction` has no
/// graveyard-to-library shuffle variant. Always fails closed with exact gap message.
pub(crate) fn lower_shuffle_graveyard_into_library(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let scope = map
        .get("scope")
        .or_else(|| map.get("players"))
        .or_else(|| map.get("player"))
        .and_then(Value::as_str)
        .unwrap_or("<unspecified>");
    Err(err(format!(
        "`shuffle_graveyard_into_library` (scope `{scope}`) requires missing variant: PublicZoneSelection::Filtered rejects destination Zone::Library (only hand/exile/command are valid) and LibraryInstruction has no graveyard-to-library shuffle variant"
    )))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use crate::lowering::instructions::zone_moves::exile_reanimate_gy::{
        lower_exile_from_graveyard, lower_exile_graveyard,
    };
    use _np_rules_native::game::artifacts::CardType;
    use _np_rules_native::game::artifacts::instruction::PublicZoneSelection;
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use _np_rules_native::game::state::Zone;
    use serde_json::json;

    fn make_ctx(event: &str, zone: &str, caps: Vec<&str>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: vec![],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{1}{B}".to_string()),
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

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test JSON must be an object")
    }

    fn own_gy_creature() -> TargetRequirement {
        TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }
    }

    fn any_gy_creature() -> TargetRequirement {
        TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }
    }

    #[test]
    fn return_from_graveyard_and_exile_helpers_lower_closed_shapes() {
        let (rec, prog) = make_ctx("resolve", "stack", vec![CAP_REANIMATE_FIXED_TARGET]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // return_from_graveyard -> hand / library / battlefield
        let r_hand = json!({ "op": "return_from_graveyard", "card": "$target.0" });
        assert_eq!(
            lower_return_from_graveyard(&ctx, as_map(&r_hand), &[own_gy_creature()], &mut derivs)
                .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );
        let r_lib = json!({
            "op": "return_from_graveyard",
            "card": "$target.0",
            "destination": "library",
            "position": "top",
        });
        assert_eq!(
            lower_return_from_graveyard(&ctx, as_map(&r_lib), &[own_gy_creature()], &mut derivs)
                .unwrap(),
            Operation::MoveToOwnerLibrary {
                target: 0,
                position: LibraryPosition::Top,
            }
        );
        let r_bf = json!({
            "op": "return_from_graveyard",
            "card": "$target.0",
            "destination": "battlefield",
            "tapped": false,
        });
        assert_eq!(
            lower_return_from_graveyard(&ctx, as_map(&r_bf), &[own_gy_creature()], &mut derivs)
                .unwrap(),
            Operation::Reanimate {
                target: 0,
                entry_counter: None,
            }
        );

        // exile_graveyard
        let ex_opp = json!({ "op": "exile_graveyard", "scope": "opponents" });
        assert_eq!(
            lower_exile_graveyard(&ctx, as_map(&ex_opp), &[], &mut derivs).unwrap(),
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::OpponentsGraveyardsToExile,
            }
        );
        let ex_target = json!({ "op": "exile_graveyard", "player": "$target.0" });
        let op = lower_exile_graveyard(
            &ctx,
            as_map(&ex_target),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap();
        assert!(op.validate().is_ok());

        // exile_from_graveyard
        let ex_one = json!({ "op": "exile_from_graveyard", "card": "$target.0" });
        assert_eq!(
            lower_exile_from_graveyard(&ctx, as_map(&ex_one), &[any_gy_creature()], &mut derivs)
                .unwrap(),
            Operation::Exile { target: 0 }
        );
        let ex_many = json!({ "op": "exile_from_graveyard", "cards": "$targets" });
        assert_eq!(
            lower_exile_from_graveyard(
                &ctx,
                as_map(&ex_many),
                &[own_gy_creature(), any_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::ExileTargets {
                targets: vec![0, 1],
            }
        );
    }

    #[test]
    fn mill_and_return_and_shuffle_gy_enforce_exact_contracts() {
        let (rec, prog) = make_ctx("resolve", "stack", vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let pretargeted = json!({
            "op": "mill_and_return",
            "player": "$controller",
            "count": 3,
            "card": "$target.0",
        });
        assert_eq!(
            lower_mill_and_return(
                &ctx,
                as_map(&pretargeted),
                &[own_gy_creature()],
                &mut derivs
            )
            .unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::Library {
                        instruction: LibraryInstruction::Mill {
                            count: 3,
                            player: MillPlayer::Controller,
                        },
                    },
                    Operation::ReturnToHand { target: 0 },
                ],
            }
        );

        let milled_choice = json!({
            "op": "mill_and_return",
            "player": "$controller",
            "count": 4,
            "filter": { "types_any": ["creature"] },
        });
        assert!(
            lower_mill_and_return(&ctx, as_map(&milled_choice), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("milled-batch binding")
        );

        let shuffle = json!({ "op": "shuffle_graveyard_into_library", "player": "$controller" });
        assert!(
            lower_shuffle_graveyard_into_library(&ctx, as_map(&shuffle), &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("Zone::Library")
        );
    }
}
