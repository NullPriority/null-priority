//! Exact resolving-spell grants for the two fixed land mana configurations.

use np_card_program::artifacts::{
    CardType, ControllerRelation, ObjectPredicate, Operation,
    continuous::TemporaryLandMana,
};
use np_game_types::object::Zone;
use serde_json::{Value, json};

use crate::catalog::{
    CATALOG, FIXED, catalog_matches, expected_cost_schema, handler_id, mana_cost_to_json,
    parse_catalog_context, zero_mana,
};
use np_lowering_input::context::{LoweringContext, LoweringResult, err};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::lower_object_predicate;

const MANA_CAPS: &[&str] = &[
    "mana.activated.fixed_output",
    "mana.activated.restricted_fixed_output",
];

impl QuotedMana {
    fn fragment(self, ability_id: &str, key: &str) -> Value {
        let mut value = json!({
            "ability_id":ability_id, "semantic_key":key, "schema_version":1,
            "cost_text":self.cost, "effect_text":self.effect, "mana":{},
            "fixed_mana_outputs":self.bundles.iter().map(|symbol| json!({(*symbol):1})).collect::<Vec<_>>(),
            "mana_ability":true, "sorcery_speed":false, "tap_source":self.tapped,
        });
        if !self.tapped {
            value["schema_version"] = json!(2);
            value["untap_source"] = json!(false);
            value["sacrifice_source"] = json!(true);
            value["life_payment"] = json!(0);
            value["mana_spend_restriction"] = Value::Null;
            value["choices"] = json!([]);
        }
        value
    }

    fn modes(self) -> Value {
        json!(
            self.bundles
                .iter()
                .map(|symbol| {
                    let mut bundle = json!({"W":0,"U":0,"B":0,"R":0,"G":0,"C":0});
                    bundle[*symbol] = json!(1);
                    json!({"bundle":bundle})
                })
                .collect::<Vec<_>>()
        )
    }
}

#[derive(Clone, Copy)]
struct QuotedMana {
    grant: TemporaryLandMana,
    cost: &'static str,
    effect: &'static str,
    bundles: &'static [&'static str],
    tapped: bool,
}

const QUOTED: [QuotedMana; 2] = [
    QuotedMana {
        grant: TemporaryLandMana::TapAnyColor,
        cost: "{T}",
        effect: "Add one mana of any color.",
        bundles: &["W", "U", "B", "R", "G"],
        tapped: true,
    },
    QuotedMana {
        grant: TemporaryLandMana::SacrificeBlack,
        cost: "Sacrifice this land",
        effect: "Add {B}.",
        bundles: &["B"],
        tapped: false,
    },
];

fn validate_child(
    ctx: &LoweringContext<'_>,
    child: &AbilityIR,
    mana: QuotedMana,
    line: u32,
) -> LoweringResult<()> {
    let bad = || err("temporary land mana lacks its exact mana activation");
    if child.event != "activate"
        || child.active_zone != "battlefield"
        || child.trust_level != "trusted"
        || child.requires_arbiter
        || !child.has_coverage("granted_activated_mana_ability")
        || !child
            .provenance
            .get("granted_only")
            .is_some_and(|value| value == true)
        || child.source_line() != Some(line)
        || child.target_schema.is_some()
        || !child.effects.is_empty()
        || !child.modes.is_empty()
        || child.trigger_limit.is_some()
        || child.event_condition.is_some()
        || child.destination.is_some()
        || child.capability_dependencies.len() != MANA_CAPS.len()
        || !MANA_CAPS.iter().all(|cap| child.has_capability(cap))
    {
        return Err(bad());
    }
    let [fixed, catalog] = child.handlers.as_slice() else {
        return Err(bad());
    };
    if handler_id(fixed) != Some(FIXED) || handler_id(catalog) != Some(CATALOG) {
        return Err(bad());
    }
    let child_ctx = ctx.for_ability(child)?;
    let (raw, meta, amount, flags, expected) =
        parse_catalog_context(&child_ctx, child, catalog, "temporary land mana")?;
    let mana_json = mana_cost_to_json(zero_mana());
    let oracle_line = format!("{}: {}", mana.cost, mana.effect);
    let modes = mana.modes();
    let fixed_proof = json!({
        "handler_id":FIXED,"event":"activate","schema_version":1,
        "ability":{"ability_id":meta.ability_id,"line_index":line - 1,
            "oracle_line":oracle_line,"cost_text":mana.cost,"effect_text":mana.effect,
            "mana_cost":mana_json,"tap_source":mana.tapped,"sacrifice_source":!mana.tapped,
            "life_payment":0,"modes":modes}
    });
    let cost = expected_cost_schema(
        &mana_json,
        mana.cost,
        mana.tapped,
        !mana.tapped,
        false,
        false,
        0,
        None,
        None,
        None,
        None,
        None,
        None,
    );
    if meta.line_index != line - 1
        || meta.oracle_line != oracle_line
        || meta.cost_text != mana.cost
        || meta.effect_text != mana.effect
        || amount != zero_mana()
        || flags.tap_source != mana.tapped
        || flags.sacrifice_source == mana.tapped
        || !flags.mana_ability
        || flags.sorcery_speed
        || raw.get("target_schema") != Some(&Value::Null)
        || raw.get("builtin_semantic_key").and_then(Value::as_str) != Some(child.key.as_str())
        || raw.get("fixed_mana_outputs") != Some(&modes)
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || raw.get("mana_spend_restriction") != Some(&Value::Null)
        || !catalog_matches(catalog, Value::Object(expected))
        || child.cost_schema.as_ref() != Some(&cost)
        || fixed != &fixed_proof
    {
        return Err(bad());
    }
    Ok(())
}

fn binding<'a>(
    ctx: &LoweringContext<'a>,
    node: &Value,
) -> LoweringResult<Option<(TemporaryLandMana, &'a AbilityIR)>> {
    if node.get("op").and_then(Value::as_str)
        != Some("apply_source_characteristics_until_end_of_turn")
        || node.get("schema_version").and_then(Value::as_u64) != Some(8)
        || node.pointer("/predicate/types_all") != Some(&json!(["land"]))
    {
        return Ok(None);
    }
    let Some(grant) = node.pointer("/ability_fragments/0/value") else {
        return Ok(None);
    };
    let Some(mana) = QUOTED.iter().copied().find(|mana| {
        grant.get("mana_ability") == Some(&Value::Bool(true))
            && grant.get("cost_text").and_then(Value::as_str) == Some(mana.cost)
            && grant.get("effect_text").and_then(Value::as_str) == Some(mana.effect)
    }) else {
        return Ok(None);
    };
    let bad = || err("temporary land mana is not its exact printed spell grant");
    let parent = ctx.current_ability.ok_or_else(bad)?;
    let Some(line) = parent.source_line().filter(|line| *line > 0) else {
        return Err(bad());
    };
    if ctx.schema_version < 6
        || ctx.record.layout != "normal"
        || !ctx.face.is_some_and(|face| face.face_id == "front")
        || parent.event != "resolve"
        || parent.active_zone != "stack"
        || parent.ability_id != "spell:front"
        || parent.key != format!("{}:spell:front", ctx.record.oracle_id)
        || parent.target_schema.is_some()
        || !parent.modes.is_empty()
        || parent.trust_level != "trusted"
        || parent.requires_arbiter
        || !parent.has_capability("continuous.ability.temporary_quoted_grant")
        || !MANA_CAPS.iter().all(|cap| parent.has_capability(cap))
        || parent.effects.as_slice() != std::slice::from_ref(node)
        || ctx.has_instruction_children()
    {
        return Err(bad());
    }
    let printed = format!(
        "Until end of turn, lands you control gain \"{}: {}\"",
        mana.cost, mana.effect
    );
    if ctx.record.oracle_text.lines().nth((line - 1) as usize) != Some(printed.as_str()) {
        return Err(bad());
    }
    let local = format!("ability:granted:front:n{line}");
    let key = format!("{}:{local}", ctx.record.oracle_id);
    if node
        != &json!({"op":"apply_source_characteristics_until_end_of_turn","schema_version":8,
        "predicate":node["predicate"],"ability_fragments":[{"kind":"granted_activated",
        "value":mana.fragment(&local, &key)}]})
    {
        return Err(bad());
    }
    let predicate = lower_object_predicate(
        &node["predicate"],
        &[Zone::Battlefield],
        ControllerRelation::ContextController,
        false,
        ctx.schema_version,
        false,
        false,
    )?;
    if node["predicate"]["controller"] != "$controller"
        || predicate
            != (ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Land],
                ..Default::default()
            })
    {
        return Err(bad());
    }
    let mut matches = ctx.program.abilities.iter().filter(|ability| {
        ability.ability_id == local && ability.key == key && ctx.is_current_face(ability)
    });
    let child = matches.next().ok_or_else(bad)?;
    if matches.next().is_some() {
        return Err(bad());
    }
    validate_child(ctx, child, mana, line)?;
    Ok(Some((mana.grant, child)))
}

pub fn lower_spell(
    ctx: &LoweringContext<'_>,
    node: &Value,
) -> LoweringResult<Option<Operation>> {
    Ok(binding(ctx, node)?.map(|(grant, _)| Operation::GrantTemporaryLandMana { grant }))
}

pub fn is_granted_child(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<bool> {
    for parent in &ctx.program.abilities {
        let [node] = parent.effects.as_slice() else {
            continue;
        };
        if parent.event != "resolve"
            || parent.resolved_face_id() != ability.resolved_face_id()
            || node
                .pointer("/ability_fragments/0/value/semantic_key")
                .and_then(Value::as_str)
                != Some(ability.key.as_str())
        {
            continue;
        }
        let parent_ctx = ctx.for_ability(parent)?;
        if binding(&parent_ctx, node)?.is_some_and(|(_, child)| std::ptr::eq(child, ability)) {
            return Ok(true);
        }
    }
    Ok(false)
}
