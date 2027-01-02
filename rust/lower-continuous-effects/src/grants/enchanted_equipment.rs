//! Bind a granted-only static sibling to the Aura that grants it to Equipment.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Value, json};

use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult};
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::continuous::{ContinuousModifier, RecipientBinding};
use np_card_program::artifacts::{AbilityKind, CardType, ObjectPredicate};
use np_game_types::object::Zone;

use super::super::common::{require_capabilities, require_static_shell, source_face_types};
use super::super::{EVENT_EVALUATE, HANDLER_CONDITIONAL_V2};

const COMPONENT_CAP: &str = "continuous.ability.static_characteristic_grant";
const ATTACHED_CAP: &str = "continuous.attached.fixed_characteristics";

fn reference(ability: &AbilityIR) -> Option<&str> {
    let [handler] = ability.handlers.as_slice() else {
        return None;
    };
    if handler.get("handler_id")?.as_str() != Some(HANDLER_CONDITIONAL_V2)
        || handler
            .get("source_condition")?
            .get("predicate")?
            .get("subtypes_all")?
            != &json!(["equipment"])
    {
        return None;
    }
    let [fragment] = handler
        .get("modifier")?
        .get("add_ability_fragments")?
        .as_array()?
        .as_slice()
    else {
        return None;
    };
    if fragment.get("kind")?.as_str() != Some("static_component") {
        return None;
    }
    fragment.get("value")?.get("semantic_key")?.as_str()
}

pub fn lower(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    lower_continuous: crate::LowerContinuousFn<'_>,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(key) = reference(ability) else {
        return Ok(None);
    };
    let bad = || {
        LoweringError::native(
            "Equipment attachment grant requires its exact separately authored static component",
        )
    };
    if ctx.schema_version < 6 {
        return Err(bad());
    }
    require_static_shell(ability, EVENT_EVALUATE)?;
    require_capabilities(
        ability,
        &[
            "continuous.ability.fixed_public_state_grant",
            COMPONENT_CAP,
            ATTACHED_CAP,
            "continuous.characteristics.fixed_public_state",
        ],
    )?;
    let (types, subtypes) = source_face_types(ctx)?;
    if !types.iter().any(|kind| kind == "enchantment")
        || !subtypes.iter().any(|kind| kind == "aura")
    {
        return Err(bad());
    }
    let suffix = ability.ability_id.strip_prefix("static:").ok_or_else(bad)?;
    let child_id = format!("static:granted:{suffix}");
    if key != format!("{}:{child_id}", ctx.record.oracle_id)
        || ctx
            .program
            .abilities
            .iter()
            .filter(|candidate| reference(candidate) == Some(key))
            .count()
            != 1
    {
        return Err(bad());
    }
    let expected = json!({
        "event":"characteristics.evaluate","handler_id":HANDLER_CONDITIONAL_V2,"schema_version":2,
        "modifier":{"add_abilities":[],"power":0,"toughness":0,"add_ability_fragments":[
            {"kind":"static_component","value":{"event":"characteristics.evaluate","grant_timestamp":null,
                "schema_version":3,"semantic_key":key}}
        ]},
        "source_condition":{"kind":"attached_matches_query","schema_version":2,"amount":null,
            "counter_name":null,"quantity":null,"predicate":{
                "colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],
                "include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,
                "subtypes_all":["equipment"],"supertypes_all":[],"tapped":null,"token":null,
                "types_all":["artifact"],"types_any":[],"zones":["battlefield"]
            }},
        "target":{"exclude_source":false,"kind":"attached","predicate":null,"target_controller":null,"types_all":[]}
    });
    if ability.handlers != [expected] {
        return Err(bad());
    }
    let mut children = ctx
        .program
        .abilities
        .iter()
        .filter(|candidate| candidate.key == key);
    let child = children.next().ok_or_else(bad)?;
    if children.next().is_some()
        || child.ability_id != child_id
        || child.resolved_face_id() != ability.resolved_face_id()
        || child.source_line().is_none()
        || child.source_line() != ability.source_line()
        || child.provenance.get("granted_only") != Some(&Value::Bool(true))
        || child.requires_arbiter
        || child.trust_level != "trusted"
    {
        return Err(bad());
    }
    require_static_shell(child, EVENT_EVALUATE)?;
    require_capabilities(child, &[ATTACHED_CAP, COMPONENT_CAP])?;
    let [handler] = child.handlers.as_slice() else {
        return Err(bad());
    };
    if handler.get("handler_id").and_then(Value::as_str)
        != Some("continuous.attached.fixed-characteristics.v1")
        || handler.get("condition")
            != Some(&json!({"relation":"source_attached_object","types_all":["creature"]}))
    {
        return Err(bad());
    }
    let child_ctx = ctx.for_ability(child)?;
    let Some(AbilityKind::Continuous {
        modifier: component,
    }) = lower_continuous(&child_ctx, child)?
    else {
        return Err(bad());
    };
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..Default::default()
    };
    if component.recipients
        != (RecipientBinding::AttachedObject {
            predicate: predicate.clone(),
        })
    {
        return Err(bad());
    }
    let modifier = ContinuousModifier {
        recipients: RecipientBinding::EnchantedEquipmentBearer { predicate },
        modifier: component.modifier,
    };
    modifier
        .validate()
        .map_err(|error| LoweringError::native(error.detail))?;
    Ok(Some(AbilityKind::Continuous { modifier }))
}

pub fn is_equipment_component(child: &AbilityIR) -> bool {
    child.ability_id.starts_with("static:granted:")
        && child.has_capability(COMPONENT_CAP)
        && child.handlers.iter().any(|handler| {
            handler.get("handler_id").and_then(Value::as_str)
                == Some("continuous.attached.fixed-characteristics.v1")
        })
}

/// A valid component is routed through the Aura, never emitted as a printed
/// static on the Aura itself. Still validate the parent independently.
pub fn is_bound_child(
    ctx: &LoweringContext<'_>,
    child: &AbilityIR,
    lower_continuous: crate::LowerContinuousFn<'_>,
) -> bool {
    child.provenance.get("granted_only") == Some(&Value::Bool(true))
        && child.ability_id.starts_with("static:granted:")
        && ctx.program.abilities.iter().any(|parent| {
            parent.trust_level == "trusted"
                && !parent.requires_arbiter
                && reference(parent) == Some(child.key.as_str())
                && ctx
                    .for_ability(parent)
                    .ok()
                    .is_some_and(|parent_ctx| matches!(lower(&parent_ctx, parent, lower_continuous), Ok(Some(_))))
        })
}
