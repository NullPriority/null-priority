//! Source-local threshold color changes and their granted destruction activation.

use np_card_program::artifacts::activation::{
    ActivationAccess, ActivationResult, ActivationSpec, ActivationTiming,
};
use np_card_program::artifacts::continuous::AttachedFormChange;
use np_card_program::artifacts::quantity::PublicCondition;
use np_card_program::artifacts::{AbilityKind, ManaColor, ManaCost};
use serde_json::{Value, json};

use super::common::{
    ContinuousQualifiers, build_envelope, require_capabilities, require_handler,
    source_object_recipient,
};
use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, has_exact_keys, is_version_one,
};
use np_lowering_input::input::AbilityIR;

pub const HANDLER: &str = "continuous.ability.public-state-color-grant.v1";

struct Binding<'a> {
    child: &'a AbilityIR,
    condition: PublicCondition,
    add: i32,
    color: ManaColor,
    mana: ManaCost,
}

fn invalid() -> LoweringError {
    LoweringError::native(
        "conditional color grant requires its exact same-face threshold and destruction ability",
    )
}

fn threshold() -> Value {
    json!({
        "kind":"query_count_at_least","schema_version":2,"amount":7,"counter_name":null,"predicate":null,
        "quantity":{"schema_version":2,"scope":"controller_zone","reduction":"object_count",
            "exclude_source":false,"exclude_attached_object":false,"counter_name":null,
            "mana_colors":[],"multiplier":1,"offset":0,
            "query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":false,
                "types_all":[],"types_any":[],"zones":["graveyard"]}}
    })
}

fn parse<'a>(
    ctx: &LoweringContext<'a>,
    parent: &AbilityIR,
    handler: &Value,
    heading_face_oracle_text: crate::HeadingFaceOracleTextFn<'_>,
) -> LoweringResult<Binding<'a>> {
    if ctx.schema_version != 6
        || parent.active_zone != "battlefield"
        || parent.event != "characteristics.evaluate"
        || !parent.modes.is_empty()
        || parent.template_id() != Some("continuous-public-conditional-typed-grant-v1")
    {
        return Err(invalid());
    }
    require_capabilities(
        parent,
        &[
            "continuous.ability.fixed_public_state_grant",
            "continuous.ability.public_state_color_grant",
            "continuous.ability.fixed_query_keyword_grant",
            "permanent.destroy.effect",
            "target.permanent.characteristic_predicate",
            "target.revalidate_resolution",
        ],
    )?;
    let h = require_handler(
        handler,
        HANDLER,
        1,
        "characteristics.evaluate",
        &[
            "handler_id",
            "schema_version",
            "event",
            "modifier",
            "set_colors",
            "source_condition",
            "target",
        ],
    )?;
    if h["target"]
        != json!({"kind":"source","exclude_source":false,"predicate":null,
            "target_controller":null,"types_all":[]})
        || h["source_condition"] != threshold()
    {
        return Err(invalid());
    }
    let modifier = has_exact_keys(
        &h["modifier"],
        &[
            "add_abilities",
            "add_ability_fragments",
            "power",
            "toughness",
        ],
        "conditional color grant modifier",
    )?;
    let (color, add, cost_text, mana) = match (
        h["set_colors"].as_array().map(Vec::as_slice),
        modifier["power"].as_i64(),
        modifier["toughness"].as_i64(),
    ) {
        (Some([color]), Some(1), Some(1)) if color == "B" => (
            ManaColor::Black,
            1,
            "{2}{B}, {T}",
            ManaCost {
                generic: 2,
                colored: [0, 0, 1, 0, 0, 0],
            },
        ),
        (Some([color]), Some(0), Some(0)) if color == "W" => (
            ManaColor::White,
            0,
            "{T}",
            ManaCost {
                generic: 0,
                colored: [0; 6],
            },
        ),
        _ => return Err(invalid()),
    };
    if modifier["add_abilities"] != json!([])
        || (add == 1 && !parent.has_capability("continuous.power_toughness.fixed_anthem"))
    {
        return Err(invalid());
    }
    let [fragment] = modifier["add_ability_fragments"]
        .as_array()
        .map(Vec::as_slice)
        .ok_or_else(invalid)?
    else {
        return Err(invalid());
    };
    let fragment = has_exact_keys(
        fragment,
        &["kind", "value"],
        "conditional color activation fragment",
    )?;
    if fragment["kind"] != "granted_activated" {
        return Err(invalid());
    }
    let spec = has_exact_keys(
        &fragment["value"],
        &[
            "ability_id",
            "cost_text",
            "effect_text",
            "fixed_mana_outputs",
            "mana",
            "mana_ability",
            "schema_version",
            "semantic_key",
            "sorcery_speed",
            "tap_source",
        ],
        "conditional destruction activation",
    )?;
    if !is_version_one(&spec["schema_version"])
        || spec["cost_text"] != cost_text
        || spec["fixed_mana_outputs"] != json!([])
        || spec["mana_ability"] != false
        || spec["sorcery_speed"] != false
        || spec["tap_source"] != true
        || spec["mana"]
            != if add == 1 {
                json!({"B":1,"GENERIC":2})
            } else {
                json!({})
            }
    {
        return Err(invalid());
    }

    let face = parent.resolved_face_id().ok_or_else(invalid)?;
    let line = parent
        .source_line()
        .filter(|line| *line > 0)
        .ok_or_else(invalid)?;
    if parent.ability_id != format!("static:{face}:n{line}")
        || parent.key != format!("{}:{}", ctx.record.oracle_id, parent.ability_id)
    {
        return Err(invalid());
    }
    let child_id = format!("ability:granted:{face}:n{line}");
    let child_key = format!("{}:{child_id}", ctx.record.oracle_id);
    if spec["semantic_key"] != child_key || spec["ability_id"] != child_id {
        return Err(invalid());
    }
    let mut children = ctx
        .program
        .abilities
        .iter()
        .filter(|candidate| candidate.key == child_key);
    let child = children.next().ok_or_else(invalid)?;
    if children.next().is_some()
        || child.ability_id != child_id
        || child.source_line() != Some(line)
        || child.resolved_face_id() != Some(face)
        || child.active_zone != "battlefield"
        || child.event != "activate"
        || child.requires_arbiter
        || child.trust_level != "trusted"
        || !child.handlers.is_empty()
        || !child.modes.is_empty()
        || child.destination.is_some()
        || child.effects.as_slice() != [json!({"op":"destroy","card":"$target.0"})]
        || !child.has_coverage("granted_activated_ability")
    {
        return Err(invalid());
    }
    require_capabilities(
        child,
        &[
            "permanent.destroy.effect",
            "target.permanent.characteristic_predicate",
            "target.revalidate_resolution",
        ],
    )?;
    let targets = child.target_schema.as_ref().ok_or_else(invalid)?;
    let target_color = match targets["colors_any"].as_array().map(Vec::as_slice) {
        Some([color]) => color.as_str().ok_or_else(invalid)?,
        _ => return Err(invalid()),
    };
    let target_color_word = match target_color {
        "U" if add == 1 => "blue",
        "G" if add == 1 => "green",
        "W" if add == 1 => "white",
        "R" if add == 1 => "red",
        "B" if add == 0 => "black",
        _ => return Err(invalid()),
    };
    if child.template_id()
        != Some(
            format!(
                "destroy-target-{}-creature-v2",
                target_color.to_ascii_lowercase()
            )
            .as_str(),
        )
        || *targets
            != json!({"categories":["permanent"],"colors_any":[target_color],
            "count":1,"types_any":["creature"],"zones":["battlefield"]})
        || spec["effect_text"] != format!("Destroy target {target_color_word} creature.")
    {
        return Err(invalid());
    }

    let printed_face =
        heading_face_oracle_text(ctx.record, face, face).ok_or_else(invalid)?;
    let expected = if add == 1 {
        format!(
            "this creature gets +1/+1, is black, and has \"{cost_text}: {}\"",
            spec["effect_text"].as_str().ok_or_else(invalid)?
        )
    } else {
        format!(
            "this creature is white and has \"{cost_text}: {}\"",
            spec["effect_text"].as_str().ok_or_else(invalid)?
        )
    };
    if printed_face
        .lines()
        .nth(line as usize - 1)
        .and_then(|text| {
            text.strip_prefix(
                "Threshold — As long as there are seven or more cards in your graveyard, ",
            )
        })
        != Some(expected.as_str())
    {
        return Err(invalid());
    }
    let price = child.cost_schema.as_ref().ok_or_else(invalid)?;
    let expected_price = json!({"W":0,"U":0,"B":u32::from(mana.colored[2]),"R":0,"G":0,"C":0,
        "GENERIC":u32::from(mana.generic)});
    if *price
        != json!({
            "choices":[],"complex_symbols":[],"discard_source":false,"energy_payment":0,
            "exile_source":false,"life_payment":0,"loyalty_delta":null,"mana":expected_price,
            "sacrifice_source":false,"source_counter_removal_cost":null,"tap_source":true,
            "text":cost_text,"uncompiled_costs":[],"untap_source":false
        })
    {
        return Err(invalid());
    }
    let condition = np_lower_queries::quantities::lower_public_condition_ext(
        &h["source_condition"],
        ctx.schema_version,
        false,
    )?;
    Ok(Binding {
        child,
        condition,
        add,
        color,
        mana,
    })
}

pub fn lower(
    ctx: &LoweringContext<'_>,
    parent: &AbilityIR,
    handler: &Value,
    heading_face_oracle_text: crate::HeadingFaceOracleTextFn<'_>,
) -> LoweringResult<AbilityKind> {
    let binding = parse(ctx, parent, handler, heading_face_oracle_text)?;
    let mut modifier = super::common::empty_modifier();
    modifier.power = binding.add;
    modifier.toughness = binding.add;
    build_envelope(
        ctx,
        source_object_recipient(),
        modifier,
        ContinuousQualifiers {
            condition: Some(binding.condition),
            form_changes: vec![AttachedFormChange::SetColors {
                colors: vec![binding.color],
            }],
            ..Default::default()
        },
    )
}

/// Because this grant only applies to the source itself, the stock child
/// ability uses its ordinary activation body and the identical live condition.
pub fn bind_activation(
    ctx: &LoweringContext<'_>,
    child: &AbilityIR,
    activation: &mut ActivationSpec,
    heading_face_oracle_text: crate::HeadingFaceOracleTextFn<'_>,
) -> LoweringResult<()> {
    let mut owners = ctx.program.abilities.iter().filter_map(|parent| {
        let [handler] = parent.handlers.as_slice() else {
            return None;
        };
        (handler["handler_id"] == HANDLER
            && handler
                .pointer("/modifier/add_ability_fragments/0/value/semantic_key")
                .and_then(Value::as_str)
                == Some(child.key.as_str()))
        .then_some((parent, handler))
    });
    let Some((parent, handler)) = owners.next() else {
        return Ok(());
    };
    if owners.next().is_some() {
        return Err(invalid());
    }
    let binding = parse(ctx, parent, handler, heading_face_oracle_text)?;
    if binding.child.key != child.key
        || activation.access != ActivationAccess::BattlefieldController
        || activation.timing != ActivationTiming::Priority
        || activation.result != ActivationResult::Stack
        || !activation.cost.tap_source
        || activation.cost.untap_source
        || activation.cost.exile_source
        || activation.cost.sacrifice_source
        || activation.cost.discard_source
        || activation.cost.has_non_mana_payment()
        || activation.cost.mana != binding.mana
        || activation.spend_restriction.is_some()
        || !activation.requirements.is_empty()
    {
        return Err(invalid());
    }
    activation.requirements.condition = Some(binding.condition);
    activation.validate(None).map_err(LoweringError::native)?;
    Ok(())
}
