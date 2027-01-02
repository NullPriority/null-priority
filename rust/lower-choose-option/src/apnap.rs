//! Strict APNAP card-choice lowering (`choose_cards_apnap` V6 extensions).

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{Operation, RecipientRef};
use np_card_program::artifacts::object_predicate::ObjectPredicate;
use np_card_program::artifacts::{
    ApnapAction, ApnapSelection, ApnapZone, CardType, HandSelection, TokenDefinition,
};
use np_game_types::object::Zone;

use crate::modes::missing_variant;
use np_lowering_input::context::{LoweringContext, LoweringResult, err, str_field};
use np_lower_queries::predicates::lower_object_predicate_ext;

pub fn lower_rounded_third_choice(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::quantity::{AmountExpr, RoundingMode};
    use serde_json::json;

    let invalid = || err("rounded-third choice requires the ordered all-player life, hand, creature and land rounds");
    let ab = ctx.current_ability.ok_or_else(invalid)?;
    let third = json!({"kind":"third_quantity","divisor":3,"rounding":"up","schema_version":1});
    let Some(slot @ (1..=3)) = ctx.current_instruction_index else { return Err(invalid()); };
    if ctx.schema_version < 6 || !np_lowering_input::context::is_spell_source(ctx)
        || !targets.is_empty() || ab.target_schema.is_some() || ctx.has_instruction_children()
        || ab.effects.len() != 4 || ab.effects[slot].as_object() != Some(map)
        || ab.effects[0] != json!({"op":"lose_life","scope":"all_active_players","amount":third})
        || !ctx.has_capability("resolution.effect_program.rounded_third_player_rounds")
        || !ctx.has_capability("choice.affected_player.fixed_discard")
        || !ctx.has_capability("choice.affected_player.fixed_sacrifice")
        || !ctx.has_capability("zone.change.destination_replacement")
    {
        return Err(invalid());
    }
    let mut selected = None;
    for (position, clause) in ab.effects.iter().enumerate().skip(1) {
        let node = clause.as_object().ok_or_else(invalid)?;
        let hand = position == 1;
        let zone = if hand { "hand" } else { "battlefield" };
        let action = if hand { "discard" } else { "sacrifice" };
        let mut expected_keys = vec!["op","actor","players","zone","predicate","count","then","prompt"];
        if hand || node.contains_key("hidden") {
            expected_keys.push("hidden");
        }
        if !np_lowering_input::context::exact_keys(node, &expected_keys)
            || str_field(node, "op") != Some("choose_cards_apnap") || str_field(node, "actor") != Some("$controller")
            || str_field(node, "players") != Some("all") || str_field(node, "zone") != Some(zone)
            || str_field(node, "then") != Some(action) || node["count"] != third
            || if hand {
                node.get("hidden").and_then(Value::as_bool) != Some(true)
            } else {
                node.get("hidden").is_some_and(|value| !value.is_boolean())
            }
            || str_field(node, "prompt").is_none_or(|prompt| prompt.trim().is_empty())
        {
            return Err(invalid());
        }
        let (zone, action, types) = match position {
            1 => (ApnapZone::Hand, ApnapAction::Discard, vec![]),
            2 => (ApnapZone::Battlefield, ApnapAction::Sacrifice, vec![CardType::Creature]),
            3 => (ApnapZone::Battlefield, ApnapAction::Sacrifice, vec![CardType::Land]),
            _ => return Err(invalid()),
        };
        let predicate = lower_object_predicate_ext(&node["predicate"], Some(&[zone.as_zone()]),
            None, None, ctx.schema_version, true, true, true)?;
        if predicate != (ObjectPredicate { zones: vec![zone.as_zone()], types_all: types, ..Default::default() }) {
            return Err(invalid());
        }
        if position == slot {
            let selection = ApnapSelection {
                players: RecipientRef::AllPlayers, zone, predicate, count: 1,
                count_expr: Some(AmountExpr::FractionOfSubject { divisor: 3, rounding: RoundingMode::Up }),
                minimum: None, alternative_discard: None, hidden: hand, action,
            };
            selection.validate().map_err(|_| invalid())?;
            // Historical captures marked every staged round hidden. Only the
            // hand is private; a battlefield sacrifice remains a public choice.
            selected = Some(selection);
        }
    }
    Ok(Operation::ChooseCardsApnap { selection: selected.ok_or_else(invalid)? })
}

pub fn lower_scoped_sacrifice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    use np_lowering_input::context::exact_keys;
    use serde_json::json;

    let keep = map.contains_key("keep_up_to_two_then_sacrifice");
    let life = map.contains_key("controller_sacrifice_toughness_life");
    let leaders = map.get("players").and_then(|players| players.get("kind")).and_then(Value::as_str) == Some("land_count_maximizers");
    let soot = map.contains_key("upkeep_source_counter_sacrifice");
    if !(keep || life || leaders || soot) {
        return Ok(None);
    }
    let invalid = || err("sacrifice choice requires the exact step or self-attack occurrence");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let mut keys = vec!["op", "actor", "players", "count", "predicate", "prompt", "then", "zone"];
    let (event, condition, players, card_type, minimum, count, action, caps) = if soot {
        keys.push("upkeep_source_counter_sacrifice");
        if map.get("upkeep_source_counter_sacrifice") != Some(&json!(1)) || map.get("players") != Some(&json!(["$context.player"]))
            || map.get("count") != Some(&json!({"binding_id":null,"characteristic":null,"coefficient":1,
                "counter_name":"soot","history_fact":null,"kind":"scalar_effect_amount",
                "origin":"source_characteristic","schema_version":2}))
        {
            return Err(invalid());
        }
        ("step.begin", json!({"all":[{"field":"step","op":"eq","value":"upkeep"}]}),
            RecipientRef::ContextPlayer, None, None, 1, ApnapAction::SacrificeForSourceCounters,
            ["choice.affected_player.upkeep_source_counters", "trigger.event.scheduled_player_result"])
    } else if keep {
        keys.push("keep_up_to_two_then_sacrifice");
        if map.get("keep_up_to_two_then_sacrifice") != Some(&json!(1)) || map.get("players") != Some(&json!(["$context.player"])) {
            return Err(invalid());
        }
        ("step.begin", json!({"all":[{"field":"step","op":"eq","value":"end_step"},
            {"field":"player","op":"ne","value":"$source.controller"}]}),
            RecipientRef::ContextPlayer, Some(CardType::Creature), Some(0), 2, ApnapAction::KeepUpToThenSacrifice,
            ["choice.affected_player.keep_up_to_two_then_sacrifice", "trigger.event.scheduled_player_result"])
    } else if life {
        keys.push("controller_sacrifice_toughness_life");
        if map.get("controller_sacrifice_toughness_life") != Some(&json!({"schema_version":1}))
            || map.get("players") != Some(&json!(["$controller"]))
        {
            return Err(invalid());
        }
        ("step.begin", json!({"all":[{"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"upkeep"}]}),
            RecipientRef::Controller, Some(CardType::Creature), None, 1,
            ApnapAction::SacrificeForLife { target_gains: false, opponent_only: false },
            ["life.change.effect", "quantity_expression.public_characteristic_aggregate"])
    } else {
        if map["players"] != json!({"kind":"land_count_maximizers","schema_version":1}) {
            return Err(invalid());
        }
        ("creature.attacks", json!({"field":"card","op":"eq","value":"$source.ref"}),
            RecipientRef::AllPlayers, Some(CardType::Land), None, 2, ApnapAction::SacrificeLandLeaders,
            ["trigger.effect.fixed_event", "trigger.event.normalized_self_attack"])
    };
    if ctx.schema_version < 6 || !targets.is_empty() || !ability.modes.is_empty()
        || ability.target_schema.is_some() || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some() || ctx.has_instruction_children()
        || ctx.current_mode.is_some() || ctx.current_instruction_index != Some(0)
        || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
        || ability.active_zone != "battlefield" || ability.event != event
        || ability.event_condition.as_ref() != Some(&condition)
        || !exact_keys(map, &keys) || str_field(map, "op") != Some("choose_cards_apnap")
        || str_field(map, "actor") != Some("$controller") || str_field(map, "then") != Some("sacrifice")
        || str_field(map, "zone") != Some("battlefield") || (!soot && as_positive_u16(&map["count"]) != Some(count))
        || str_field(map, "prompt").is_none_or(|prompt| prompt.trim().is_empty())
        || !["choice.affected_player.fixed_sacrifice", "trigger.effect.fixed_event",
            "trigger.placement.apnap", "zone.change.destination_replacement"]
            .into_iter().chain(caps).all(|cap| ctx.has_capability(cap))
    {
        return Err(invalid());
    }
    let predicate = lower_object_predicate_ext(&map["predicate"], Some(&[Zone::Battlefield]),
        None, None, ctx.schema_version, false, false, false)?;
    if predicate != (ObjectPredicate { zones: vec![Zone::Battlefield], types_all: card_type.into_iter().collect(),
        ..Default::default() })
    {
        return Err(invalid());
    }
    let selection = ApnapSelection {
        players, zone: ApnapZone::Battlefield, predicate, count,
        count_expr: soot.then(ApnapSelection::soot_counter_quantity),
        alternative_discard: None, minimum, hidden: false, action,
    };
    selection.validate().map_err(|_| invalid())?;
    Ok(Some(Operation::ChooseCardsApnap { selection }))
}

pub fn lower_scheduled_upkeep_life_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_lowering_input::context::exact_keys;
    use np_card_program::artifacts::instruction::OptionalPaymentCost;
    use serde_json::json;

    let invalid = || err("life payment requires the precise affected upkeep player and declined permanent return");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    if ctx.schema_version < 6 || !targets.is_empty() || !ability.modes.is_empty()
        || ability.target_schema.is_some() || ability.cost_schema.is_some() || ability.trigger_limit.is_some()
        || ctx.has_instruction_children() || ctx.current_mode.is_some() || ctx.current_instruction_index != Some(0)
        || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
        || ability.event != "step.begin" || ability.active_zone != "battlefield"
        || ability.event_condition != Some(json!({"all":[{"field":"step","op":"eq","value":"upkeep"}]}))
        || !["casting.additional_cost.fixed_life_payment", "choice.controller.fixed_return_owner_hand",
            "effect.choice.optional_fixed_mana_payment", "effect.choice.upkeep_player_fixed_life_return",
            "trigger.effect.fixed_event", "trigger.event.scheduled_player_result", "trigger.placement.apnap"]
            .into_iter().all(|cap| ctx.has_capability(cap))
        || !exact_keys(map, &["op","player","payment","effects","declined_effects","schema_version",
            "scheduled_upkeep_life_return"])
        || str_field(map, "op") != Some("offer_optional_mana_payment")
        || map["player"] != json!("$context.player") || map["effects"] != json!([])
        || map["schema_version"] != json!(2) || map["scheduled_upkeep_life_return"] != json!(1)
        || map["payment"] != json!({"amount":2,"kind":"life","predicate":null,"requirements":null,"schema_version":2})
    {
        return Err(invalid());
    }
    let [declined] = map["declined_effects"].as_array().map(Vec::as_slice).ok_or_else(invalid)? else {
        return Err(invalid());
    };
    let child = declined.as_object().ok_or_else(invalid)?;
    if !exact_keys(child, &["op","actor","players","count","predicate","prompt","then","zone"])
        || str_field(child, "op") != Some("choose_cards_apnap") || child["actor"] != json!("$controller")
        || child["players"] != json!(["$context.player"]) || child["count"] != json!(1)
        || child["zone"] != json!("battlefield") || child["then"] != json!("return_owner_hand")
        || str_field(child, "prompt").is_none_or(|prompt| prompt.trim().is_empty())
    {
        return Err(invalid());
    }
    let predicate = lower_object_predicate_ext(&child["predicate"], Some(&[Zone::Battlefield]),
        None, None, ctx.schema_version, false, false, false)?;
    if predicate != (ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() }) {
        return Err(invalid());
    }
    Ok(Operation::OfferOptionalPayment {
        payer: RecipientRef::ContextPlayer, cost: OptionalPaymentCost::PayLife { amount: 2 },
        mandatory: false, then_body: vec![], else_body: vec![Operation::ChooseCardsApnap {
            selection: ApnapSelection {
                players: RecipientRef::ContextPlayer, action: ApnapAction::ReturnToHand,
                zone: ApnapZone::Battlefield, predicate, count: 1, count_expr: None,
                minimum: None, alternative_discard: None, hidden: false,
            },
        }],
    })
}

pub fn as_positive_u16(value: &Value) -> Option<u16> {
    let raw = value.as_u64()?;
    let n = u16::try_from(raw).ok()?;
    (n > 0).then_some(n)
}

pub fn is_source_ref(value: &str) -> bool {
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
pub fn lower_choose_cards_apnap_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::ChooseOptionHooks,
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
            Some("$context.player") if (hooks.current_opponent_own_library_search)(ctx)
                && zone == ApnapZone::Battlefield && action == ApnapAction::Sacrifice
                && ctx.has_capability("resolution.event_player.fixed_sacrifice")
                && ctx.has_capability("choice.affected_player.fixed_sacrifice") =>
            {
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

    if players_val == &serde_json::json!(["$context.player"])
        && (hidden || !targets.is_empty() || count != 1 || map.contains_key("target")
            || predicate != (ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }))
    {
        return Err(err("own-library searcher must choose one creature they control"));
    }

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
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use np_card_program::artifacts::CardType;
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
    fn rounded_third_choice_stages_private_hand_then_public_permanent_rounds() {
        use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
        use np_card_program::artifacts::quantity::{AmountExpr, RoundingMode};
        let raw = json!([{"amount":{"divisor":3,"kind":"third_quantity","rounding":"up","schema_version":1},"op":"lose_life","scope":"all_active_players"},{"actor":"$controller","count":{"divisor":3,"kind":"third_quantity","rounding":"up","schema_version":1},"hidden":true,"op":"choose_cards_apnap","players":"all","predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["hand"]},"prompt":"Choose the required card(s) to discard.","then":"discard","zone":"hand"},{"actor":"$controller","count":{"divisor":3,"kind":"third_quantity","rounding":"up","schema_version":1},"hidden":true,"op":"choose_cards_apnap","players":"all","predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]},"prompt":"Choose the required permanent(s) to sacrifice.","then":"sacrifice","zone":"battlefield"},{"actor":"$controller","count":{"divisor":3,"kind":"third_quantity","rounding":"up","schema_version":1},"hidden":true,"op":"choose_cards_apnap","players":"all","predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":["land"],"types_any":[],"zones":["battlefield"]},"prompt":"Choose the required permanent(s) to sacrifice.","then":"sacrifice","zone":"battlefield"}]);
        let caps = json!(["choice.affected_player.fixed_discard","choice.affected_player.fixed_sacrifice","life.change.effect","life.loss.third_current_player","resolution.effect_program.bound_references","resolution.effect_program.closed_components","resolution.effect_program.rounded_third_player_rounds","zone.change.destination_replacement"]);
        let mut ab = AbilityIR { event: "resolve".into(), active_zone: "stack".into(),
            effects: raw.as_array().unwrap().clone(),
            capability_dependencies: caps.as_array().unwrap().iter()
                .map(|cap| cap.as_str().unwrap().into()).collect(), ..Default::default() };
        let record = CardRecord::default();
        let program = CardProgram::default();
        let check = |ability: &AbilityIR, slot| {
            let mut ctx = LoweringContext::new(&record,&program,6).for_instruction(slot);
            ctx.current_ability = Some(ability);
            lower_rounded_third_choice(&ctx, ability.effects[slot].as_object().unwrap(), &[])
        };
        for (slot, zone, hidden) in [(1, ApnapZone::Hand, true), (2, ApnapZone::Battlefield, false),
            (3, ApnapZone::Battlefield, false)] {
            let Operation::ChooseCardsApnap { selection } = check(&ab,slot).unwrap()
                else { panic!("missing staged player round"); };
            assert_eq!((selection.zone,selection.hidden,selection.players),(zone,hidden,RecipientRef::AllPlayers));
            assert_eq!(selection.count_expr,Some(AmountExpr::FractionOfSubject { divisor: 3, rounding: RoundingMode::Up }));
        }
        // Public sacrifice may omit the legacy visibility boolean; hand discard may not.
        let mut public = ab.clone();
        for index in [2, 3] {
            public.effects[index].as_object_mut().unwrap().remove("hidden");
            assert_eq!(check(&public, index).unwrap(), check(&ab, index).unwrap());
        }
        let mut malformed = ab.clone();
        malformed.effects[1].as_object_mut().unwrap().remove("hidden");
        assert!(check(&malformed, 1).is_err());
        malformed = ab.clone();
        malformed.effects[2]["hidden"] = json!("private");
        assert!(check(&malformed, 1).is_err());
        malformed = ab.clone();
        malformed.effects[1]["hidden"] = json!(false);
        assert!(check(&malformed, 1).is_err());
        ab.effects.swap(2,3);
        assert!(check(&ab,1).is_err());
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
        let op = lower_choose_cards_apnap_w7(&ctx, as_map(&inst), &[], &mut derivatives, &crate::noop_hooks()).unwrap();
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
            lower_choose_cards_apnap_w7(&ctx, as_map(&bad_excl), &[], &mut derivatives, &crate::noop_hooks()).is_err()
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
        let err_msg = lower_choose_cards_apnap_w7(&ctx, as_map(&defending), &[], &mut derivatives, &crate::noop_hooks())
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
            lower_choose_cards_apnap_w7(&ctx, as_map(&lib_top), &[], &mut derivatives, &crate::noop_hooks()).is_err()
        );

        // entry_clash fails closed.
        let clash = json!({
            "op": "choose_cards_apnap",
            "entry_clash": 1,
            "if_win": "source_counter",
            "player": "$controller"
        });
        assert!(lower_choose_cards_apnap_w7(&ctx, as_map(&clash), &[], &mut derivatives, &crate::noop_hooks()).is_err());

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
            lower_choose_cards_apnap_w7(&ctx, as_map(&dyn_count), &[], &mut derivatives, &crate::noop_hooks()).is_err()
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
            lower_choose_cards_apnap_w7(&ctx, as_map(&accept), &targets, &mut derivatives, &crate::noop_hooks()).unwrap(),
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
            lower_choose_cards_apnap_w7(&ctx, as_map(&reject_count), &targets, &mut derivatives, &crate::noop_hooks())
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
            lower_choose_cards_apnap_w7(&ctx, as_map(&grave_pact), &[], &mut derivatives, &crate::noop_hooks()).unwrap(),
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
            lower_choose_cards_apnap_w7(&ctx, as_map(&prev_ctrl), &[], &mut derivatives, &crate::noop_hooks()).unwrap(),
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
            lower_choose_cards_apnap_w7(&enter_ctx, as_map(&prev_ctrl), &[], &mut derivatives, &crate::noop_hooks())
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
            lower_choose_cards_apnap_w7(&cast_ctx, as_map(&oppression), &[], &mut derivatives, &crate::noop_hooks())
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
            lower_choose_cards_apnap_w7(&enter_ctx, as_map(&tainted), &[], &mut derivatives, &crate::noop_hooks())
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
            lower_choose_cards_apnap_w7(&enter_ctx, as_map(&lord), &targets, &mut derivatives, &crate::noop_hooks())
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
