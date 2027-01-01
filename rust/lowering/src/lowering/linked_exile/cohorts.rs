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

pub(in crate::lowering) fn graveyard_exchange(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<Vec<Operation>>> {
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};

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
