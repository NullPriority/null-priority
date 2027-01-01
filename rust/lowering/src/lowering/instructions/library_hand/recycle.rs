//! Graveyard-to-library recycle and public land-prefix reveal handlers.
//!
//! Extracted verbatim from `w7_inst_graveyard_mill.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;

use crate::lowering::context::{LoweringContext, LoweringResult, err};
// [refactor] split from w8_graveyard_hand_ext

pub(crate) fn lower_recycle_graveyards_into_libraries(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if !targets.is_empty() {
        return Err(err(
            "`recycle_graveyards_into_libraries` does not accept target requirements",
        ));
    }
    let spec = crate::lowering::instructions::library_hand::recycle_graveyard_hand_ext::parse_recycle_graveyards_into_libraries(map)?;
    Err(err(format!(
        "`recycle_graveyards_into_libraries` (v={}, player={:?}, scope={:?}, mode={:?}) requires missing native artifact variant `Operation::RecycleGraveyardsIntoLibraries` (`PublicZoneSelection::Filtered` only allows destinations Hand/Exile/Command, not `Zone::Library`, and cannot return owned commanders)",
        spec.schema_version, spec.player, spec.scope, spec.mode
    )))
}

// ---------------------------------------------------------------------------
// 4. choose_own_graveyard_return (dist=17, solo=12, ex: Incarnation Technique)
// ---------------------------------------------------------------------------


pub(crate) fn lower_opponent_land_prefix_to_graveyard(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::LibraryInstruction;
    use serde_json::json;
    let invalid = || err("unsupported land-prefix trigger or reveal boundary");
    let ab = ctx.current_ability.ok_or_else(invalid)?;
    if ctx.schema_version < 6 || !targets.is_empty() || ab.active_zone != "battlefield"
        || ab.trigger_limit.is_some() || ab.cost_schema.is_some() || ab.target_schema.is_some()
        || !ab.handlers.is_empty() || !ab.modes.is_empty() || ab.effects.len() != 1
        || ab.effects[0].as_object() != Some(map) || ctx.instruction_child_depth != 0
        || !ab.has_coverage("current_ability_fragment_required")
        || !["library.reveal.opponents_prefix_through_land_to_graveyard",
            "library.select.reveal_until_controller", "trigger.effect.fixed_event",
            "trigger.placement.apnap", "zone.graveyard.ordered_simultaneous_arrival"]
            .iter().all(|cap| ab.has_capability(cap))
    {
        return Err(invalid());
    }
    let damaged_player = match ab.event.as_str() {
        "spell.cast" if ab.has_capability("trigger.event.normalized_spell_cast")
            && ab.event_condition.as_ref() == Some(&json!({"field":"controller","op":"eq","value":"$source.controller"}))
            && ab.effects[0] == json!({"controller":"$controller","op":"opponent_land_prefix_to_graveyard",
                "schema_version":1}) => false,
        "damage.dealt.self" if ab.has_capability("trigger.event.normalized_damage")
            && ab.event_condition.as_ref() == Some(&json!({"all":[
                {"field":"target_kind","op":"eq","value":"player"},
                {"field":"combat","op":"truthy","value":true},
                {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"}
            ]}))
            && ab.effects[0] == json!({"controller":"$controller","op":"opponent_land_prefix_to_graveyard",
                "schema_version":2,"target_player":"$context.target","land_count":4}) => true,
        _ => return Err(invalid()),
    };
    Ok(Operation::Library { instruction: LibraryInstruction::RevealThroughLand { damaged_player } })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardRecord,CardProgram,AbilityIR};
    use serde_json::json;

    #[test]
    fn land_prefix_requires_cast_or_combat_damage_and_exact_count() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let mut ab = AbilityIR {
            event:"spell.cast".into(), active_zone:"battlefield".into(),
            coverage:vec!["current_ability_fragment_required".into()],
            capability_dependencies:["library.reveal.opponents_prefix_through_land_to_graveyard",
                "library.select.reveal_until_controller","trigger.effect.fixed_event","trigger.placement.apnap",
                "zone.graveyard.ordered_simultaneous_arrival","trigger.event.normalized_spell_cast",
                "trigger.event.normalized_damage"].into_iter().map(str::to_owned).collect(),
            effects:vec![json!({"op":"opponent_land_prefix_to_graveyard","controller":"$controller","schema_version":1})],
            event_condition:Some(json!({"field":"controller","op":"eq","value":"$source.controller"})),
            ..Default::default()
        };
        let lower = |ab:&AbilityIR| {
            let mut ctx = LoweringContext::new(&record,&program,6);
            ctx.current_ability = Some(ab);
            lower_opponent_land_prefix_to_graveyard(&ctx,ab.effects[0].as_object().unwrap(),&[],&mut vec![])
        };
        assert!(lower(&ab).is_ok());
        ab.event="damage.dealt.self".into();
        assert!(lower(&ab).is_err());
        ab.event_condition=Some(json!({"all":[
            {"field":"target_kind","op":"eq","value":"player"},
            {"field":"combat","op":"truthy","value":true},
            {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"}
        ]}));
        ab.effects[0]=json!({"op":"opponent_land_prefix_to_graveyard","controller":"$controller",
            "schema_version":2,"target_player":"$context.target","land_count":4});
        assert!(lower(&ab).is_ok());
        ab.effects[0]["land_count"]=json!(3);
        assert!(lower(&ab).is_err());
    }
}
