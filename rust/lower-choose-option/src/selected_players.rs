//! Nonmodal announced player sets for whole-hand and bounded discard results.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use np_lowering_input::context::{LoweringContext, LoweringResult, err};
use np_card_program::artifacts::action_targets::TargetCount;
use np_card_program::artifacts::quantity::{
    AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
};
use np_card_program::artifacts::{
    ApnapAction, ApnapSelection, ApnapZone, ObjectPredicate, Operation, RecipientRef, TargetGroup,
    TargetRequirement,
};
use np_game_types::object::Zone;
use serde_json::{Map, Value, json};

pub fn uses_announced_players(ability: &np_lowering_input::input::AbilityIR) -> bool {
    ability.has_capability("resolution.target_set.selected_player_results")
        && ability.has_capability("target.cardinality.any_number")
        && match ability.effects.as_slice() {
            [node] => node["op"] == "choose_cards_apnap" && node["players"] == "$targets",
            [discard, draw, _] => discard["op"] == "discard_whole_hands"
                && discard["players"] == "$targets" && draw["op"] == "draw_each_player"
                && draw["players"] == "$targets",
            _ => false,
        }
}

fn players(
    ctx: &LoweringContext<'_>,
    targets: &[TargetRequirement],
    opponents_only: bool,
) -> LoweringResult<RecipientRef> {
    let fail = || err("selected players require one exact any-number player declaration");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    let relation = if opponents_only { "opponent" } else { "any" };
    let expected = json!({
        "categories":["player"],"count_parameter":{"parameter":"any_number","schema_version":2,
            "selection":"up_to"},"player_relation":relation,"zones":["player"]
    });
    if ctx.schema_version < 6
        || ctx.current_mode.is_some()
        || ctx.has_instruction_children()
        || !targets.is_empty()
        || ability.event != "resolve"
        || ability.active_zone != "stack"
        || !ability.modes.is_empty()
        || ability.target_schema.as_ref() != Some(&expected)
        || ![
            "resolution.target_set.selected_player_results",
            "target.cardinality.any_number",
            "target.revalidate_resolution",
        ]
        .iter()
        .all(|cap| ability.has_capability(cap))
    {
        return Err(fail());
    }
    let groups = np_lower_targets::targets::lower_target_groups(ctx, &expected)?;
    let [group] = groups.as_slice() else {
        return Err(fail());
    };
    let requirement = if opponents_only {
        TargetRequirement::OpponentPlayer
    } else {
        TargetRequirement::Player
    };
    if group != &TargetGroup::new(group.id, requirement, TargetCount::AnyNumber { minimum: 0 }) {
        return Err(fail());
    }
    Ok(RecipientRef::AnnouncedPlayerSet { group: group.id.0 })
}

pub fn lower_whole_hand_then_fixed_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let recipient = players(ctx, targets, true)?;
    let ability = ctx.current_ability.unwrap();
    let discard = json!({"actor":"$controller","op":"discard_whole_hands","players":"$targets"});
    let fixed_draw = json!({"op":"draw_each_player","count":7,"players":"$targets"});
    let draw = json!({"op":"draw","count":1,"player":"$controller","private":true});
    if !ability.has_capability("zone.discard.whole_hand")
        || !ability.has_capability("zone.draw.library_to_hand")
        || ability.effects.as_slice() != [discard.clone(), fixed_draw.clone(), draw]
    {
        return Err(err(
            "selected opponent wheel needs its exact independent discard and draw clauses",
        ));
    }
    match ctx.current_instruction_index {
        Some(0) if discard.as_object() == Some(map) => Ok(Operation::DiscardHands {
            players: recipient,
            random_count: None,
        }),
        Some(1) if fixed_draw.as_object() == Some(map) => Ok(Operation::DrawFor {
            amount: 7,
            recipient,
        }),
        _ => Err(err(
            "selected opponent result is outside its authored instruction slot",
        )),
    }
}

pub fn lower_max_permanent_mana_discard(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let fail = || {
        err(
            "selected player discard needs the exact caster maximum and one private hand choice per target",
        )
    };
    let recipient = players(ctx, targets, false)?;
    let ability = ctx.current_ability.ok_or_else(fail)?;
    if ![
        "choice.affected_player.fixed_discard",
        "quantity_expression.public_query_effect_amount",
        "zone.change.destination_replacement",
    ]
    .iter()
    .all(|cap| ability.has_capability(cap))
        || !matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
        || map.len() != 9
        || map.get("op").and_then(Value::as_str) != Some("choose_cards_apnap")
        || map.get("actor").and_then(Value::as_str) != Some("$controller")
        || map.get("players").and_then(Value::as_str) != Some("$targets")
        || map.get("hidden").and_then(Value::as_bool) != Some(true)
        || map.get("zone").and_then(Value::as_str) != Some("hand")
        || map.get("then").and_then(Value::as_str) != Some("discard")
        || map
            .get("prompt")
            .and_then(Value::as_str)
            .is_none_or(|prompt| prompt.trim().is_empty())
    {
        return Err(fail());
    }
    let hand = ObjectPredicate {
        zones: vec![Zone::Hand],
        ..Default::default()
    };
    let predicate = np_lower_queries::predicates::lower_object_predicate_ext(
        map.get("predicate").ok_or_else(fail)?,
        Some(&[Zone::Hand]),
        None,
        None,
        ctx.schema_version,
        true,
        true,
        true,
    )?;
    let amount = np_lower_queries::quantities::lower_amount(
        map.get("count").ok_or_else(fail)?,
        ctx.schema_version,
    )?;
    let expected = AmountExpr::PublicQuery {
        quantity: QueryQuantity {
            domain: QueryDomain::Battlefield,
            reduction: QueryReduction::MaximumManaValue,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller:
                    np_card_program::artifacts::ControllerRelation::ContextController,
                ..Default::default()
            },
        },
        read: ObjectRead::Current,
    };
    if amount != expected || predicate != hand {
        return Err(fail());
    }
    let selection = ApnapSelection {
        players: recipient,
        zone: ApnapZone::Hand,
        predicate,
        count: 1,
        count_expr: Some(amount),
        minimum: None,
        alternative_discard: None,
        hidden: true,
        action: ApnapAction::Discard,
    };
    selection
        .validate()
        .map_err(|error| err(error.to_string()))?;
    Ok(Operation::ChooseCardsApnap { selection })
}

#[cfg(test)]
#[test]
fn selected_hand_results_preserve_any_number_and_opponent_roles() {
    use np_lowering_input::input::{AbilityIR, CardRecord, CardProgram};
    let record = CardRecord::default();
    let program = CardProgram::default();
    for (opponents, schema, effects, capabilities) in [
        (false, serde_json::from_str::<Value>(r#"
            {"categories":["player"],"count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"},
            "player_relation":"any","zones":["player"]}
            "#).unwrap(),
         serde_json::from_str::<Value>(r#"
             [{"actor":"$controller","count":{"coefficient":1,"kind":"public_query_effect_amount","quantity":{"counter_name":
             null,"exclude_attached_object":false,"exclude_source":false,"mana_colors":[],"multiplier":1,"offset":0,"query":
             {"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":
             false,"keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":
             null,"token":null,"types_all":[],"types_any":[],"zones":["battlefield"]},"reduction":"maximum_mana_value",
             "schema_version":2,"scope":"controller_zone"},"schema_version":1},"hidden":true,"op":"choose_cards_apnap",
             "players":"$targets","predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":
             [],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":
             [],"tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["hand"]},"prompt":"Choose the required card(s) to discard.",
             "then":"discard","zone":"hand"}]
             "#).unwrap().as_array().unwrap().clone(), ["choice.affected_player.fixed_discard", "quantity_expression.public_query_effect_amount", "resolution.target_set.selected_player_results", "target.cardinality.any_number", "target.revalidate_resolution", "zone.change.destination_replacement"].into_iter().map(String::from).collect()),
        (true, serde_json::from_str::<Value>(r#"
            {"categories":["player"],"count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"},
            "player_relation":"opponent","zones":["player"]}
            "#).unwrap(),
         serde_json::from_str::<Value>(r#"
             [{"actor":"$controller","op":"discard_whole_hands","players":"$targets"},{"count":7,"op":"draw_each_player",
             "players":"$targets"},{"count":1,"op":"draw","player":"$controller","private":true}]
             "#).unwrap().as_array().unwrap().clone(), ["resolution.target_set.selected_player_results", "target.cardinality.any_number", "target.revalidate_resolution", "zone.discard.whole_hand", "zone.draw.library_to_hand"].into_iter().map(String::from).collect()),
    ] {
        let mut ability = AbilityIR {
            event: "resolve".into(), active_zone: "stack".into(), target_schema: Some(schema),
            capability_dependencies: capabilities, effects, ..Default::default()
        };
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            if opponents {
                lower_whole_hand_then_fixed_draw(&ctx, ability.effects[0].as_object().unwrap(), &[])
            } else {
                lower_max_permanent_mana_discard(&ctx, ability.effects[0].as_object().unwrap(), &[])
            }
        };
        assert!(uses_announced_players(&ability));
        assert!(matches!(lower(&ability).unwrap(),
            Operation::DiscardHands { players: RecipientRef::AnnouncedPlayerSet { group:0 }, .. }
                | Operation::ChooseCardsApnap { selection: ApnapSelection {
                    players: RecipientRef::AnnouncedPlayerSet { group:0 }, ..
                }}));
        ability.target_schema.as_mut().unwrap()["player_relation"] =
            json!(if opponents { "any" } else { "opponent" });
        assert!(lower(&ability).is_err());
    }
}
