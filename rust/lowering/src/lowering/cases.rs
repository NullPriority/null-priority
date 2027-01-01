//! Lower the checked Case source envelopes into ordinary Case actions.

use super::context::{LoweringContext, LoweringResult, err};
use super::input::{AbilityIR, CardProgram, CardRecord, parse_type_line};
use _np_rules_native::game::artifacts::trigger::PlayerRelation;
use _np_rules_native::game::artifacts::{
    AbilityDefinition, AbilityKind, HandSelection, Operation, RecipientRef, TriggerEvent,
};
use _np_rules_native::game::events::{
    Cardinality, InterveningCondition, SourceRoster, StepPlayer, Subscription, Timing,
};
use _np_rules_native::game::scheduler::Step;
use serde_json::json;

#[derive(Clone, Copy, Eq, PartialEq)]
enum Role {
    EntryDiscard,
    ToSolve,
    SolvedUpkeep,
}

fn exact_role(ability: &AbilityIR) -> Option<Role> {
    if ability.active_zone != "battlefield"
        || ability.resolved_face_id() != Some("front")
        || ability
            .target_schema
            .as_ref()
            .is_some_and(|value| !value.is_null())
        || ability
            .cost_schema
            .as_ref()
            .is_some_and(|value| !value.is_null())
        || ability
            .event_condition
            .as_ref()
            .is_some_and(|value| !value.is_null())
        || ability
            .trigger_limit
            .as_ref()
            .is_some_and(|value| !value.is_null())
        || ability.requires_arbiter
        || ability.trust_level != "trusted"
        || !ability.handlers.is_empty()
        || !ability.modes.is_empty()
        || ability.destination.is_some()
    {
        return None;
    }
    // Translate the pinned legacy IR carriers, not a card identity. Each
    // supported role must carry its entire input and a distinct capability.
    let (operation, capability, role) = match ability.event.as_str() {
        "enters_battlefield" => (
            "p2_b6_15_case_crimson_pulse_etb",
            "trigger.etb.case_crimson_pulse_discard_draw_two",
            Role::EntryDiscard,
        ),
        "beginning_of_end_step" => (
            "p2_b6_15_case_crimson_pulse_solve",
            "trigger.end_step.case_crimson_pulse_solve_empty_hand",
            Role::ToSolve,
        ),
        "beginning_of_upkeep" => (
            "p2_b6_15_case_crimson_pulse_upkeep",
            "trigger.upkeep.case_crimson_pulse_solved_wheel",
            Role::SolvedUpkeep,
        ),
        _ => return None,
    };
    (ability.capability_dependencies == [capability]
        && ability.effects == [json!({"op":operation,"p2_b6_15_version":1,"player":"$controller"})])
    .then_some(role)
}

pub(super) fn validate_program(record: &CardRecord, program: &CardProgram) -> LoweringResult<()> {
    let (_, types, subtypes) = parse_type_line(&record.type_line);
    if types != ["enchantment"] || subtypes != ["case"] {
        return Err(err(
            "Case layout needs an Enchantment with the Case subtype",
        ));
    }
    if !matches!(program.abilities.as_slice(), [entry, solve, upkeep]
        if exact_role(entry) == Some(Role::EntryDiscard) && exact_role(solve) == Some(Role::ToSolve)
            && exact_role(upkeep) == Some(Role::SolvedUpkeep))
    {
        return Err(err(
            "Case requires a supported complete entry, to-solve, and solved ability set",
        ));
    }
    Ok(())
}

fn own_step(step: Step, guard: InterveningCondition) -> TriggerEvent {
    TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Step {
            step,
            player: StepPlayer::Controller(PlayerRelation::Controller),
            only_first_postcombat_main: false,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: Some(guard),
    })
}

pub(super) fn lower(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityDefinition> {
    if ctx.schema_version != 6 {
        return Err(err("Case state requires schema version 6"));
    }
    let role = exact_role(ability).ok_or_else(|| err("unsupported Case role"))?;
    let (event, instructions) = match role {
        Role::EntryDiscard => (
            TriggerEvent::SelfEnteredBattlefield,
            vec![
                Operation::SelectFromHand {
                    instruction: HandSelection::Discard { count: 1 },
                },
                Operation::Draw { amount: 2 },
            ],
        ),
        Role::ToSolve => (
            own_step(Step::End, InterveningCondition::ToSolveEmptyHand),
            vec![Operation::SolveCase],
        ),
        Role::SolvedUpkeep => (
            own_step(Step::Upkeep, InterveningCondition::CaseSolved),
            vec![
                Operation::DiscardHands {
                    players: RecipientRef::Controller,
                    random_count: None,
                },
                Operation::Draw { amount: 2 },
            ],
        ),
    };
    Ok(super::make_ability(
        ability.key.clone(),
        AbilityKind::Triggered { event },
        vec![],
        instructions,
        None,
        vec![],
        None,
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn case_solver_rejects_changed_authoring_roles_and_conditions() {
        let mut source = AbilityIR {
            key: "fixture:trigger:front:n2".into(),
            ability_id: "trigger:front:n2".into(),
            face_id: Some("front".into()),
            event: "beginning_of_end_step".into(),
            active_zone: "battlefield".into(),
            destination: None,
            trust_level: "trusted".into(),
            requires_arbiter: false,
            coverage: vec![],
            capability_dependencies: vec![
                "trigger.end_step.case_crimson_pulse_solve_empty_hand".into(),
            ],
            effects: vec![
                json!({"op":"p2_b6_15_case_crimson_pulse_solve","p2_b6_15_version":1,"player":"$controller"}),
            ],
            modes: vec![],
            handlers: vec![],
            target_schema: None,
            cost_schema: None,
            event_condition: None,
            trigger_limit: None,
            provenance: json!({}),
        };
        assert!(exact_role(&source) == Some(Role::ToSolve));
        source.effects[0]["player"] = json!("$opponent");
        assert!(exact_role(&source).is_none());
        source.effects[0]["player"] = json!("$controller");
        source.event_condition = Some(json!({"field":"player","op":"eq","value":"$opponent"}));
        assert!(exact_role(&source).is_none());
        source.event_condition = None;
        source.event = "beginning_of_upkeep".into();
        assert!(exact_role(&source).is_none());
    }
}
