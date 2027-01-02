//! The quoted targeted tap-to-return grant, with a separately verified child.

use np_lowering_input::context::{LoweringContext, LoweringResult, err};
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::{
    AbilityKind, Operation, TargetRequirement, action_targets::TargetGroup, temporary_activation,
};
use serde_json::{Value, json};

const QUOTE: &str = "Return target nonland permanent to its owner's hand.";
const CAPS: &[&str] = &[
    "permanent.return.owner_hand",
    "target.permanent.characteristic_predicate",
    "target.revalidate_resolution",
];

fn binding<'a>(
    ctx: &LoweringContext<'a>,
    node: &Value,
    parent: &'a AbilityIR,
    lower_activation: &dyn Fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<AbilityKind>>,
    lower_targets: &dyn Fn(&LoweringContext<'_>, &Value) -> LoweringResult<Vec<TargetRequirement>>,
) -> LoweringResult<Option<&'a AbilityIR>> {
    let value = &node["ability_fragments"][0]["value"];
    if node["op"] != "apply_source_characteristics_until_end_of_turn"
        || node["schema_version"] != 7
        || value["effect_text"] != QUOTE
    {
        return Ok(None);
    }
    let fail = || err("temporary bounce requires its exact printed grant and executable tap child");
    let line = parent
        .source_line()
        .filter(|line| *line > 0)
        .ok_or_else(fail)?;
    let local = format!("ability:granted:front:n{line}");
    let key = format!("{}:{local}", ctx.record.oracle_id);
    let source_line = format!("Until end of turn, target creature gains \"{{T}}: {QUOTE}\"");
    if ctx.schema_version != 6
        || ctx.record.layout != "normal"
        || !ctx.face.is_some_and(|face| face.face_id == "front")
        || parent.event != "resolve"
        || parent.active_zone != "stack"
        || parent.trust_level != "trusted"
        || parent.requires_arbiter
        || parent.ability_id != "spell:front"
        || parent.resolved_face_id() != Some("front")
        || parent.key != format!("{}:spell:front", ctx.record.oracle_id)
        || !parent.has_capability("continuous.ability.temporary_quoted_grant")
        || !CAPS.iter().all(|cap| parent.has_capability(cap))
        || !parent.modes.is_empty()
        || parent.effects.as_slice() != std::slice::from_ref(node)
        || ctx.record.oracle_text.lines().nth((line - 1) as usize) != Some(source_line.as_str())
        || node
            != &json!({
                "op":"apply_source_characteristics_until_end_of_turn", "schema_version":7,
                "card":"$target.0", "exclude_source":false, "keywords":[], "printed_only":false,
                "ability_fragments":[{"kind":"granted_activated","value":{
                    "ability_id":local,"semantic_key":key,"schema_version":1,
                    "cost_text":"{T}","effect_text":QUOTE,"mana":{},"fixed_mana_outputs":[],
                    "mana_ability":false,"sorcery_speed":false,"tap_source":true,
                }}],
            })
    {
        return Err(fail());
    }
    let mut children = ctx.program.abilities.iter().filter(|ability| {
        ability.ability_id == local && ability.resolved_face_id() == Some("front")
    });
    let child = children.next().ok_or_else(fail)?;
    if children.next().is_some()
        || child.key != key
        || child.source_line() != Some(line)
        || child.trust_level != "trusted"
        || child.requires_arbiter
        || !child.has_coverage("granted_activated_ability")
        || child.provenance["granted_only"] != true
        || child.event_condition.is_some()
        || child.capability_dependencies.len() != CAPS.len()
        || !CAPS.iter().all(|cap| child.has_capability(cap))
        || !child.modes.is_empty()
        || child.effects.as_slice() != [json!({"op":"bounce","card":"$target.0"})]
        || child
            .cost_schema
            .as_ref()
            .and_then(|cost| cost["text"].as_str())
            != Some("{T}")
    {
        return Err(fail());
    }
    let expected = temporary_activation::bounce(key);
    let child_context = ctx.for_ability(child)?;
    if lower_activation(&child_context, child)?.as_ref() != Some(&expected.kind)
        || lower_targets(
            &child_context,
            child.target_schema.as_ref().ok_or_else(fail)?,
        )? != expected.targets
    {
        return Err(fail());
    }
    Ok(Some(child))
}

pub fn is_granted_child(
    ctx: &LoweringContext<'_>,
    child: &AbilityIR,
    lower_activation: &dyn Fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<AbilityKind>>,
    lower_targets: &dyn Fn(&LoweringContext<'_>, &Value) -> LoweringResult<Vec<TargetRequirement>>,
) -> bool {
    ctx.program.abilities.iter().any(|parent| {
        let [node] = parent.effects.as_slice() else {
            return false;
        };
        if node
            .pointer("/ability_fragments/0/value/semantic_key")
            .and_then(Value::as_str)
            != Some(child.key.as_str())
        {
            return false;
        }
        ctx.for_ability(parent)
            .ok()
            .and_then(|ctx| binding(&ctx, node, parent, lower_activation, lower_targets).ok().flatten())
            .is_some_and(|found| std::ptr::eq(found, child))
    })
}

pub fn lower_spell(
    ctx: &LoweringContext<'_>,
    node: &Value,
    targets: &[TargetRequirement],
    groups: &[TargetGroup],
    lower_activation: &dyn Fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<AbilityKind>>,
    lower_targets: &dyn Fn(&LoweringContext<'_>, &Value) -> LoweringResult<Vec<TargetRequirement>>,
) -> LoweringResult<Option<Operation>> {
    let Some(parent) = ctx.current_ability else {
        return Ok(None);
    };
    let Some(child) = binding(ctx, node, parent, lower_activation, lower_targets)? else {
        return Ok(None);
    };
    if ctx.has_instruction_children()
        || !groups.is_empty()
        || !np_lower_targets::targets::is_creature_target_list(targets)
    {
        return Err(err(
            "temporary bounce requires exactly one creature recipient",
        ));
    }
    Ok(Some(Operation::GrantTemporaryBounceActivation {
        ability: Box::new(temporary_activation::bounce(child.key.clone())),
    }))
}
