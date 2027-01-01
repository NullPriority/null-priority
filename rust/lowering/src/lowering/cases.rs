//! Lower the checked Case source envelopes into ordinary Case actions.

use super::context::{LoweringContext, LoweringResult, err};
use super::input::{AbilityIR, CardProgram, CardRecord, parse_type_line};
use _np_rules_native::game::artifacts::trigger::PlayerRelation;
use _np_rules_native::game::artifacts::{
    AbilityDefinition, AbilityKind, HandSelection, Operation, RecipientRef, TriggerEvent,
};
use _np_rules_native::game::events::{
    Cardinality, CaseSolveCondition, InterveningCondition, SourceRoster, StepPlayer, Subscription, Timing,
};
use _np_rules_native::game::scheduler::Step;
use serde_json::json;

#[derive(Clone, Copy, Eq, PartialEq)]
enum Role {
    EntryDiscard,
    ToSolve,
    SolvedUpkeep,
    UpkeepSurveil,
    SolveGraveyardCount,
    SolvedCopy,
    SolvePublic(CaseSolveCondition),
    SolvedSpellDraw,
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
    if ability.event_condition.as_ref().is_some_and(|value| !value.is_null()) {
        return typed_case_role(ability).or_else(|| graveyard_case_role(ability));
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

fn typed_case_role(ability: &AbilityIR) -> Option<Role> {
    let guard = ability.event_condition.as_ref()?;
    let [node] = ability.effects.as_slice() else { return None };
    if ability.event == "step.begin" && guard == &json!({"all":[
        {"field":"player","op":"eq","value":"$source.controller"},
        {"field":"step","op":"eq","value":"end"},
    ]})
        && ability.capability_dependencies == ["trigger.effect.fixed_event",
            "trigger.placement.apnap","trigger.source.fixed_maintenance"]
        && node == &json!({"op":"solve_case","schema_version":1,"condition":node["condition"]})
    {
        let condition: CaseSolveCondition = serde_json::from_value(node["condition"].clone()).ok()?;
        return condition.is_valid().then_some(Role::SolvePublic(condition));
    }
    (ability.event == "spell.cast"
        && guard == &json!({"all":[
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"field":"types","op":"contains_any","value":["instant","sorcery"]},
            {"field":"case_solved","op":"eq","value":true},
        ]})
        && ability.capability_dependencies == ["trigger.effect.fixed_event",
            "trigger.event.normalized_spell_cast","trigger.placement.apnap","zone.draw.library_to_hand"]
        && node == &json!({"op":"draw","player":"$controller","count":1,"private":true}))
    .then_some(Role::SolvedSpellDraw)
}

pub(super) fn has_native_role(ability: &AbilityIR) -> bool {
    exact_role(ability).is_some()
}

fn graveyard_case_role(ability: &AbilityIR) -> Option<Role> {
    let phase = |step| json!({"all":[
        {"field":"player","op":"eq","value":"$source.controller"},
        {"field":"step","op":"eq","value":step}
    ]});
    let guard = ability.event_condition.as_ref()?;
    match ability.event.as_str() {
        "step.begin" if guard == &phase("upkeep")
            && ability.effects == [json!({"count":1,"op":"surveil","player":"$controller"})]
            && ability.capability_dependencies == [
                "library.surveil.fixed_controller","trigger.effect.fixed_event","trigger.placement.apnap"] =>
            Some(Role::UpkeepSurveil),
        "step.begin" if guard == &json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"end"},
            {"field":"p2_b1_19_case_visage_can_solve","op":"eq","value":true}
        ]}) && ability.effects == [json!({"op":"p2_b1_19_case_visage_solve","p2_b1_19_version":1})]
            && ability.capability_dependencies == [
                "trigger.case.visage_to_solve_fifteen_graveyard","trigger.placement.apnap"] =>
            Some(Role::SolveGraveyardCount),
        "spell.cast" if guard == &json!({"all":[
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"field":"types","op":"contains_any","value":["creature"]},
            {"field":"p2_b1_19_case_visage_solved_nonlegendary_cast","op":"eq","value":true}
        ]}) && ability.effects == [json!({"op":"p2_b1_19_case_visage_copy_spell","p2_b1_19_version":1})]
            && ability.capability_dependencies == ["stack.copy.additional_spell_copy",
                "trigger.case.visage_solved_copy_nonlegendary_creature_spell",
                "trigger.event.normalized_public_action","trigger.placement.apnap"] =>
            Some(Role::SolvedCopy),
        _ => None,
    }
}

pub(super) fn validate_program(record: &CardRecord, program: &CardProgram) -> LoweringResult<()> {
    let (_, types, subtypes) = parse_type_line(&record.type_line);
    if types != ["enchantment"] || subtypes != ["case"] {
        return Err(err(
            "Case layout needs an Enchantment with the Case subtype",
        ));
    }
    if let [ordinary, solve, solved] = program.abilities.as_slice()
        && matches!(exact_role(solve), Some(Role::SolvePublic(
            CaseSolveCondition::InstantOrSorcerySpellsCast { minimum: 4 }
        )))
        && exact_role(solved) == Some(Role::SolvedSpellDraw)
        && instant_sorcery_reduction(record, program, ordinary)?
    {
        return Ok(());
    }
    if !matches!(program.abilities.as_slice(), [entry, solve, upkeep]
        if matches!((exact_role(entry),exact_role(solve),exact_role(upkeep)),
            (Some(Role::EntryDiscard),Some(Role::ToSolve),Some(Role::SolvedUpkeep))
            | (Some(Role::UpkeepSurveil),Some(Role::SolveGraveyardCount),Some(Role::SolvedCopy))))
    {
        return Err(err(
            "Case requires a supported complete entry, to-solve, and solved ability set",
        ));
    }
    Ok(())
}

fn instant_sorcery_reduction(
    record: &CardRecord, program: &CardProgram, ability: &AbilityIR,
) -> LoweringResult<bool> {
    use _np_rules_native::game::artifacts::action_targets::AffectedSpellController;
    use _np_rules_native::game::artifacts::{CardType, CastCostModifier, ObjectPredicate};
    use _np_rules_native::game::state::Zone;
    if ability.capability_dependencies != ["casting.cost.modifier.fixed_query"] {
        return Ok(false);
    }
    let ctx = LoweringContext::new(record, program, 6);
    Ok(matches!(super::costs::lower_cost_modifier(&ctx, ability)?,
        Some(AbilityKind::CastCost { modifier }) if modifier == CastCostModifier {
            rule: None,
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack], types_any: vec![CardType::Instant, CardType::Sorcery],
                ..Default::default()
            },
            affected_controller: AffectedSpellController::SourceController,
            generic_increase: 0, generic_reduction: 1,
            quantity: None, applies_to_self: false, condition: None, target_condition: None,
        }))
}

fn own_step(step: Step, guard: Option<InterveningCondition>) -> TriggerEvent {
    TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Step {
            step,
            player: StepPlayer::Controller(PlayerRelation::Controller),
            only_first_postcombat_main: false,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: guard,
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
        Role::SolvePublic(condition) => (
            own_step(Step::End, Some(InterveningCondition::ToSolveCase { condition })),
            vec![Operation::SolveCase],
        ),
        Role::SolvedSpellDraw => (TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::case_controller_instant_or_sorcery_cast(),
            cardinality: Cardinality::EachMember, limit: None,
            intervening: Some(InterveningCondition::CaseSolved),
        }), vec![Operation::Draw { amount: 1 }]),
        Role::UpkeepSurveil => (own_step(Step::Upkeep, None), vec![Operation::Library {
            instruction: _np_rules_native::game::artifacts::LibraryInstruction::Surveil { count: 1 },
        }]),
        Role::SolveGraveyardCount => (own_step(Step::End, Some(InterveningCondition::ToSolveGraveyardCount { minimum: 15 })),
            vec![Operation::SolveCase]),
        Role::SolvedCopy => (TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::case_controller_nonlegendary_creature_cast(),
            cardinality: Cardinality::EachMember, limit: None,
            intervening: Some(InterveningCondition::CaseSolved),
        }), vec![Operation::CopyStackItem {
            source: _np_rules_native::game::artifacts::instruction::StackCopySource::EventSpellCopySource,
            target_mode: _np_rules_native::game::artifacts::instruction::StackCopyTargetMode::RetainTargetsOnly,
        }]),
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
            own_step(Step::End, Some(InterveningCondition::ToSolveEmptyHand)),
            vec![Operation::SolveCase],
        ),
        Role::SolvedUpkeep => (
            own_step(Step::Upkeep, Some(InterveningCondition::CaseSolved)),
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

    #[test]
    fn case_cast_roles_require_exact_controller_threshold_and_draw() {
        let mut source = AbilityIR {
            key: "fixture:trigger:front:n2".into(),
            ability_id: "trigger:front:n2".into(),
            face_id: Some("front".into()),
            event: "step.begin".into(),
            active_zone: "battlefield".into(),
            destination: None,
            trust_level: "trusted".into(),
            requires_arbiter: false,
            coverage: vec![],
            capability_dependencies: vec![
                "trigger.effect.fixed_event".into(),
                "trigger.placement.apnap".into(),
                "trigger.source.fixed_maintenance".into(),
            ],
            effects: vec![json!({"op":"solve_case","schema_version":1,"condition":{
                "kind":"instant_or_sorcery_spells_cast","minimum":4,
            }})],
            modes: vec![],
            handlers: vec![],
            target_schema: None,
            cost_schema: None,
            event_condition: Some(json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"step","op":"eq","value":"end"},
            ]})),
            trigger_limit: None,
            provenance: json!({}),
        };
        assert!(exact_role(&source) == Some(Role::SolvePublic(
            CaseSolveCondition::InstantOrSorcerySpellsCast { minimum: 4 }
        )));
        source.effects[0]["condition"]["minimum"] = json!(0);
        assert!(exact_role(&source).is_none());
        source.effects[0]["condition"]["minimum"] = json!(4);
        source.event_condition.as_mut().unwrap()["all"][1]["value"] = json!("upkeep");
        assert!(exact_role(&source).is_none());

        source.event = "spell.cast".into();
        source.event_condition = Some(json!({"all":[
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"field":"types","op":"contains_any","value":["instant","sorcery"]},
            {"field":"case_solved","op":"eq","value":true},
        ]}));
        source.capability_dependencies = vec![
            "trigger.effect.fixed_event".into(),
            "trigger.event.normalized_spell_cast".into(),
            "trigger.placement.apnap".into(),
            "zone.draw.library_to_hand".into(),
        ];
        source.effects = vec![json!({"op":"draw","player":"$controller","count":1,"private":true})];
        assert!(exact_role(&source) == Some(Role::SolvedSpellDraw));
        source.effects[0]["count"] = json!(2);
        assert!(exact_role(&source).is_none());
        source.effects[0]["count"] = json!(1);
        source.event_condition.as_mut().unwrap()["all"][0]["value"] = json!("$opponent");
        assert!(exact_role(&source).is_none());
    }
}
