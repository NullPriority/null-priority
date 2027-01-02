//! Binds a current Max Speed fragment to exactly one printed child.
use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult};
use np_lowering_input::input::AbilityIR;
use np_card_program::artifacts::AbilityKind;
use serde_json::{Value, json};
use std::collections::BTreeSet;

const TEMPLATE: &str = "max-speed-component-scope-v1";
const CAPABILITY: &str = "variant.speed.player";
const PREFIX: &str = "Max speed — ";

pub fn is_scope(ability: &AbilityIR) -> bool {
    ability.template_id() == Some(TEMPLATE)
}

fn invalid_scope() -> LoweringError {
    LoweringError::native("Max Speed requires its exact same-line component scope")
}

pub fn lower_scope(
    ctx: &LoweringContext<'_>,
    parent: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    ctx.require_version(6, "Max Speed component scope")?;
    let face = ctx.face.ok_or_else(invalid_scope)?;
    let line = parent
        .source_line()
        .filter(|&line| line > 0)
        .ok_or_else(invalid_scope)?;
    let raw_line = printed_line(ctx, line).ok_or_else(invalid_scope)?;
    let expected_id = format!("static:{}:n{line}:max-speed-scope", face.face_id);
    if !is_scope(parent)
        || parent.event != "characteristics.evaluate"
        || parent.active_zone != "all"
        || parent.ability_id != expected_id
        || parent.key != format!("{}:{expected_id}", ctx.record.oracle_id)
        || parent.resolved_face_id() != Some(face.face_id.as_str())
        || !parent.has_capability(CAPABILITY)
        || !parent.effects.is_empty()
        || !parent.modes.is_empty()
        || parent.target_schema.is_some()
        || parent.cost_schema.is_some()
        || parent.destination.is_some()
        || parent.event_condition.is_some()
        || parent.trigger_limit.is_some()
        || parent.requires_arbiter
        || parent.trust_level != "trusted"
        || normalized_body(raw_line).is_none()
    {
        return Err(invalid_scope());
    }
    let [handler] = parent.handlers.as_slice() else {
        return Err(invalid_scope());
    };
    let children = handler
        .pointer("/fragment/value/child_semantic_keys")
        .and_then(Value::as_array)
        .ok_or_else(invalid_scope)?;
    let [child_id] = children.as_slice() else {
        return Err(invalid_scope());
    };
    let child_id = child_id.as_str().ok_or_else(invalid_scope)?;
    let mut matches = ctx
        .program
        .abilities
        .iter()
        .filter(|candidate| candidate.key == child_id);
    let child = matches.next().ok_or_else(invalid_scope)?;
    let expected_capabilities = child
        .capability_dependencies
        .iter()
        .map(String::as_str)
        .chain([CAPABILITY])
        .collect::<BTreeSet<_>>();
    if matches.next().is_some()
        || is_scope(child)
        || child.key != format!("{}:{}", ctx.record.oracle_id, child.ability_id)
        || child.resolved_face_id() != parent.resolved_face_id()
        || child.source_line() != Some(line)
        || child.provenance.get("source_span") != parent.provenance.get("source_span")
        || parent
            .capability_dependencies
            .iter()
            .map(String::as_str)
            .collect::<BTreeSet<_>>()
            != expected_capabilities
        || parent.capability_dependencies.len() != expected_capabilities.len()
        || *handler
            != json!({
                "event": "characteristics.evaluate",
                "handler_id": "ability.static.component-scope.v1",
                "schema_version": 1,
                "fragment": {
                    "kind": "static_component_scope",
                    "value": {
                        "applicability": {
                            "designation": "controller_speed",
                            "kind": "controller_speed_equals",
                            "minimum": 4
                        },
                        "child_semantic_keys": [child_id],
                        "keywords": [],
                        "parent_semantic_key": parent.key,
                        "schema_version": 1
                    }
                }
            })
    {
        return Err(invalid_scope());
    }
    Ok(AbilityKind::MaxSpeedScope {
        child_ability_id: child_id.into(),
    })
}

fn normalized_body(line: &str) -> Option<&str> {
    line.strip_prefix(PREFIX)
        .filter(|body| !body.trim().is_empty())
}

fn printed_line<'a>(ctx: &LoweringContext<'a>, line: u32) -> Option<&'a str> {
    let face = ctx.face?;
    let text = if face.oracle_text.is_empty() && ctx.record.faces.is_empty() {
        &ctx.record.oracle_text
    } else {
        &face.oracle_text
    };
    text.lines()
        .nth(usize::try_from(line.checked_sub(1)?).ok()?)
}

/// Require an exact live guard for every lowered Max Speed source line.
/// Explicit components retain their own strict parent/sibling verification.
/// The return value marks catalog-derived scopes for keyword reconciliation.
pub fn verify_child_scope(
    ctx: &LoweringContext<'_>,
    child: &AbilityIR,
    kind: Option<&AbilityKind>,
) -> LoweringResult<bool> {
    use np_card_program::artifacts::quantity::PublicCondition;
    let Some(line) = child.source_line() else {
        return Ok(false);
    };
    if is_scope(child) || printed_line(ctx, line).and_then(normalized_body).is_none() {
        return Ok(false);
    }
    if parent_scope(ctx, child, line)? {
        return Ok(false);
    }
    ctx.require_version(6, "Max Speed source guard")?;
    if !ctx.is_current_face(child)
        || child.key != format!("{}:{}", ctx.record.oracle_id, child.ability_id)
    {
        return Err(invalid_scope());
    }
    match kind {
        Some(AbilityKind::QualifiedContinuous { modifier })
            if child.has_capability(CAPABILITY)
                && modifier.condition == Some(PublicCondition::ControllerMaxSpeed) =>
        {
            Ok(false)
        }
        Some(AbilityKind::Activated { activation })
            if is_current_activation_catalog(child)
                && activation.requirements.condition
                    == Some(PublicCondition::ControllerMaxSpeed) =>
        {
            Ok(true)
        }
        _ => Err(invalid_scope()),
    }
}

fn is_current_activation_catalog(child: &AbilityIR) -> bool {
    let [handler] = child.handlers.as_slice() else {
        return false;
    };
    child.event == "activate"
        && !child.requires_arbiter
        && child.trust_level == "trusted"
        && handler["handler_id"] == "activation.catalog.pinned.v1"
        && handler["event"] == "activate"
        && handler["schema_version"].as_u64() == Some(1)
        && handler["ability"]["builtin_semantic_key"].as_str() == Some(child.key.as_str())
}

fn parent_scope(ctx: &LoweringContext<'_>, child: &AbilityIR, line: u32) -> LoweringResult<bool> {
    let mut parents = ctx.program.abilities.iter().filter(|parent| {
        is_scope(parent)
            && parent.resolved_face_id() == child.resolved_face_id()
            && (parent.source_line() == Some(line)
                || parent.handlers.iter().any(|handler| {
                    handler
                        .pointer("/fragment/value/child_semantic_keys")
                        .and_then(Value::as_array)
                        .is_some_and(|keys| {
                            keys.iter()
                                .any(|key| key.as_str() == Some(child.key.as_str()))
                        })
                }))
    });
    let Some(parent) = parents.next() else {
        return Ok(false);
    };
    if parents.next().is_some()
        || lower_scope(ctx, parent)?
            != (AbilityKind::MaxSpeedScope {
                child_ability_id: child.key.clone(),
            })
    {
        return Err(invalid_scope());
    }
    Ok(true)
}

pub fn bind_activation(
    ctx: &LoweringContext<'_>,
    child: &AbilityIR,
    catalog_line: &str,
    catalog_line_index: u32,
    catalog_cost: &str,
) -> LoweringResult<bool> {
    let printed = child.source_line().and_then(|line| {
        printed_line(ctx, line).and_then(|raw| normalized_body(raw).map(|body| (line, raw, body)))
    });
    let Some((line, raw, printed_body)) = printed else {
        if normalized_body(catalog_line).is_some() {
            return Err(invalid_scope());
        }
        return Ok(false);
    };
    ctx.require_version(6, "Max Speed catalog activation")?;
    if child.event != "activate"
        || Some(line) != catalog_line_index.checked_add(1)
        || (catalog_line != raw && catalog_line != printed_body)
        || printed_body.split_once(':').map(|(price, _)| price.trim()) != Some(catalog_cost)
    {
        return Err(invalid_scope());
    }
    if !parent_scope(ctx, child, line)? && !is_current_activation_catalog(child) {
        return Err(invalid_scope());
    }
    Ok(true)
}

/// Some current Max Speed catalogs bind the printed line and price but leave
/// their target field empty. Reconcile only the two closed printed clauses
/// whose targets and complete results are represented in the program.
pub fn corroborates_uncopied_activation_targets(
    ctx: &LoweringContext<'_>,
    child: &AbilityIR,
    catalog_target: Option<&serde_json::Value>,
    sorcery_speed: bool,
) -> bool {
    if catalog_target.is_some_and(|target| !target.is_null()) {
        return false;
    }
    let Some(body) = child.source_line()
        .and_then(|line| printed_line(ctx, line))
        .and_then(normalized_body)
        .and_then(|line| line.split_once(':').map(|(_, body)| body.trim()))
    else {
        return false;
    };
    let (targets, effect) = match (body, sorcery_speed) {
        ("Target creature gains haste until end of turn.", false) => (
            json!({"categories":["permanent"],"count":1,"types_any":["creature"],"zones":["battlefield"]}),
            json!({"op":"grant_keyword_until_end_of_turn","card":"$target.0","keyword":"Haste"}),
        ),
        ("Put a +1/+1 counter on target creature or Vehicle you control. Activate only as a sorcery.", true) => (
            json!({
                "categories":["permanent"],"count":1,"zones":["battlefield"],"controller_relation":"you",
                "characteristic_forms_any":[
                    {"types_all":["creature"],"subtypes_any":[],"supertypes_any":[]},
                    {"types_all":[],"subtypes_any":["vehicle"],"supertypes_any":[]}
                ]
            }),
            json!({"op":"place_counters","card":"$target.0","source":"$source","amount":1,"counter":"+1/+1"}),
        ),
        _ => return false,
    };
    child.target_schema.as_ref() == Some(&targets) && child.effects == [effect]
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord, FaceIR};

    #[test]
    fn independent_max_speed_static_requires_the_lowered_controller_guard() {
        let child = AbilityIR {
            key: "fixture:static:front:n1".into(),
            ability_id: "static:front:n1".into(),
            face_id: Some("front".into()),
            event: "characteristics.evaluate".into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            provenance: json!({"source_span":{"line":1,"start":0,"end":32}}),
            capability_dependencies: vec![
                CAPABILITY.into(),
                "continuous.characteristics.fixed_public_state".into(),
                "continuous.power_toughness.fixed_anthem".into(),
            ],
            handlers: vec![json!({
                "event":"characteristics.evaluate", "handler_id":"continuous.characteristics.fixed-public-state.v1",
                "schema_version":1,
                "source_condition":{"amount":null,"counter_name":null,"kind":"controller_max_speed","schema_version":1},
                "modifier":{"add_abilities":[],"power":1,"toughness":0},
                "target":{"exclude_source":false,"kind":"source","predicate":null,"target_controller":null,"types_all":[]}
            })],
            ..AbilityIR::default()
        };
        let record = CardRecord {
            oracle_id: "fixture".into(),
            type_line: "Creature".into(),
            oracle_text: "Max speed — This creature gets +1/+0.".into(),
            ..CardRecord::default()
        };
        let mut program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".into(),
                type_line: "Creature".into(),
                ..FaceIR::default()
            }],
            abilities: vec![child.clone()],
            ..CardProgram::default()
        };
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&child).unwrap();
        let mut modifier = np_card_program::layer_spec::Modifier::default();
        modifier.power = 1;
        modifier.toughness = 0;
        let mut native = AbilityKind::QualifiedContinuous {
            modifier: np_card_program::artifacts::continuous::QualifiedContinuousModifier {
                base: np_card_program::artifacts::continuous::ContinuousModifier {
                    recipients: np_card_program::artifacts::continuous::RecipientBinding::SourceObject {
                        predicate: np_card_program::artifacts::object_predicate::ObjectPredicate::default(),
                    },
                    modifier,
                },
                condition: Some(
                    np_card_program::artifacts::quantity::PublicCondition::ControllerMaxSpeed,
                ),
                quantity: None,
                exclude_recipient_from_quantity: false,
                recipient_quantity: None,
                protection: Vec::new(),
                declaration_rules: Vec::new(),
                form: None,
                form_changes: Vec::new(),
                hexproof_from: Vec::new(),
                hexproof_from_qualities: Vec::new(),
                granted_abilities: Vec::new(),
                all_creature_types: false,
                leveler_bands: None,
                control_change: None,
                station_symbols: None,
            },
        };
        assert!(!verify_child_scope(&ctx, &child, Some(&native)).unwrap());
        assert!(verify_child_scope(&ctx, &child, None).is_err());

        let mut broken = child.clone();
        broken.handlers[0]["source_condition"]["kind"] =
            json!("controller_more_life_than_opponent");
        program.abilities[0] = broken.clone();
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&broken).unwrap();
        let AbilityKind::QualifiedContinuous { modifier } = &mut native else {
            panic!("expected a continuous effect")
        };
        modifier.condition = Some(np_card_program::artifacts::quantity::PublicCondition::ControllerMoreLifeThanOpponent);
        assert!(verify_child_scope(&ctx, &broken, Some(&native)).is_err());
    }

    #[test]
    fn markerless_max_speed_recovers_only_the_printed_target_and_timing() {
        let record = CardRecord {
            oracle_id:"fixture".into(),
            oracle_text:"Max speed — {T}: Target creature gains haste until end of turn.".into(),
            ..Default::default()
        };
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".into(),
                oracle_text: record.oracle_text.clone(),
                ..Default::default()
            }],
            ..Default::default()
        };
        let ctx = LoweringContext::new(&record,&program,6);
        let mut child = AbilityIR {
            face_id: Some("front".into()),
            provenance:json!({"source_span":{"line":1,"start":0,"end":record.oracle_text.chars().count()}}),
            target_schema:Some(json!({"categories":["permanent"],"count":1,"types_any":["creature"],"zones":["battlefield"]})),
            effects:vec![json!({"op":"grant_keyword_until_end_of_turn","card":"$target.0","keyword":"Haste"})],
            ..Default::default()
        };
        assert!(corroborates_uncopied_activation_targets(&ctx,&child,Some(&Value::Null),false));
        assert!(corroborates_uncopied_activation_targets(&ctx,&child,None,false));
        let faceless = CardProgram::default();
        let wrong_context = LoweringContext::new(&record, &faceless, 6);
        assert!(!corroborates_uncopied_activation_targets(&wrong_context,&child,None,false));
        let mut wrong_effect = child.clone();
        wrong_effect.effects[0]["keyword"] = json!("Flying");
        assert!(!corroborates_uncopied_activation_targets(&ctx,&wrong_effect,None,false));
        assert!(!corroborates_uncopied_activation_targets(&ctx,&child,None,true));
        assert!(!corroborates_uncopied_activation_targets(&ctx,&child,Some(&json!({"count":2})),false));
        child.target_schema.as_mut().unwrap()["count"] = json!(2);
        assert!(!corroborates_uncopied_activation_targets(&ctx,&child,None,false));
    }

    #[test]
    fn markerless_max_speed_activation_requires_the_current_catalog_and_native_requirement() {
        let line = "Max speed — {B}, Sacrifice another creature or Vehicle: Draw a card.";
        let price = "{B}, Sacrifice another creature or Vehicle";
        let mut child = AbilityIR {
            key: "fixture:ability:ab1".into(),
            ability_id: "ability:ab1".into(),
            face_id: Some("front".into()),
            event: "activate".into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            provenance: json!({"source_span":{"line":1,"start":0,"end":69}}),
            handlers: vec![json!({
                "event":"activate","handler_id":"activation.catalog.pinned.v1","schema_version":1,
                "ability":{"builtin_semantic_key":"fixture:ability:ab1"}
            })],
            ..AbilityIR::default()
        };
        let record = CardRecord {
            oracle_id: "fixture".into(),
            oracle_text: line.into(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".into(),
                ..FaceIR::default()
            }],
            abilities: vec![child.clone()],
            ..CardProgram::default()
        };
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut guarded = serde_json::from_value::<AbilityKind>(json!({
            "kind":"activated",
            "activation":{
                "timing":"priority", "result":{"kind":"stack"},
                "cost":{"mana":{"generic":0,"colored":[0,0,1,0,0,0]},"tap_source":false,"sacrifice_source":false},
                "requirements":{"condition":{"kind":"controller_max_speed"}}
            }
        })).unwrap();
        assert!(bind_activation(&ctx, &child, line, 0, price).unwrap());
        assert!(verify_child_scope(&ctx, &child, Some(&guarded)).unwrap());
        assert!(bind_activation(&ctx, &child, line, 1, price).is_err());
        assert!(bind_activation(&ctx, &child, line, 0, "{B}").is_err());
        let AbilityKind::Activated { activation } = &mut guarded else {
            panic!("expected activated ability")
        };
        activation.requirements.condition = None;
        assert!(verify_child_scope(&ctx, &child, Some(&guarded)).is_err());
        child.handlers[0]["ability"]["builtin_semantic_key"] = json!("fixture:ability:ab2");
        assert!(bind_activation(&ctx, &child, line, 0, price).is_err());
    }

    #[test]
    fn max_speed_scope_checks_same_face_child_line_capabilities_and_exact_four() {
        let mut child = AbilityIR {
            key: "fixture:ability:ab1".into(),
            ability_id: "ability:ab1".into(),
            face_id: Some("front".into()),
            event: "activate".into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            provenance: json!({"source_span": {"line": 1, "start": 0, "end": 30}}),
            capability_dependencies: vec!["mana.activated.fixed_output".into()],
            ..AbilityIR::default()
        };
        let parent = AbilityIR {
            key: "fixture:static:front:n1:max-speed-scope".into(),
            ability_id: "static:front:n1:max-speed-scope".into(),
            face_id: Some("front".into()),
            event: "characteristics.evaluate".into(),
            active_zone: "all".into(),
            trust_level: "trusted".into(),
            provenance: json!({"template_id": TEMPLATE, "source_span": child.provenance["source_span"]}),
            capability_dependencies: vec!["mana.activated.fixed_output".into(), CAPABILITY.into()],
            handlers: vec![json!({
                "handler_id": "ability.static.component-scope.v1",
                "event": "characteristics.evaluate",
                "schema_version": 1,
                "fragment": {
                    "kind": "static_component_scope",
                    "value": {
                        "parent_semantic_key": "fixture:static:front:n1:max-speed-scope",
                        "child_semantic_keys": ["fixture:ability:ab1"],
                        "keywords": [],
                        "schema_version": 1,
                        "applicability": {
                            "designation": "controller_speed",
                            "kind": "controller_speed_equals",
                            "minimum": 4
                        }
                    }
                }
            })],
            ..AbilityIR::default()
        };
        let text = "Max speed — {T}: Add {R}{R}.";
        let record = CardRecord {
            oracle_id: "fixture".into(),
            oracle_text: text.into(),
            ..CardRecord::default()
        };
        let mut program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".into(),
                oracle_text: text.into(),
                ..FaceIR::default()
            }],
            abilities: vec![child.clone(), parent.clone()],
            ..CardProgram::default()
        };
        let ctx = LoweringContext::new(&record, &program, 6);
        assert_eq!(
            lower_scope(&ctx, &parent).unwrap(),
            AbilityKind::MaxSpeedScope {
                child_ability_id: child.key.clone()
            }
        );
        assert!(bind_activation(&ctx, &child, text, 0, "{T}").unwrap());
        assert!(bind_activation(&ctx, &child, "{T}: Add {R}{R}.", 0, "{T}").unwrap());
        assert!(bind_activation(&ctx, &child, "{T}: Add {G}.", 0, "{T}").is_err());
        assert!(bind_activation(&ctx, &child, text, 1, "{T}").is_err());
        assert!(bind_activation(&ctx, &child, text, 0, "{Q}").is_err());

        let mut forged = parent.clone();
        forged.handlers[0]["fragment"]["value"]["applicability"]["minimum"] = json!(3);
        assert!(lower_scope(&ctx, &forged).is_err());
        assert!(lower_scope(&LoweringContext::new(&record, &program, 5), &parent).is_err());

        child.face_id = Some("back".into());
        program.abilities[0] = child;
        assert!(lower_scope(&LoweringContext::new(&record, &program, 6), &parent).is_err());
    }
}
