//! Counter placement/removal (reuses `quantities::lower_counter_kind`: 21 fixed + 12 kw),
//! populate, token creation, Living Weapon, and created-token-fights lowering.

#[allow(unused_imports)]
use np_card_program::TokenValidateExt;
#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
mod derived_counter_amounts;
pub mod endure;
pub mod event_binding;
mod event_player_counters;
pub mod fabricate;
pub mod counter_growth;
pub mod placement;
pub mod placement_counters;
pub mod placement_s01_remaining;
pub mod time_travel;
pub mod token_batch_tokens_ext;
pub mod transfer_counters;
pub mod transfer_s01_keywords;
pub mod transfer_s01_remaining;

pub mod adapt;
pub mod amass;
pub mod bolster;
pub mod declared_attack_tokens;
pub mod sets;
pub mod support;
pub mod token_batch;
pub mod transfer;

mod damage_recipient_tokens;
mod modal_creature_count;

use serde_json::{Map, Value};

pub fn lower_adjust_target_counter_kinds(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    let schema = serde_json::json!({"categories":["permanent"],"count":1,"zones":["battlefield"]});
    if ctx.schema_version != 6
        || !is_event_zone(ctx, "permanent.enter", "battlefield")
        || ability.target_schema.as_ref() != Some(&schema)
        || targets.len() != 1 || !targets[0].is_battlefield_object()
        || ability.effects.len() != 1 || !ability.modes.is_empty()
        || !ability.has_capability("target.revalidate_resolution")
        || !has_all_caps(ctx, &["counter.producer.target_each_kind_increment",
            "counter.removal.fixed_effect", "counter.placement.quantity_replacement",
            "trigger.effect.fixed_event"])
        || *map != serde_json::json!({
            "op":"adjust_each_counter_kind_on_target", "schema_version":1,
            "source":"$source", "target":"$target.0",
        }).as_object().expect("fixed descriptor").clone()
    {
        return Err(err("each-kind counter adjustment requires its exact targeted entry trigger"));
    }
    Ok(Operation::AdjustTargetCounterKinds)
}

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{InvestigateCount, Operation, RecipientRef};
use np_card_program::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use np_card_program::artifacts::quantity::{AmountArithmetic, AmountExpr, BoundAmountRef};
use np_card_program::artifacts::{CardType, TokenDefinition};
use np_game_types::counter::PlayerCounterName;
use np_game_types::object::Zone;
use np_lowering_input::context::{
    LoweringContext,
    LoweringResult,
    as_u16,
    err,
    is_spell_source,
    req_field,
    str_field,
};
use np_lower_queries::predicates::lower_object_predicate_ext;
use np_lower_targets::targets::{is_creature_target_list, is_permanent_target_list};
use np_lower_tokens::tokens::{
    extract_token_creation_options,
    is_token_copy_effect,
    parse_incubate_spec,
    register_token,
    validate_token_copy_effect,
};
use np_lower_tokens::tokens::copy_overrides_copy_spec_mishra::{
    CopySpecOrigin,
    merge_copy_spec_cleanup,
    parse_extended_copy_spec,
};
use np_lower_queries::quantities::lower_counter_kind;

use np_lower_inst_helpers::helpers::*;
fn parse_regeneration(map: &Map<String, Value>) -> LoweringResult<()> {
    match map.get("regeneration_prohibited") {
        None => Ok(()),
        Some(v) if v.as_bool() == Some(true) => Ok(()),
        Some(_) => Err(err("`regeneration_prohibited` must be `true` when present")),
    }
}

pub fn lower_tokens_for_lower_life(
    ctx: &LoweringContext<'_>, map: &Map<String,Value>,
    targets: &[TargetRequirement], derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    let ab = require_ability(ctx)?;
    require_exact_keys(map,&["op","schema_version","player","name","color","power","toughness","subtype"])?;
    if ctx.schema_version < 6 || !targets.is_empty() || !is_event_zone(ctx,"step.begin","battlefield")
        || !has_all_caps(ctx,&["token.creation.per_opponent_less_life","token.creation.fixed_definition",
            "life.change.effect","trigger.event.normalized_public_action","trigger.placement.apnap"])
        || ctx.current_instruction_index != Some(1) || ctx.has_instruction_children()
        || ab.effects.len()!=2 || ab.effects[1].as_object()!=Some(map)
        || ab.effects[0] != serde_json::json!({"op":"lose_life_each_opponent","amount":2})
        || map["schema_version"].as_u64()!=Some(1) || str_field(map,"player")!=Some("$controller")
        || str_field(map,"color")!=Some("B") || str_field(map,"power")!=Some("1")
        || str_field(map,"toughness")!=Some("3") || str_field(map,"subtype")!=Some("Demon")
    {
        return Err(err("lower-life tokens require the exact post-loss step effect"));
    }
    let token = hooks.lower_fixed_token(ctx,&serde_json::json!({
        "op":"create_token","quantity":1,"name":map["name"],"controller":"$controller",
        "characteristics":{"type_line":"Token Creature \u{2014} Demon","literal_token_name_version":1,
            "power":"1","toughness":"3","colors":["B"]}
    }))?;
    Ok(Operation::CreateTokensForPlayerTotals {
        token: register_token(derivatives,token),
        measure: np_card_program::artifacts::instruction::TokenPlayerMeasure::OpponentsWithLessLife,
    })
}

pub fn lower_investigate_sequential(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("investigate_sequential requires schema version 6+"));
    }
    if !targets.is_empty() {
        let ab = require_ability(ctx)?;
        let counter_then_investigate = is_spell_source(ctx)
            && matches!(targets, [TargetRequirement::StackSpell { .. }])
            && ctx.current_instruction_index == Some(1) && !ctx.has_instruction_children()
            && ab.effects.len() == 2
            && ab.effects[0] == serde_json::json!({"op":"counter_stack_target","stack":"$target.0"})
            && ab.effects[1].as_object() == Some(map)
            && map.get("count").and_then(Value::as_u64) == Some(3)
            && has_all_caps(ctx, &["target.revalidate_resolution","stack.counter.effect",
                "keyword_action.investigate.fixed"]);
        if !counter_then_investigate {
            return Err(err("targeted investigation must follow a bound stack counter"));
        }
    }
    let spec = token_batch_tokens_ext::parse_investigate_sequential(
        &Value::Object(map.clone()),
        ctx.schema_version,
    )?;
    let count = match spec.count {
        token_batch_tokens_ext::InvestigateCountSpec::Fixed { value } => {
            InvestigateCount::Amount {
                expr: AmountExpr::Fixed(i32::try_from(value).map_err(|_| {
                    err("investigate_sequential fixed count overflows i32")
                })?),
            }
        }
        token_batch_tokens_ext::InvestigateCountSpec::CommittedEventAmount {
            coefficient, ..
        } => {
            let base = AmountExpr::Captured(BoundAmountRef::CommittedEventAmount);
            let expr = if coefficient == 1 {
                base
            } else {
                AmountExpr::Adjusted {
                    expr: Box::new(base),
                    arithmetic: AmountArithmetic {
                        multiplier: i32::try_from(coefficient).map_err(|_| {
                            err("investigate_sequential coefficient overflows i32")
                        })?,
                        offset: 0,
                        divisor: None,
                        rounding: None,
                    },
                }
            };
            InvestigateCount::Amount { expr }
        }
        token_batch_tokens_ext::InvestigateCountSpec::CastX { coefficient, .. } => {
            let base = AmountExpr::Captured(BoundAmountRef::AnnouncedX);
            let expr = if coefficient == 1 {
                base
            } else {
                AmountExpr::Adjusted {
                    expr: Box::new(base),
                    arithmetic: AmountArithmetic {
                        multiplier: i32::try_from(coefficient).map_err(|_| {
                            err("investigate_sequential coefficient overflows i32")
                        })?,
                        offset: 0,
                        divisor: None,
                        rounding: None,
                    },
                }
            };
            InvestigateCount::Amount { expr }
        }
        token_batch_tokens_ext::InvestigateCountSpec::PublicQuery(pq) => {
            let expr = pq.lowered_expr.ok_or_else(|| {
                err("investigate_sequential public_query_effect_amount missing lowered AmountExpr")
            })?;
            InvestigateCount::Amount { expr }
        }
        token_batch_tokens_ext::InvestigateCountSpec::OpponentsWithLargerHands { .. } => {
            InvestigateCount::OpponentsWithLargerHands
        }
    };
    let clue_raw = serde_json::json!({
        "op": "create_token",
        "controller": "$controller",
        "name": "Clue",
        "quantity": 1,
        "characteristics": {
            "type_line": "Token Artifact \u{2014} Clue",
            "literal_token_name_version": 1,
            "activated_ability_profile": "two_sac_draw_card_v1",
            "display_text": "{2}, Sacrifice this token: Draw a card.",
        }
    });
    let clue_def = hooks.lower_fixed_token(ctx, &clue_raw)?;
    let clue_token = register_token(derivatives, clue_def);
    let op = Operation::InvestigateSequential { clue_token, count };
    op.validate().map_err(|e| err(e.detail))?;
    Ok(op)
}

pub fn lower_combat_investigation_ungoad(
    ctx: &LoweringContext<'_>, node: &Value, targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    use serde_json::json;
    let ability = require_ability(ctx)?;
    if ctx.schema_version != 6 || !targets.is_empty() || ctx.instruction_child_depth != 0
        || ctx.current_mode.is_some() || ability.effects.as_slice() != std::slice::from_ref(node)
        || ability.event != "step.begin" || ability.active_zone != "battlefield"
        || !ability.modes.is_empty()
        || !has_all_caps(ctx, &["keyword_action.investigate.fixed", "token.creation.fixed_definition",
            "trigger.beginning_combat.investigate_per_goaded_then_ungoad", "trigger.placement.apnap"])
        || ability.event_condition.as_ref() != Some(&json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"beginning_combat"},
        ]}))
        || node != &json!({"op":"p2_b1_24_serene_sleuth_combat_investigate_ungoad","p2_b1_24_version":1})
    {
        return Err(err("investigate and clear goad requires the exact controller beginning-of-combat frame"));
    }
    let descriptor = json!({"op":"investigate_sequential","schema_version":1,
        "controller":"$controller","count":1});
    let Operation::InvestigateSequential { clue_token, .. } =
        lower_investigate_sequential(ctx, descriptor.as_object().unwrap(), targets, derivatives, hooks)?
    else {
        return Err(err("combat investigation lost its Clue derivative"));
    };
    Ok(Operation::InvestigateSequential { clue_token, count: InvestigateCount::GoadedCreaturesThenClear })
}

pub fn lower_populate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("populate requires schema version 6+"));
    }
    if !targets.is_empty()
        && ctx.current_mode.is_none()
        && !ctx.current_ability.is_some_and(|ability| ability.target_schema.is_some())
    {
        return Err(err("populate cannot introduce ability targets"));
    }
    if map.get("schema_version").and_then(Value::as_u64) == Some(3) {
        return np_lower_tokens::tokens::populate::lower_populate_with_cleanup(ctx, map, targets);
    }
    require_exact_keys(map, &["op"])?;
    Ok(Operation::Populate)
}

const SOURCE_COUNTER_EVENTS: &[(&str, &str)] = &[
    ("counter.single_put", "battlefield"),
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("permanent.enter", "battlefield"),
    ("creature.enter", "battlefield"),
    ("artifact.enter", "battlefield"),
    ("land.enter", "battlefield"),
    ("creature.dies", "battlefield"),
    ("creature.dies.self", "battlefield"),
    ("permanent.leave", "battlefield"),
    ("permanent.leave.self", "battlefield"),
    ("permanent.tap", "battlefield"),
    ("permanent.sacrificed", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.blocks", "battlefield"),
    ("combat.damage.received", "battlefield"),
    ("damage.received", "battlefield"),
    ("damage.dealt", "battlefield"),
    ("damage.dealt.self", "battlefield"),
    ("step.begin", "battlefield"),
    ("spell.cast", "battlefield"),
    ("spell.cast_or_copy", "battlefield"),
    ("card.drawn", "battlefield"),
    ("card.second_draw", "battlefield"),
    ("card.discarded", "battlefield"),
    ("card.leave_graveyard", "battlefield"),
    ("permanent.turned_face_up", "battlefield"),
    ("life.gained", "battlefield"),
    ("life.lost", "battlefield"),
    ("life.change", "battlefield"),
    ("life.first_gain", "battlefield"),
    ("counter.placed", "battlefield"),
    ("counter.added", "battlefield"),
];

const TARGET_COUNTER_EVENTS: &[(&str, &str)] = &[
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("permanent.enter", "battlefield"),
    ("creature.enter", "battlefield"),
    ("artifact.enter", "battlefield"),
    ("land.enter", "battlefield"),
    ("creature.dies", "battlefield"),
    ("creature.dies.self", "battlefield"),
    ("permanent.leave", "battlefield"),
    ("permanent.leave.self", "battlefield"),
    ("permanent.tap", "battlefield"),
    ("permanent.sacrificed", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.blocks", "battlefield"),
    ("combat.damage.received", "battlefield"),
    ("damage.received", "battlefield"),
    ("damage.dealt", "battlefield"),
    ("damage.dealt.self", "battlefield"),
    ("step.begin", "battlefield"),
    ("spell.cast", "battlefield"),
    ("spell.cast_or_copy", "battlefield"),
    ("card.drawn", "battlefield"),
    ("card.second_draw", "battlefield"),
    ("card.discarded", "battlefield"),
    ("card.leave_graveyard", "battlefield"),
    ("permanent.turned_face_up", "battlefield"),
    ("life.gained", "battlefield"),
    ("life.lost", "battlefield"),
    ("life.change", "battlefield"),
    ("life.first_gain", "battlefield"),
    ("counter.placed", "battlefield"),
    ("counter.added", "battlefield"),
    ("resolve", "stack"),
];

const ATTACH_TOKEN_CAPABILITIES: &[&str] = &[
    "trigger.keyword.living_weapon",
    "trigger.keyword.for_mirrodin",
    "trigger.keyword.job_select",
];

fn is_existing_named_counter_count(raw: &Value) -> bool {
    matches!(
        np_lower_queries::quantities::counter_amount::parse_dynamic_counter_amount(raw),
        Ok(np_lower_queries::quantities::counter_amount::DynamicCounterAmount::ExistingNamedCounterCount {
            schema_version: 1
        })
    )
}

// The activation owner validates the complete price. These operands read
// the declared value once, even when the price contains two X symbols.
fn activated_x_amount(ctx: &LoweringContext<'_>, raw: &Value) -> LoweringResult<bool> {
    if !is_event_zone(ctx, "activate", "battlefield")
        || raw.get("kind").and_then(Value::as_str) != Some("cast_x_effect_amount")
    {
        return Ok(false);
    }
    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6
        || !has_all_caps(ctx, &[
            "activation.mana_cost.announced_x",
            "quantity_expression.declared_effect_amount",
        ])
        || !matches!(ability.cost_schema.as_ref()
            .and_then(|cost| cost.get("announced_x_symbols"))
            .and_then(Value::as_u64), Some(1 | 2))
        || raw != &serde_json::json!({
            "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1
        })
    {
        return Err(err("activated X requires an exact declared variable mana price"));
    }
    Ok(true)
}

pub fn lower_end_step_damage_counter(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use serde_json::json;
    let ab = require_ability(ctx)?;
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.instruction_child_depth != 0
        || ab.event != "step.begin" || ab.active_zone != "battlefield"
        || !ab.has_coverage("intervening_condition") || !ab.has_capability("counter.producer.fixed_effect")
        || !ab.has_capability("trigger.condition.fixed_public_state")
        || !ab.modes.is_empty() || ab.trigger_limit.as_ref().is_some_and(|v| !v.is_null())
        || !matches!(ab.effects.as_slice(), [node] if node.as_object() == Some(map))
        || ab.event_condition.as_ref() != Some(&json!({"all":[{"field":"step","op":"eq","value":"end_step"},{"condition":{"kind":"source_dealt_damage_to_opponent_this_turn","require_combat":false,"schema_version":1},"field":"fixed_public_state_condition","op":"truthy","value":true}]}))
        || Some(map) != json!({"end_step_damaged_opponent_counter":{"amount":1,"controller":"$controller","counter_name":"+1/+1","require_combat":false},"end_step_damaged_opponent_counter_version":1,"op":"put_self_counter_if_damaged_opponent_this_turn"}).as_object()
    {
        return Err(err("source counter requires exact opponent damage history and matching end step"));
    }
    Ok(Operation::AddSourceCounters {
        kind: np_card_program::artifacts::CounterKind::PlusOnePlusOne, count: 1,
    })
}

pub fn lower_fixed_counter_groups(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    groups: &[np_card_program::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::action_targets::TargetCount;
    require_exact_keys(map, &["op","source","cards","amount","counter"])?;
    if ctx.schema_version < 6 || !targets.is_empty()
        || str_field(map, "op") != Some("place_counters")
        || str_field(map, "source") != Some("$source")
        || !has_all_caps(ctx, &["counter.producer.fixed_effect",
            "counter.producer.fixed_permanent_group_effect", "target.revalidate_resolution"])
    {
        return Err(err("fixed counter groups require a complete V6 placement"));
    }
    let include_source = if map["cards"] == serde_json::json!(["$source.zone_object","$target.0"]) {
        if !is_event_zone(ctx, "activate", "battlefield") {
            return Err(err("source and target counters require a battlefield activation"));
        }
        true
    } else if map["cards"] == serde_json::json!(["$target.0","$target.1"]) {
        false
    } else {
        return Err(err("unexpected fixed counter recipients"));
    };
    if groups.len() != (if include_source { 1 } else { 2 })
        || groups.iter().enumerate().any(|(index, group)| {
            group.id.0 as usize != index || group.division.is_some() || group.division_spec.is_some()
                || !is_permanent_target_list(std::slice::from_ref(&group.requirement))
                || !(group.count == TargetCount::Fixed(1)
                    || (index + 1 == groups.len() && matches!(group.count,
                        TargetCount::UpTo(1) | TargetCount::Range { minimum: 0, maximum: 1 })))
        })
    {
        return Err(err("fixed placement requires one permanent per declared group"));
    }
    let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;
    let count = as_u16(&map["amount"]).filter(|v| (1..=3).contains(v))
        .ok_or_else(|| err("fixed counter group amount must be 1..=3"))?;
    let op = Operation::PlaceCounterGroup { include_source, kind, count: u32::from(count) };
    op.validate().map_err(|e| err(e.to_string()))?;
    Ok(op)
}

pub fn lower_captured_counter_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::instruction::CounterSetFollowup;
    require_exact_keys(map, &["op","schema_version","player","query"])?;
    if ctx.schema_version < 6 || !targets.is_empty()
        || str_field(map, "op") != Some("place_counters_then_grant_captured_keyword")
        || str_field(map, "player") != Some("$controller")
        || !has_all_caps(ctx, &["counter.producer.fixed_permanent_set_effect",
            "resolution.effect_program.captured_counter_keyword_grant"])
        || map["query"] != serde_json::json!({
            "colors_all":[],"colors_any":[],"controller":"$controller","exclude_ref":null,
            "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
            "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
            "types_all":["creature"],"types_any":[],"zones":["battlefield"]
        })
    {
        return Err(err("expected an exact captured set of controlled creatures"));
    }
    let followup = match map["schema_version"].as_u64() {
        Some(1) if has_all_caps(ctx, &["combat.attack.vigilance",
            "continuous.resolution.fixed_characteristics_until_end_of_turn"]) => CounterSetFollowup::Vigilance,
        Some(2) if is_event_zone(ctx, "activate", "battlefield")
            && ctx.current_ability.is_some_and(|ability|
                ability.template_id() == Some("loyalty-captured-counter-flying-v1")
                    && ability.effects.len() == 1 && ability.target_schema.is_none()
                    && ability.cost_schema.as_ref().is_some_and(|cost| cost["loyalty_delta"].as_i64() == Some(0)))
            && has_all_caps(ctx, &["activation.loyalty.fixed_spell_results", "combat.block.flying",
                "continuous.resolution.until_controller_next_turn",
                "resolution.effect_program.captured_counter_flying_until_next_turn"]) =>
            CounterSetFollowup::FlyingUntilNextTurn,
        Some(4) if has_all_caps(ctx, &["resolution.effect_program.captured_counter_untap",
            "permanent.tap_state.fixed_set","permanent.untap.effect","trigger.placement.apnap"]) =>
            CounterSetFollowup::Untap,
        Some(5) if has_all_caps(ctx, &["combat.damage.assignment.trample",
            "continuous.resolution.fixed_characteristics_until_end_of_turn"]) => CounterSetFollowup::Trample,
        _ => return Err(err("unsupported captured counter followup or missing capability")),
    };
    Ok(Operation::PlaceCountersThenFollowup { followup })
}

pub fn lower_entered_creature_counter_draw(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::instruction::CounterSetFollowup;
    use serde_json::json;
    let ability = ctx.current_ability.ok_or_else(|| err("entered creatures need an activation"))?;
    let node = json!({"op":"entered_this_turn_counters_draw"});
    if ctx.schema_version < 6 || !targets.is_empty() || ability.target_schema.is_some()
        || ability.template_id() != Some("entered-this-turn-counters-draw-v1")
        || !is_event_zone(ctx, "activate", "battlefield") || ability.effects != [node.clone()]
        || map != node.as_object().unwrap()
        || !ability.cost_schema.as_ref().is_some_and(|price| price["tap_source"] == true
            && price["mana"] == json!({"GENERIC":1,"W":0,"U":0,"B":0,"R":0,"G":0,"C":0}))
        || !has_all_caps(ctx, &["activation.counters.entered_this_turn_threshold_draw",
            "counter.placement.mixed_controlled_recipients_plus_one", "zone.draw.library_to_hand"])
    {
        return Err(err("entered creature counter draw requires one exact paid source activation"));
    }
    Ok(Operation::PlaceCountersThenFollowup { followup: CounterSetFollowup::EnteredCreaturesDrawAtTwo })
}

/// Each clause owns a separate target group. Empty groups never compact
/// the following clause, and two clauses may name the same creature.
pub fn counter_group_pair(
    ctx: &LoweringContext<'_>,
    ab: &np_lowering_input::input::AbilityIR,
) -> Option<Operation> {
    use np_card_program::artifacts::CounterKind::{PlusOnePlusOne, Charge};
    if ctx.schema_version < 6 || !ab.modes.is_empty() {
        return None;
    }
    let schema = ab.target_schema.as_ref()?;
    let effect = |card: &str, counter: &str, amount: u32| serde_json::json!({
        "op":"place_counters","card":card,"counter":counter,"amount":amount,"source":"$source"
    });
    if ab.event == "resolve" && ab.active_zone == "stack"
        && ab.has_capability("counter.producer.fixed_effect") && ab.has_capability("target.revalidate_resolution")
        && schema == &serde_json::json!({"groups":[
            {"id":"clause_0","categories":["permanent"],"zones":["battlefield"],"types_any":["creature"],"min":1,"max":1},
            {"id":"clause_1","categories":["permanent"],"zones":["battlefield"],"types_any":["creature"],"min":1,"max":1}
        ]})
        && ab.effects == [
            effect("$target_group.clause_0.0","+1/+1",1),
            effect("$target_group.clause_1.0","+1/+1",1),
        ]
    {
        return Some(Operation::PlaceCounterGroups { placements:[(PlusOnePlusOne,1),(PlusOnePlusOne,1)] });
    }
    if ab.event == "card.second_draw" && ab.active_zone == "battlefield" && ab.event_condition.is_none()
        && ab.has_capability("trigger.seek_out.plus_one_counter_and_two_charge_counters_spacecraft")
        && ab.has_capability("trigger.event.normalized_card_draw")
        && ab.has_capability("trigger.placement.apnap")
        && ab.has_capability("target.permanent.characteristic_predicate")
        && schema == &serde_json::json!({"groups":[
            {"id":"target_0","categories":["permanent"],"zones":["battlefield"],"types_any":["creature"],"source_exclusion":true,"up_to":1},
            {"id":"target_1","categories":["permanent"],"zones":["battlefield"],"subtypes_any":["spacecraft"],"up_to":1}
        ]})
        && ab.effects == [
            effect("$target_group.target_0.0","+1/+1",1),
            effect("$target_group.target_1.0","charge",2),
        ]
    {
        return Some(Operation::PlaceCounterGroups { placements:[(PlusOnePlusOne,1),(Charge,2)] });
    }
    None
}

pub fn lower_place_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    if targets.is_empty() && !ctx.has_instruction_children() && ctx.current_mode.is_none()
        && let Some(ability) = ctx.current_ability
        && ability.effects.first().and_then(Value::as_object) == Some(map)
        && let Some((_, amount)) = np_lower_triggers::entry_and_zone::counters::event_counter_quantity(
            ctx.schema_version, ability,
        )
    {
        return Ok(Operation::AddEventPlusOneCounters { amount });
    }
    if let Some(operation) =
        np_lower_triggers::combat::attached_attack_counters::lower_counter(ctx, map, targets)?
    {
        return Ok(operation);
    }

    if let Some(operation) = placement_counters::lower_committed_growth_counter(ctx,map,targets,hooks)? {
        return Ok(operation);
    }
    if is_event_zone(ctx, "spell.mana_paid", "battlefield") {
        require_exact_keys(map, &["op", "card", "counter", "amount", "source"])?;
        if str_field(map, "card") != Some("$source.zone_object")
            || str_field(map, "source") != Some("$source")
            || !has_all_caps(ctx, &["counter.producer.fixed_effect", "counter.producer.fixed_event_trigger",
                "counter.producer.fixed_public_source_event"])
            || !hooks.is_single_expend_source(ctx, map, targets)?
        {
            return Err(err("Expend counter placement requires the triggering source incarnation"));
        }
        return Ok(Operation::AddSourceCounters {
            kind: lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?,
            count: req_positive_u32(map, "amount")?,
        });
    }
    if let Some(op) = sets::try_lower_resolution_counter_quantity(ctx, map, targets)? {
        return Ok(op);
    }
    if let Some(op) = derived_counter_amounts::lower(ctx, map, targets)? {
        return Ok(op);
    }
    if ctx.schema_version >= 6 && is_creature_target_list(targets) {
        use np_card_program::artifacts::CounterKind;
        if let Some(ab) = ctx.current_ability
            && (hooks.is_variable_reinforce)(ab)
            && ab.effects[0].as_object() == Some(map)
        {
            return Ok(Operation::AddCountersAmount {
                target: 0, kind: CounterKind::PlusOnePlusOne,
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            });
        }
        if is_event_zone(ctx, "activate", "graveyard")
            && ctx.has_capability("counter.producer.named_doubling")
            && ctx.has_capability("activation.source_zone_change.fixed")
            && ctx.has_capability("counter.producer.fixed_effect")
            && ctx.current_instruction_index == Some(1)
            && let Some(ab) = ctx.current_ability
            && ab.cost_schema.as_ref().is_some_and(|cost| cost["exile_source"] == true)
            && matches!(ab.effects.as_slice(), [first, second]
                if first == &serde_json::json!({
                    "op":"place_counters","card":"$target.0","source":"$source","counter":"+1/+1","amount":1
                }) && second.as_object() == Some(map) && second == &serde_json::json!({
                    "op":"place_counters","card":"$target.0","source":"$source","counter":"+1/+1",
                    "amount":{"kind":"existing_named_counter_count","schema_version":1}
                }))
        {
            return Ok(Operation::DoubleCountersOnTargets {
                targets: vec![0], kind: Some(CounterKind::PlusOnePlusOne), announced_target_count: false,
            });
        }
    }
    if ctx.schema_version >= 6
        && targets.is_empty() && is_event_zone(ctx, "permanent.enter", "battlefield")
        && ctx.has_capability("counter.producer.matching_token_arrival_count")
        && ctx.has_capability("counter.producer.fixed_effect")
        && ctx.current_ability.is_some_and(|ab| ab.has_coverage("one_or_more_event_batch")
            && ab.event_condition.as_ref() == Some(&serde_json::json!({"all":[
                {"field":"controller","op":"eq","value":"$source.controller"},
                {"field":"token","op":"truthy","value":true}
            ]})))
        && map == serde_json::json!({
            "op":"place_counters","counter":"+1/+1","card":"$source.zone_object",
            "source":"$source","amount":"$event.matched_arrival_count"
        }).as_object().unwrap()
    {
        return Ok(Operation::CounterSourceByArrivalCount);
    }
    if ctx.schema_version >= 6
        && ctx.current_ability.is_some_and(|ab| ab.event == "card.discarded.batch")
        && ctx.has_capability("counter.producer.controller_discard_batch")
        && targets.is_empty()
        && str_field(map, "amount") == Some("$event.controller_discard_count")
        && str_field(map, "card") == Some("$source.zone_object")
        && str_field(map, "counter") == Some("+1/+1")
        && str_field(map, "source") == Some("$source")
        && str_field(map, "op") == Some("place_counters")
        && map.len() == 5
    {
        return Ok(Operation::AddSourceCountersAmount {
            kind: np_card_program::artifacts::CounterKind::PlusOnePlusOne,
            amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
        });
    }
    if ctx.schema_version >= 6 && targets.is_empty() && map.get("card").is_some_and(Value::is_object)
        && map.get("amount").is_some_and(Value::is_object)
        && str_field(map,"op") == Some("place_counters")
        && str_field(map,"counter") == Some("+1/+1")
        && str_field(map,"source") == Some("$source")
        && has_all_caps(ctx, &["counter.producer.fixed_attached_effect","counter.producer.fixed_effect"])
    {
        require_exact_keys(map,&["op","source","counter","card","amount"])?;
        let attachment = |relation: &str, kind: &str, version: u16| serde_json::json!({
            "kind":"source_attachment", "schema_version":version,
            "relation":relation, "required_card_type":kind
        });
        if is_event_zone(ctx,"step.begin","battlefield")
            && ctx.has_capability("counter.producer.named_doubling")
            && map["card"] == attachment("enchanted_object","creature",1)
            && map["amount"] == serde_json::json!({"kind":"existing_named_counter_count","schema_version":1})
        {
            return Ok(Operation::DoubleEnchantedPlusCounters);
        }
        if is_event_zone(ctx,"creature.dies","battlefield")
            && has_all_caps(ctx,&[
                "counter.producer.equipped_creature_death_subtype_amount",
                "attachment.reference.current_or_lki","object.reference.source_attachment_information"
            ])
            && map["card"] == attachment("equipped_object","creature",2)
            && map["amount"] == serde_json::json!({
                "kind":"equipped_death_vampire_counter_amount","attachment":map["card"]
            })
        {
            return Ok(Operation::CounterEquippedCreatureBySubtype);
        }
        if is_event_zone(ctx,"permanent.enter.self","battlefield")
            && has_all_caps(ctx,&["quantity_expression.source_entry_x","quantity_expression.declared_effect_amount"])
            && map["card"] == attachment("enchanted_object","permanent",1)
            && map["amount"] == serde_json::json!({"kind":"source_entry_x_amount","schema_version":1,"coefficient":1})
        {
            return Ok(Operation::CounterEnchantedPermanentByEntryX);
        }
        return Err(err("unsupported dynamic counter attachment or amount"));
    }
    if ctx.schema_version >= 6
        && map.get("amount").is_some_and(Value::is_object)
        && str_field(map, "source") == Some("$source")
        && map.len() == 5
        && map.contains_key("op")
        && map.contains_key("card")
        && map.contains_key("counter")
        && map.contains_key("amount")
        && map.contains_key("source")
        && let (Ok(ab), Ok(counter_name), Ok(card), Some(raw_amount)) = (
            require_ability(ctx),
            req_str(map, "counter"),
            req_str(map, "card"),
            map.get("amount"),
        )
    {
        let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
        let is_saga_chapter =
            ab.active_zone == "battlefield" && ab.event.starts_with("saga.chapter.");
        let is_source_card = (card == "$source.zone_object" || card == "$source")
            && targets.is_empty()
            && (SOURCE_COUNTER_EVENTS.contains(&event_zone) || is_saga_chapter);
        let target_slot = parse_target_slot_ref(card).filter(|slot| {
            targets.get(usize::from(*slot)).is_some_and(|req| {
                is_permanent_target_list(std::slice::from_ref(req))
                    || matches!(req, TargetRequirement::MentorAttackingCreature)
            }) && (TARGET_COUNTER_EVENTS.contains(&event_zone) || is_saga_chapter)
        });
        if !is_source_card && target_slot == Some(0) && targets.len() == 1
            && str_field(map, "op") == Some("place_counters")
            && np_lowering_input::context::is_spell_source(ctx)
            && counter_name == "+1/+1" && ctx.has_capability("counter.producer.fixed_effect")
            && let Some(amount) = hooks.paid_sacrifice_mana_value(ctx, raw_amount)?
        {
            return Ok(Operation::AddCountersAmount {
                target: 0, kind: np_card_program::artifacts::CounterKind::PlusOnePlusOne, amount,
            });
        }
        if is_source_card || target_slot.is_some() {
            if !is_source_card
                && is_existing_named_counter_count(raw_amount)
                && let Some(slot) = target_slot
            {
                let kind = lower_counter_kind(counter_name, ctx.schema_version)?;
                return Ok(Operation::DoubleCountersOnTargets {
                    targets: vec![slot],
                    kind: Some(kind),
                    announced_target_count: false,
                });
            }
            let paid_slot =
                np_lower_queries::quantities::paid_object_activation::resolve_verified_activation_cost_slot_id(
                    ctx, raw_amount,
                )?;
            return match np_lower_queries::quantities::counter_amount::plan_add_counters_amount(
                raw_amount,
                paid_slot,
                None,
                counter_name,
                is_source_card,
                if is_source_card { None } else { target_slot },
                ctx.schema_version,
            ) {
                Ok(np_lower_queries::quantities::counter_amount::DynamicCounterOpPlan::AddSourceCountersAmount {
                    kind,
                    amount,
                }) => {
                    if np_lower_queries::quantities::counter_amount::contains_announced_x(&amount)
                        && !activated_x_amount(ctx, raw_amount)?
                    {
                        hooks.require_announced_x(ctx)?;
                    }
                    Ok(Operation::AddSourceCountersAmount { kind, amount })
                }
                Ok(np_lower_queries::quantities::counter_amount::DynamicCounterOpPlan::AddCountersAmount {
                    target,
                    kind,
                    amount,
                }) => {
                    if np_lower_queries::quantities::counter_amount::contains_announced_x(&amount) {
                        hooks.require_announced_x(ctx)?;
                    }
                    Ok(Operation::AddCountersAmount {
                        target,
                        kind,
                        amount,
                    })
                }
                Ok(_) => Err(err("unexpected dynamic counter plan for place_counters")),
                Err(dyn_err) => Err(dyn_err),
            };
        }
    }
    match lower_place_counters_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            if ctx.schema_version >= 6
                && let Some(op) = try_lower_event_object_counters(ctx, map)?
            {
                return Ok(op);
            }
            crate::counters_tokens::placement_counters::lower_place_counters_w8(ctx, map, targets, derivatives, hooks)
                .map_err(|w8_err| if ctx.schema_version >= 6 { w8_err } else { existing_err })
        }
    }
}

fn try_lower_event_object_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Option<Operation>> {
    use np_card_program::artifacts::instruction::EventCounterBinding;

    if require_exact_keys(map, &["op", "card", "counter", "amount", "source"]).is_err()
        || str_field(map, "source") != Some("$source")
    {
        return Ok(None);
    }
    let Some(ab) = ctx.current_ability else {
        return Ok(None);
    };
    if ab.active_zone != "battlefield" {
        return Ok(None);
    }
    if let Some(operation) = placement_counters::lower_event_plus_one_amount(ctx, map)? {
        return Ok(Some(operation));
    }
    let binding = match (str_field(map, "card"), ab.event.as_str()) {
        (Some("$event.entry_object"), "creature.enter" | "permanent.enter") => {
            EventCounterBinding::EntryObject
        }
        (
            Some("$event.counter_object"),
            "creature.attacks"
            | "damage.dealt"
            | "permanent.turned_face_up"
            | "permanent.untap",
        ) => EventCounterBinding::CounterObject,
        (Some("$event.counter_object"), "permanent.tap")
            if ab.target_schema.is_none()
                && matches!(ab.effects.as_slice(), [node] if node.as_object() == Some(map))
                && ab.event_condition.as_ref() == Some(&serde_json::json!({
                    "field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"
                }))
                && has_all_caps(ctx, &["counter.producer.fixed_event_object", "counter.producer.fixed_event_trigger",
                    "counter.producer.fixed_effect", "trigger.event.normalized_public_action"]) =>
        {
            EventCounterBinding::AttachedTappedObject
        }
        (Some("$event.damaged_permanent"), "damage.dealt")
            if ab.target_schema.is_none()
                && matches!(ab.effects.as_slice(), [node] if node.as_object() == Some(map))
                && has_all_caps(ctx, &["counter.producer.fixed_event_object", "counter.producer.fixed_effect",
                    "trigger.event.damage_permanent_recipient", "trigger.event.normalized_damage"])
                && ab.event_condition.as_ref()
                    .and_then(|condition| np_lower_triggers::combat::damage::lower_damage_dealt_condition(condition).ok())
                    .is_some_and(|filter| {
                        use np_card_program::artifacts::{DamageSourceRelation, DamageRecipientFilter};
                        filter.combat_only == Some(true) && filter.source_relation == DamageSourceRelation::Source
                            && matches!(filter.recipient, DamageRecipientFilter::Permanent { predicate }
                                if predicate.types_any == [CardType::Creature]
                                    || predicate.types_all == [CardType::Creature])
                    }) =>
        {
            EventCounterBinding::DamageRecipientObject
        }
        (Some("$event.counter_object"), "damage.received") => {
            EventCounterBinding::DamageRecipientObject
        }
        _ => return Ok(None),
    };
    let count = req_positive_u32(map, "amount")?;
    let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;
    Ok(Some(Operation::AddEventObjectCounters {
        binding,
        kind,
        count,
    }))
}

fn lower_place_counters_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::instruction::CounterKind;

    require_exact_keys(map, &["op", "card", "counter", "amount", "source"])?;
    if str_field(map, "source") != Some("$source") {
        return Err(err("place_counters requires `$source` binding"));
    }
    let counter_name = req_str(map, "counter")?;
    let count = req_positive_u32(map, "amount")?;
    let card = req_str(map, "card")?;

    // Preserved V1ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Å“V5 fast paths.
    if let Some(ab) = ctx.current_ability {
        if ctx.schema_version >= 5
            && targets.is_empty()
            && card == "$source.zone_object"
            && counter_name == "page"
            && count == 1
            && ab.has_capability("trigger.event.owned_commander_entry_or_attack")
        {
            return Ok(Operation::AddSourceCounters {
                kind: CounterKind::Page,
                count: 1,
            });
        }
        if ctx.schema_version >= 3
            && targets.is_empty()
            && ab.event == "creature.attacks"
            && card == "$source.zone_object"
            && counter_name == "+1/+1"
        {
            return Ok(Operation::AddSourceCounters {
                kind: CounterKind::PlusOnePlusOne,
                count,
            });
        }
    }
    if card == "$target.0" && counter_name == "+1/+1" && is_creature_target_list(targets) {
        return Ok(Operation::AddCounters {
            target: 0,
            kind: CounterKind::PlusOnePlusOne,
            count,
        });
    }

    if ctx.schema_version >= 6 && targets.is_empty()
        && str_field(map, "op") == Some("place_counters")
        && card == "$source.zone_object" && counter_name == "+1/+1"
        && matches!(count, 1 | 2)
        && ctx.current_ability.is_some_and(|ab| {
            ab.event == "permanent.mutated.self" && ab.active_zone == "battlefield"
                && ab.event_condition.is_none()
                && ab.has_capability("trigger.event.normalized_public_action")
                && ab.has_capability("counter.producer.fixed_effect")
                && ab.has_capability("counter.producer.fixed_event_trigger")
                && ab.has_capability("counter.producer.fixed_public_source_event")
        })
    {
        return Ok(Operation::AddSourceCounters { kind: CounterKind::PlusOnePlusOne, count });
    }

    if ctx.schema_version >= 6
        && is_event_zone(ctx, "combat.player_attacked", "battlefield")
        && ctx.instruction_child_depth == 0
        && ctx.current_instruction_index == Some(0)
        && count == 1
        && has_all_caps(ctx, &["counter.producer.fixed_effect", "counter.producer.fixed_event_trigger",
            "trigger.event.direct_player_attack", "trigger.event.normalized_public_action",
            "trigger.placement.apnap"])
    {
        use np_card_program::artifacts::CombatStateFilter;
        let ability = require_ability(ctx)?;
        if ability.effects.as_slice().first().and_then(Value::as_object) == Some(map)
            && ability.effects.len() == 1
        {
            if card == "$source.zone_object" && counter_name == "charge" && targets.is_empty()
                && ctx.has_capability("counter.producer.fixed_public_source_event")
                && ability.event_condition.as_ref() == Some(&serde_json::json!({
                    "field":"player","op":"eq","value":"$source.controller",
                }))
            {
                return Ok(Operation::AddSourceCounters { kind: CounterKind::Charge, count });
            }
            if card == "$target.0" && counter_name == "stun"
                && matches!(targets, [TargetRequirement::Object { predicate }]
                    if *predicate == (ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                        combat_state: Some(CombatStateFilter::AttackingActor), ..Default::default()
                    }))
                && has_all_caps(ctx, &["counter.producer.fixed_public_target_event", "target.revalidate_resolution"])
                && ability.event_condition.as_ref() == Some(&serde_json::json!({
                    "field":"defender","op":"eq","value":"$source.controller",
                }))
            {
                return Ok(Operation::AddCounters { target: 0, kind: CounterKind::Stun, count });
            }
        }
    }

    // General V6 path covering all 21 fixed + 12 keyword counters.
    if ctx.schema_version < 6 {
        return Err(err(format!(
            "general counter kind `{counter_name}` requires schema version 6+"
        )));
    }
    let ab = require_ability(ctx)?;
    let kind = lower_counter_kind(counter_name, ctx.schema_version)?;
    let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
    let is_saga_chapter = ab.active_zone == "battlefield" && ab.event.starts_with("saga.chapter.");
    let day_night_counter = card == "$source.zone_object" && count == 1
        && kind == CounterKind::PlusOnePlusOne && ab.event == "game.day_night.changed"
        && ab.has_capability("counter.producer.day_night_toggle")
        && np_lower_triggers::steps_and_draw::lower_day_night_toggle(ctx, ab).is_ok();
    if (card == "$source.zone_object" || card == "$source")
        && targets.is_empty()
        && (SOURCE_COUNTER_EVENTS.contains(&event_zone) || is_saga_chapter || day_night_counter)
    {
        return Ok(Operation::AddSourceCounters { kind, count });
    }
    if card == "$target.0"
        && (is_permanent_target_list(targets)
            || targets
                .first()
                .is_some_and(|first| is_permanent_target_list(std::slice::from_ref(first)))
            || matches!(targets, [TargetRequirement::MentorAttackingCreature]))
        && (TARGET_COUNTER_EVENTS.contains(&event_zone) || is_saga_chapter)
    {
        return Ok(Operation::AddCounters {
            target: 0,
            kind,
            count,
        });
    }
    Err(err(
        "place_counters lacks an admitted source/target binding or event frame",
    ))
}

pub fn lower_place_counters_on_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    if ctx.schema_version >= 6
        && map.get("amount").is_some_and(Value::is_object)
        && str_field(map, "source") == Some("$source")
        && map.len() == 5
        && map.contains_key("op")
        && map.contains_key("source")
        && map.contains_key("set")
        && map.contains_key("counter")
        && map.contains_key("amount")
        && let (Ok(_ab), Ok(counter_name), Some(raw_amount), Some(set)) = (
            require_ability(ctx),
            req_str(map, "counter"),
            map.get("amount"),
            map.get("set").and_then(Value::as_object),
        )
        && set.len() == 4
        && set.get("target_controller").is_some_and(Value::is_null)
        && let Some(controller) = set
            .get("controller_relation")
            .and_then(Value::as_str)
            .and_then(|rel| match rel {
                "actor" => Some(ControllerRelation::ContextController),
                "any" => Some(ControllerRelation::Any),
                "opponents" => Some(ControllerRelation::Opponent),
                _ => None,
            })
        && let (Some(exclude_source), Some(query)) =
            (set.get("exclude_source").and_then(Value::as_bool), set.get("query"))
    {
        let predicate = lower_object_predicate_ext(
            query,
            Some(&[Zone::Battlefield]),
            Some(controller),
            Some(exclude_source),
            ctx.schema_version,
            true,
            true,
            false,
        )?;
        if is_existing_named_counter_count(raw_amount) {
            predicate
                .validate()
                .map_err(|e| err(e.to_string()))?;
            if predicate.zones.as_slice() != [Zone::Battlefield] {
                return Err(err(
                    "place_counters_on_set doubling predicate must restrict to Zone::Battlefield",
                ));
            }
            let kind = lower_counter_kind(counter_name, ctx.schema_version)?;
            return Ok(Operation::DoubleCountersOnSet { predicate, kind });
        }
        let paid_slot =
            np_lower_queries::quantities::paid_object_activation::resolve_verified_activation_cost_slot_id(
                ctx, raw_amount,
            )?;
        return match np_lower_queries::quantities::counter_amount::plan_place_counters_on_set_amount(
            raw_amount,
            paid_slot,
            None,
            predicate,
            counter_name,
            ctx.schema_version,
        ) {
            Ok(np_lower_queries::quantities::counter_amount::DynamicCounterOpPlan::PlaceCountersOnSetAmount {
                predicate,
                kind,
                amount,
            }) => Ok(Operation::PlaceCountersOnSetAmount {
                predicate,
                kind,
                amount,
            }),
            Ok(_) => Err(err("unexpected dynamic counter plan for place_counters_on_set")),
            Err(dyn_err) => Err(dyn_err),
        };
    }
    match lower_place_counters_on_set_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            sets::lower_place_counters_on_set(ctx, map, targets, derivatives, hooks)
                .map_err(|w9_err| if ctx.schema_version >= 6 { w9_err } else { existing_err })
        }
    }
}

fn lower_place_counters_on_set_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("place_counters_on_set requires schema version 6+"));
    }
    let _ = require_ability(ctx)?;
    require_exact_keys(map, &["op", "source", "set", "counter", "amount"])?;
    if str_field(map, "source") != Some("$source") {
        return Err(err("place_counters_on_set requires `$source` binding"));
    }
    let count = req_positive_u32(map, "amount")?;
    let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;
    let set = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("place_counters_on_set `set` must be an object"))?;
    require_exact_keys(
        set,
        &[
            "controller_relation",
            "exclude_source",
            "query",
            "target_controller",
        ],
    )?;
    if !set["target_controller"].is_null() {
        return Err(err(
            "place_counters_on_set does not support target_controller binding",
        ));
    }
    let controller = match req_str(set, "controller_relation")? {
        "actor" => ControllerRelation::ContextController,
        "any" => ControllerRelation::Any,
        "opponents" => ControllerRelation::Opponent,
        other => {
            return Err(err(format!(
                "place_counters_on_set has unsupported controller_relation `{other}`"
            )));
        }
    };
    let exclude_source = req_bool(set, "exclude_source")?;
    let predicate = lower_object_predicate_ext(
        req_field(set, "query")?,
        Some(&[Zone::Battlefield]),
        Some(controller),
        Some(exclude_source),
        ctx.schema_version,
        true,
        true,
        false,
    )?;
    Ok(Operation::PlaceCountersOnSet {
        predicate,
        kind,
        count,
    })
}

pub fn lower_place_player_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version >= 6
        && map.get("amount").is_some_and(Value::is_object)
        && str_field(map, "source") == Some("$source")
        && let (Ok(_ab), Ok(counter_str), Ok(subjects), Some(raw_amount)) = (
            require_ability(ctx),
            req_str(map, "counter"),
            req_str(map, "subjects"),
            map.get("amount"),
        )
    {
        let counter = match counter_str {
            "poison" => Some(PlayerCounterName::poison()),
            "energy" => Some(PlayerCounterName::energy()),
            "experience" => Some(PlayerCounterName::experience()),
            "rad" => Some(PlayerCounterName::rad()),
            "ticket" => Some(PlayerCounterName::ticket()),
            _ => None,
        };
        let has_rad_version =
            counter_str == "rad" && map.contains_key("rad_producer_version");
        let rad_ok = !has_rad_version || as_u16(&map["rad_producer_version"]) == Some(1);
        let recipient = if rad_ok {
            match subjects {
                "controller" => {
                    let expected = if has_rad_version { 6 } else { 5 };
                    (map.len() == expected).then_some(RecipientRef::Controller)
                }
                "each-opponent" => {
                    let expected = if has_rad_version { 6 } else { 5 };
                    (map.len() == expected).then_some(RecipientRef::Opponents)
                }
                "each-player" => {
                    let expected = if has_rad_version { 6 } else { 5 };
                    (map.len() == expected).then_some(RecipientRef::AllPlayers)
                }
                "target" => {
                    let expected = if has_rad_version { 7 } else { 6 };
                    (map.len() == expected
                        && str_field(map, "target") == Some("$target.0")
                        && matches!(
                            targets,
                            [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
                        ))
                    .then_some(RecipientRef::AnnouncedTarget { slot: 0 })
                }
                _ => None,
            }
        } else {
            None
        };
        if let (Some(counter), Some(recipient)) = (counter, recipient) {
            let paid_slot =
                np_lower_queries::quantities::paid_object_activation::resolve_verified_activation_cost_slot_id(
                    ctx, raw_amount,
                )?;
            return match np_lower_queries::quantities::counter_amount::plan_place_player_counters_amount(
                raw_amount,
                paid_slot,
                None,
                recipient,
                counter,
                ctx.schema_version,
            ) {
                Ok(np_lower_queries::quantities::counter_amount::DynamicCounterOpPlan::PlacePlayerCountersAmount {
                    recipient,
                    counter,
                    amount,
                }) => Ok(Operation::PlacePlayerCountersAmount {
                    recipient,
                    counter,
                    amount,
                }),
                Ok(_) => Err(err("unexpected dynamic counter plan for place_player_counters")),
                Err(dyn_err) => Err(dyn_err),
            };
        }
    }
    match lower_place_player_counters_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            sets::lower_place_player_counters(ctx, map, targets, derivatives)
                .map_err(|w9_err| if ctx.schema_version >= 6 { w9_err } else { existing_err })
        }
    }
}

fn lower_place_player_counters_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("place_player_counters requires schema version 6+"));
    }
    let _ = require_ability(ctx)?;
    if str_field(map, "source") != Some("$source") {
        return Err(err("place_player_counters requires `$source` binding"));
    }
    let counter = match req_str(map, "counter")? {
        "poison" => PlayerCounterName::poison(),
        "energy" => PlayerCounterName::energy(),
        "experience" => PlayerCounterName::experience(),
        "rad" => PlayerCounterName::rad(),
        "ticket" => PlayerCounterName::ticket(),
        other => {
            return Err(err(format!(
                "place_player_counters has unsupported counter `{other}`"
            )));
        }
    };
    let has_rad_version = counter.as_str() == "rad" && map.contains_key("rad_producer_version");
    if has_rad_version && as_u16(&map["rad_producer_version"]) != Some(1) {
        return Err(err("place_player_counters rad_producer_version must be 1"));
    }
    let amount = req_positive_u32(map, "amount")?;
    let recipient = match req_str(map, "subjects")? {
        "controller" => {
            if has_rad_version {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "subjects",
                        "counter",
                        "amount",
                        "rad_producer_version",
                    ],
                )?;
            } else {
                require_exact_keys(map, &["op", "source", "subjects", "counter", "amount"])?;
            }
            RecipientRef::Controller
        }
        "each-opponent" => {
            if has_rad_version {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "subjects",
                        "counter",
                        "amount",
                        "rad_producer_version",
                    ],
                )?;
            } else {
                require_exact_keys(map, &["op", "source", "subjects", "counter", "amount"])?;
            }
            RecipientRef::Opponents
        }
        "each-player" => {
            if has_rad_version {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "subjects",
                        "counter",
                        "amount",
                        "rad_producer_version",
                    ],
                )?;
            } else {
                require_exact_keys(map, &["op", "source", "subjects", "counter", "amount"])?;
            }
            RecipientRef::AllPlayers
        }
        "target" => {
            if has_rad_version {
                require_exact_keys(
                    map,
                    &[
                        "op",
                        "source",
                        "subjects",
                        "counter",
                        "amount",
                        "target",
                        "rad_producer_version",
                    ],
                )?;
            } else {
                require_exact_keys(
                    map,
                    &["op", "source", "subjects", "counter", "amount", "target"],
                )?;
            }
            if str_field(map, "target") != Some("$target.0")
                || !matches!(
                    targets,
                    [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
                )
            {
                return Err(err(
                    "place_player_counters target requires `$target.0` bound to a player target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        other => {
            return Err(err(format!(
                "place_player_counters has unsupported subjects `{other}`"
            )));
        }
    };
    Ok(Operation::PlacePlayerCounters {
        recipient,
        counter,
        amount,
    })
}

pub fn lower_graveyard_exile_counter_growth(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::{AbilityKind, TriggerEvent};
    use np_card_program::event_spec::{Cardinality, Subscription, Timing};
    let ability = ctx.current_ability.ok_or_else(|| err("graveyard exile counters lack observation"))?;
    if !targets.is_empty()
        || map != serde_json::json!({
            "op":"rakshasa_vizier_graveyard_exile_growth", "player":"$controller", "version":1
        }).as_object().unwrap()
        || !matches!(hooks.lower_trigger(ctx, ability)?,
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                timing: Timing::LeaveGraveyard {
                    destination: Some(Zone::Exile), ..
                }, cardinality: Cardinality::OneOrMore, ..
            }) }))
    {
        return Err(err("graveyard exile counters require the sealed exile cohort"));
    }
    Ok(Operation::CounterSourceByArrivalCount)
}

pub fn lower_remove_chosen_counter(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6
        || str_field(map, "op") != Some("remove_chosen_counter")
        || str_field(map, "source") != Some("$source")
        || str_field(map, "card") != Some("$target.0")
        || !is_permanent_target_list(targets)
        || !has_all_caps(ctx, &["counter.removal.chosen_kind", "counter.removal.fixed_effect",
            "target.revalidate_resolution"])
    {
        return Err(err("chosen counter removal requires one permanent target"));
    }
    let up_to_three = match map.get("schema_version").and_then(Value::as_u64) {
        Some(1) => {
            require_exact_keys(map, &["op","card","source","schema_version"])?;
            false
        }
        Some(2) if map.get("maximum").and_then(Value::as_u64) == Some(3)
            && ctx.has_capability("counter.removal.chosen_bounded_quantities") => {
            require_exact_keys(map, &["op","card","source","schema_version","maximum"])?;
            true
        }
        _ => return Err(err("unrecognized chosen counter removal bound")),
    };
    Ok(Operation::RemoveChosenCounters { target: 0, up_to_three })
}

pub fn has_optional_creature_counter_removal(ability: &np_lowering_input::input::AbilityIR) -> bool {
    use serde_json::json;
    (ability.event.as_str(), ability.active_zone.as_str()) == ("permanent.enter.self", "battlefield")
        && ability.target_schema.as_ref() == Some(&json!({
            "categories":["permanent"],"types_any":["creature"],"zones":["battlefield"],"up_to":1
        }))
        && ability.effects == [json!({"op":"remove_all_counters","source":"$source","card":"$target.0"})]
        && ["counter.removal.all_effect","counter.removal.optional_target_all_effect","target.revalidate_resolution"]
            .into_iter().all(|capability| ability.has_capability(capability))
}

pub fn lower_optional_creature_counter_removal(
    ctx: &LoweringContext<'_>, effect: &Value, targets: &[TargetRequirement],
    groups: &[np_card_program::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::action_targets::TargetGroup;
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.current_mode.is_some()
        || ctx.current_instruction_index != Some(0) || ctx.has_instruction_children()
        || groups != [TargetGroup::optional_creature_counter_removal()]
        || !ctx.current_ability.is_some_and(|ability|
            has_optional_creature_counter_removal(ability) && ability.effects.first() == Some(effect))
    {
        return Err(err("optional counter removal requires its exact entry creature group"));
    }
    Ok(Operation::RemoveAllTargetCounters { target: 0, counter: None })
}

pub fn lower_remove_all_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("remove_all_counters requires schema version 6+"));
    }
    let _ = require_ability(ctx)?;
    if !ctx.has_capability("counter.removal.all_effect") {
        return Err(err(
            "remove_all_counters lacks counter.removal.all_effect capability",
        ));
    }
    if str_field(map, "card") == Some("$source.zone_object") {
        require_exact_keys(map, &["op", "source", "card", "counter", "schema_version"])?;
        if str_field(map, "source") != Some("$source")
            || map["schema_version"].as_u64() != Some(2)
            || !targets.is_empty()
            || !ctx.has_capability("counter.removal.all_named_source_effect")
            || !matches!(require_ability(ctx)?.event.as_str(), "step.begin" | "damage.dealt.self")
            || require_ability(ctx)?.active_zone != "battlefield"
        {
            return Err(err("named source counter removal requires its checked battlefield trigger"));
        }
        return Ok(Operation::RemoveAllSourceCounters {
            counter: lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?,
        });
    }
    if map.contains_key("card") {
        if str_field(map, "source") != Some("$source")
            || str_field(map, "card") != Some("$target.0")
            || !is_permanent_target_list(targets)
            || !ctx.has_capability("target.revalidate_resolution")
            || ctx.has_capability("counter.removal.optional_target_all_effect")
        {
            return Err(err("counter removal requires one mandatory permanent target"));
        }
        let counter = if map.contains_key("counter") {
            require_exact_keys(map, &["op", "source", "card", "counter", "schema_version"])?;
            if !ctx.has_capability("counter.removal.all_named_target_effect")
                || map["schema_version"].as_u64() != Some(3)
                || str_field(map, "counter") != Some("-1/-1")
            {
                return Err(err("unsupported named counter removal on a target"));
            }
            Some(lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?)
        } else {
            require_exact_keys(map, &["op", "source", "card"])?;
            None
        };
        return Ok(Operation::RemoveAllTargetCounters { target: 0, counter });
    }
    if str_field(map, "source") != Some("$source") || !targets.is_empty() {
        return Err(err(
            "remove_all_counters requires untargeted `$source` binding",
        ));
    }

    if map.contains_key("opponents_lose_all_counters_version") {
        require_exact_keys(map, &["op", "source", "opponents_lose_all_counters_version"])?;
        let printed = ctx.current_mode.and_then(|mode| ctx.face.and_then(|face| {
            face.oracle_text.lines()
                .filter_map(|line| line.trim_start().strip_prefix("• "))
                .nth(usize::from(mode))
        }));
        if !is_spell_source(ctx) || ctx.has_instruction_children()
            || ctx.current_instruction_index != Some(0)
            || !ctx.has_capability("counter.removal.opponents_all_kinds")
            || map["opponents_lose_all_counters_version"].as_u64() != Some(1)
            || printed != Some("Each opponent loses all counters.")
        {
            return Err(err("opponent counter sweep requires its exact printed mode"));
        }
        return Ok(Operation::RemoveAllOpponentPlayerCounters);
    }

    // Named counter sweep (e.g. Oblivion Stone ab2: counter = "fate").
    if map.contains_key("all_permanents_named_version") {
        require_exact_keys(
            map,
            &["op", "source", "all_permanents_named_version", "counter"],
        )?;
        if as_u16(&map["all_permanents_named_version"]) != Some(1) {
            return Err(err("named remove_all_counters requires version 1"));
        }
        let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;
        return Ok(Operation::RemoveAllCounters {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            counter: Some(kind),
        });
    }

    if map.contains_key("all_permanents_then_token_exile_version") {
        require_exact_keys(map, &["op", "source", "all_permanents_then_token_exile_version"])?;
        if map["all_permanents_then_token_exile_version"].as_u64() != Some(1)
            || !is_spell_source(ctx)
            || !ctx.has_capability("zone.move.fixed_public_set")
        {
            return Err(err("counter sweep and token exile requires a checked untargeted spell"));
        }
        use np_card_program::artifacts::instruction::{
            PublicZoneRelationAxis, PublicZoneSeatScope, PublicZoneSelection,
        };
        let battlefield = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        };
        return Ok(Operation::Sequence {
            body: vec![
                Operation::RemoveAllCounters {
                    predicate: battlefield.clone(),
                    counter: None,
                },
                Operation::MovePublicZoneSet {
                    selection: PublicZoneSelection::Filtered {
                        origin: Zone::Battlefield,
                        destination: Zone::Exile,
                        axis: PublicZoneRelationAxis::Controller,
                        scope: PublicZoneSeatScope::Any,
                        exclude_source: false,
                        predicate: ObjectPredicate { token: Some(true), ..battlefield },
                        battlefield_controller: None,
                        battlefield_tapped: false,
                    },
                },
            ],
        });
    }

    require_exact_keys(map, &["op", "source", "predicate"])?;
    let predicate = lower_object_predicate_ext(
        &map["predicate"],
        Some(&[Zone::Battlefield]),
        None,
        None,
        ctx.schema_version,
        ctx.schema_version >= 6,
        ctx.schema_version >= 6,
        false,
    )?;
    Ok(Operation::RemoveAllCounters {
        predicate,
        counter: None,
    })
}

/// A slot-zero mana value is valid only as the follower of the matching
/// destroy operation. Its ordinary lowering owns the regeneration policy.
fn destroy_token_quantity(
    ctx: &LoweringContext<'_>,
    targets: &[TargetRequirement],
    map: &Map<String, Value>,
    quantity: &Value,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<AmountExpr> {
    use serde_json::json;
    if quantity.get("origin").and_then(Value::as_str) != Some("target_characteristic") {
        return hooks.lower_batch_amount(ctx, quantity, "quantity");
    }
    let bad = || err("token target mana value needs an adjacent matching destruction or exile");
    let ability = ctx.current_ability.ok_or_else(bad)?;
    let [movement, create] = ability.effects.as_slice() else { return Err(bad()) };
    let destroy = ctx.has_capability("resolution.effect_program.destroy_target_mana_value_tokens")
        && (movement == &json!({"op":"destroy","card":"$target.0"})
            || movement == &json!({"op":"destroy","card":"$target.0","regeneration_prohibited":true}));
    let exile = ctx.has_capability("resolution.effect_program.exile_target_mana_value_tokens")
        && ctx.has_capability("permanent.exile.effect")
        && movement == &json!({"op":"exile_permanent","card":"$target.0"});
    if ctx.schema_version < 6 || !is_spell_source(ctx) || !is_permanent_target_list(targets)
        || ctx.instruction_child_depth != 0 || ctx.current_instruction_index != Some(1)
        || !(destroy || exile)
        || create.as_object() != Some(map) || str_field(map, "controller") != Some("$controller")
        || str_field(map, "op") != Some("create_token") || map.get("quantity") != Some(quantity)
        || quantity != &json!({
            "kind":"scalar_effect_amount","origin":"target_characteristic","schema_version":1,
            "binding_id":null,"coefficient":1,"history_fact":null,"characteristic":"mana_value"
        })
    {
        return Err(bad());
    }
    (hooks.lower_dynamic_amount)(ctx, targets, quantity, "token.quantity")
}

pub fn lower_exile_time_counter_token(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::{AbilityKind, TriggerEvent};
    use np_card_program::event_spec::{SourceRoster, Subscription, Timing};
    let ability = require_ability(ctx)?;
    if !targets.is_empty() || ctx.has_instruction_children()
        || ability.effects.len() != 1 || ability.effects[0].as_object() != Some(map)
        || !ctx.has_capability("trigger.exile_time_removed.create_dinosaur_token")
        || !ctx.has_capability("token.creation.fixed_definition")
        || !matches!(hooks.lower_trigger(ctx, ability)?,
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Exile, timing: Timing::CounterRemoved { exile_source: true, .. }, ..
            }) }))
        || serde_json::json!({
            "op":"p2_b2_23_dinosaurs_token","p2_b2_23_version":1,"name":"Dinosaur Token","quantity":1,
            "characteristics":{"colors":["R","W"],"keywords":["Flying","Haste"],"power":"2","toughness":"2",
                "type_line":"Token Creature — Dinosaur"}
        }).as_object() != Some(map)
    {
        return Err(err("Exile time-counter token requires the exact source, result, and counter receipt"));
    }
    let mut normalized = map.clone();
    normalized.remove("p2_b2_23_version");
    normalized.insert("op".into(), serde_json::json!("create_token"));
    normalized.insert("controller".into(), serde_json::json!("$controller"));
    normalized.get_mut("characteristics").and_then(Value::as_object_mut)
        .ok_or_else(|| err("exile time-counter token lacks its fixed characteristics"))?
        .insert("literal_token_name_version".into(), Value::from(1));
    lower_create_token(ctx, &normalized, targets, derivatives, hooks)
}

pub fn lower_announced_opponent_count_tokens(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    flat: &[TargetRequirement],
    groups: &[np_card_program::artifacts::action_targets::TargetGroup],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::action_targets::TargetCount;
    use serde_json::json;
    let [group] = groups else { return Err(err("token count requires one opponent group")); };
    let ability = require_ability(ctx)?;
    require_exact_keys(map, &["op", "controller", "name", "characteristics", "quantity"])?;
    if ctx.schema_version < 6 || !is_spell_source(ctx) || !flat.is_empty()
        || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || !matches!(ability.effects.as_slice(), [sole] if sole.as_object() == Some(map))
        || group.id.0 != 0 || group.division.is_some() || group.division_spec.is_some()
        || group.count != (TargetCount::AnyNumber { minimum: 0 })
        || group.requirement != TargetRequirement::OpponentPlayer
        || str_field(map, "controller") != Some("$controller")
        || map["quantity"] != json!({"kind":"selected_opponent_creature_count","schema_version":1})
        || !has_all_caps(ctx, &["quantity_expression.public_query_effect_amount",
            "target.cardinality.any_number", "target.revalidate_resolution",
            "token.creation.fixed_definition", "token.creation.selected_opponent_creature_count"])
        || !hooks.lower_spell_cost(ctx, ability)?
            .is_some_and(|cost| cost.per_target_mana.is_some())
    {
        return Err(err("token count requires the exact priced announced opponent group"));
    }
    let mut fixed = map.clone();
    fixed.insert("quantity".into(), json!(1));
    let id = register_token(derivatives, hooks.lower_fixed_token(ctx, &Value::Object(fixed))?);
    Ok(Operation::CreateTokenAmount {
        token: id,
        amount: AmountExpr::Captured(BoundAmountRef::AnnouncedOpponentsCreatureCount),
        recipient: None,
        tapped: false,
        attacking: false,
        cleanup: None,
    })
}

mod experience_tokens;

fn lower_token_stat_with_paired_death_history(
    ctx: &LoweringContext<'_>,
    targets: &[TargetRequirement],
    raw: &Value,
    paired: Option<&Value>,
    label: &str,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<AmountExpr> {
    if ctx.schema_version >= 6 && is_spell_source(ctx) && targets.is_empty()
        && paired == Some(raw) && ctx.has_capability("quantity_expression.declared_effect_amount")
        && raw.get("history_fact").and_then(Value::as_str) == Some("creatures_died")
        && let Some(ability) = ctx.current_ability && let Some(line) = ability.source_line()
        && let Some(face) = ctx.face
        && let Some(binding) = np_lower_queries::quantities::amount_binding_id(raw)?
        && let Some(hash) = binding.strip_prefix(&format!("{}:{}:n{line}:scalar:x:", face.face_id, face.face_id))
        && hash.len() == 24 && hash.bytes().all(|byte| byte.is_ascii_digit() || matches!(byte, b'a'..=b'f'))
        && let Some(printed) = face.oracle_text.lines().nth(line.saturating_sub(1) as usize)
        && printed.contains("where X is the number of creatures that died this turn")
    {
        // Both stats consume the one checked local X identity. The history
        // reader itself receives an unbound scalar query.
        let mut quantity = raw.clone();
        quantity["binding_id"] = Value::Null;
        return np_lower_queries::quantities::lower_amount(&quantity, ctx.schema_version);
    }
    (hooks.lower_dynamic_amount)(ctx, targets, raw, label)
}

fn lower_source_counter_threshold_tokens(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    use serde_json::json;
    let invalid = || err("threshold token quantity requires its original counter placement and artifact entry");
    let ability = require_ability(ctx)?;
    let [counter_op, token_op] = ability.effects.as_slice() else { return Err(invalid()); };
    let condition = json!({"all":[{"field":"controller","op":"eq","value":"$source.controller"},
        {"field":"token","op":"eq","value":false}]});
    let quantity = req_field(map, "quantity")?;
    let name = quantity["count"]["counter_name"].as_str().ok_or_else(invalid)?;
    let minimum = support::as_positive_u32(&quantity["minimum"]).ok_or_else(invalid)?;
    let counter = lower_counter_kind(name, ctx.schema_version)?;
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.has_instruction_children()
        || ctx.current_mode.is_some() || ctx.current_instruction_index != Some(1)
        || ability.event != "artifact.enter" || ability.active_zone != "battlefield"
        || ability.target_schema.is_some() || ability.trigger_limit.is_some()
        || ability.event_condition.as_ref() != Some(&condition) || token_op.as_object() != Some(map)
        || !has_all_caps(ctx, &["counter.producer.fixed_effect", "quantity_expression.scalar_effect_amount",
            "token.creation.fixed_definition", "token.creation.quantity_replacement",
            "trigger.event.normalized_zone_change", "trigger.placement.apnap"])
        || counter_op != &json!({"op":"place_counters", "card":"$source.zone_object",
            "source":"$source", "counter":name, "amount":1})
        || quantity != &json!({"schema_version":1, "kind":"source_counter_token_threshold",
            "below":1, "at_least":2, "minimum":minimum, "count":{
                "binding_id":null, "characteristic":null, "coefficient":1, "counter_name":name,
                "history_fact":null, "kind":"scalar_effect_amount", "origin":"source_characteristic", "schema_version":2
            }})
        || str_field(map, "controller") != Some("$controller")
    {
        return Err(invalid());
    }
    let mut fixed = map.clone();
    fixed.insert("quantity".into(), Value::from(1));
    let token = register_token(derivatives, hooks.lower_fixed_token(ctx, &Value::Object(fixed))?);
    Ok(Operation::CreateTokenBySourceCounterThreshold { token, counter, minimum })
}

pub fn lower_create_token(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    if map.contains_key("source_death_power_tokens") {
        return (hooks.lower_death_power_tokens)(ctx, map, targets, derivatives);
    }
    if map.get("quantity").and_then(|quantity| quantity.get("combat_d20_token_count_version")).is_some() {
        return (hooks.lower_die_token_triggers)(ctx, map, targets, derivatives);
    }
    if map.get("quantity").and_then(|quantity| quantity.get("kind")).and_then(Value::as_str)
        == Some("target_player_public_query_amount")
    {
        return modal_creature_count::lower(ctx, map, targets, derivatives, hooks);
    }
    if map.get("quantity").and_then(|quantity| quantity.get("kind")).and_then(Value::as_str)
        == Some("paid_creature_toughness_food_quantity")
    {
        return token_batch::lower_paid_creature_food(ctx, map, targets, derivatives, hooks);
    }
    if map.get("quantity").and_then(|quantity| quantity.get("kind")).and_then(Value::as_str)
        == Some("damaged_player_artifact_treasures")
    {
        return damage_recipient_tokens::lower_artifact_treasures(ctx, map, targets, derivatives, hooks);
    }
    if map.get("quantity").and_then(|quantity| quantity.get("kind")).and_then(Value::as_str)
        == Some("source_counter_token_threshold")
    {
        return lower_source_counter_threshold_tokens(ctx, map, targets, derivatives, hooks);
    }
    if map.contains_key("controller_experience_token_quantity") {
        return experience_tokens::lower(ctx, map, targets, derivatives, hooks);
    }
    if map.contains_key("cast_spell_all_colors_bonus_version") {
        let ability = require_ability(ctx)?;
        let condition = serde_json::json!({"all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "colors", "op": "count_gte", "value": 2}
        ]});
        if ctx.schema_version < 6 || !targets.is_empty() || ctx.has_instruction_children()
            || ctx.current_mode.is_some() || ctx.current_instruction_index != Some(1)
            || ability.event != "spell.cast" || ability.active_zone != "battlefield"
            || ability.target_schema.is_some() || ability.trigger_limit.is_some()
            || ability.event_condition.as_ref() != Some(&condition)
            || ability.effects.len() != 2 || ability.effects[1].as_object() != Some(map)
            || ability.effects[0] != serde_json::json!({"op": "scry", "player": "$controller", "count": 1})
            || !has_all_caps(ctx, &["token.creation.fixed_definition", "trigger.spell_cast.multicolored_scry_all_colors_token",
                "trigger.event.normalized_spell_cast", "trigger.placement.apnap"])
            || map["cast_spell_all_colors_bonus_version"].as_u64() != Some(1)
            || map["quantity"].as_u64() != Some(1)
            || str_field(map, "controller") != Some("$controller")
        {
            return Err(err("all-colors token requires its exact untargeted multicolored cast trigger"));
        }
        let mut normalized = map.clone();
        normalized.remove("cast_spell_all_colors_bonus_version");
        let token = hooks.lower_fixed_token(ctx, &Value::Object(normalized))?;
        return Ok(Operation::CreateTokenIfCastSpellAllColors {
            token: register_token(derivatives, token),
        });
    }
    if map.contains_key("attacker_declared_defender_token_version") {
        return declared_attack_tokens::mandatory(ctx, map, targets, derivatives, hooks);
    }
    if map.contains_key("attacking_opponent_token_version") {
        use serde_json::json;
        let invalid = || err("attack token requires the exact directly attacked player pair");
        let ability = ctx.current_ability.ok_or_else(invalid)?;
        let [first, second] = ability.effects.as_slice() else { return Err(invalid()) };
        let version = map["attacking_opponent_token_version"].as_u64();
        let expected = match version {
            Some(1) if ability.has_capability("mana.activated.fixed_output") => json!({"characteristics":{"activated_ability_profile":"sac_any_color_mana_v1","display_text":"Sacrifice this token: Add one mana of any color.","literal_token_name_version":1,"type_line":"Token Artifact \u{2014} Gold"},"controller":"$controller","name":"Gold Token","op":"create_token","quantity":1}),
            Some(2) => json!({"characteristics":{"colors":["B"],"literal_token_name_version":1,"power":"2","toughness":"2","type_line":"Token Creature \u{2014} Zombie"},"controller":"$controller","name":"Zombie Token","op":"create_token","quantity":1}),
            _ => return Err(invalid()),
        };
        let mut plain = map.clone();
        plain.remove("attacking_opponent_token_version");
        if ctx.schema_version < 6 || !targets.is_empty()
            || ctx.current_instruction_index != Some(1) || ctx.instruction_child_depth != 0
            || ability.event != "combat.player_attacked" || ability.active_zone != "battlefield"
            || ability.target_schema.is_some() || ability.cost_schema.is_some()
            || !ability.handlers.is_empty() || !ability.modes.is_empty() || ability.trigger_limit.is_some()
            || ability.event_condition.as_ref() != Some(&json!({
                "field":"source_attached_player","op":"eq","value":"$context.defender"
            }))
            || !["token.creation.attacked_player_attacking_opponent","token.creation.fixed_definition",
                "trigger.effect.fixed_event","trigger.event.direct_player_attack",
                "trigger.event.normalized_public_action","trigger.placement.apnap"].iter()
                    .all(|cap| ability.has_capability(cap))
            || first != &expected || Value::Object(plain) != expected || second.as_object() != Some(map)
        {
            return Err(invalid());
        }
        let token = register_token(derivatives, hooks.lower_fixed_token(ctx, first)?);
        return Ok(Operation::CreateAttackingOpponentToken { token });
    }
    if map.contains_key("total_rad_counters_version") {
        let ab = require_ability(ctx)?;
        if ctx.schema_version < 6 || !targets.is_empty() || !ab.event.starts_with("saga.chapter.")
            || ab.active_zone != "battlefield" || ab.effects.len()!=1 || ab.effects[0].as_object()!=Some(map)
            || !has_all_caps(ctx, &[
                "counter.producer.saga_lore", "saga.chapter.tokens_equal_total_player_rad_counters",
                "token.creation.fixed_definition", "variant.rad.inherent_resolution",
            ]) || map["total_rad_counters_version"].as_u64() != Some(1)
            || map.get("quantity").and_then(Value::as_u64) != Some(0)
            || map.get("characteristics").and_then(|c| c.get("literal_token_name_version")).is_some()
        {
            return Err(err("rad token quantity requires an exact Saga counter marker"));
        }
        let mut raw = Value::Object(map.clone());
        raw.as_object_mut().unwrap().remove("total_rad_counters_version");
        raw["quantity"] = Value::from(1);
        raw["characteristics"].as_object_mut().ok_or_else(|| err("rad token lacks characteristics"))?
            .insert("literal_token_name_version".into(), Value::from(1));
        let token = hooks.lower_fixed_token(ctx,&raw)?;
        return Ok(Operation::CreateTokensForPlayerTotals {
            token: register_token(derivatives,token),
            measure: np_card_program::artifacts::instruction::TokenPlayerMeasure::TotalRadCounters,
        });
    }
    if map.contains_key("copy_recipient_binding") {
        require_exact_keys(map, &["op","controller","quantity","copy_spec","copy_recipient_binding"])?;
        if ctx.schema_version < 6 || !is_spell_source(ctx)
            || !has_all_caps(ctx,&["token.creation.target_player_copy","token.creation.fixed_copy",
                "target.revalidate_resolution","copy.card.retained_snapshot"])
            || str_field(map,"controller") != Some("$target.0")
            || map["quantity"].as_u64() != Some(1)
            || map["copy_recipient_binding"] != serde_json::json!({
                "copy_index":1,"recipient_index":0,"schema_version":1
            })
            || !matches!(targets, [TargetRequirement::Player, TargetRequirement::Object { predicate }]
                if predicate.controller == ControllerRelation::ContextController
                    && is_creature_target_list(&targets[1..]))
        {
            return Err(err("token copy requires an ordered player and controlled creature"));
        }
        let spec = parse_extended_copy_spec(&map["copy_spec"])?;
        if map["copy_spec"]["schema_version"].as_u64() != Some(1)
            || spec.origin != CopySpecOrigin::Target || spec.copy_exception.is_some()
            || spec.cleanup.is_some() || !spec.temporary_keywords.is_empty()
        {
            return Err(err("paired recipient copy is restricted to an unmodified target"));
        }
        return Ok(Operation::CreateTokenCopy {
            target: 1, amount: AmountExpr::Fixed(1),
            recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
            tapped:false, attacking:false, cleanup:None, origin:CopySpecOrigin::Target,
            copy_exception:None, temporary_keywords:Vec::new(), keyword_duration:None,
        });
    }
    if map.contains_key("aura_target_ref") {
        let armor = np_lower_tokens::tokens::lower_attached_armor(ctx,&Value::Object(map.clone()),targets)?;
        return Ok(Operation::CreateAttachedArmorToken { token:register_token(derivatives,armor), target:0 });
    }
    if map.contains_key("departure_plus_counter_mutagen_version") {
        let Some(ability) = ctx.current_ability else {
            return Err(err("counter token creation requires a departure ability"));
        };
        if ctx.schema_version < 6 || !targets.is_empty() || ability.event != "permanent.leave"
            || ability.active_zone != "battlefield"
            || !ability.has_capability("token.creation.controlled_departure_lki_plus_counters")
            || !ability.has_capability("token.ability.fixed_mutagen")
            || map.len() != 6 || map["departure_plus_counter_mutagen_version"].as_u64() != Some(1)
            || map.get("quantity").and_then(Value::as_u64) != Some(1)
            || map.get("characteristics").and_then(|c| c.get("activated_ability_profile"))
                .and_then(Value::as_str) != Some("one_tap_sac_target_counter_v1")
        {
            return Err(err("departure counter creation requires the exact unit token and receipt"));
        }
        let mut normalized = map.clone();
        normalized.remove("departure_plus_counter_mutagen_version");
        let definition = hooks.lower_fixed_token(ctx, &Value::Object(normalized))?;
        return Ok(Operation::CreateTokensForDepartureCounters {
            token: register_token(derivatives, definition),
        });
    }
    if str_field(map, "controller") == Some("$gift_recipient") {
        let Some(ability) = ctx.current_ability else { return Err(err("gift token lacks a trigger")); };
        if ctx.schema_version < 6 || !targets.is_empty() || ability.event != "permanent.enter.self"
            || ability.active_zone != "battlefield" || !ability.has_coverage("gift")
            || !ability.has_capability("casting.additional_cost.gift_card_spell")
            || ability.cost_schema != Some(serde_json::json!({"gift_permanent_promise":{"kind":"an Octopus","schema_version":1}}))
            || ability.event_condition != Some(serde_json::json!({"field":"gift_cost_paid","op":"truthy","value":true}))
            || map.len() != 5 || map.get("quantity").and_then(Value::as_u64) != Some(1)
            || map.get("characteristics") != Some(&serde_json::json!({
                "colors":["U"],"literal_token_name_version":1,"power":"8","toughness":"8",
                "type_line":"Token Creature — Octopus"
            }))
        {
            return Err(err("permanent gift requires the exact promised token and cost"));
        }
        let mut normalized = map.clone();
        normalized.insert("controller".into(), Value::String("$controller".into()));
        let definition = hooks.lower_fixed_token(ctx, &Value::Object(normalized))?;
        return Ok(Operation::CreatePromisedToken { token: register_token(derivatives, definition) });
    }
    // Copy-token creation (V6): {"op": "create_token", "controller": "$controller",
    // "quantity": <int|expr>, "copy_of": "$target.0", [tapped, attacking, cleanup]}.
    if is_token_copy_effect(map) {
        if ctx.schema_version < 6 {
            return Err(err("copy-token creation requires schema version 6+"));
        }
        if targets.len() != 1 {
            return Err(err("copy-token creation requires exactly one target"));
        }
        let mut normalized = map.clone();
        let (tapped, attacking, cleanup) =
            extract_token_creation_options(&mut normalized, ctx.schema_version)?;
        let copy_of = validate_token_copy_effect(&normalized)?;
        if copy_of != "$target.0" {
            return Err(err(format!(
                "copy-token `copy_of` must be `$target.0`, got `{copy_of}`"
            )));
        }
        let qty = req_field(&normalized, "quantity")?;
        let amount = if qty.is_object() {
            hooks.lower_batch_amount(ctx, qty, "quantity")?
        } else {
            let count = qty
                .as_u64()
                .and_then(|v| if v > 0 { i32::try_from(v).ok() } else { None })
                .ok_or_else(|| err("copy-token quantity must be a positive i32"))?;
            AmountExpr::Fixed(count)
        };
        return Ok(Operation::CreateTokenCopy {
            target: 0,
            amount,
            recipient: None,
            tapped,
            attacking,
            cleanup,
            origin: CopySpecOrigin::Target,
            copy_exception: None,
            temporary_keywords: Vec::new(),
            keyword_duration: None,
        });
    }

    // Extended `copy_spec` token copy (V6): supports schema_version 1/6/9,
    // source/target/graveyard_target origins, closed CR 707.9 exceptions, and temporary keywords.
    if map.contains_key("copy_spec") {
        // Wave 8: origin-aware arity (unlocks `CopySpecOrigin::Source` with 0 targets).
        // Preserve existing dynamic `quantity` object support for targeted copies.
        if !map.get("quantity").is_some_and(Value::is_object) {
            return np_lower_tokens::tokens::copy_source::lower_create_token_copy_spec(
                ctx,
                map,
                targets,
                derivatives,
            );
        }
        if ctx.schema_version < 6 {
            return Err(err("copy-token creation requires schema version 6+"));
        }
        if targets.len() != 1 {
            return Err(err("copy-token creation requires exactly one target"));
        }
        let mut normalized = map.clone();
        let (tapped, attacking, opt_cleanup) =
            extract_token_creation_options(&mut normalized, ctx.schema_version)?;
        require_exact_keys(&normalized, &["op", "controller", "quantity", "copy_spec"])?;
        if str_field(&normalized, "controller") != Some("$controller") {
            return Err(err("copy-token `copy_spec` requires `$controller`"));
        }
        let parsed = parse_extended_copy_spec(&normalized["copy_spec"])?;
        let cleanup = merge_copy_spec_cleanup(opt_cleanup, parsed.cleanup)?;
        let keyword_duration = parsed.effective_keyword_duration();
        let qty = req_field(&normalized, "quantity")?;
        let amount = if qty.is_object() {
            hooks.lower_batch_amount(ctx, qty, "quantity")?
        } else {
            let count = qty
                .as_u64()
                .and_then(|v| if v > 0 { i32::try_from(v).ok() } else { None })
                .ok_or_else(|| err("copy-token quantity must be a positive i32"))?;
            AmountExpr::Fixed(count)
        };
        return Ok(Operation::CreateTokenCopy {
            target: 0,
            amount,
            recipient: None,
            tapped,
            attacking,
            cleanup,
            origin: parsed.origin,
            copy_exception: parsed.copy_exception,
            temporary_keywords: parsed.temporary_keywords,
            keyword_duration,
        });
    }

    // A following token instruction belongs to the actual caster, regardless
    // of whether the independent counter instruction succeeded.
    let (recipient, strip_target_key) = if str_field(map, "controller") == Some("$context.player") {
        let ability = require_ability(ctx)?;
        if ctx.schema_version < 6
            || !is_event_zone(ctx, "spell.cast", "battlefield")
            || ctx.current_instruction_index != Some(1) || ctx.has_instruction_children()
            || !targets.is_empty() || ability.target_schema.is_some()
            || ability.effects.len() != 2 || ability.effects[1].as_object() != Some(map)
            || ability.effects[0] != serde_json::json!({
                "op":"counter_stack_target","stack":"$context.stack"
            })
            || !has_all_caps(ctx, &[
                "resolution.effect.cast_event_counter_mana_value_birds",
                "stack.counter.cast_event_spell", "quantity_expression.cast_spell_mana_value",
                "quantity_expression.scalar_effect_amount", "token.creation.fixed_definition",
            ])
            || map.get("quantity") != Some(&serde_json::json!({
                "binding_id":null, "characteristic":"mana_value", "coefficient":1,
                "history_fact":null, "kind":"scalar_effect_amount",
                "origin":"committed_cast_spell_mana_value", "schema_version":8
            }))
        {
            return Err(err("event-caster tokens require their preceding committed-cast counter clause"));
        }
        require_exact_keys(map, &["op","quantity","characteristics","controller","name"])?;
        (Some(RecipientRef::ContextPlayer), false)
    } else if map.get("controller").is_some_and(|raw|
        raw == &serde_json::json!({"kind":"target_owner_information","index":0,"schema_version":1}))
    {
        let ab = require_ability(ctx)?;
        if ctx.schema_version < 6 || !is_graveyard_target_list(targets)
            || !has_all_caps(ctx, &["resolution.target_owner_information",
                "resolution.effect_program.target_recipient_result","card.exile.public_graveyard",
                "target.revalidate_resolution","token.creation.fixed_definition"])
            || ctx.current_instruction_index != Some(1) || ctx.has_instruction_children()
            || ab.effects.len() != 2 || ab.effects[1].as_object() != Some(map)
            || ab.effects[0] != serde_json::json!({"op":"exile_public_graveyard_card","card":"$target.0"})
            || map.get("quantity").and_then(Value::as_u64) != Some(1)
        {
            return Err(err("owner token requires the exact preceding graveyard exile"));
        }
        require_exact_keys(map,&["op","quantity","characteristics","controller","name"])?;
        (Some(RecipientRef::TargetOwner { slot: 0 }), false)
    } else if let Some(ctrl_obj) =
        map.get("controller").and_then(Value::as_object)
    {
        if ctx.schema_version < 3
            || !is_target_info_ref(ctrl_obj, "target_controller_information")
            || !is_permanent_target_list(targets)
            || !ctx.has_capability("resolution.target_controller_information")
        {
            return Err(err(
                "target-controller token lacks proved controller binding",
            ));
        }
        let ability = require_ability(ctx)?;
        let idx = ctx
            .current_instruction_index
            .ok_or_else(|| err("target-controller token requires an instruction index"))?;
        // The target-controller clause belongs to the selected mode. A sibling
        // mode cannot provide the departure operand.
        let effects = if let Some(mode) = ctx.current_mode {
            let mode_key = format!("mode_{}", usize::from(mode) + 1);
            ability.target_schema.as_ref()
                .and_then(|schema| schema.get("modes"))
                .and_then(|modes| modes.get(&mode_key))
                .and_then(|mode| mode.get("effects"))
                .and_then(Value::as_array)
                .ok_or_else(|| err("target-controller token lacks its authored mode"))?
        } else {
            &ability.effects
        };
        if idx == 0 || idx >= effects.len()
            || (ctx.current_mode.is_some() && effects[idx].as_object() != Some(map))
        {
            return Err(err("target-controller token lacks preceding removal"));
        }
        let prefix = effects[idx - 1]
            .as_object()
            .ok_or_else(|| err("preceding instruction must be an object"))?;
        let after_destroy = str_field(prefix, "op") == Some("destroy")
            && str_field(prefix, "card") == Some("$target.0");
        let after_exile =
            ctx.schema_version >= 6 && is_exile_permanent_target0(&effects[idx - 1]);
        if !after_destroy && !after_exile {
            return Err(err(
                "target-controller token lacks preceding destroy or V6 exile_permanent on `$target.0`",
            ));
        }
        if after_destroy {
            let _ = parse_regeneration(prefix)?;
        }
        (Some(RecipientRef::TargetController { slot: 0 }), false)
    } else if ctx.schema_version >= 6
        && str_field(map, "controller") == Some("$target.current_controller.0")
    {
        if targets.len() != 1 {
            return Err(err("target-controller token requires exactly one target"));
        }
        let ability = require_ability(ctx)?;
        let idx = ctx
            .current_instruction_index
            .ok_or_else(|| err("target-controller token requires an instruction index"))?;
        if idx >= ability.effects.len() {
            return Err(err(
                "target-controller token instruction index out of bounds",
            ));
        }
        // Inside `resolve_stack_counter_followup` / `counter_stack_followup` child body:
        // the enclosing effect at `idx` is the stack-counter op on `$target.0`.
        let inside_counter_followup = ctx.instruction_child_depth > 0
            && ability.effects[idx].as_object().is_some_and(|parent| {
                matches!(
                    str_field(parent, "op"),
                    Some(
                        "resolve_stack_counter_followup"
                            | "counter_stack_followup"
                            | "counter_spell"
                    )
                ) && (str_field(parent, "stack") == Some("$target.0")
                    || str_field(parent, "target") == Some("$target.0"))
            });
        // Or flat sequence immediately following a stack-counter or permanent-removal op on `$target.0`.
        let after_removal_or_counter = idx > 0
            && ability.effects[idx - 1].as_object().is_some_and(|prefix| {
                let is_counter = str_field(prefix, "op") == Some("counter_stack_target")
                    && str_field(prefix, "stack") == Some("$target.0");
                let is_destroy = str_field(prefix, "op") == Some("destroy")
                    && str_field(prefix, "card") == Some("$target.0");
                let is_exile = is_exile_permanent_target0(&ability.effects[idx - 1]);
                is_counter || is_destroy || is_exile
            });
        if !inside_counter_followup && !after_removal_or_counter {
            return Err(err(
                "target-controller token `$target.current_controller.0` lacks stack-counter or permanent-removal op on `$target.0`",
            ));
        }
        if !inside_counter_followup {
            if let Some(prefix) = ability.effects[idx - 1].as_object() {
                if str_field(prefix, "op") == Some("destroy") {
                    let _ = parse_regeneration(prefix)?;
                }
            }
        }
        (Some(RecipientRef::TargetController { slot: 0 }), false)
    } else if let Some((slot, from_target_key)) = (ctx.schema_version >= 6)
        .then(|| {
            if let Some(slot) = str_field(map, "controller").and_then(parse_target_slot_ref) {
                Some((slot, false))
            } else if !map.contains_key("controller") {
                str_field(map, "target")
                    .and_then(parse_target_slot_ref)
                    .map(|slot| (slot, true))
            } else {
                None
            }
        })
        .flatten()
    {
        if !matches!(
            targets.get(usize::from(slot)),
            Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
        ) {
            return Err(err(
                "targeted create_token requires a declared player or opponent target",
            ));
        }
        (Some(RecipientRef::AnnouncedTarget { slot }), from_target_key)
    } else {
        if !targets.is_empty() {
            let multi_independent = ctx.schema_version >= 6
                && str_field(map, "controller") == Some("$controller")
                && (ctx
                    .current_ability
                    .is_some_and(|ab| ab.effects.len() > 1 || ctx.instruction_child_depth > 0)
                    || (ctx.current_mode.is_some()
                        && ctx.current_instruction_index.is_some_and(|idx| idx > 0)))
                && !json_mentions_target(map);
            if !multi_independent {
                return Err(err("controller create_token does not accept targets"));
            }
        }
        (None, false)
    };

    // Normalize controller to "$controller" when deriving the token definition.
    let mut normalized = map.clone();
    if recipient.is_some() {
        if strip_target_key {
            normalized.remove("target");
        }
        normalized.insert(
            "controller".to_owned(),
            Value::String("$controller".to_owned()),
        );
    }

    // Temporary haste on the resulting objects is independent of an attack
    // requirement. Keep it out of the token's copiable characteristics.
    if map.contains_key("created_token_haste_version")
        && !map.contains_key("created_token_attack_this_combat")
    {
        if ctx.schema_version < 6
            || recipient.is_some()
            || str_field(map, "controller") != Some("$controller")
            || map["created_token_haste_version"].as_u64() != Some(1)
            || !has_all_caps(ctx, &[
                "token.creation.fixed_definition",
                "token.creation.fixed_temporary_haste",
                "continuous.resolution.fixed_keyword_zone_object",
            ])
        {
            return Err(err("temporary haste requires a fixed controller token and exact capabilities"));
        }
        let count = match map.get("quantity").and_then(as_u16) {
            Some(n @ 1..=2) => u32::from(n),
            _ => return Err(err("temporary haste requires a fixed one- or two-token batch")),
        };
        let cleanup = if let Some(raw) = normalized.remove("token_cleanup") {
            if !has_all_caps(ctx, &[
                "token.creation.fixed_definition_cleanup",
                "token.creation.fixed_haste_then_cleanup",
            ]) || raw != serde_json::json!({
                "kind": "created_token_cleanup", "schema_version": 1,
                "action": "sacrifice", "timing": "next_end_step"
            }) {
                return Err(err("unsupported temporary haste cleanup"));
            }
            Some(np_lower_tokens::tokens::parse_token_cleanup(&raw)?)
        } else {
            None
        };
        normalized.remove("created_token_haste_version");
        let token_def = hooks.lower_fixed_token(ctx, &Value::Object(normalized))?;
        if !token_def.card_types.contains(&np_card_program::artifacts::CardType::Creature) {
            return Err(err("temporary haste requires a creature token"));
        }
        let token = register_token(derivatives, token_def);
        return Ok(Operation::CreateTokenWithTemporaryHaste { token, count, cleanup });
    }

    // Attack-this-combat token creation (V5+).
    if ctx.schema_version >= 5
        && (map.contains_key("created_token_attack_this_combat")
            || map.contains_key("created_token_haste_version"))
    {
        let ability = require_ability(ctx)?;
        let condition_ok = ability.event_condition.as_ref().is_none_or(|cond| {
            cond == &serde_json::json!({
                "all": [
                    { "field": "player", "op": "eq", "value": "$source.controller" },
                    { "field": "step", "op": "eq", "value": "beginning_combat" },
                ]
            })
        });
        let checked_version = match map.get("created_token_attack_this_combat").and_then(as_u16) {
            Some(1) => map.get("created_token_haste_version").and_then(as_u16) == Some(1)
                && ctx.has_capability("token.creation.fixed_temporary_haste"),
            Some(2) => !map.contains_key("created_token_haste_version")
                && ability.event_condition.is_some() && targets.is_empty()
                && !ctx.has_instruction_children() && ctx.current_mode.is_none()
                && matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
                && has_all_caps(ctx, &["combat.declaration.typed_components", "token.creation.fixed_definition",
                    "trigger.effect.fixed_event", "trigger.placement.apnap"]),
            _ => false,
        };
        if !checked_version
            || map.get("quantity").and_then(as_u16) != Some(1)
            || !is_event_zone(ctx, "step.begin", "battlefield")
            || !condition_ok
            || !has_all_caps(
                ctx,
                &[
                    "token.creation.fixed_attack_this_combat",
                ],
            )
        {
            return Err(err(
                "attack-this-combat token lacks exact beginning-combat frame",
            ));
        }
        normalized.remove("created_token_attack_this_combat");
        normalized.remove("created_token_haste_version");
        let token_def = hooks.lower_fixed_token(ctx, &Value::Object(normalized))?;
        let token = register_token(derivatives, token_def);
        return Ok(Operation::CreateTokenAttackThisCombat { token });
    }

    // Extract operation-level entry/cleanup options (`tapped`, `attacking`, `cleanup`).
    let (tapped, attacking, cleanup) =
        extract_token_creation_options(&mut normalized, ctx.schema_version)?;

    // A sacrificed source no longer exists on the battlefield. Both stats
    // use the same declared X from its paid activation receipt.
    if let Some(power) = map.get("characteristics").and_then(|chars| chars.get("power"))
        && activated_x_amount(ctx, power)?
    {
        let ab = require_ability(ctx)?;
        let cost = ab.cost_schema.as_ref().ok_or_else(|| err("missing activation price"))?;
        if !targets.is_empty() || recipient.is_some() || tapped || attacking || cleanup.is_some()
            || cost.get("announced_x_symbols").and_then(Value::as_u64) != Some(1)
            || cost.get("tap_source").and_then(Value::as_bool) != Some(true)
            || cost.get("sacrifice_source").and_then(Value::as_bool) != Some(true)
            || !has_all_caps(ctx,&["activation.mana_cost.announced_x_source_sacrifice",
                "activation.source_zone_change.fixed","token.creation.fixed_definition"])
            || map["characteristics"].get("toughness") != Some(power)
            || map.get("quantity").and_then(Value::as_u64) != Some(1)
        {
            return Err(err("activated token requires the same X for both stats and its exact price"));
        }
        let mut raw = Value::Object(normalized);
        raw["characteristics"]["power"] = Value::String("0".into());
        raw["characteristics"]["toughness"] = Value::String("0".into());
        let token = hooks.lower_fixed_token(ctx,&raw)?;
        let x = AmountExpr::Captured(BoundAmountRef::AnnouncedX);
        return Ok(Operation::CreateTokenDynamicPT {
            token: register_token(derivatives,token), amount:AmountExpr::Fixed(1),
            power_expr:Some(x.clone()), toughness_expr:Some(x),
            recipient, tapped, attacking, cleanup,
        });
    }

    if map.get("characteristics").is_some_and(|chars| {
        chars["power"] == "$context.amount" || chars["toughness"] == "$context.amount"
    }) {
        let ability = require_ability(ctx)?;
        let condition = serde_json::json!({"all":[
            {"field":"source_controller","op":"eq","value":"$source.controller"},
            {"field":"target_kind","op":"eq","value":"player"},
            {"field":"combat","op":"truthy","value":true}
        ]});
        if ctx.schema_version < 6 || !targets.is_empty() || ctx.has_instruction_children()
            || ctx.current_mode.is_some() || ctx.current_instruction_index != Some(0)
            || ability.event != "damage.dealt.controlled_trample_combat_player"
            || ability.active_zone != "battlefield" || ability.event_condition.as_ref() != Some(&condition)
            || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
            || !has_all_caps(ctx, &["combat.damage.assignment.trample", "token.creation.fixed_definition",
                "trigger.event.controlled_trample_combat_damage_player_total"])
            || map["characteristics"]["power"] != "$context.amount"
            || map["characteristics"]["toughness"] != "$context.amount"
            || map["quantity"].as_u64() != Some(1)
            || str_field(map, "controller") != Some("$controller")
            || recipient.is_some() || tapped || attacking || cleanup.is_some()
        {
            return Err(err("damage-sized token needs the committed trample combat damage to one player"));
        }
        let mut raw = Value::Object(normalized);
        raw["characteristics"]["power"] = Value::String("0".into());
        raw["characteristics"]["toughness"] = Value::String("0".into());
        let token = hooks.lower_fixed_token(ctx, &raw)?;
        let amount = AmountExpr::Captured(BoundAmountRef::CommittedEventAmount);
        return Ok(Operation::CreateTokenDynamicPT {
            token: register_token(derivatives, token), amount: AmountExpr::Fixed(1),
            power_expr: Some(amount.clone()), toughness_expr: Some(amount),
            recipient: None, tapped: false, attacking: false, cleanup: None,
        });
    }

    // Dynamic power/toughness AmountExpr objects (V6+) lowered onto
    // `Operation::CreateTokenDynamicPT`, using placeholder "0" on TokenDefinition.
    let mut power_expr = None;
    let mut toughness_expr = None;
    if let Some(chars) = normalized
        .get_mut("characteristics")
        .and_then(Value::as_object_mut)
    {
        if let Some(val) = chars.get("power").filter(|v| v.is_object()).cloned() {
            if ctx.schema_version < 6 {
                return Err(err("dynamic token power requires schema version 6+"));
            }
            power_expr = Some(lower_token_stat_with_paired_death_history(
                ctx, targets, &val, chars.get("toughness"), "token.characteristics.power", hooks,
            )?);
            chars.insert("power".to_owned(), Value::String("0".to_owned()));
        }
        if let Some(val) = chars.get("toughness").filter(|v| v.is_object()).cloned() {
            if ctx.schema_version < 6 {
                return Err(err("dynamic token toughness requires schema version 6+"));
            }
            let printed_power = map.get("characteristics").and_then(|chars| chars.get("power"));
            toughness_expr = Some(lower_token_stat_with_paired_death_history(
                ctx, targets, &val, printed_power, "token.characteristics.toughness", hooks,
            )?);
            chars.insert("toughness".to_owned(), Value::String("0".to_owned()));
        }
    }

    // Dynamic quantity token creation (V3+).
    let quantity_val = req_field(map, "quantity")?;
    let discarded = ctx.schema_version >= 6
        && ctx.current_ability.is_some_and(|ab| ab.event == "card.discarded.batch")
        && ctx.has_capability("token.creation.controller_discard_batch")
        && targets.is_empty()
        && str_field(map, "controller") == Some("$controller")
        && quantity_val.as_str() == Some("$event.controller_discard_token_count");
    if quantity_val.is_object() || discarded {
        if ctx.schema_version < 3 {
            return Err(err("dynamic token quantity requires schema version 3+"));
        }
        let amount = if discarded {
            AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)
        } else if activated_x_amount(ctx, quantity_val)? {
            let price = require_ability(ctx)?.cost_schema.as_ref()
                .ok_or_else(|| err("activated token X lacks its declared price"))?;
            let sacrifice = price.get("sacrifice_source").and_then(Value::as_bool) == Some(true)
                && ctx.has_capability("activation.mana_cost.announced_x_source_sacrifice");
            let exile = price.get("exile_source").and_then(Value::as_bool) == Some(true)
                && price.get("announced_x_symbols").and_then(Value::as_u64) == Some(1)
                && ctx.has_capability("activation.mana_cost.announced_x_source_exile");
            if !targets.is_empty() || recipient.is_some() || power_expr.is_some() || toughness_expr.is_some()
                || tapped || attacking || cleanup.is_some() || sacrifice == exile
                || !has_all_caps(ctx, &[
                    "activation.source_zone_change.fixed", "token.creation.fixed_definition",
                ])
            {
                return Err(err("activated token X requires an untargeted and exact source payment"));
            }
            AmountExpr::Captured(BoundAmountRef::AnnouncedX)
        } else if quantity_val.get("origin").and_then(Value::as_str)
            == Some("committed_cast_spell_mana_value")
        {
            if !ctx.has_capability("quantity_expression.cast_spell_mana_value")
                || !targets.is_empty()
                || !matches!(recipient, None | Some(RecipientRef::ContextPlayer))
                || power_expr.is_some()
                || toughness_expr.is_some()
                || tapped || attacking || cleanup.is_some()
            {
                return Err(err("cast mana value requires plain untargeted controller tokens"));
            }
            let captured = (hooks.lower_dynamic_amount)(
                ctx, targets, quantity_val, "quantity",
            )?;
            if captured != AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue) {
                return Err(err("expected unadjusted committed cast mana value"));
            }
            captured
        } else {
            destroy_token_quantity(ctx, targets, map, quantity_val, hooks)?
        };
        normalized.insert("quantity".to_owned(), Value::from(1));
        let token_def = hooks.lower_fixed_token(ctx, &Value::Object(normalized))?;
        let token = register_token(derivatives, token_def);
        if power_expr.is_some() || toughness_expr.is_some() {
            return Ok(Operation::CreateTokenDynamicPT {
                token,
                amount,
                power_expr,
                toughness_expr,
                recipient,
                tapped,
                attacking,
                cleanup,
            });
        }
        return Ok(Operation::CreateTokenAmount {
            token,
            amount,
            recipient,
            tapped,
            attacking,
            cleanup,
        });
    }

    // Fixed creature, artifact creature (Germ), or predefined ability token
    // (Treasure, Gold, Food, Clue, Map, Shard).
    let count = quantity_val
        .as_u64()
        .and_then(|v| if v > 0 { u32::try_from(v).ok() } else { None })
        .ok_or_else(|| err("create_token quantity must be a positive u32"))?;
    let token_def = hooks.lower_fixed_token(ctx, &Value::Object(normalized))?;
    let token = register_token(derivatives, token_def);
    if power_expr.is_some() || toughness_expr.is_some() {
        let count_i32 = i32::try_from(count)
            .map_err(|_| err("create_token quantity exceeds i32 range"))?;
        return Ok(Operation::CreateTokenDynamicPT {
            token,
            amount: AmountExpr::Fixed(count_i32),
            power_expr,
            toughness_expr,
            recipient,
            tapped,
            attacking,
            cleanup,
        });
    }
    Ok(Operation::CreateToken {
        token,
        count,
        recipient,
        tapped,
        attacking,
        cleanup,
    })
}

fn is_attachable_equipment_face(ctx: &LoweringContext<'_>) -> bool {
    let Some(face) = ctx.face else {
        return false;
    };
    let (_, types, subtypes) = np_lowering_input::input::parse_type_line(&face.type_line);
    let has_equip_subtype = subtypes.iter().any(|s| s == "equipment")
        && !subtypes.iter().any(|s| s == "aura" || s == "fortification");
    let is_equipment = types.len() == 1 && types[0] == "artifact" && has_equip_subtype;
    let is_reconfigure = ctx.schema_version >= 6
        && types.iter().any(|t| t == "artifact")
        && types.iter().any(|t| t == "creature")
        && has_equip_subtype;
    is_equipment || is_reconfigure
}

pub fn lower_living_weapon(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6
        || !targets.is_empty()
        || !is_event_zone(ctx, "permanent.enter.self", "battlefield")
    {
        return Err(err(
            "create_token_then_attach_source requires V6 untargeted self-entry trigger",
        ));
    }
    require_exact_keys(
        map,
        &[
            "op",
            "schema_version",
            "source",
            "controller",
            "token",
            "token_mechanics",
        ],
    )?;
    let has_attach_keyword = ATTACH_TOKEN_CAPABILITIES
        .iter()
        .any(|cap| ctx.has_capability(cap));
    let is_plain_equipment_etb_token = !has_attach_keyword
        && ctx.schema_version >= 6
        && is_attachable_equipment_face(ctx)
        && ctx.has_capability("trigger.event.normalized_zone_change")
        && ctx.has_capability("trigger.placement.apnap");
    if as_u16(&map["schema_version"]) != Some(1)
        || str_field(map, "source") != Some("$source.zone_object")
        || str_field(map, "controller") != Some("$controller")
        || !has_all_caps(
            ctx,
            &[
                "attachment.action.fixed_source",
                "token.creation.fixed_definition",
            ],
        )
        || !(has_attach_keyword || is_plain_equipment_etb_token)
    {
        return Err(err(
            "Living Weapon / For Mirrodin! / Job Select lacks its exact source or capabilities",
        ));
    }
    let extra_mechanics: Vec<&str> = if has_attach_keyword {
        if !is_single_str_array(&map["token_mechanics"], "cr-111-tokens") {
            return Err(err(
                "Living Weapon / For Mirrodin! / Job Select needs its checked entry, fixed source and created recipient",
            ));
        }
        Vec::new()
    } else {
        let mechanics = map["token_mechanics"].as_array().ok_or_else(|| {
            err("Equipment token-entry trigger requires an array of token_mechanics")
        })?;
        let mut names = Vec::with_capacity(mechanics.len());
        let mut has_cr_111 = false;
        for entry in mechanics {
            let name = entry
                .as_str()
                .ok_or_else(|| err("Equipment token_mechanics entry must be a string"))?;
            if name == "cr-111-tokens" {
                has_cr_111 = true;
            } else {
                names.push(name);
            }
        }
        if !has_cr_111 {
            return Err(err(
                "Equipment token-entry trigger requires cr-111-tokens in token_mechanics",
            ));
        }
        names
    };
    let token_obj = map["token"]
        .as_object()
        .ok_or_else(|| err("Living Weapon token must be an object"))?;
    if as_u16(&token_obj["quantity"]) != Some(1)
        || str_field(token_obj, "controller") != Some("$controller")
    {
        return Err(err("Living Weapon requires one controller-owned token"));
    }
    let token_ctx = match ctx.current_instruction_index {
        Some(_) => *ctx,
        None => ctx.for_instruction(0),
    };
    let token_def = hooks.lower_fixed_token(&token_ctx, &map["token"])?;
    for mechanic in extra_mechanics {
        let covered = token_def.keywords.iter().any(|kw| {
            let label = kw.label();
            label.eq_ignore_ascii_case(mechanic)
                || label.to_ascii_lowercase().replace(' ', "-") == mechanic
        });
        if !covered {
            return Err(err(format!(
                "Equipment token-entry trigger token_mechanics entry {mechanic:?} is not represented on the lowered token"
            )));
        }
    }
    let token = register_token(derivatives, token_def);
    Ok(Operation::CreateTokenThenAttachSource { token })
}

pub fn lower_created_token_fights(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.effects.len() != 1
    {
        return Err(err(
            "created_token_fights requires one untargeted V6 resolving spell",
        ));
    }
    require_exact_keys(map, &["op", "created_token_fights", "token"])?;
    if as_u16(&map["created_token_fights"]) != Some(1)
        || !has_all_caps(
            ctx,
            &[
                "token.creation.fixed_opponent_fights",
                "damage.creature_power.fixed_interaction",
                "damage.batch.fixed_set",
                "damage.amount.positive",
                "damage.result.multitype_permanent",
                "token.creation.fixed_definition",
                "token.creation.quantity_replacement",
            ],
        )
    {
        return Err(err(
            "created_token_fights lacks required version or capabilities",
        ));
    }
    let token_spec = map["token"]
        .as_object()
        .ok_or_else(|| err("created_token_fights token must be an object"))?;
    require_exact_keys(token_spec, &["name", "characteristics"])?;
    let mut synth = Map::new();
    synth.insert("op".to_owned(), Value::String("create_token".to_owned()));
    synth.insert(
        "controller".to_owned(),
        Value::String("$controller".to_owned()),
    );
    synth.insert("quantity".to_owned(), Value::from(1));
    synth.insert("name".to_owned(), token_spec["name"].clone());
    synth.insert(
        "characteristics".to_owned(),
        token_spec["characteristics"].clone(),
    );
    let token_def = hooks.lower_fixed_token(ctx, &Value::Object(synth))?;
    let token = register_token(derivatives, token_def);
    Ok(Operation::CreateTokenFightOpponents { token })
}

pub fn lower_incubate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("incubate requires schema version 6+"));
    }
    if !targets.is_empty() {
        let ability = require_ability(ctx)?;
        let is_adjacent = is_spell_source(ctx) && !ctx.has_instruction_children()
            && ctx.current_mode.is_none() && ctx.current_instruction_index == Some(1)
            && is_creature_target_list(targets)
            && ctx.has_capability("resolution.effect_sequence.fixed_clauses")
            && ctx.has_capability("target.revalidate_resolution")
            && matches!(ability.effects.as_slice(), [exile, incubate]
                if exile == &serde_json::json!({"op":"exile_permanent","card":"$target.0"})
                    && incubate.as_object() == Some(map));
        if !is_adjacent {
            return Err(err("incubate does not accept targets outside an exact preceding exile"));
        }
    }
    let spec = parse_incubate_spec(&Value::Object(map.clone()), ctx.schema_version)?;
    if matches!(spec.amount, AmountExpr::Fixed(n) if n <= 0) {
        return Err(err("incubate amount must be positive"));
    }
    let op = Operation::Incubate {
        amount: spec.amount,
        repetitions: spec.repetitions,
    };
    op.validate().map_err(|e| err(e.detail))?;
    Ok(op)
}

pub fn lower_create_token_then_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "create_token_then_counters requires schema version 6+",
        ));
    }
    if map.get("schema_version").and_then(Value::as_u64) == Some(3) {
        require_exact_keys(map, &["op", "controller", "source", "schema_version", "token_mechanics", "token", "amount"])?;
        let ability = require_ability(ctx)?;
        let condition = serde_json::json!({"all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "end_step"}
        ]});
        if !targets.is_empty() || ctx.has_instruction_children() || ctx.current_mode.is_some()
            || ability.event != "step.begin" || ability.active_zone != "battlefield"
            || ability.event_condition.as_ref() != Some(&condition)
            || ability.effects.len() != 1 || ability.effects[0].as_object() != Some(map)
            || !has_all_caps(ctx, &["counter.placement.quantity_replacement", "counter.producer.fixed_effect",
                "quantity_expression.distinct_public_names", "token.creation.fixed_definition",
                "token.creation.post_creation_counter"])
            || str_field(map, "op") != Some("create_token_then_counters")
            || str_field(map, "source") != Some("$source")
            || str_field(map, "controller") != Some("$controller")
            || map["token_mechanics"] != serde_json::json!(["cr-111-tokens"])
            || map["amount"].as_u64() != Some(0)
            || map["token"]["quantity"].as_u64() != Some(1)
            || map["token"]["controller"].as_str() != Some("$controller")
        {
            return Err(err("distinct-name post-creation counters require the controller end-step token effect"));
        }
        let token = hooks.lower_fixed_token(ctx, &map["token"])?;
        use np_card_program::artifacts::quantity::{
            ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
        };
        let op = Operation::CreateTokenThenCounters {
            token: token.clone(),
            amount: AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Artifact],
                        controller: ControllerRelation::ContextController,
                        token: Some(true), ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::DistinctPublicNames,
                },
                read: ObjectRead::Current,
            },
        };
        op.validate().map_err(|error| err(error.detail))?;
        register_token(derivatives, token);
        return Ok(op);
    }
    let spec = hooks.parse_create_token_then_counters_spec(ctx, &Value::Object(map.clone()))?;
    if matches!(spec.amount, AmountExpr::Fixed(n) if n <= 0) {
        return Err(err(
            "create_token_then_counters counter amount must be positive",
        ));
    }
    if !spec.token.validate_for_pack(6) {
        return Err(err(
            "create_token_then_counters token definition failed v6 validation",
        ));
    }
    let _ = register_token(derivatives, spec.token.clone());
    let op = Operation::CreateTokenThenCounters {
        token: spec.token,
        amount: spec.amount,
    };
    op.validate().map_err(|e| err(e.detail))?;
    Ok(op)
}

#[cfg(test)]
mod damage_counter_tests {
    use super::*;
    use serde_json::json;
    #[test]
    #[ignore = "requires unextracted np-lowering::triggers::lower_trigger"]
    fn exile_time_counter_result_derives_the_exact_creature_token() {
        use np_card_program::artifacts::Keyword;
        let raw = json!({
            "op":"p2_b2_23_dinosaurs_token","p2_b2_23_version":1,"name":"Dinosaur Token","quantity":1,
            "characteristics":{"colors":["R","W"],"keywords":["Flying","Haste"],"power":"2","toughness":"2",
                "type_line":"Token Creature — Dinosaur"}
        });
        let (record, mut program) =
            super::support::make_ctx_data("counter.removed", "exile", None, vec![raw.clone()]);
        let ability = &mut program.abilities[0];
        ability.event_condition = Some(json!({"all":[
            {"field":"card","op":"eq","value":"$source.ref"},
            {"field":"zone","op":"eq","value":"exile"},
            {"field":"counter","op":"eq","value":"time"}
        ]}));
        ability.capability_dependencies = [
            "trigger.event.normalized_counter_removal", "trigger.placement.apnap",
            "trigger.exile_time_removed.create_dinosaur_token", "token.creation.fixed_definition",
        ].into_iter().map(str::to_owned).collect();
        let lower = |program: &np_lowering_input::input::CardProgram| {
            let ability = &program.abilities[0];
            let ctx = LoweringContext::new(&record, program, 6)
                .for_ability(ability).unwrap().for_instruction(0);
            let mut tokens = Vec::new();
            let result = lower_exile_time_counter_token(&ctx, ability.effects[0].as_object().unwrap(),
                &[], &mut tokens, &crate::test_hooks());
            (result, tokens)
        };
        let (result, tokens) = lower(&program);
        assert!(matches!(result, Ok(Operation::CreateToken { count: 1, .. })));
        let [token] = tokens.as_slice() else { panic!("expected exactly one derivative") };
        assert_eq!(token.subtypes.as_slice(), ["dinosaur"]);
        assert_eq!((token.power, token.toughness), (Some(2), Some(2)));
        assert!(token.keywords.contains(&Keyword::Flying) && token.keywords.contains(&Keyword::Haste));
        assert!(token.validate_for_pack(6));
        program.abilities[0].effects[0]["characteristics"]["literal_token_name_version"] = json!(2);
        let (denied, tokens) = lower(&program);
        assert!(denied.is_err() && tokens.is_empty());
        program.abilities[0].effects[0] = raw;
        program.abilities[0].event_condition.as_mut().unwrap()["all"][2]["value"] = json!("lore");
        let (denied, tokens) = lower(&program);
        assert!(denied.is_err() && tokens.is_empty());
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::instructions::lower_instruction"]
    fn end_step_damage_counter_must_match_trigger_scope() {
        let effect = json!({"end_step_damaged_opponent_counter":{"amount":1,"controller":"$controller","counter_name":"+1/+1","require_combat":false},"end_step_damaged_opponent_counter_version":1,"op":"put_self_counter_if_damaged_opponent_this_turn"});
        let (record, mut prog) = super::support::make_ctx_data("step.begin", "battlefield", None, vec![effect]);
        prog.abilities[0].event_condition = Some(json!({"all":[{"field":"step","op":"eq","value":"end_step"},{"condition":{"kind":"source_dealt_damage_to_opponent_this_turn","require_combat":false,"schema_version":1},"field":"fixed_public_state_condition","op":"truthy","value":true}]}));
        prog.abilities[0].coverage.push("intervening_condition".into());
        prog.abilities[0].capability_dependencies = vec!["counter.producer.fixed_effect".into(),
            "trigger.condition.fixed_public_state".into()];
        let check = |prog: &np_lowering_input::input::CardProgram, version| -> LoweringResult<Operation> {
            let mut ctx = LoweringContext::new(&record, prog, version);
            let ab = &prog.abilities[0];
            ctx.current_ability = Some(ab);
            unreachable!("ignored: requires unextracted np-lowering::instructions::lower_instruction")
        };
        assert!(matches!(check(&prog, 6), Ok(Operation::AddSourceCounters { count: 1, .. })));
        assert!(check(&prog, 5).is_err());
        prog.abilities[0].effects[0]["end_step_damaged_opponent_counter"]["require_combat"] = json!(true);
        assert!(check(&prog, 6).is_err());
        prog.abilities[0].effects[0]["end_step_damaged_opponent_counter"]["require_combat"] = json!(false);
        prog.abilities[0].event_condition.as_mut().unwrap()["all"][0]["value"] = json!("upkeep");
        assert!(check(&prog, 6).is_err());
    }
}

#[cfg(test)]
mod destruction_token_tests {
    use super::*;
    use super::support::{as_map, make_ctx_data};
    use np_card_program::artifacts::quantity::PaidObjectCharacteristic;
    use serde_json::json;

    #[test]
    #[ignore = "requires unextracted np-lowering::damage_life::life_changes::lower_dynamic_amount"]
    fn destroy_token_quantity_is_bound_to_the_same_permanent() {
        let quantity = json!({
            "kind":"scalar_effect_amount","origin":"target_characteristic","schema_version":1,
            "binding_id":null,"coefficient":1,"history_fact":null,"characteristic":"mana_value"
        });
        let create = json!({"op":"create_token","controller":"$controller","quantity":quantity});
        for (destroy, ok) in [
            (json!({"op":"destroy","card":"$target.0"}), true),
            (json!({"op":"destroy","card":"$target.0","regeneration_prohibited":true}), true),
            (json!({"op":"destroy","card":"$target.1"}), false),
            (json!({"op":"exile","card":"$target.0"}), false),
        ] {
            let (record, mut program) = make_ctx_data("resolve", "stack", None, vec![destroy, create.clone()]);
            program.abilities[0].capability_dependencies.push(
                "resolution.effect_program.destroy_target_mana_value_tokens".into()
            );
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(1);
            let lower = |target| destroy_token_quantity(&ctx, &[target], as_map(&create), &quantity, &crate::test_hooks());
            assert_eq!(matches!(lower(TargetRequirement::Creature),
                Ok(AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                    slot: 0, characteristic: PaidObjectCharacteristic::ManaValue
                }))), ok);
            assert!(lower(TargetRequirement::Player).is_err());
        }
    }
}

#[cfg(test)]
mod monstrosity_tests {
    use super::{CardType, ControllerRelation, lower_create_token, lower_create_token_then_counters};
    use np_card_program::artifacts::instruction::Operation;
    use serde_json::json;

    use np_lowering_input::context::LoweringContext;

    use super::adapt::lower_adapt;
    use super::support::{as_map, make_ctx_data};

    #[test]
    fn attacked_player_token_pair_requires_equal_derivatives_and_direct_attack() {
        for (version, first) in [(1, json!({"characteristics":{"activated_ability_profile":"sac_any_color_mana_v1","display_text":"Sacrifice this token: Add one mana of any color.","literal_token_name_version":1,"type_line":"Token Artifact \u{2014} Gold"},"controller":"$controller","name":"Gold Token","op":"create_token","quantity":1})), (2, json!({"characteristics":{"colors":["B"],"literal_token_name_version":1,"power":"2","toughness":"2","type_line":"Token Creature \u{2014} Zombie"},"controller":"$controller","name":"Zombie Token","op":"create_token","quantity":1}))] {
            let mut second = first.clone();
            second["attacking_opponent_token_version"] = json!(version);
            let (record,mut program) = make_ctx_data("combat.player_attacked","battlefield",None,
                vec![first.clone(), second.clone()]);
            program.abilities[0].capability_dependencies = [
                "token.creation.attacked_player_attacking_opponent","token.creation.fixed_definition",
                "trigger.effect.fixed_event","trigger.event.direct_player_attack","mana.activated.fixed_output",
                "trigger.event.normalized_public_action","trigger.placement.apnap"
            ].into_iter().map(str::to_owned).collect();
            program.abilities[0].event_condition=Some(json!({
                "field":"source_attached_player","op":"eq","value":"$context.defender"
            }));
            let lower = |ab: &np_lowering_input::input::AbilityIR| {
                let ctx=LoweringContext::new(&record,&program,6).for_ability(ab).unwrap().for_instruction(1);
                super::lower_create_token(&ctx, as_map(&ab.effects[1]), &[], &mut vec![], &crate::test_hooks())
            };
            let mut ab=program.abilities[0].clone();
            assert!(matches!(lower(&ab),Ok(Operation::CreateAttackingOpponentToken { .. })));
            ab.effects[0]["quantity"]=json!(2);
            assert!(lower(&ab).is_err());
            ab.effects[0]=first;
            ab.event="creature.attacks".into();
            assert!(lower(&ab).is_err());
        }
    }

    #[test]
    fn departure_tokens_use_a_sealed_counter_count_instead_of_literal_one() {
        let mut body = json!({
            "op":"create_token", "controller":"$controller", "quantity":1,
            "departure_plus_counter_mutagen_version":1, "name":"Mutagen Token",
            "characteristics":{
                "activated_ability_profile":"one_tap_sac_target_counter_v1",
                "type_line":"Token Artifact — Mutagen", "literal_token_name_version":1,
                "display_text":"{1}, {T}, Sacrifice this token: Put a +1/+1 counter on target creature. Activate only as a sorcery."
            }
        });
        let (rec, mut prog) = make_ctx_data("permanent.leave", "battlefield", None, vec![body.clone()]);
        prog.abilities[0].capability_dependencies = vec![
            "token.creation.fixed_definition".into(), "token.ability.fixed_mutagen".into(),
            "token.creation.controlled_departure_lki_plus_counters".into(),
        ];
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut definitions = Vec::new();
        let op = super::lower_create_token(&ctx, as_map(&body), &[], &mut definitions, &crate::test_hooks()).unwrap();
        assert!(matches!(op, Operation::CreateTokensForDepartureCounters { .. }));
        assert_eq!(definitions.len(), 1);
        body["quantity"] = json!(2);
        assert!(super::lower_create_token(&ctx, as_map(&body), &[], &mut definitions, &crate::test_hooks()).is_err());
        body["quantity"] = json!(1);
        body["extra"] = json!(true);
        assert!(super::lower_create_token(&ctx, as_map(&body), &[], &mut definitions, &crate::test_hooks()).is_err());
        assert_eq!(definitions.len(), 1);
    }

    #[test]
    #[ignore = "requires unextracted np-lowering::choose_option::modes_emblems_choice::lower_monstrosity"]
    fn monstrosity_lowers_fixed_amounts_and_rejects_invalid_or_dynamic() {
        let fixed = json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": 3
        });
        let (rec, prog) = make_ctx_data("activate", "battlefield", None, vec![fixed.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_adapt(&ctx, as_map(&fixed), &[], &mut derivs, &crate::test_hooks()).unwrap(),
            Operation::Monstrosity { amount: 3 }
);

        let large = json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": 10
        });
        assert_eq!(
            lower_adapt(&ctx, as_map(&large), &[], &mut derivs, &crate::test_hooks()).unwrap(),
            Operation::Monstrosity { amount: 10 }
);

        // Zero amount fails closed.
        let zero = json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": 0
        });
        assert!(lower_adapt(&ctx, as_map(&zero), &[], &mut derivs, &crate::test_hooks()).is_err());

        // Dynamic public_query_effect_amount (e.g. Maester Seymour) still fails closed.
        let dynamic = json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "monstrosity",
            "amount": {
                "binding_id": "front:front:n2:quantity:x:controlled-creature-counter-monstrosity",
                "coefficient": 1,
                "kind": "public_query_effect_amount",
                "quantity": {"reduction": "total_counters"},
                "schema_version": 2
            }
        });
        assert!(lower_adapt(&ctx, as_map(&dynamic), &[], &mut derivs, &crate::test_hooks()).is_err());

        // Schema v5 rejects monstrosity.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_adapt(&ctx_v5, as_map(&fixed), &[], &mut derivs, &crate::test_hooks()).is_err());
    }


    #[test]
    #[ignore = "requires unextracted np-lowering::damage_life::life_changes::lower_dynamic_amount"]
    fn token_quantity_uses_only_committed_cast_mana_value() {
        use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
        let node = json!({
            "characteristics": {
                "colors": [
                    "B"
                ],
                "literal_token_name_version": 1,
                "power": "1",
                "toughness": "1",
                "type_line": "Token Creature — Thrull"
            },
            "controller": "$controller",
            "name": "Thrull Token",
            "op": "create_token",
            "quantity": {
                "binding_id": "front:front:n1:scalar:x:bc8e08a6ca15f9e802006bc6",
                "characteristic": "mana_value",
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "committed_cast_spell_mana_value",
                "schema_version": 8
            }
        });
        let lower = |event: &str, version: u16, cap: bool| {
            let (record, mut program) = make_ctx_data(event, "battlefield", None, vec![node.clone()]);
            let caps = &mut program.abilities[0].capability_dependencies;
            caps.push("token.creation.fixed_definition".into());
            if cap {
                caps.push("quantity_expression.cast_spell_mana_value".into());
            }
            let ctx = LoweringContext::new(&record, &program, version)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            super::lower_create_token(&ctx, as_map(&node), &[], &mut Vec::new(), &crate::test_hooks())
        };
        assert!(matches!(lower("spell.cast", 6, true).unwrap(),
            Operation::CreateTokenAmount {
                amount: AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue), ..
            }));
        assert!(lower("card.drawn", 6, true).is_err());
        assert!(lower("spell.cast", 5, true).is_err());
        assert!(lower("spell.cast", 6, false).is_err());
    }

    #[test]
    fn token_batch_preserves_twice_announced_x_only_on_resolving_spells() {
        use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};

        let quantity = json!({"coefficient": 2, "kind": "cast_x_effect_amount", "schema_version": 2});
        let lower = |mana: &str, schema, field: &str| {
            let (mut rec, mut prog) = make_ctx_data("resolve", "stack", None, vec![
                json!({"op": "create_token", "quantity": quantity, "controller": "$controller"}),
            ]);
            rec.mana_cost = Some(mana.into());
            prog.abilities[0].capability_dependencies = vec![
                "quantity_expression.declared_effect_amount".into(),
                "token.creation.fixed_definition".into(),
                "token.creation.typed_ability_definition".into(),
            ];
            let base = LoweringContext::new(&rec, &prog, schema);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            super::lower_batch_amount(&ctx, &quantity, field, &crate::test_hooks().helper_hooks)
        };
        let AmountExpr::Adjusted { expr, arithmetic } =
            lower("{X}{X}{G}", 6, "quantity").unwrap()
        else {
            panic!("expected a multiple of announced X");
        };
        assert_eq!(*expr, AmountExpr::Captured(BoundAmountRef::AnnouncedX));
        assert_eq!(arithmetic.multiplier, 2);
        assert_eq!(arithmetic.offset, 0);
        assert_eq!(arithmetic.divisor, None);
        assert!(lower("{2}{G}", 6, "quantity").is_err());
        assert!(lower("{X}{X}{G}", 5, "quantity").is_err());
        assert!(lower("{X}{X}{G}", 6, "amount").is_err());
    }

    #[test]
    fn all_colors_cast_bonus_requires_prior_scry_and_the_exact_controller() {
        let token = json!({"op":"create_token","quantity":1,"controller":"$controller",
            "cast_spell_all_colors_bonus_version":1,"name":"Angel Token",
            "characteristics":{"type_line":"Token Creature — Angel","colors":["W"],"keywords":["Flying","Vigilance"],
                "power":"4","toughness":"4","literal_token_name_version":1}});
        let (record, mut program) = make_ctx_data("spell.cast", "battlefield", None, vec![
            json!({"op":"scry","count":1,"player":"$controller"}), token.clone(),
        ]);
        program.abilities[0].event_condition = Some(json!({"all":[
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"field":"colors","op":"count_gte","value":2},
        ]}));
        program.abilities[0].capability_dependencies = [
            "token.creation.fixed_definition","trigger.spell_cast.multicolored_scry_all_colors_token",
            "trigger.event.normalized_spell_cast","trigger.placement.apnap",
        ].into_iter().map(str::to_owned).collect();
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(1);
        let mut derivatives = Vec::new();
        assert!(matches!(lower_create_token(&ctx, as_map(&token), &[], &mut derivatives, &crate::test_hooks()),
            Ok(Operation::CreateTokenIfCastSpellAllColors { token })
            if token == derivatives[0].id));
        assert!(lower_create_token(&ctx.for_instruction(0), as_map(&token), &[], &mut derivatives, &crate::test_hooks()).is_err());
        let mut invalid = token;
        invalid["controller"] = json!("$target.0");
        assert!(lower_create_token(&ctx, as_map(&invalid), &[], &mut derivatives, &crate::test_hooks()).is_err());
        assert_eq!(derivatives.len(), 1);
    }

    #[test]
    fn post_creation_distinct_names_uses_current_controlled_artifact_token_query() {
        use np_card_program::artifacts::quantity::{ObjectRead, QueryReduction};
        let raw = json!({"op":"create_token_then_counters","source":"$source",
            "controller":"$controller","schema_version":3,"amount":0,"token_mechanics":["cr-111-tokens"],
            "token":{"op":"create_token","quantity":1,"controller":"$controller","name":"Gremlin Token",
                "characteristics":{"type_line":"Token Artifact Creature — Gremlin","colors":["R"],
                    "power":"0","toughness":"0","literal_token_name_version":1}}});
        let (record, mut program) = make_ctx_data("step.begin", "battlefield", None, vec![raw.clone()]);
        program.abilities[0].event_condition = Some(json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"end_step"},
        ]}));
        program.abilities[0].capability_dependencies = [
            "counter.placement.quantity_replacement","counter.producer.fixed_effect",
            "quantity_expression.distinct_public_names","token.creation.fixed_definition",
            "token.creation.post_creation_counter",
        ].into_iter().map(str::to_owned).collect();
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let mut derivatives = Vec::new();
        let op = lower_create_token_then_counters(&ctx, as_map(&raw), &[], &mut derivatives, &crate::test_hooks()).unwrap();
        assert!(matches!(op, Operation::CreateTokenThenCounters {
            amount: np_card_program::artifacts::quantity::AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }, ..
        } if quantity.reduction == QueryReduction::DistinctPublicNames
            && quantity.predicate.token == Some(true)
            && quantity.predicate.controller == ControllerRelation::ContextController
            && quantity.predicate.types_all == [CardType::Artifact]));
        assert_eq!(derivatives.len(), 1);
        let mut invalid = raw;
        invalid["source"] = json!("$target.0");
        assert!(lower_create_token_then_counters(&ctx, as_map(&invalid), &[], &mut derivatives, &crate::test_hooks()).is_err());
        assert_eq!(derivatives.len(), 1);
    }

    #[test]
    fn independently_required_combat_token_does_not_gain_haste_from_creation() {
        let token = json!({"op":"create_token","controller":"$controller","quantity":1,
            "name":"Goblin Token","created_token_attack_this_combat":2,
            "characteristics":{"literal_token_name_version":1,"colors":["R"],
                "type_line":"Token Creature — Goblin","power":"1","toughness":"1"}});
        let (record, mut program) = make_ctx_data("step.begin", "battlefield", None, vec![token.clone()]);
        program.abilities[0].event_condition = Some(json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"beginning_combat"}
        ]}));
        program.abilities[0].capability_dependencies = [
            "combat.declaration.typed_components", "token.creation.fixed_attack_this_combat",
            "token.creation.fixed_definition", "trigger.effect.fixed_event", "trigger.placement.apnap",
        ].into_iter().map(str::to_owned).collect();
        let mut derivatives = Vec::new();
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        assert!(matches!(lower_create_token(&ctx, as_map(&token), &[], &mut derivatives, &crate::test_hooks()),
            Ok(Operation::CreateTokenAttackThisCombat { .. })));
        assert!(derivatives[0].keywords.is_empty());
        let mut wrong = token;
        wrong["created_token_haste_version"] = json!(1);
        assert!(lower_create_token(&ctx, as_map(&wrong), &[], &mut derivatives, &crate::test_hooks()).is_err());
    }

    #[test]
    fn incubate_after_exile_consumes_no_second_target() {
        use super::{lower_incubate, TargetRequirement, AmountExpr};
        let exile = json!({"op":"exile_permanent","card":"$target.0"});
        let token = json!({"op":"incubate","source":"$source","controller":"$controller",
            "schema_version":1,"repetitions":1,"amount":3});
        let (record, mut program) = make_ctx_data("resolve", "stack", None, vec![exile, token.clone()]);
        program.abilities[0].capability_dependencies = [
            "resolution.effect_sequence.fixed_clauses", "target.revalidate_resolution",
        ].into_iter().map(str::to_owned).collect();
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(1);
        assert!(matches!(lower_incubate(&ctx, as_map(&token), &[TargetRequirement::Creature], &mut Vec::new()),
            Ok(Operation::Incubate { amount: AmountExpr::Fixed(3), repetitions: 1 })));
        assert!(lower_incubate(&ctx, as_map(&token), &[TargetRequirement::Player], &mut Vec::new()).is_err());
        assert!(lower_incubate(&ctx.for_instruction(0), as_map(&token), &[TargetRequirement::Creature],
            &mut Vec::new()).is_err());
    }

    #[test]
    fn event_counter_placement_resolves_attached_tap_or_damaged_creature() {
        use np_card_program::artifacts::instruction::EventCounterBinding;
        for (event, card, name, binding, condition) in [
            ("permanent.tap", "$event.counter_object", "-0/-2", EventCounterBinding::AttachedTappedObject,
                json!({"field":"source_attachment_target_ref","op":"eq","value":"$context.card"})),
            ("damage.dealt", "$event.damaged_permanent", "-1/-1", EventCounterBinding::DamageRecipientObject,
                json!({"all":[
                    {"all":[{"field":"source","op":"eq","value":"$source.ref"},
                            {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"}]},
                    {"field":"target_kind","op":"eq","value":"permanent"},
                    {"field":"target_types","op":"contains_any","value":["creature"]},
                    {"field":"combat","op":"truthy","value":true},
                ]})),
        ] {
            let raw = json!({"op":"place_counters","source":"$source","card":card,"counter":name,"amount":1});
            let (record, mut program) = make_ctx_data(event, "battlefield", None, vec![raw.clone()]);
            program.abilities[0].event_condition = Some(condition);
            program.abilities[0].capability_dependencies = [
                "counter.producer.fixed_event_object", "counter.producer.fixed_effect",
                "counter.producer.fixed_event_trigger", "trigger.event.normalized_public_action",
                "trigger.event.damage_permanent_recipient", "trigger.event.normalized_damage",
            ].into_iter().map(str::to_owned).collect();
            let lower = |program: &np_lowering_input::input::CardProgram| {
                let ctx = LoweringContext::new(&record, program, 6).for_ability(&program.abilities[0]).unwrap();
                super::try_lower_event_object_counters(&ctx, as_map(&raw))
            };
            assert!(matches!(lower(&program), Ok(Some(Operation::AddEventObjectCounters {
                binding: actual, count: 1, ..
            })) if actual == binding));
            program.abilities[0].event_condition = None;
            assert!(matches!(lower(&program), Ok(None)));
        }
    }

    #[test]
    fn create_token_then_counters_lowers_v6_registers_derivative_and_fails_closed() {
        let fixed = json!({
            "op": "create_token_then_counters",
            "controller": "$controller",
            "source": "$source",
            "amount": 3,
            "schema_version": 1,
            "token_mechanics": ["cr-111-tokens"],
            "token": {
                "op": "create_token",
                "controller": "$controller",
                "name": "Fractal Token",
                "quantity": 1,
                "characteristics": {
                    "type_line": "Token Creature \u{2014} Fractal",
                    "colors": ["U", "G"],
                    "power": "0",
                    "toughness": "0",
                    "literal_token_name_version": 1
                }
            }
        });
        let (rec, mut prog) = make_ctx_data("resolve", "stack", None, vec![fixed.clone()]);
        prog.abilities[0]
            .capability_dependencies
            .push("token.creation.fixed_definition".to_string());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        let op = super::lower_create_token_then_counters(&ctx, as_map(&fixed), &[], &mut derivs, &crate::test_hooks())
            .expect("v6 create_token_then_counters should lower");
        match op {
            Operation::CreateTokenThenCounters { token, amount } => {
                assert_eq!(amount, np_card_program::artifacts::quantity::AmountExpr::Fixed(3));
                assert_eq!(token.subtypes, vec!["fractal".to_string()]);
                assert_eq!(derivs.len(), 1);
                assert_eq!(derivs[0].id, token.id);
            }
            other => panic!("unexpected operation: {other:?}"),
        }

        // Zero counter amount fails closed.
        let mut zero = fixed.clone();
        zero["amount"] = json!(0);
        let mut zero_derivs = Vec::new();
        assert!(super::lower_create_token_then_counters(&ctx, as_map(&zero), &[], &mut zero_derivs, &crate::test_hooks()).is_err());
        assert!(zero_derivs.is_empty());

        // Schema v5 fails closed.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut v5_derivs = Vec::new();
        assert!(super::lower_create_token_then_counters(&ctx_v5, as_map(&fixed), &[], &mut v5_derivs, &crate::test_hooks()).is_err());
        assert!(v5_derivs.is_empty());
    }
}


#[cfg(test)]
mod targeted_removal_and_haste_tests {
    use super::*;
    use super::support::{as_map, make_ctx_data};
    use serde_json::json;

    #[test]
    fn counter_groups_preserve_separate_optional_ranges_and_exclusion() {
        let schema = json!({"groups":[
            {"id":"target_0","categories":["permanent"],"zones":["battlefield"],"types_any":["creature"],"source_exclusion":true,"up_to":1},
            {"id":"target_1","categories":["permanent"],"zones":["battlefield"],"subtypes_any":["spacecraft"],"up_to":1}
        ]});
        let effects = vec![
            json!({"op":"place_counters","source":"$source","card":"$target_group.target_0.0","counter":"+1/+1","amount":1}),
            json!({"op":"place_counters","source":"$source","card":"$target_group.target_1.0","counter":"charge","amount":2}),
        ];
        let (record,mut prog) = make_ctx_data("card.second_draw","battlefield",Some(schema.clone()),effects);
        prog.abilities[0].capability_dependencies = [
            "counter.placement.quantity_replacement","counter.producer.fixed_effect",
            "target.permanent.characteristic_predicate","trigger.seek_out.plus_one_counter_and_two_charge_counters_spacecraft",
            "trigger.event.normalized_card_draw","trigger.placement.apnap",
        ].into_iter().map(str::to_owned).collect();
        let ctx = LoweringContext::new(&record,&prog,6).for_ability(&prog.abilities[0]).unwrap();
        let mut ab = prog.abilities[0].clone();
        assert!(counter_group_pair(&ctx,&ab).is_some());
        let groups = np_lower_targets::targets::lower_target_groups(&ctx,&schema).unwrap();
        assert_eq!(groups.len(),2);
        assert!(matches!(&groups[0].requirement,TargetRequirement::Object {predicate} if predicate.exclude_source));
        assert_eq!(groups[0].count.minimum(),0);
        assert_eq!(groups[1].count.minimum(),0);
        ab.effects.swap(0,1);
        assert!(counter_group_pair(&ctx,&ab).is_none());
        ab.effects.swap(0,1);
        ab.target_schema.as_mut().unwrap()["groups"][0]["source_exclusion"] = json!(false);
        assert!(counter_group_pair(&ctx,&ab).is_none());
    }

    #[test]
    fn graveyard_counter_doubling_requires_first_placement_and_source_exile() {
        let first = json!({"op":"place_counters","card":"$target.0","source":"$source","counter":"+1/+1","amount":1});
        let mut second = first.clone();
        second["amount"] = json!({"kind":"existing_named_counter_count","schema_version":1});
        let (record,mut prog) = make_ctx_data("activate","graveyard",None,vec![first,second.clone()]);
        prog.abilities[0].capability_dependencies = [
            "counter.producer.named_doubling","activation.source_zone_change.fixed","counter.producer.fixed_effect"
        ].into_iter().map(str::to_owned).collect();
        prog.abilities[0].cost_schema = Some(json!({"exile_source":true}));
        let ctx = LoweringContext::new(&record,&prog,6).for_ability(&prog.abilities[0]).unwrap();
        let check = |i| lower_place_counters(&ctx.for_instruction(i),as_map(&second),&[TargetRequirement::Creature],&mut vec![], &crate::test_hooks());
        assert!(matches!(check(1).unwrap(),Operation::DoubleCountersOnTargets { kind:Some(_), .. }));
        assert!(check(0).is_err());
    }

    #[test]
    fn counter_cohort_requires_same_controller_and_token_entry() {
        let node = json!({"op":"place_counters","counter":"+1/+1","source":"$source",
            "card":"$source.zone_object","amount":"$event.matched_arrival_count"});
        let (record,mut prog) = make_ctx_data("permanent.enter","battlefield",None,vec![node.clone()]);
        let ab = &mut prog.abilities[0];
        ab.capability_dependencies = vec!["counter.producer.matching_token_arrival_count".into(),"counter.producer.fixed_effect".into()];
        ab.coverage.push("one_or_more_event_batch".into());
        ab.event_condition = Some(json!({"all":[
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"field":"token","op":"truthy","value":true}
        ]}));
        let ctx = LoweringContext::new(&record,&prog,6).for_ability(&prog.abilities[0]).unwrap();
        assert_eq!(lower_place_counters(&ctx,as_map(&node),&[],&mut vec![], &crate::test_hooks()).unwrap(),
            Operation::CounterSourceByArrivalCount);
        let mut bad = node;
        bad["extra"] = json!(true);
        assert!(lower_place_counters(&ctx,as_map(&bad),&[],&mut vec![], &crate::test_hooks()).is_err());
    }

    #[test]
    fn copy_recipient_and_source_require_separate_ordered_roles() {
        let mut raw = json!({"op":"create_token","controller":"$target.0","quantity":1,
            "copy_recipient_binding":{"schema_version":1,"copy_index":1,"recipient_index":0},
            "copy_spec":{"schema_version":1,"origin":"target","cleanup":"none","keyword_duration":"zone_object",
                "temporary_keywords":[],"exception":{"schema_version":1,"add_ability_fragments":[],
                    "add_card_types":[],"add_keywords":[],"add_subtypes":[],"colors":null,
                    "creature_subtypes":null,"power":null,"remove_legendary":false,"toughness":null}}});
        let (rec,mut prog) = make_ctx_data("resolve","stack",None,vec![raw.clone()]);
        prog.abilities[0].capability_dependencies = [
            "token.creation.target_player_copy","token.creation.fixed_copy",
            "target.revalidate_resolution","copy.card.retained_snapshot",
        ].into_iter().map(str::to_owned).collect();
        let base=LoweringContext::new(&rec,&prog,6);
        let ctx=base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let targets=[TargetRequirement::Player,TargetRequirement::Object { predicate:ObjectPredicate {
            zones:vec![Zone::Battlefield],controller:ControllerRelation::ContextController,
            types_all:vec![np_card_program::artifacts::CardType::Creature], ..Default::default()
        } }];
        let lower=|raw:&Value| lower_create_token(&ctx,as_map(raw),&targets,&mut Vec::new(), &crate::test_hooks());
        assert!(matches!(lower(&raw),Ok(Operation::CreateTokenCopy {
            target:1,recipient:Some(RecipientRef::AnnouncedTarget { slot:0 }), ..
        })));
        raw["copy_recipient_binding"]["copy_index"]=json!(0);
        assert!(lower(&raw).is_err());
    }

    #[test]
    fn activated_token_stats_bind_one_x_and_reject_mixed_stats() {
        let x = json!({"schema_version":1,"kind":"cast_x_effect_amount","coefficient":1});
        let raw = json!({"op":"create_token","quantity":1,"name":"Golem Token","controller":"$controller",
            "characteristics":{"type_line":"Token Artifact Creature \u{2014} Golem",
                "literal_token_name_version":1,"colors":[],"power":x,"toughness":x}});
        let (rec,mut prog) = make_ctx_data("activate","battlefield",None,vec![raw.clone()]);
        prog.abilities[0].capability_dependencies = [
            "activation.mana_cost.announced_x_source_sacrifice","activation.source_zone_change.fixed",
            "token.creation.fixed_definition","activation.mana_cost.announced_x",
            "quantity_expression.declared_effect_amount",
        ].into_iter().map(str::to_owned).collect();
        prog.abilities[0].cost_schema = Some(json!({
            "announced_x_symbols":1,"sacrifice_source":true,"tap_source":true
        }));
        let base = LoweringContext::new(&rec,&prog,6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let lower = |value:&Value| lower_create_token(&ctx,as_map(value),&[],&mut Vec::new(), &crate::test_hooks());
        assert!(matches!(lower(&raw),Ok(Operation::CreateTokenDynamicPT {
            power_expr:Some(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
            toughness_expr:Some(AmountExpr::Captured(BoundAmountRef::AnnouncedX)), ..
        })));
        let mut wrong=raw.clone();
        wrong["characteristics"]["toughness"]=json!("2");
        assert!(lower(&wrong).is_err());
    }

    #[test]
    fn source_exile_token_quantity_uses_one_paid_activation_x() {
        let node = json!({
            "op":"create_token","controller":"$controller","name":"Warrior Token",
            "quantity":{"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1},
            "characteristics":{"type_line":"Token Creature — Warrior","literal_token_name_version":1,
                "colors":["W"],"power":"2","toughness":"2","keywords":["Vigilance"]}
        });
        let (record, mut program) = make_ctx_data("activate", "battlefield", None, vec![node.clone()]);
        program.abilities[0].capability_dependencies = [
            "activation.mana_cost.announced_x","quantity_expression.declared_effect_amount",
            "activation.mana_cost.announced_x_source_exile","activation.source_zone_change.fixed",
            "token.creation.fixed_definition",
        ].into_iter().map(str::to_owned).collect();
        program.abilities[0].cost_schema = Some(json!({
            "announced_x_symbols":1,"exile_source":true,"sacrifice_source":false
        }));
        let lower = |program: &np_lowering_input::input::CardProgram| {
            let ctx = LoweringContext::new(&record, program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_create_token(&ctx, as_map(&node), &[], &mut Vec::new(), &crate::test_hooks())
        };
        assert!(matches!(lower(&program), Ok(Operation::CreateTokenAmount {
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX), recipient: None, ..
        })));
        program.abilities[0].cost_schema.as_mut().unwrap()["exile_source"] = json!(false);
        assert!(lower(&program).is_err());
    }

    #[test]
    fn target_controller_token_mode_requires_its_own_preceding_destroy() {
        let token = json!({
            "op":"create_token","name":"Officer Token","quantity":2,
            "controller":{"kind":"target_controller_information","index":0,"schema_version":1},
            "characteristics":{"type_line":"Token Creature — Officer","literal_token_name_version":1,
                "colors":["R"],"power":"1","toughness":"1"}
        });
        let (record, mut program) = make_ctx_data("resolve", "stack", None, vec![]);
        program.abilities[0].capability_dependencies = [
            "resolution.target_controller_information","token.creation.fixed_definition",
        ].into_iter().map(str::to_owned).collect();
        let destroy = json!({"op":"destroy","card":"$target.0"});
        program.abilities[0].target_schema = Some(json!({"modes":{
            "mode_1":{"effects":[destroy.clone(),token.clone()]},
            "mode_2":{"effects":[{"op":"draw","count":1,"player":"$controller"},token.clone()]}
        }}));
        let lower = |mode| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0])
                .unwrap().for_instruction(1);
            ctx.current_mode = Some(mode);
            lower_create_token(&ctx, as_map(&token), &[TargetRequirement::Creature], &mut Vec::new(), &crate::test_hooks())
        };
        assert!(matches!(lower(0), Ok(Operation::CreateToken {
            count: 2, recipient: Some(RecipientRef::TargetController { slot: 0 }), ..
        })));
        assert!(lower(1).is_err());
    }

    #[test]
    fn graveyard_owner_token_requires_matching_departure_and_exact_slot() {
        let raw = json!({"op":"create_token","name":"Spirit Token","quantity":1,
            "controller":{"kind":"target_owner_information","index":0,"schema_version":1},
            "characteristics":{"type_line":"Token Creature \u{2014} Spirit","power":"1","toughness":"1",
                "literal_token_name_version":1,"colors":["W"],"keywords":["Flying"]}});
        let (rec,mut prog) = make_ctx_data("resolve","stack",None,vec![
            json!({"op":"exile_public_graveyard_card","card":"$target.0"}),raw.clone()]);
        prog.abilities[0].capability_dependencies = [
            "resolution.target_owner_information","resolution.effect_program.target_recipient_result",
            "card.exile.public_graveyard","target.revalidate_resolution","token.creation.fixed_definition",
            "combat.block.flying",
        ].into_iter().map(str::to_owned).collect();
        let base=LoweringContext::new(&rec,&prog,6);
        let ctx=base.for_ability(&prog.abilities[0]).unwrap().for_instruction(1);
        let targets = [TargetRequirement::Object { predicate: ObjectPredicate {
            zones:vec![Zone::Graveyard], ..Default::default()
        } }];
        let lower=|raw:&Value| lower_create_token(&ctx,as_map(raw),&targets,&mut Vec::new(), &crate::test_hooks());
        assert!(matches!(lower(&raw),Ok(Operation::CreateToken {
            recipient:Some(RecipientRef::TargetOwner { slot:0 }), ..
        })));
        let mut bad=raw.clone();
        bad["controller"]["index"] = json!(1);
        assert!(lower(&bad).is_err());
        assert!(lower_create_token(&ctx,as_map(&raw),&[TargetRequirement::Creature],&mut Vec::new(), &crate::test_hooks()).is_err());
    }

    #[test]
    fn investigation_requires_the_exact_preceding_counter() {
        let raw = json!({"op":"investigate_sequential","schema_version":1,"controller":"$controller","count":3});
        let (rec,mut prog) = make_ctx_data("resolve","stack",None,vec![
            json!({"op":"counter_stack_target","stack":"$target.0"}),raw.clone()]);
        prog.abilities[0].capability_dependencies=["keyword_action.investigate.fixed",
            "target.revalidate_resolution","stack.counter.effect"].into_iter().map(str::to_owned).collect();
        let base=LoweringContext::new(&rec,&prog,6);
        let ctx=base.for_ability(&prog.abilities[0]).unwrap().for_instruction(1);
        let targets = [TargetRequirement::StackSpell { exclude_self:true, predicate:None }];
        assert!(lower_investigate_sequential(&ctx,as_map(&raw),&targets,&mut Vec::new(), &crate::test_hooks()).is_ok());
        assert!(lower_investigate_sequential(&ctx,as_map(&raw),&[TargetRequirement::Player],&mut Vec::new(), &crate::test_hooks()).is_err());
    }

    #[test]
    fn activated_x_requires_declared_price_and_exact_operand() {
        let mut amount = json!({"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1});
        let (rec, mut prog) = make_ctx_data("activate", "battlefield", None, vec![]);
        prog.abilities[0].capability_dependencies.extend([
            "activation.mana_cost.announced_x".to_owned(),
            "quantity_expression.declared_effect_amount".to_owned(),
        ]);
        for units in [0, 1, 2, 3] {
            prog.abilities[0].cost_schema = Some(json!({"announced_x_symbols":units}));
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap();
            assert_eq!(activated_x_amount(&ctx, &amount).is_ok(), matches!(units, 1 | 2));
        }
        prog.abilities[0].cost_schema = Some(json!({"announced_x_symbols":1}));
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        amount["coefficient"] = json!(2);
        assert!(activated_x_amount(&ctx, &amount).is_err());
    }

    #[test]
    fn chosen_counter_removal_keeps_versioned_limit_and_target() {
        let mut raw = json!({"op":"remove_chosen_counter","source":"$source",
            "card":"$target.0","schema_version":1});
        let (rec, mut prog) = make_ctx_data("activate", "battlefield", None, vec![raw.clone()]);
        prog.abilities[0].capability_dependencies = ["counter.removal.fixed_effect",
            "counter.removal.chosen_kind", "counter.removal.chosen_bounded_quantities",
            "target.revalidate_resolution"].into_iter().map(String::from).collect();
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        let lower = |raw: &Value| lower_remove_chosen_counter(
            &ctx, as_map(raw), &[TargetRequirement::Creature], &mut Vec::new());
        assert!(matches!(lower(&raw), Ok(Operation::RemoveChosenCounters { up_to_three: false, .. })));
        raw["maximum"] = json!(3);
        assert!(lower(&raw).is_err());
        raw["schema_version"] = json!(2);
        assert!(matches!(lower(&raw), Ok(Operation::RemoveChosenCounters { up_to_three: true, .. })));
        raw["maximum"] = json!(4);
        assert!(lower(&raw).is_err());
        raw["card"] = json!("$target.1");
        assert!(lower(&raw).is_err());
    }

    #[test]
    fn named_source_counter_removal_never_redirects_to_an_announced_target() {
        let raw = json!({"op":"remove_all_counters","source":"$source",
            "card":"$source.zone_object","counter":"+1/+1","schema_version":2});
        let (rec, mut prog) = make_ctx_data("step.begin", "battlefield", None, vec![raw.clone()]);
        prog.abilities[0].capability_dependencies.extend([
            "counter.removal.all_effect".to_owned(),
            "counter.removal.all_named_source_effect".to_owned(),
        ]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let lower = |node: &Value, targets: &[TargetRequirement]| {
            lower_remove_all_counters(&ctx, as_map(node), targets, &mut Vec::new())
        };
        assert!(matches!(lower(&raw, &[]), Ok(Operation::RemoveAllSourceCounters {
            counter: np_card_program::artifacts::CounterKind::PlusOnePlusOne,
        })));
        assert!(lower(&raw, &[TargetRequirement::Creature]).is_err());
        let mut wrong = raw.clone();
        wrong["schema_version"] = json!(3);
        assert!(lower(&wrong, &[]).is_err());
        wrong = raw;
        wrong["card"] = json!("$target.0");
        assert!(lower(&wrong, &[]).is_err());
    }

    #[test]
    fn counter_sweep_orders_token_exile_after_the_counter_event_batch() {
        let mut raw = json!({"op":"remove_all_counters","source":"$source",
            "all_permanents_then_token_exile_version":1});
        let (rec, mut prog) = make_ctx_data("resolve", "stack", None, vec![raw.clone()]);
        prog.abilities[0].capability_dependencies.extend([
            "counter.removal.all_effect".to_owned(),
            "zone.move.fixed_public_set".to_owned(),
        ]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let lower = |node: &Value, targets: &[TargetRequirement]| {
            lower_remove_all_counters(&ctx, as_map(node), targets, &mut Vec::new())
        };
        assert!(matches!(lower(&raw, &[]), Ok(Operation::Sequence { body })
            if matches!(body.as_slice(), [
                Operation::RemoveAllCounters { counter: None, .. },
                Operation::MovePublicZoneSet { .. },
            ])));
        assert!(lower(&raw, &[TargetRequirement::Creature]).is_err());
        raw["all_permanents_then_token_exile_version"] = json!(2);
        assert!(lower(&raw, &[]).is_err());
    }

    #[test]
    fn targeted_removal_rejects_missing_slot_and_extra_qualifiers() {
        let raw = json!({"op":"remove_all_counters","source":"$source","card":"$target.0"});
        let (rec, mut prog) = make_ctx_data("resolve", "stack", None, vec![raw.clone()]);
        prog.abilities[0].capability_dependencies.extend([
            "counter.removal.all_effect".to_owned(), "target.revalidate_resolution".to_owned(),
            "counter.removal.all_named_target_effect".to_owned(),
        ]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let lower = |node: &Value, targets: &[TargetRequirement]| {
            lower_remove_all_counters(&ctx, as_map(node), targets, &mut Vec::new())
        };
        let creature = &[TargetRequirement::Creature];
        assert!(matches!(lower(&raw, creature), Ok(Operation::RemoveAllTargetCounters { target: 0, counter: None })));
        assert!(lower(&raw, &[]).is_err());
        assert!(lower(&raw, &[TargetRequirement::Player]).is_err());
        let mut named = raw.clone();
        named["counter"] = json!("-1/-1");
        named["schema_version"] = json!(3);
        assert!(matches!(lower(&named, creature), Ok(Operation::RemoveAllTargetCounters { counter: Some(_), .. })));
        named["card"] = json!("$target.1");
        assert!(lower(&named, creature).is_err());
        let mut extra = raw;
        extra["predicate"] = json!({});
        assert!(lower(&extra, creature).is_err());
    }

    #[test]
    fn temporary_haste_does_not_force_attack_or_change_token_definition() {
        let mut raw = json!({
            "op":"create_token","controller":"$controller","name":"Goblin Token",
            "quantity":2,"created_token_haste_version":1,
            "characteristics":{"literal_token_name_version":1,"colors":["R"],
                "type_line":"Token Creature \u{2014} Goblin","power":"1","toughness":"1"}
        });
        let (rec, mut prog) = make_ctx_data("resolve", "stack", None, vec![raw.clone()]);
        prog.abilities[0].capability_dependencies.extend([
            "token.creation.fixed_definition".to_owned(), "token.creation.fixed_temporary_haste".to_owned(),
            "continuous.resolution.fixed_keyword_zone_object".to_owned(),
        ]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivatives = Vec::new();
        assert!(matches!(lower_create_token(&ctx, as_map(&raw), &[], &mut derivatives, &crate::test_hooks()),
            Ok(Operation::CreateTokenWithTemporaryHaste { count: 2, cleanup: None, .. })));
        assert!(derivatives[0].keywords.is_empty());
        raw["created_token_haste_version"] = json!(2);
        assert!(lower_create_token(&ctx, as_map(&raw), &[], &mut derivatives, &crate::test_hooks()).is_err());
        raw["created_token_haste_version"] = json!(1);
        raw["created_token_attack_this_combat"] = json!(1);
        assert!(lower_create_token(&ctx, as_map(&raw), &[], &mut derivatives, &crate::test_hooks()).is_err());
    }
}

#[cfg(test)]
mod counter_recipient_tests {
    use super::*;
    use super::support::{as_map, make_ctx_data};
    use serde_json::json;
    use np_card_program::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};

    #[test]
    fn captured_counter_followup_rejects_changed_cohort_or_duration() {
        let mut raw = json!({
            "op":"place_counters_then_grant_captured_keyword","schema_version":1,
            "player":"$controller","query":{
                "colors_all":[],"colors_any":[],"controller":"$controller","exclude_ref":null,
                "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
                "types_all":["creature"],"types_any":[],"zones":["battlefield"]
            }
        });
        let (rec, mut prog) = make_ctx_data("permanent.enter.self","battlefield",None,vec![raw.clone()]);
        prog.abilities[0].capability_dependencies = [
            "counter.producer.fixed_permanent_set_effect", "resolution.effect_program.captured_counter_keyword_grant",
            "combat.attack.vigilance","continuous.resolution.fixed_characteristics_until_end_of_turn",
        ].into_iter().map(String::from).collect();
        let base = LoweringContext::new(&rec,&prog,6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        let lower = |raw: &Value| lower_captured_counter_set(&ctx,as_map(raw),&[],&mut Vec::new());
        assert!(matches!(lower(&raw),Ok(Operation::PlaceCountersThenFollowup { .. })));
        raw["schema_version"] = json!(2);
        assert!(lower(&raw).is_err());
        raw["schema_version"] = json!(1);
        raw["query"]["controller"] = json!(null);
        assert!(lower(&raw).is_err());
    }

    #[test]
    fn grouped_counter_operands_keep_optional_occurrences_and_reject_reordered_slots() {
        let mut raw = json!({"op":"place_counters","source":"$source","amount":1,
            "counter":"+1/+1","cards":["$target.0","$target.1"]});
        let (rec, mut prog) = make_ctx_data("resolve","stack",None,vec![raw.clone()]);
        prog.abilities[0].capability_dependencies = ["counter.producer.fixed_effect",
            "counter.producer.fixed_permanent_group_effect", "target.revalidate_resolution"]
            .into_iter().map(String::from).collect();
        let base = LoweringContext::new(&rec,&prog,6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        let groups = [
            TargetGroup::new(TargetGroupId(0),TargetRequirement::Creature,TargetCount::Fixed(1)),
            TargetGroup::new(TargetGroupId(1),TargetRequirement::Creature,TargetCount::UpTo(1)),
        ];
        assert!(lower_fixed_counter_groups(&ctx,as_map(&raw),&[],&groups).is_ok());
        assert!(lower_fixed_counter_groups(&ctx,as_map(&raw),&[],&groups[..1]).is_err());
        raw["cards"] = json!(["$target.1","$target.0"]);
        assert!(lower_fixed_counter_groups(&ctx,as_map(&raw),&[],&groups).is_err());
    }
}

#[cfg(test)]
mod attack_counter_carrier_tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
    use np_card_program::artifacts::{CombatStateFilter, CounterKind};
    use serde_json::json;

    #[test]
    fn direct_attack_counters_distinguish_attacker_and_defender_roles() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let mut ability = AbilityIR {
            event: "combat.player_attacked".into(), active_zone: "battlefield".into(),
            capability_dependencies: [
                "counter.producer.fixed_effect", "counter.producer.fixed_event_trigger",
                "counter.producer.fixed_public_source_event", "counter.producer.fixed_public_target_event",
                "trigger.event.direct_player_attack", "trigger.event.normalized_public_action",
                "trigger.placement.apnap", "target.revalidate_resolution",
            ].into_iter().map(str::to_owned).collect(),
            ..Default::default()
        };
        let check = |ability: &AbilityIR, targets: &[TargetRequirement]| {
            let mut context = LoweringContext::new(&record, &program, 6).for_instruction(0);
            context.current_ability = Some(ability);
            lower_place_counters(&context, ability.effects[0].as_object().unwrap(), targets, &mut vec![], &crate::test_hooks())
        };
        ability.effects = vec![json!({"op":"place_counters","source":"$source",
            "card":"$source.zone_object","counter":"charge","amount":1})];
        ability.event_condition = Some(json!({"field":"player","op":"eq","value":"$source.controller"}));
        assert_eq!(check(&ability,&[]).unwrap(), Operation::AddSourceCounters { kind: CounterKind::Charge, count:1 });
        ability.event_condition = Some(json!({"field":"defender","op":"eq","value":"$source.controller"}));
        assert!(check(&ability,&[]).is_err());
        ability.effects[0]["card"] = json!("$target.0");
        ability.effects[0]["counter"] = json!("stun");
        let attacking_actor = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
            combat_state: Some(CombatStateFilter::AttackingActor), ..Default::default()
        }};
        assert_eq!(check(&ability,&[attacking_actor]).unwrap(),
            Operation::AddCounters { target:0, kind:CounterKind::Stun, count:1 });
        assert!(check(&ability,&[TargetRequirement::Creature]).is_err());
    }
}
