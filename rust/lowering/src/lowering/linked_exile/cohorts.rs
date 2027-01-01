//! Exact source envelopes for public linked exile cohorts.

use serde_json::{Value, json};

use _np_rules_native::game::artifacts::action_targets::TargetGroup;
use _np_rules_native::game::artifacts::instruction::{
    LinkedExileSubject, LinkedReturnDestination, Operation,
};
use _np_rules_native::game::state::ExileLinkLifetime;

use crate::lowering::{
    context::{LoweringContext, LoweringResult, err},
    input::AbilityIR,
};

pub(in crate::lowering) fn opponent_nonland_group(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<TargetGroup>> {
    if !ability
        .effects
        .iter()
        .any(|effect| effect.pointer("/spec/announced_opponents").is_some())
    {
        return Ok(None);
    }
    let invalid = || {
        err("linked opponent exile requires its exact source entry and per-controller announcement")
    };
    let required_caps = [
        "target.set.one_per_player",
        "target.revalidate_resolution",
        "zone.exile_until_source_departure.announced_opponent_set",
    ];
    if ctx.schema_version != 6
        || ability.event != "permanent.enter.self"
        || ability.active_zone != "battlefield"
        || !ability.modes.is_empty()
        || !required_caps.iter().all(|cap| ability.has_capability(cap))
        || ability.target_schema.as_ref()
            != Some(&json!({
                "categories": ["permanent"], "controller_relation": "opponent",
                "count_parameter": {"parameter": "any_number", "schema_version": 2, "selection": "up_to"},
                "distinct_controllers": true, "retain_controller": true,
                "types_none": ["land"], "zones": ["battlefield"],
            }))
    {
        return Err(invalid());
    }
    let [exile, return_node] = ability.effects.as_slice() else {
        return Err(invalid());
    };
    let binding = exile
        .get("binding_id")
        .and_then(Value::as_str)
        .filter(|key| !key.is_empty())
        .ok_or_else(invalid)?;
    let spec = json!({
        "announced_opponents": true, "controller": "owner", "entry_counters": [],
        "keywords": [], "schema_version": 6, "tapped": false, "timing": "source_departure",
    });
    if *exile
        != json!({
            "op": "linked_exile_return", "phase": "exile", "binding_id": binding, "cards": "$targets", "spec": spec,
        })
        || *return_node
            != json!({
                "op": "linked_exile_return", "phase": "return", "binding_id": binding, "spec": spec,
            })
    {
        return Err(invalid());
    }
    Ok(Some(TargetGroup::opposing_nonlands_per_controller()))
}

/// Verify a Saga chapter's nonland, non-Saga selection across all players.
pub(in crate::lowering) fn nonsaga_nonland_group(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<Option<TargetGroup>> {
    if !ability.has_capability("zone.exile_until_source_departure.announced_non_saga_player_set") {
        return Ok(None);
    }
    let invalid = || err("Saga exile needs a retained controller and matching departure pair");
    if ctx.schema_version < 6 || ability.active_zone != "battlefield"
        || !matches!(ability.event.as_str(), "saga.chapter.1" | "saga.chapter.2")
        || !ability.modes.is_empty()
        || !["target.set.one_per_player","target.revalidate_resolution","zone.linked_exile_return.fixed"]
            .iter().all(|capability| ability.has_capability(capability))
        || ability.target_schema.as_ref() != Some(&json!({
            "categories":["permanent"],"controller_relation":"any",
            "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"},
            "distinct_controllers":true,"retain_controller":true,
            "subtypes_none":["saga"],"types_none":["land"],"zones":["battlefield"],
        }))
    {
        return Err(invalid());
    }
    let [exile, return_node] = ability.effects.as_slice() else { return Err(invalid()); };
    let binding = exile.get("binding_id").and_then(Value::as_str)
        .filter(|value| !value.is_empty()).ok_or_else(invalid)?;
    let spec = json!({"controller":"owner","entry_counters":[],"keywords":[],
        "schema_version":2,"tapped":false,"timing":"source_departure"});
    if *exile != json!({"op":"linked_exile_return","phase":"exile","binding_id":binding,"cards":"$targets","spec":spec})
        || *return_node != json!({"op":"linked_exile_return","phase":"return","binding_id":binding,"spec":spec})
    {
        return Err(invalid());
    }
    Ok(Some(TargetGroup::nonsaga_nonlands_per_controller()))
}

pub(in crate::lowering) fn opponent_graveyard_group(
    ctx: &LoweringContext<'_>, schema: &Value,
) -> LoweringResult<TargetGroup> {
    let invalid = || err("per-opponent reanimation requires its exact mandatory entry and optional graveyard roles");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    if ctx.schema_version != 6 || ctx.has_instruction_children() || ability.requires_arbiter
        || ability.trust_level != "trusted" || !ability.handlers.is_empty() || !ability.modes.is_empty()
        || ability.event != "permanent.enter.self" || ability.active_zone != "battlefield"
        || ability.template_id() != Some("opponent-graveyard-targeted-entry-v1")
        || ability.event_condition.is_some() || ability.trigger_limit.is_some() || ability.cost_schema.is_some()
        || !["target.revalidate_resolution","target.set.one_per_player","trigger.event.normalized_zone_change",
            "trigger.placement.apnap","zone.change.destination_replacement","zone.move.fixed_public_set",
            "zone.reanimate.opponent_graveyard_target_groups"].iter().all(|cap| ability.has_capability(cap))
        || ability.effects.as_slice() != [json!({"op":"choose_option","cards":"$targets","player":"$controller",
            "opponent_graveyard_trigger_return":1})]
        || *schema != json!({"globally_distinct":true,"opponent_graveyard_target_groups":true,"groups":[{
            "categories":["card"],"id":"opponent_graveyard","min":0,"max":1,"owner_relation":"opponent",
            "token":false,"types_any":["creature"],"zones":["graveyard"]
        }]})
    {
        return Err(invalid());
    }
    Ok(TargetGroup::opposing_graveyard_creatures_per_owner())
}

pub(in crate::lowering) fn damaged_death_reanimation(
    schema_version: u16, ability: &AbilityIR,
) -> LoweringResult<bool> {
    const CAP: &str = "trigger.dies.dread_slaver_reanimate_black_zombie";
    if !ability.has_capability(CAP) {
        return Ok(false);
    }
    if schema_version != 6 || ability.event != "dies" || ability.active_zone != "battlefield"
        || ability.requires_arbiter || ability.trust_level != "trusted"
        || ability.template_id() != Some("p2-b6-50-dread-slaver-v1")
        || !ability.handlers.is_empty() || !ability.modes.is_empty() || ability.destination.is_some()
        || ability.target_schema.is_some() || ability.event_condition.is_some()
        || ability.cost_schema.is_some() || ability.trigger_limit.is_some()
        || ability.effects.as_slice() != [json!({"op":"p2_b6_50_dread_slaver",
            "p2_b6_50_version":1,"player":"$controller"})]
    {
        return Err(err("damaged creature return needs the exact source damage and death producer"));
    }
    Ok(true)
}

pub(in crate::lowering) fn graveyard_exchange(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<Vec<Operation>>> {
    if damaged_death_reanimation(ctx.schema_version, ability)? {
        return Ok(Some(vec![Operation::ReanimateObservedDeathWithForm {
            form: _np_rules_native::game::artifacts::instruction::ReanimatedForm::BlackZombie,
        }]));
    }
    if ability.effects.iter().any(|effect| effect.get("opponent_graveyard_trigger_return").is_some()) {
        let schema = ability.target_schema.as_ref().ok_or_else(|| err("per-opponent return needs its target groups"))?;
        opponent_graveyard_group(ctx, schema)?;
        return Ok(Some(vec![Operation::ReanimateOpposingGraveyardCohort]));
    }
    if ability.effects.iter().any(|effect| {
        effect.get("op").and_then(Value::as_str) == Some("sacrifice_other_creatures_then_return_prior_graveyard")
    }) {
        return lower_cast_entry_graveyard_exchange(ctx, ability).map(Some);
    }
    if !ability
        .effects
        .iter()
        .any(|effect| effect.get("graveyard_exile_sacrifice_return").is_some())
    {
        return Ok(None);
    }
    let nodes = ["exile", "sacrifice", "return"].map(|phase| {
        json!({
            "op": "linked_exile_return", "graveyard_exile_sacrifice_return": 1, "phase": phase,
        })
    });
    if ctx.schema_version != 6
        || ability.event != "resolve"
        || ability.active_zone != "stack"
        || !ability.modes.is_empty()
        || ability.target_schema.is_some()
        || ability.effects != nodes
        || !ability.has_capability("resolution.graveyard.exile_sacrifice_return")
        || !ability.has_capability("zone.linked_exile_return.fixed")
    {
        return Err(err(
            "graveyard exchange requires its exact ordered untargeted spell clauses",
        ));
    }
    Ok(Some(vec![
        Operation::LinkedExileSetup {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            subject: LinkedExileSubject::GraveyardCreatures,
        },
        Operation::SacrificeAllBattlefieldCreatures,
        Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::BattlefieldOwner,
            tapped: false,
            delayed_next_end_step: false,
            entry_counters: Vec::new(),
            transformed: false,
        },
    ]))
}

fn lower_cast_entry_graveyard_exchange(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Vec<Operation>> {
    if ctx.schema_version != 6 || ability.requires_arbiter || ability.trust_level != "trusted"
        || ability.template_id() != Some("cast-entry-sacrifice-others-return-prior-graveyard-v1")
        || ability.event != "permanent.enter.self" || ability.active_zone != "battlefield"
        || !ability.modes.is_empty() || !ability.handlers.is_empty() || ability.destination.is_some()
        || ability.target_schema.is_some() || ability.cost_schema.is_some() || ability.trigger_limit.is_some()
        || !ability.has_coverage("intervening_condition")
        || !["trigger.condition.source_entry_cast", "trigger.event.normalized_zone_change",
            "trigger.placement.apnap", "zone.change.destination_replacement",
            "zone.reanimate.all_non_sacrificed_after_mass_sacrifice",
        ].iter().all(|capability| ability.has_capability(capability))
        || ability.event_condition.as_ref() != Some(&json!({
            "field":"source_entry_cast_by_controller", "op":"eq", "value":true,
        }))
        || ability.effects.as_slice() != [json!({
            "op":"sacrifice_other_creatures_then_return_prior_graveyard", "source":"$source",
        })]
    {
        return Err(err("cast entry graveyard exchange requires its exact cast and sacrifice clauses"));
    }
    Ok(vec![
        Operation::SacrificeOtherBattlefieldCreatures,
        Operation::ReturnGraveyardCreaturesExceptSacrificed,
    ])
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};

    #[test]
    fn damaged_death_return_requires_the_pinned_observer_body() {
        let mut ability = AbilityIR {
            event:"dies".into(), active_zone:"battlefield".into(), trust_level:"trusted".into(),
            provenance:json!({"template_id":"p2-b6-50-dread-slaver-v1"}),
            capability_dependencies:vec!["trigger.dies.dread_slaver_reanimate_black_zombie".into()],
            effects:vec![json!({"op":"p2_b6_50_dread_slaver","p2_b6_50_version":1,"player":"$controller"})],
            ..Default::default()
        };
        assert_eq!(damaged_death_reanimation(6, &ability).unwrap(), true);
        ability.effects[0]["player"] = json!("$owner");
        assert!(damaged_death_reanimation(6, &ability).is_err());
    }

    #[test]
    fn graveyard_exchange_requires_cast_entry_and_unmodified_source() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut ability = AbilityIR {
            event: "permanent.enter.self".into(), active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            provenance: json!({"template_id":"cast-entry-sacrifice-others-return-prior-graveyard-v1"}),
            capability_dependencies: ["trigger.condition.source_entry_cast", "trigger.event.normalized_zone_change",
                "trigger.placement.apnap", "zone.change.destination_replacement",
                "zone.reanimate.all_non_sacrificed_after_mass_sacrifice"].map(str::to_owned).to_vec(),
            coverage: vec!["intervening_condition".into()],
            event_condition: Some(json!({"field":"source_entry_cast_by_controller", "op":"eq", "value":true})),
            effects: vec![json!({"op":"sacrifice_other_creatures_then_return_prior_graveyard", "source":"$source"})],
            ..Default::default()
        };
        assert_eq!(graveyard_exchange(&ctx, &ability).unwrap().unwrap(), [
            Operation::SacrificeOtherBattlefieldCreatures,
            Operation::ReturnGraveyardCreaturesExceptSacrificed,
        ]);
        let mut narrowed = ability.clone();
        narrowed.event_condition.as_mut().unwrap()["origin"] = json!("hand");
        assert!(graveyard_exchange(&ctx, &narrowed).is_err());
        ability.effects[0]["source"] = json!("$context.card");
        assert!(graveyard_exchange(&ctx, &ability).is_err());
    }

    #[test]
    fn saga_exile_cohort_keeps_all_players_and_excludes_other_sagas() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut ability = AbilityIR {
            event: "saga.chapter.1".into(), active_zone: "battlefield".into(),
            capability_dependencies: [
                "zone.exile_until_source_departure.announced_non_saga_player_set",
                "zone.linked_exile_return.fixed", "target.set.one_per_player", "target.revalidate_resolution",
            ].map(str::to_owned).to_vec(),
            target_schema: Some(json!({
                "categories":["permanent"],"controller_relation":"any",
                "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"},
                "distinct_controllers":true,"retain_controller":true,
                "subtypes_none":["saga"],"types_none":["land"],"zones":["battlefield"],
            })),
            ..Default::default()
        };
        let spec = json!({"controller":"owner","entry_counters":[],"keywords":[],
            "schema_version":2,"tapped":false,"timing":"source_departure"});
        ability.effects = vec![
            json!({"op":"linked_exile_return","phase":"exile","binding_id":"test","cards":"$targets","spec":spec.clone()}),
            json!({"op":"linked_exile_return","phase":"return","binding_id":"test","spec":spec}),
        ];
        assert_eq!(nonsaga_nonland_group(&ctx,&ability).unwrap(), Some(TargetGroup::nonsaga_nonlands_per_controller()));
        let mut bad = ability.clone();
        bad.target_schema.as_mut().unwrap()["retain_controller"] = json!(false);
        assert!(nonsaga_nonland_group(&ctx, &bad).is_err());
        ability.effects[1]["binding_id"] = json!("different");
        assert!(nonsaga_nonland_group(&ctx, &ability).is_err());
    }

    #[test]
    fn linked_public_cohorts_reject_swapped_phases_and_unlocked_targets() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut exchange = AbilityIR {
            event: "resolve".into(), active_zone: "stack".into(),
            capability_dependencies: vec!["resolution.graveyard.exile_sacrifice_return".into(),
                "zone.linked_exile_return.fixed".into()],
            effects: ["exile", "sacrifice", "return"].into_iter().map(|phase| json!({
                "op":"linked_exile_return","phase":phase,"graveyard_exile_sacrifice_return":1,
            })).collect(),
            ..Default::default()
        };
        assert!(matches!(
            &graveyard_exchange(&ctx, &exchange).unwrap().unwrap()[..],
            [
                Operation::LinkedExileSetup {
                    subject: LinkedExileSubject::GraveyardCreatures,
                    ..
                },
                Operation::SacrificeAllBattlefieldCreatures,
                Operation::ReturnLinkedExiled { .. },
            ]
        ));
        exchange.effects.swap(0, 1);
        assert!(graveyard_exchange(&ctx, &exchange).is_err());

        let spec = json!({"announced_opponents":true,"controller":"owner","entry_counters":[],
            "keywords":[],"schema_version":6,"tapped":false,"timing":"source_departure"});
        let mut opponent = AbilityIR {
            event: "permanent.enter.self".into(),
            active_zone: "battlefield".into(),
            capability_dependencies: vec![
                "target.set.one_per_player".into(),
                "target.revalidate_resolution".into(),
                "zone.exile_until_source_departure.announced_opponent_set".into(),
            ],
            target_schema: Some(
                json!({"categories":["permanent"],"controller_relation":"opponent",
                "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"},
                "distinct_controllers":true,"retain_controller":true,"types_none":["land"],"zones":["battlefield"]}),
            ),
            effects: vec![
                json!({"op":"linked_exile_return","phase":"exile","cards":"$targets","binding_id":"pair","spec":spec}),
                json!({"op":"linked_exile_return","phase":"return","binding_id":"pair","spec":spec}),
            ],
            ..Default::default()
        };
        assert_eq!(
            opponent_nonland_group(&ctx, &opponent).unwrap(),
            Some(TargetGroup::opposing_nonlands_per_controller())
        );
        let mut bad = opponent.clone();
        bad.effects[1]["binding_id"] = json!("different");
        assert!(opponent_nonland_group(&ctx, &bad).is_err());
        opponent.target_schema.as_mut().unwrap()["retain_controller"] = json!(false);
        assert!(opponent_nonland_group(&ctx, &opponent).is_err());
    }
}
