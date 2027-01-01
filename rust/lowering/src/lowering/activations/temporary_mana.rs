//! Exact resolving-spell grants for the two fixed land mana configurations.

use _np_rules_native::game::artifacts::{
    CardType, ControllerRelation, ManaColor, ObjectPredicate, Operation,
    continuous::TemporaryLandMana,
};
use _np_rules_native::game::state::Zone;
use serde_json::{Value, json};

use super::catalog::{
    CATALOG, FIXED, catalog_matches, expected_cost_schema, handler_id, mana_cost_to_json,
    parse_catalog_context, zero_mana,
};
use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::lower_object_predicate;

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

pub(crate) fn lower_spell(
    ctx: &LoweringContext<'_>,
    node: &Value,
) -> LoweringResult<Option<Operation>> {
    Ok(binding(ctx, node)?.map(|(grant, _)| Operation::GrantTemporaryLandMana { grant }))
}

#[cfg(test)]
pub(in crate::lowering) mod tests {
    use super::super::catalog::{
        ActivationFlags, SourceMeta, catalog_envelope, expected_catalog_map,
    };
    use super::*;
    use crate::lowering::{
        CardStatus,
        input::FaceIR,
        lower_card_record,
        project::{ProjectionInput, decode_capture_value},
        tests::{base_program, base_record},
    };
    use std::path::PathBuf;

    const CASES: [(TemporaryLandMana, &str, &str); 2] = [
        (TemporaryLandMana::TapAnyColor, "Tap Mana Grant", "{G}"),
        (
            TemporaryLandMana::SacrificeBlack,
            "Sacrifice Mana Grant",
            "{B}",
        ),
    ];

    fn synthetic_case(grant: TemporaryLandMana, name: &str, cost: &str) -> ProjectionInput {
        let mana = QUOTED
            .iter()
            .copied()
            .find(|mana| mana.grant == grant)
            .unwrap();
        let mut record = base_record(name, "Instant", Some(cost));
        let mut program = base_program();
        let oracle_line = format!("{}: {}", mana.cost, mana.effect);
        record.oracle_text = format!("Until end of turn, lands you control gain \"{oracle_line}\"");
        program.faces = vec![FaceIR {
            face_id: "front".into(),
            name: record.name.clone(),
            type_line: record.type_line.clone(),
            mana_cost: record.mana_cost.clone(),
            oracle_text: record.oracle_text.clone(),
            ..FaceIR::default()
        }];

        let local_id = "ability:granted:front:n1";
        let key = format!("{}:{local_id}", record.oracle_id);
        let mana_cost = mana_cost_to_json(zero_mana());
        let mut catalog_fields = serde_json::Map::new();
        catalog_fields.insert("builtin_semantic_key".into(), json!(key));
        catalog_fields.insert("fixed_mana_outputs".into(), mana.modes());
        let meta = SourceMeta {
            ability_id: "ab1".into(),
            line_index: 0,
            oracle_line,
            cost_text: mana.cost.into(),
            effect_text: mana.effect.into(),
        };
        let flags = ActivationFlags {
            tap_source: mana.tapped,
            sacrifice_source: !mana.tapped,
            mana_ability: true,
            sorcery_speed: false,
        };
        let catalog = expected_catalog_map(&meta, &mana_cost, flags, &catalog_fields);
        let fixed = json!({
            "handler_id": FIXED, "event": "activate", "schema_version": 1,
            "ability": {
                "ability_id": meta.ability_id, "line_index": meta.line_index,
                "oracle_line": meta.oracle_line, "cost_text": meta.cost_text,
                "effect_text": meta.effect_text, "mana_cost": mana_cost,
                "tap_source": flags.tap_source, "sacrifice_source": flags.sacrifice_source,
                "life_payment": 0, "modes": mana.modes()
            }
        });
        let child = AbilityIR {
            key: key.clone(),
            ability_id: local_id.into(),
            face_id: Some("front".into()),
            event: "activate".into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            coverage: vec!["granted_activated_mana_ability".into()],
            capability_dependencies: MANA_CAPS.iter().map(|cap| (*cap).into()).collect(),
            cost_schema: Some(expected_cost_schema(
                &mana_cost,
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
            )),
            handlers: vec![fixed, catalog_envelope(Value::Object(catalog))],
            provenance: json!({
                "granted_only": true, "template_id": "activated-mana-fixed-output-v1",
                "source_span": { "line": 1 }
            }),
            ..AbilityIR::default()
        };
        let spell = AbilityIR {
            key: format!("{}:spell:front", record.oracle_id),
            ability_id: "spell:front".into(),
            face_id: Some("front".into()),
            event: "resolve".into(),
            active_zone: "stack".into(),
            trust_level: "trusted".into(),
            destination: Some("graveyard".into()),
            capability_dependencies: std::iter::once("continuous.ability.temporary_quoted_grant")
                .chain(MANA_CAPS.iter().copied())
                .map(str::to_owned)
                .collect(),
            effects: vec![json!({
                "op": "apply_source_characteristics_until_end_of_turn",
                "schema_version": 8,
                "predicate": {
                    "zones": ["battlefield"], "controller": "$controller", "types_all": ["land"]
                },
                "ability_fragments": [{
                    "kind": "granted_activated", "value": mana.fragment(local_id, &key)
                }]
            })],
            provenance: json!({
                "template_id": "temporary-quoted-ability-eot-v1", "source_span": { "line": 1 }
            }),
            ..AbilityIR::default()
        };
        program.abilities = vec![child, spell];
        ProjectionInput { record, program }
    }

    pub(in crate::lowering) fn temporary_land_mana_cases()
    -> Vec<(ProjectionInput, TemporaryLandMana)> {
        let mut cases: Vec<_> = CASES
            .into_iter()
            .map(|(grant, name, cost)| (synthetic_case(grant, name, cost), grant))
            .collect();
        if let Some(path) = std::env::var_os("NP_TEMPORARY_LAND_MANA_CAPTURES") {
            let path = PathBuf::from(path);
            let content = std::fs::read(&path)
                .unwrap_or_else(|error| panic!("Could not read {}: {error}", path.display()));
            let captures: Vec<Value> = serde_json::from_slice(&content)
                .unwrap_or_else(|error| panic!("Could not decode {}: {error}", path.display()));
            assert_eq!(captures.len(), CASES.len(), "{}", path.display());
            for (index, (capture, (grant, _, _))) in captures.into_iter().zip(CASES).enumerate() {
                cases.push((
                    decode_capture_value(capture, &path, index + 1).unwrap(),
                    grant,
                ));
            }
        }
        cases
    }

    #[test]
    fn temporary_land_mana_compiles_both_pinned_recipient_actions() {
        for (input, expected) in temporary_land_mana_cases() {
            let card = lower_card_record(&input.record, &input.program, 6);
            assert_eq!(card.status, CardStatus::Lowered, "{:?}", card.card_issue);
            let spell = card.card.unwrap().abilities.into_iter().next().unwrap();
            assert_eq!(
                spell.instructions,
                [Operation::GrantTemporaryLandMana { grant: expected }]
            );
            let mut wrong = input.program.clone();
            let child = wrong
                .abilities
                .iter_mut()
                .find(|ability| ability.event == "activate")
                .unwrap();
            child.handlers[0]["ability"]["life_payment"] = json!(1);
            let refused = lower_card_record(&input.record, &wrong, 6);
            assert_ne!(refused.status, CardStatus::Lowered);
        }
    }
}

pub(in crate::lowering) fn is_granted_child(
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
