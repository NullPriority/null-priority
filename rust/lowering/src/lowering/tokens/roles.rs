//! Targeted Roles with a token-local modifier and an optional graveyard trigger.
use serde_json::{Map, Value};
use _np_rules_native::game::artifacts::{CardType, Operation, TargetRequirement, TokenDefinition};
use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::input::{AbilityIR, CardProgram, FaceIR};
use super::{RoleTokenKind, parse_create_role_token_spec};

pub(crate) fn role_child_parent<'a>(
    program: &'a CardProgram,
    child: &AbilityIR,
) -> Option<&'a AbilityIR> {
    let face = child.resolved_face_id()?;
    let is_trigger = child.ability_id == format!("trigger:{face}:n1:granted:token:2");
    if (!is_trigger && child.ability_id != format!("static:{face}:n1:role:1"))
        || child.key != format!("{}:{}", program.oracle_id, child.ability_id)
        || child.provenance.get("granted_only")?.as_bool() != Some(true)
        || (is_trigger && (child.event != "permanent.graveyard.self"
            || child.template_id() != Some("fixed-typed-effect-source-graveyard-trigger-v1")
            || child.target_schema.is_some() || child.event_condition.is_some()
            || child.effects != [serde_json::json!({"op": "lose_life_each_opponent", "amount": 1})]
            || !["life.change.effect", "trigger.effect.fixed_event",
                "trigger.event.normalized_zone_change", "trigger.placement.apnap"].iter()
                    .all(|cap| child.has_capability(cap))))
        || (!is_trigger && (child.template_id() != Some("continuous-attached-fixed-characteristics-v1")
            || child.event != "characteristics.evaluate"
            || child.handlers.len() != 1
            || child.handlers[0]["handler_id"] != "continuous.attached.fixed-characteristics.v1"))
        || child.active_zone != "battlefield"
        || !child.modes.is_empty()
    {
        return None;
    }
    let mut parents = program.abilities.iter().filter(|parent| {
        parent.ability_id == format!("spell:{face}")
            && parent.resolved_face_id() == Some(face)
            && parent.effects.iter().any(|effect| {
                parse_create_role_token_spec(effect, 6).is_ok_and(|spec| {
                    matches!(spec.role, RoleTokenKind::Monster | RoleTokenKind::Royal | RoleTokenKind::Wicked)
                        && if is_trigger {
                            spec.wicked_trigger_semantic_key.as_ref() == Some(&child.key)
                                && spec.wicked_trigger_ability_id.as_ref() == Some(&child.ability_id)
                        } else { spec.static_semantic_key == child.key }
                })
            })
    });
    let parent = parents.next()?;
    parents.next().is_none().then_some(parent)
}

pub(crate) fn lower_create_role_token(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let raw = Value::Object(map.clone());
    let spec = parse_create_role_token_spec(&raw, ctx.schema_version)?;
    let invalid = || err("Role needs a single creature target and its own trusted modifier");
    let parent = ctx.current_ability.ok_or_else(invalid)?;
    let target_ok = match targets {
        [TargetRequirement::Creature] => true,
        [TargetRequirement::Object { predicate }] => {
            predicate.zones == [_np_rules_native::game::state::Zone::Battlefield]
                && (predicate.types_all.contains(&CardType::Creature)
                    || predicate.types_any == [CardType::Creature])
        }
        _ => false,
    };
    if !target_ok || spec.aura_target_ref != "$target.0"
        || !matches!(spec.role, RoleTokenKind::Monster | RoleTokenKind::Royal | RoleTokenKind::Wicked)
        || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || parent.effects.get(ctx.current_instruction_index.ok_or_else(invalid)?) != Some(&raw)
        || !["attachment.aura.simple_object", "state_based.role_attachment.uniqueness",
             "token.creation.fixed_definition", "token.creation.predefined_role",
             "target.revalidate_resolution"].iter().all(|cap| parent.has_capability(cap))
    {
        return Err(invalid());
    }
    let mut children = ctx.program.abilities.iter().filter(|a| a.key == spec.static_semantic_key);
    let child = children.next().ok_or_else(invalid)?;
    if children.next().is_some() || child.requires_arbiter || child.trust_level != "trusted"
        || !ctx.is_current_face(child)
        || role_child_parent(ctx.program, child).map(|p| &p.key) != Some(&parent.key)
        || !child.has_capability(match spec.role {
            RoleTokenKind::Royal => "trigger.keyword.ward.fixed_generic",
            RoleTokenKind::Monster => "combat.damage.assignment.trample",
            RoleTokenKind::Wicked => "continuous.attached.fixed_characteristics",
            _ => return Err(invalid()),
        })
    {
        return Err(invalid());
    }
    let face = FaceIR {
        type_line: "Enchantment — Aura Role".into(),
        ..ctx.face.ok_or_else(invalid)?.clone()
    };
    let child_ctx = ctx.for_ability(child)?;
    let kind = crate::lowering::continuous::lower_continuous(
        &child_ctx.with_face(&face), child,
    )?.ok_or_else(invalid)?;
    let (id, key, path) = super::token_id_for_context(ctx)?;
    let modifier = crate::lowering::make_ability(
        format!("{id}:role:modifier"), kind, vec![], vec![], None, vec![], None,
    );
    let mut abilities = vec![modifier];
    if let Some(key) = spec.wicked_trigger_semantic_key {
        let mut matches = ctx.program.abilities.iter().filter(|a| a.key == key);
        let trigger = matches.next().ok_or_else(invalid)?;
        if matches.next().is_some() || trigger.requires_arbiter || trigger.trust_level != "trusted"
            || !ctx.is_current_face(trigger)
            || role_child_parent(ctx.program, trigger).map(|p| &p.key) != Some(&parent.key)
        {
            return Err(invalid());
        }
        let trigger_ctx = ctx.for_ability(trigger)?;
        let event = crate::lowering::triggers::lower_trigger(&trigger_ctx, trigger)?
            .ok_or_else(invalid)?;
        let loss = crate::lowering::instructions::lower_instruction(
            &trigger_ctx.for_instruction(0), &trigger.effects[0], &[],
        )?;
        abilities.push(crate::lowering::make_ability(
            format!("{id}:role:departure"), event, vec![], vec![loss], None, vec![], None,
        ));
    }
    let role = super::finalize_token(
        ctx, id, key, path, raw["name"].as_str().ok_or_else(invalid)?,
        vec![CardType::Enchantment], false, vec!["aura".into(), "role".into()],
        vec![], None, None, vec![], abilities,
    )?;
    Ok(Operation::CreateAttachedRoleToken {
        token: super::register_token(derivatives, role), target: 0,
    })
}


#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::CardRecord;
    use serde_json::json;

    #[test]
    fn attached_role_requires_exact_static_key_and_enchant_relation() {
        let record = CardRecord { oracle_id: "sample".into(), ..Default::default() };
        let mut program = CardProgram {
            oracle_id: "sample".into(),
            faces: vec![FaceIR { face_id: "front".into(), type_line: "Instant".into(), ..Default::default() }],
            abilities: serde_json::from_value(json!([
              {
                "key": "sample:spell:front",
                "ability_id": "spell:front",
                "face_id": "front",
                "active_zone": "stack",
                "event": "resolve",
                "trust_level": "trusted",
                "capability_dependencies": [
                  "attachment.aura.simple_object",
                  "combat.damage.assignment.trample",
                  "continuous.attached.fixed_characteristics",
                  "continuous.resolution.fixed_characteristics_until_end_of_turn",
                  "state_based.role_attachment.uniqueness",
                  "target.revalidate_resolution",
                  "token.creation.fixed_definition",
                  "token.creation.predefined_role"
                ],
                "effects": [
                  {
                    "card": "$target.0",
                    "op": "modify_stats_until_end_of_turn",
                    "power": 2,
                    "toughness": 0
                  },
                  {
                    "aura_target_ref": "$target.0",
                    "characteristics": {
                      "ability_fragments": [
                        {
                          "kind": "enchant",
                          "value": {
                            "controller_relation": "any",
                            "object_kind": "creature",
                            "schema_version": 1
                          }
                        },
                        {
                          "kind": "static_component",
                          "value": {
                            "schema_version": 1,
                            "semantic_key": "sample:static:front:n1:role:1"
                          }
                        }
                      ],
                      "colors": [],
                      "type_line": "Token Enchantment — Aura Role"
                    },
                    "controller": "$controller",
                    "name": "Monster",
                    "op": "create_role_token",
                    "quantity": 1
                  }
                ],
                "handlers": [],
                "provenance": {
                  "template_id": "predefined-monster-role-stats-same-target-v1"
                }
              },
              {
                "key": "sample:static:front:n1:role:1",
                "ability_id": "static:front:n1:role:1",
                "face_id": "front",
                "active_zone": "battlefield",
                "event": "characteristics.evaluate",
                "trust_level": "trusted",
                "capability_dependencies": [
                  "combat.damage.assignment.trample",
                  "continuous.attached.fixed_characteristics"
                ],
                "effects": [],
                "handlers": [
                  {
                    "condition": {
                      "relation": "source_attached_object",
                      "types_all": [
                        "creature"
                      ]
                    },
                    "event": "characteristics.evaluate",
                    "handler_id": "continuous.attached.fixed-characteristics.v1",
                    "modifier": {
                      "add_abilities": [
                        "Trample"
                      ],
                      "add_ability_fragments": [],
                      "add_rules_text": [],
                      "base_power": null,
                      "base_toughness": null,
                      "color_operations": [],
                      "power": 1,
                      "quantity": null,
                      "quantity_power": 0,
                      "quantity_toughness": 0,
                      "remove_abilities": [],
                      "remove_all_abilities": false,
                      "toughness": 1,
                      "type_operations": []
                    },
                    "schema_version": 1
                  }
                ],
                "provenance": {
                  "granted_only": true,
                  "template_id": "continuous-attached-fixed-characteristics-v1"
                }
              }
            ])).unwrap(),
            ..Default::default()
        };
        let lower = |program: &CardProgram| {
            let parent = &program.abilities[0];
            let ctx = LoweringContext::new(&record, program, 6)
                .for_ability(parent).unwrap().for_instruction(1);
            lower_create_role_token(&ctx, parent.effects[1].as_object().unwrap(),
                &[TargetRequirement::Creature], &mut Vec::new())
        };
        assert!(matches!(lower(&program).unwrap(), Operation::CreateAttachedRoleToken { target: 0, .. }));
        let mut bad = program.clone();
        bad.abilities[0].effects[1]["characteristics"]["ability_fragments"][0]["value"]["object_kind"] =
            json!("artifact");
        assert!(lower(&bad).is_err());
        let mut bad = program.clone();
        bad.abilities[0].effects[1]["name"] = json!("Royal");
        assert!(lower(&bad).is_err());
        program.abilities[1].key = "other:static:front:n1:role:1".into();
        assert!(lower(&program).is_err());
    }
}
