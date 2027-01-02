//! Exile a controlled permanent across a separately paid return activation.

use np_lowering_input::context::{LoweringContext, LoweringResult, err};
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::instruction::{
    LinkedExileSubject, LinkedReturnDestination, Operation,
};
use np_card_program::artifacts::{ControllerRelation, TargetRequirement};
use np_game_types::object::ExileLinkLifetime;
use np_game_types::object::Zone;
use serde_json::{Map, Value, json};

fn shell(ability: &AbilityIR, field: &str) -> bool {
    ability.event == "activate"
        && ability.active_zone == "battlefield"
        && ability.modes.is_empty()
        && ability.has_capability("zone.exile.linked_ability_pair")
        && ability.has_capability("zone.change.destination_replacement")
        && ability
            .cost_schema
            .as_ref()
            .is_some_and(|cost| cost[field] == true)
}

pub fn lower(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    let Some(marker) = map.get("linked_exile_play") else {
        return Ok(None);
    };
    let mode = marker.get("mode").and_then(Value::as_str);
    if !matches!(
        mode,
        Some("activated_exile_own_permanent" | "activated_return_exiled_to_battlefield")
    ) {
        return Ok(None);
    }
    let invalid = || err("activated exile and return need the same checked source pair");
    let binding = marker
        .get("binding_id")
        .and_then(Value::as_str)
        .filter(|key| !key.is_empty())
        .ok_or_else(invalid)?;
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let select = json!({"card":"$target.0","op":"exile",
        "linked_exile_play":{"binding_id":binding,"mode":"activated_exile_own_permanent","schema_version":1}});
    let ret = json!({"op":"exile",
        "linked_exile_play":{"binding_id":binding,"mode":"activated_return_exiled_to_battlefield","schema_version":1}});
    let target = json!({"categories":["permanent"],"controller_relation":"you","count":1,"zones":["battlefield"]});
    let mut members = ctx.program.abilities.iter().filter(|candidate| {
        candidate.resolved_face_id() == ability.resolved_face_id()
            && candidate.effects.iter().any(|effect| {
                effect
                    .pointer("/linked_exile_play/binding_id")
                    .and_then(Value::as_str)
                    == Some(binding)
            })
    });
    let paired = matches!((members.next(), members.next(), members.next()), (Some(a),Some(b),None)
    if [(a,b),(b,a)].into_iter().any(|(before, after)| {
        shell(before, "tap_source") && shell(after, "sacrifice_source")
            && before.effects.as_slice() == [select.clone()] && after.effects.as_slice() == [ret.clone()]
            && before.target_schema.as_ref() == Some(&target) && after.target_schema.is_none()
            && before.has_capability("target.revalidate_resolution")
            && after.has_capability("activation.source_zone_change.fixed")
            && (ability.key == before.key || ability.key == after.key)
    }));
    if ctx.schema_version != 6
        || ctx.has_instruction_children()
        || !paired
        || !matches!(ability.effects.as_slice(), [op] if op.as_object() == Some(map))
    {
        return Err(invalid());
    }
    if select.as_object() == Some(map) {
        if !matches!(targets, [TargetRequirement::Object { predicate }]
            if predicate.zones == [Zone::Battlefield] && predicate.controller == ControllerRelation::ContextController)
        {
            return Err(invalid());
        }
        return Ok(Some(Operation::LinkedExileSetup {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            subject: LinkedExileSubject::Targets { slots: vec![0] },
        }));
    }
    if ret.as_object() != Some(map) || !targets.is_empty() {
        return Err(invalid());
    }
    Ok(Some(Operation::ReturnLinkedExiled {
        lifetime: ExileLinkLifetime::LinkedSourceEffect,
        destination: LinkedReturnDestination::BattlefieldController,
        tapped: false,
        delayed_next_end_step: false,
        entry_counters: vec![],
        transformed: false,
    }))
}
