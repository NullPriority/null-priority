//! Exact public object selection nodes emitted by the card compiler.

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use _np_rules_native::game::artifacts::instruction::{Operation, PublicObjectChoice};
use _np_rules_native::game::artifacts::TargetRequirement;
use serde_json::{Map, Value, json};

pub(in crate::lowering::choose_option) fn lower_equipped_tap_state(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let card = json!({"kind":"source_attachment","relation":"equipped_object",
                      "required_card_type":"creature","schema_version":2});
    if ctx.schema_version < 6 || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
        || !targets.is_empty()
        || !ctx.current_ability.is_some_and(|ability| ability.event == "activate"
            && ability.active_zone == "battlefield" && ability.effects.len() == 1
            && ability.modes.is_empty())
        || !["attachment.reference.current_or_lki", "object.reference.source_attachment_information",
            "permanent.tap.effect", "permanent.untap.effect", "permanent.tap_state.optional_choice"]
            .iter().all(|cap| ctx.has_capability(cap))
        || json!({
            "op":"choose_option","optional_equipped_tap_state":1,"player":"$controller",
            "prompt":"Change the equipped creature's tap state?",
            "options":[{"id":"tap","label":"Tap"},{"id":"untap","label":"Untap"},
                       {"id":"decline","label":"Leave unchanged"}],
            "then_by_choice":{"tap":[{"op":"tap","card":card}],
                              "untap":[{"op":"untap","card":card}],"decline":[]}
        }).as_object() != Some(map)
    {
        return Err(err("Equipped tap-state choice requires the exact attachment reference and options"));
    }
    Ok(Operation::ChoosePublicObject { choice: PublicObjectChoice::EquippedCreatureTapState })
}

pub(super) fn lower(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use PublicObjectChoice::*;
    let invalid = || err("Public object selection requires the exact source, roles and result");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    if ctx.schema_version < 6 || ctx.instruction_child_depth != 0 {
        return Err(invalid());
    }
    let exact = |node: Value| node.as_object() == Some(map);
    let base = |event: &str, zone: &str| {
        ability.event == event && ability.active_zone == zone && ability.effects.len() == 1
            && ability.modes.is_empty() && ctx.current_mode.is_none()
    };
    let has = |caps: &[&str]| caps.iter().all(|cap| ctx.has_capability(cap));
    let choice = if base("permanent.enter.self", "battlefield") && targets.is_empty()
        && has(&["permanent.destroy.fixed_set", "quantity_expression.public_characteristic_aggregate"])
        && exact(json!({"op":"choose_objects","opponent_greatest_power_destruction":1,"player":"$controller"}))
    {
        GreatestPowerDestroyEachOpponent
    } else if ability.event.starts_with("saga.chapter.")
        && ability.active_zone == "battlefield" && ability.effects.len() == 1
        && ability.modes.is_empty() && ctx.current_mode.is_none()
        && targets == [TargetRequirement::OpponentPlayer]
        && has(&["counter.producer.saga_lore", "permanent.exile.effect",
                 "quantity_expression.public_characteristic_aggregate", "target.revalidate_resolution"])
        && exact(json!({"op":"choose_objects","opponent_greatest_power_exile":{
            "opponent":"$target.0","schema_version":1
        },"player":"$controller"}))
    {
        GreatestPowerExileTargetOpponent
    } else if base("activate", "battlefield") && targets.is_empty()
        && has(&["zone.exile.commander_owned_face_up_artifact_to_hand"])
        && exact(json!({"op":"choose_objects","owned_face_up_artifact_exile_return":{
            "rules_scope":"commander","schema_version":1
        },"player":"$controller"}))
    {
        OwnedFaceUpArtifactToHand
    } else if base("resolve", "stack") && targets.is_empty()
        && has(&["damage.redirection.controller_scope_until_cleanup"])
        && exact(json!({
            "op":"choose_objects","controller_damage_redirection_choice":1,"minimum":1,"maximum":1,
            "prompt":"Choose a creature or planeswalker you control.",
            "selector":{"categories":["permanent"],"controller_relation":"you",
                "types_any":["creature","planeswalker"],"zones":["battlefield"]},"then":[]
        }))
    {
        ControllerDamageRedirection
    } else if ability.event == "resolve" && ability.active_zone == "stack"
        && ctx.current_mode.is_some() && targets.is_empty()
        && has(&["casting.additional_cost.spree_fixed_modes",
                 "continuous.resolution.fixed_characteristics_until_end_of_turn",
                 "permanent.indestructible.ordinary"])
        && exact(json!({
            "op":"choose_objects","controlled_creature_protection_choice":1,"minimum":1,"maximum":1,
            "prompt":"Choose a creature you control to gain indestructible until end of turn.",
            "selector":{"categories":["permanent"],"controller_relation":"you",
                        "types_all":["creature"],"zones":["battlefield"]},
            "then":[{"op":"grant_keyword_until_end_of_turn","card":"$selected.0","keyword":"Indestructible"}]
        }))
    {
        ControlledCreatureIndestructible
    } else {
        return Err(invalid());
    };
    Ok(Operation::ChoosePublicObject { choice })
}
