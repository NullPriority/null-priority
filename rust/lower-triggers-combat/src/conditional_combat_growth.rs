//! Beginning-of-combat targeted growth whose larger modifier reads live toxic.

use serde_json::json;

use np_card_program::artifacts::instruction::CreatureModifierPlan;
use np_card_program::artifacts::trigger::PlayerRelation;
use np_card_program::artifacts::{
    AbilityDefinition, AbilityKind, CardType, ControllerRelation, ObjectPredicate, Operation,
    TargetRequirement, TriggerEvent,
};
use np_card_program::event_spec::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
use np_game_types::turn::Step;
use np_game_types::object::Zone;

use np_lowering_input::context::{LoweringContext, LoweringResult, err};
use np_lowering_input::input::AbilityIR;

pub fn lower(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> LoweringResult<Option<AbilityDefinition>> {
    if !ability.has_capability("trigger.porcelain_zealot.begin_combat_pump_toxic") {
        return Ok(None);
    }
    const PRINTED: &str = "At the beginning of combat on your turn, target creature you control gets +1/+1 until end of turn. If that creature has toxic, instead it gets +2/+2 until end of turn.";
    let source_line = ability.source_line().and_then(|line| line.checked_sub(1))
        .and_then(|line| ctx.record.oracle_text.lines().nth(line as usize));
    if ctx.schema_version != 6 || ability.event != "begin_combat"
        || ability.active_zone != "battlefield" || ability.requires_arbiter || ability.trust_level != "trusted"
        || ability.template_id() != Some("p2-b6-40-porcelain-zealot-v1")
        || source_line != Some(PRINTED)
        || !ability.handlers.is_empty() || !ability.modes.is_empty()
        || ability.target_schema.is_some() || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some() || ability.destination.is_some() || ability.event_condition.is_some()
        || ability.effects != [json!({
            "op":"p2_b6_40_porcelain_zealot","p2_b6_40_version":1,"player":"$controller"
        })]
    {
        return Err(err("conditional combat growth requires its exact authored trigger and creature choice"));
    }
    Ok(Some(AbilityDefinition {
        id: ability.key.clone(),
        kind: AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
            timing: Timing::Step { step: Step::BeginningCombat,
                player: StepPlayer::Controller(PlayerRelation::Controller), only_first_postcombat_main: false },
        }) },
        targets: vec![TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            controller: ControllerRelation::ContextController, ..Default::default()
        }}],
        instructions: vec![Operation::ApplyCreatureModifierPlan { plan: CreatureModifierPlan::CombatGrowthIfToxic }],
        costs: None,
        modes: vec![],
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    }))
}
