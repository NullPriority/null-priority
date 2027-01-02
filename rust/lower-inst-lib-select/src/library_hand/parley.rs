//! Closed recipes that reveal every library's top card before drawing.

use np_card_program::artifacts::{
    CardType, LibraryInstruction, ObjectPredicate, Operation, ParleyReward, TargetRequirement,
    TokenDefinition,
    object_predicate::{CombatStateFilter, ControllerRelation},
};
use np_game_types::object::Zone;
use serde_json::{Map, Value, json};

use np_lowering_input::context::{LoweringContext, LoweringResult, err, str_field};
use np_lower_inst_helpers::helpers::{require_ability, require_exact_keys};
use np_lower_queries::predicates::lower_object_predicate_ext;
use np_lower_tokens::tokens::register_token;

pub fn lower(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    lower_fixed_token: fn(&LoweringContext<'_>, &Value) -> LoweringResult<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "followup"])?;
    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || ctx.has_instruction_children()
        || ctx.current_mode.is_some()
        || !matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
        || !ctx.has_capability("library.top.reveal_each_player_result")
        || !ctx.has_capability("zone.draw.library_to_hand")
    {
        return Err(err(
            "public top reveal needs one sealed untargeted reveal-and-draw clause",
        ));
    }
    let payload = map["followup"]
        .as_object()
        .ok_or_else(|| err("missing public reveal followup"))?;
    require_exact_keys(payload, &["schema_version", "instructions"])?;
    if payload["schema_version"].as_u64() != Some(1) {
        return Err(err("unrecognized public reveal followup version"));
    }
    let body = payload["instructions"]
        .as_array()
        .ok_or_else(|| err("missing reveal reward list"))?;
    let parts = body
        .iter()
        .map(|clause| {
            let fields = clause
                .as_object()
                .ok_or_else(|| err("malformed public reveal reward"))?;
            require_exact_keys(fields, &["kind", "effect"])?;
            let kind =
                str_field(fields, "kind").ok_or_else(|| err("missing reveal reward basis"))?;
            Ok((kind, &fields["effect"]))
        })
        .collect::<LoweringResult<Vec<_>>>()?;
    let event = (ability.event.as_str(), ability.active_zone.as_str());
    let reward = match parts.as_slice() {
        [("nonland", effect)]
            if effect["op"] == "create_token"
                && matches!(
                    event,
                    ("resolve", "stack") | ("creature.attacks", "battlefield")
                ) =>
        {
            let (token, tapped) = lower_token(ctx, effect, derivatives, lower_fixed_token)?;
            ParleyReward::NonlandTokens { token, tapped }
        }
        [("nonland", effect)]
            if event == ("permanent.enter.self", "battlefield")
                && ctx.has_capability("counter.producer.fixed_effect")
                && **effect
                    == json!({"op":"place_counters","amount":1,"card":"$source.zone_object",
                "counter":"+1/+1","source":"$source"}) =>
        {
            ParleyReward::NonlandSourceCounters
        }
        [("land", token), ("nonland", pump)] if event == ("step.begin", "battlefield") => {
            lower_pump(ctx, pump, false)?;
            let (token, tapped) = lower_token(ctx, token, derivatives, lower_fixed_token)?;
            if tapped {
                return Err(err("land reward cannot introduce tapped entry"));
            }
            ParleyReward::LandTokensAndNonlandPump { token }
        }
        [("nonland", pump)] if event == ("creature.attacks", "battlefield") => {
            lower_pump(ctx, pump, true)?;
            ParleyReward::NonlandAttackingPump
        }
        _ => return Err(err("unsupported public reveal reward and timing")),
    };
    Ok(Operation::Library {
        instruction: LibraryInstruction::Parley { reward },
    })
}

fn lower_token(
    ctx: &LoweringContext<'_>,
    raw: &Value,
    derivatives: &mut Vec<TokenDefinition>,
    lower_fixed_token: fn(&LoweringContext<'_>, &Value) -> LoweringResult<TokenDefinition>,
) -> LoweringResult<(np_card_program::artifacts::CardId, bool)> {
    if !ctx.has_capability("token.creation.fixed_definition")
        || raw["op"] != "create_token"
        || raw["controller"] != "$controller"
        || raw["quantity"].as_u64() != Some(1)
    {
        return Err(err(
            "public reveal tokens require one fixed template per matching card",
        ));
    }
    let mut plain = raw
        .as_object()
        .ok_or_else(|| err("invalid token reward"))?
        .clone();
    let tapped = match plain.remove("tapped") {
        None => false,
        Some(Value::Bool(true)) => true,
        _ => return Err(err("invalid public reveal tapped-entry marker")),
    };
    let definition = lower_fixed_token(ctx, &Value::Object(plain))?;
    Ok((register_token(derivatives, definition), tapped))
}

fn lower_pump(ctx: &LoweringContext<'_>, raw: &Value, attacking_only: bool) -> LoweringResult<()> {
    let fields = raw
        .as_object()
        .ok_or_else(|| err("missing public reveal modifier"))?;
    require_exact_keys(fields, &["op", "power", "toughness", "predicate"])?;
    let predicate = lower_object_predicate_ext(
        &fields["predicate"],
        None,
        None,
        None,
        ctx.schema_version,
        false,
        false,
        false,
    )?;
    if !ctx.has_capability("continuous.resolution.fixed_characteristics_until_end_of_turn")
        || raw["op"] != "modify_all_matching_permanents_until_end_of_turn"
        || raw["power"].as_i64() != Some(1)
        || raw["toughness"].as_i64() != Some(1)
        || predicate
            != (ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                controller: ControllerRelation::ContextController,
                combat_state: attacking_only.then_some(CombatStateFilter::Attacking),
                ..Default::default()
            })
    {
        return Err(err(
            "public reveal pump differs from the declared creature cohort",
        ));
    }
    Ok(())
}
