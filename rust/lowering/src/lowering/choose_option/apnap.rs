//! Strict APNAP card-choice lowering (`choose_cards_apnap` V6 extensions).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, RecipientRef};
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::artifacts::{
    ApnapAction, ApnapSelection, ApnapZone, HandSelection, TokenDefinition,
};
use _np_rules_native::game::state::Zone;

use crate::lowering::choose_option::modes::missing_variant;
use crate::lowering::context::{LoweringContext, LoweringResult, err, str_field};
use crate::lowering::predicates::lower_object_predicate_ext;

pub(crate) fn as_positive_u16(value: &Value) -> Option<u16> {
    let raw = value.as_u64()?;
    let n = u16::try_from(raw).ok()?;
    (n > 0).then_some(n)
}

pub(crate) fn is_source_ref(value: &str) -> bool {
    matches!(value, "$source" | "$source.zone_object")
}

const APNAP_ALLOWED_KEYS: &[&str] = &[
    "op",
    "actor",
    "players",
    "zone",
    "predicate",
    "count",
    "then",
    "hidden",
    "prompt",
    "target",
    "exclude_ref",
];

/// Lower V6 `choose_cards_apnap` extensions expressible on existing
/// `Operation::ChooseCardsApnap` and `Operation::SelectFromHand`:
/// - `exclude_ref: "$source.zone_object" | "$source"` maps strictly onto
///   `ObjectPredicate::exclude_source = true` (closes `Demonic Taskmaster`).
/// - Target-independent V6 controller hand discard (`count` in `1..=2`,
///   `hidden: true`, plain `Zone::Hand` predicate) lowers to
///   `Operation::SelectFromHand { instruction: HandSelection::Discard { count } }`
///   even when `targets` is non-empty (closes `Statute of Denial` shape).
/// - All unsupported player selectors (`$context.defending_player`, `$targets`),
///   actions (`library_top`), clash markers (`entry_clash`), and dynamic counts
///   (`alternative_discard_count`, `public_query_effect_amount`) fail closed.
pub(crate) fn lower_choose_cards_apnap_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("w7 choose_cards_apnap requires schema version 6+"));
    }
    if str_field(map, "op") != Some("choose_cards_apnap") {
        return Err(err("expected opcode `choose_cards_apnap`"));
    }

    if map.contains_key("entry_clash") {
        return missing_variant("choose_cards_apnap entry_clash", "Operation::Clash");
    }

    for key in map.keys() {
        if !APNAP_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "choose_cards_apnap has unsupported field `{key}`"
            )));
        }
    }

    if let Some(actor) = map.get("actor") {
        if actor.as_str() != Some("$controller") {
            return Err(err("choose_cards_apnap requires `$controller` actor"));
        }
    }
    if let Some(prompt) = map.get("prompt") {
        if prompt.as_str().is_none_or(|s| s.trim().is_empty()) {
            return Err(err(
                "choose_cards_apnap `prompt` must be a non-empty string",
            ));
        }
    }

    let zone = match str_field(map, "zone") {
        Some("hand") => ApnapZone::Hand,
        Some("battlefield") => ApnapZone::Battlefield,
        Some("graveyard") => ApnapZone::Graveyard,
        Some("exile") => ApnapZone::Exile,
        other => {
            return Err(err(format!(
                "choose_cards_apnap has unsupported zone {other:?}"
            )));
        }
    };

    let action = match str_field(map, "then") {
        Some("discard") => ApnapAction::Discard,
        Some("sacrifice") => ApnapAction::Sacrifice,
        Some("exile") => ApnapAction::Exile,
        Some("return_to_hand" | "return_owner_hand") => ApnapAction::ReturnToHand,
        Some("library_top") => {
            return missing_variant(
                "choose_cards_apnap `then: \"library_top\"`",
                "ApnapAction::PutOnLibraryTop",
            );
        }
        other => {
            return Err(err(format!(
                "choose_cards_apnap has unsupported action {other:?}"
            )));
        }
    };

    let players_val = map
        .get("players")
        .ok_or_else(|| err("choose_cards_apnap missing required field `players`"))?;
    let players = match players_val {
        Value::String(s) if s == "all" => RecipientRef::AllPlayers,
        Value::String(s) if s == "opponents" || s == "other_players" => RecipientRef::Opponents,
        Value::String(s) if s == "$controller" => RecipientRef::Controller,
        Value::String(s) if s == "$targets" => {
            return missing_variant(
                "choose_cards_apnap `players: \"$targets\"`",
                "RecipientRef::MultiTargetPlayers",
            );
        }
        Value::Array(arr) if arr.len() == 1 => match arr[0].as_str() {
            Some("all") => RecipientRef::AllPlayers,
            Some("opponents" | "other_players") => RecipientRef::Opponents,
            Some("$controller") => RecipientRef::Controller,
            Some("$context.previous_controller") => {
                if ctx.current_ability.map(|a| a.event.as_str()) != Some("creature.dies") {
                    return Err(err(
                        "choose_cards_apnap `$context.previous_controller` requires a `creature.dies` trigger event",
                    ));
                }
                RecipientRef::ContextPlayer
            }
            Some("$context.controller") => {
                let event = ctx.current_ability.map(|a| a.event.as_str()).unwrap_or("");
                if event != "spell.cast" {
                    return missing_variant(
                        &format!("choose_cards_apnap `$context.controller` on `{event}`"),
                        "TriggerContext event player binding in context_player",
                    );
                }
                RecipientRef::ContextPlayer
            }
            Some("$target.0") => {
                if targets.len() != 1 {
                    return Err(err(
                        "targeted choose_cards_apnap requires exactly one target",
                    ));
                }
                if let Some(t) = map.get("target") {
                    if t.as_str() != Some("$target.0") {
                        return Err(err("choose_cards_apnap `target` must match `$target.0`"));
                    }
                }
                RecipientRef::AnnouncedTarget { slot: 0 }
            }
            Some("$context.defending_player") => {
                return missing_variant(
                    "choose_cards_apnap `players: [\"$context.defending_player\"]`",
                    "RecipientRef::DefendingPlayer",
                );
            }
            _ => return Err(err("choose_cards_apnap has unsupported player entry")),
        },
        _ => return Err(err("choose_cards_apnap has unsupported `players` selector")),
    };

    let count_val = map
        .get("count")
        .ok_or_else(|| err("choose_cards_apnap missing required field `count`"))?;
    let count = match as_positive_u16(count_val) {
        Some(n) => n,
        None => {
            if let Some(kind) = count_val
                .as_object()
                .and_then(|obj| obj.get("kind"))
                .and_then(Value::as_str)
            {
                return missing_variant(
                    &format!("choose_cards_apnap count kind `{kind}`"),
                    "ApnapSelection.count: AmountExpr",
                );
            }
            return Err(err("choose_cards_apnap `count` must be a positive u16"));
        }
    };

    let hidden = match map.get("hidden") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("choose_cards_apnap `hidden` must be a boolean"))?,
    };

    let exclude_source = match map.get("exclude_ref") {
        None | Some(Value::Null) => None,
        Some(Value::String(s)) if is_source_ref(s) => Some(true),
        Some(Value::String(other)) => {
            return Err(err(format!(
                "choose_cards_apnap `exclude_ref` `{other}` is unsupported (only `$source` / `$source.zone_object`)"
            )));
        }
        Some(_) => {
            return Err(err(
                "choose_cards_apnap `exclude_ref` must be a string or null",
            ));
        }
    };

    let raw_pred = map
        .get("predicate")
        .ok_or_else(|| err("choose_cards_apnap missing required field `predicate`"))?;
    if let Some(pred_excl) = raw_pred
        .as_object()
        .and_then(|obj| obj.get("exclude_ref"))
        .filter(|v| !v.is_null())
    {
        if exclude_source == Some(true) && pred_excl.as_str().is_some_and(is_source_ref) {
            // Consistent duplicate source exclusion.
        } else {
            return Err(err(
                "choose_cards_apnap predicate has conflicting or unsupported `exclude_ref`",
            ));
        }
    }

    let predicate = lower_object_predicate_ext(
        raw_pred,
        Some(&[zone.as_zone()]),
        None,
        exclude_source,
        ctx.schema_version,
        true,
        true,
        true,
    )?;

    // Target-independent V6 controller hand discard may follow a targeted
    // instruction in the same ability (e.g. Statute of Denial).
    let hand_only = ObjectPredicate {
        zones: vec![Zone::Hand],
        ..ObjectPredicate::default()
    };
    if !targets.is_empty()
        && players == RecipientRef::Controller
        && zone == ApnapZone::Hand
        && action == ApnapAction::Discard
        && hidden
        && exclude_source.is_none()
        && !map.contains_key("target")
        && predicate == hand_only
        && matches!(count, 1 | 2)
    {
        return Ok(Operation::SelectFromHand {
            instruction: HandSelection::Discard { count },
        });
    }

    // Target-independent battlefield sacrifice may share an ability with a
    // separate targeted instruction (e.g. Lord of Tresserhorn, Witch of the Moors).
    let target_independent_battlefield_sac = !map.contains_key("target")
        && matches!(
            players,
            RecipientRef::Controller | RecipientRef::Opponents | RecipientRef::AllPlayers
        )
        && zone == ApnapZone::Battlefield
        && action == ApnapAction::Sacrifice
        && !hidden;
    if players != (RecipientRef::AnnouncedTarget { slot: 0 })
        && !targets.is_empty()
        && !target_independent_battlefield_sac
    {
        return Err(err("untargeted choose_cards_apnap does not accept targets"));
    }

    let selection = ApnapSelection {
        players,
        zone,
        predicate,
        count,
        count_expr: None,
        alternative_discard: None,
        minimum: None,
        hidden,
        action,
    };
    selection
        .validate()
        .map_err(|_| err("choose_cards_apnap failed ApnapSelection::validate"))?;
    Ok(Operation::ChooseCardsApnap { selection })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::CardType;
    use serde_json::json;


    fn make_ctx_data(event: &str, zone: &str, caps: Vec<&str>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("w7:{event}:front:n1"),
            ability_id: format!("w7:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "w7-card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Instant"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "w7-card-1".to_string(),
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
        value.as_object().expect("fixture must be JSON object")
    }

    #[test]
    fn lowers_choose_cards_apnap_exclude_source_ref() {
        let (record, program) = make_ctx_data("upkeep", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();
        let inst = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$controller"],
            "zone": "battlefield",
            "count": 1,
            "exclude_ref": "$source.zone_object",
            "then": "sacrifice",
            "prompt": "Choose a creature other than this creature to sacrifice.",
            "predicate": {
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "exclude_ref": null
            }
        });
        let op = lower_choose_cards_apnap_w7(&ctx, as_map(&inst), &[], &mut derivatives).unwrap();
        assert_eq!(
            op,
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::Controller,
                    zone: ApnapZone::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        exclude_source: true,
                        ..ObjectPredicate::default()
                    },
                    count: 1,
                    count_expr: None,
                    alternative_discard: None,
                    minimum: None,
                    hidden: false,
                    action: ApnapAction::Sacrifice,
                }
            }
        );
    }

    #[test]
    fn rejects_invalid_choose_cards_apnap_variants() {
        let (record, program) = make_ctx_data("attack", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();

        // Unsupported non-source exclude_ref.
        let bad_excl = json!({
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "zone": "battlefield",
            "count": 1,
            "exclude_ref": "$target.0",
            "then": "sacrifice",
            "predicate": { "zones": ["battlefield"], "types_all": ["creature"] }
        });
        assert!(
            lower_choose_cards_apnap_w7(&ctx, as_map(&bad_excl), &[], &mut derivatives).is_err()
        );

        // Defending player selector fails closed.
        let defending = json!({
            "op": "choose_cards_apnap",
            "players": ["$context.defending_player"],
            "zone": "battlefield",
            "count": 1,
            "then": "sacrifice",
            "predicate": { "zones": ["battlefield"], "types_all": ["artifact"] }
        });
        let err_msg = lower_choose_cards_apnap_w7(&ctx, as_map(&defending), &[], &mut derivatives)
            .unwrap_err()
            .message;
        assert!(err_msg.contains("DefendingPlayer"));

        // library_top fails closed.
        let lib_top = json!({
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "zone": "hand",
            "count": 1,
            "then": "library_top",
            "predicate": { "zones": ["hand"] }
        });
        assert!(
            lower_choose_cards_apnap_w7(&ctx, as_map(&lib_top), &[], &mut derivatives).is_err()
        );

        // entry_clash fails closed.
        let clash = json!({
            "op": "choose_cards_apnap",
            "entry_clash": 1,
            "if_win": "source_counter",
            "player": "$controller"
        });
        assert!(lower_choose_cards_apnap_w7(&ctx, as_map(&clash), &[], &mut derivatives).is_err());

        // Dynamic count fails closed.
        let dyn_count = json!({
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "zone": "hand",
            "count": { "kind": "alternative_discard_count", "fallback_count": 2 },
            "hidden": true,
            "then": "discard",
            "predicate": { "zones": ["hand"] }
        });
        assert!(
            lower_choose_cards_apnap_w7(&ctx, as_map(&dyn_count), &[], &mut derivatives).is_err()
        );
    }

    #[test]
    fn lowers_statute_style_target_independent_hand_discard_and_rejects_adjacent() {
        let (record, program) = make_ctx_data("resolve", "stack", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let targets = [TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        }];
        let mut derivatives = Vec::new();

        let accept = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$controller"],
            "zone": "hand",
            "count": 1,
            "hidden": true,
            "then": "discard",
            "prompt": "Choose a card to discard.",
            "predicate": { "zones": ["hand"] }
        });
        assert_eq!(
            lower_choose_cards_apnap_w7(&ctx, as_map(&accept), &targets, &mut derivatives).unwrap(),
            Operation::SelectFromHand {
                instruction: HandSelection::Discard { count: 1 }
            }
        );

        let reject_count = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$controller"],
            "zone": "hand",
            "count": 3,
            "hidden": true,
            "then": "discard",
            "prompt": "Choose 3 cards to discard.",
            "predicate": { "zones": ["hand"] }
        });
        assert!(
            lower_choose_cards_apnap_w7(&ctx, as_map(&reject_count), &targets, &mut derivatives)
                .is_err()
        );
    }

    #[test]
    fn lowers_other_players_context_players_and_target_independent_battlefield_sacrifice() {
        let mut derivatives = Vec::new();

        // other_players -> Opponents (Grave Pact / Shattergang Brothers shape in FFA Commander).
        let (record, program) = make_ctx_data("creature.dies", "battlefield", vec![]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let grave_pact = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": "other_players",
            "zone": "battlefield",
            "count": 1,
            "then": "sacrifice",
            "prompt": "Choose the required permanent(s) to sacrifice.",
            "predicate": { "zones": ["battlefield"], "types_all": ["creature"] }
        });
        assert_eq!(
            lower_choose_cards_apnap_w7(&ctx, as_map(&grave_pact), &[], &mut derivatives).unwrap(),
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::Opponents,
                    zone: ApnapZone::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    count: 1,
                    count_expr: None,
                    alternative_discard: None,
                    minimum: None,
                    hidden: false,
                    action: ApnapAction::Sacrifice,
                }
            }
        );

        // $context.previous_controller on creature.dies -> ContextPlayer (Burning Sands shape).
        let prev_ctrl = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$context.previous_controller"],
            "zone": "battlefield",
            "count": 1,
            "then": "sacrifice",
            "prompt": "Choose the required permanent(s) to sacrifice.",
            "predicate": { "zones": ["battlefield"], "types_all": ["land"] }
        });
        assert_eq!(
            lower_choose_cards_apnap_w7(&ctx, as_map(&prev_ctrl), &[], &mut derivatives).unwrap(),
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::ContextPlayer,
                    zone: ApnapZone::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Land],
                        ..ObjectPredicate::default()
                    },
                    count: 1,
                    count_expr: None,
                    alternative_discard: None,
                    minimum: None,
                    hidden: false,
                    action: ApnapAction::Sacrifice,
                }
            }
        );

        // $context.previous_controller rejected on non-dies event.
        let (enter_rec, enter_prog) = make_ctx_data("creature.enter", "battlefield", vec![]);
        let enter_ctx = LoweringContext::new(&enter_rec, &enter_prog, 6)
            .for_ability(&enter_prog.abilities[0])
            .unwrap();
        assert!(
            lower_choose_cards_apnap_w7(&enter_ctx, as_map(&prev_ctrl), &[], &mut derivatives)
                .is_err()
        );

        // $context.controller on spell.cast -> ContextPlayer (Oppression shape).
        let (cast_rec, cast_prog) = make_ctx_data("spell.cast", "battlefield", vec![]);
        let cast_ctx = LoweringContext::new(&cast_rec, &cast_prog, 6)
            .for_ability(&cast_prog.abilities[0])
            .unwrap();
        let oppression = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$context.controller"],
            "zone": "hand",
            "count": 1,
            "hidden": true,
            "then": "discard",
            "prompt": "Choose the required card(s) to discard.",
            "predicate": { "zones": ["hand"] }
        });
        assert_eq!(
            lower_choose_cards_apnap_w7(&cast_ctx, as_map(&oppression), &[], &mut derivatives)
                .unwrap(),
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::ContextPlayer,
                    zone: ApnapZone::Hand,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Hand],
                        ..ObjectPredicate::default()
                    },
                    count: 1,
                    count_expr: None,
                    alternative_discard: None,
                    minimum: None,
                    hidden: true,
                    action: ApnapAction::Discard,
                }
            }
        );

        // $context.controller fails closed on creature.enter (Tainted Aether shape).
        let tainted = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$context.controller"],
            "zone": "battlefield",
            "count": 1,
            "then": "sacrifice",
            "prompt": "Choose the required permanent(s) to sacrifice.",
            "predicate": { "zones": ["battlefield"], "types_any": ["creature", "land"] }
        });
        assert!(
            lower_choose_cards_apnap_w7(&enter_ctx, as_map(&tainted), &[], &mut derivatives)
                .is_err()
        );

        // Target-independent battlefield sacrifice with sibling target (Lord of Tresserhorn).
        let targets = [TargetRequirement::OpponentPlayer];
        let lord = json!({
            "op": "choose_cards_apnap",
            "actor": "$controller",
            "players": ["$controller"],
            "zone": "battlefield",
            "count": 2,
            "then": "sacrifice",
            "prompt": "Choose the required permanent(s) to sacrifice.",
            "predicate": { "zones": ["battlefield"], "types_all": ["creature"] }
        });
        assert_eq!(
            lower_choose_cards_apnap_w7(&enter_ctx, as_map(&lord), &targets, &mut derivatives)
                .unwrap(),
            Operation::ChooseCardsApnap {
                selection: ApnapSelection {
                    players: RecipientRef::Controller,
                    zone: ApnapZone::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    count: 2,
                    count_expr: None,
                    alternative_discard: None,
                    minimum: None,
                    hidden: false,
                    action: ApnapAction::Sacrifice,
                }
            }
        );
    }
}
