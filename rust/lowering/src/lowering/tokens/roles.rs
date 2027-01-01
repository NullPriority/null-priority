//! Targeted Roles with a token-local modifier and an optional graveyard trigger.
use serde_json::{Map, Value};
use np_card_program::artifacts::{CardType, Operation, TargetRequirement, TokenDefinition};
use np_card_program::artifacts::action_targets::TargetGroup;
use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::input::{AbilityIR, CardProgram, FaceIR};
use super::{RoleTokenKind, parse_create_role_token_spec};

/// The exact root of a supported Role creation on the spell or triggered source.
pub(crate) fn role_creation(parent: &AbilityIR, mode: Option<usize>, root: usize) -> Option<&Value> {
    if let Some(mode) = mode {
        let name = format!("mode_{}", mode.checked_add(1)?);
        parent.target_schema.as_ref()?.get("modes")?.get(name.as_str())?
            .get("effects")?.as_array()?.get(root)
    } else if has_control_then_wicked_role(parent) && root == 1 {
        parent.effects.get(3)
    } else {
        parent.effects.get(root)
    }
}

pub(crate) fn role_child_parent<'a>(
    program: &'a CardProgram,
    child: &AbilityIR,
) -> Option<&'a AbilityIR> {
    let face = child.resolved_face_id()?;
    let line = child.source_line()?;
    let is_trigger = child.ability_id == format!("trigger:{face}:n{line}:granted:token:2");
    if (!is_trigger && child.ability_id != format!("static:{face}:n{line}:role:1"))
        || child.key != format!("{}:{}", program.oracle_id, child.ability_id)
        || child.provenance.get("granted_only")?.as_bool() != Some(true)
        || child.trust_level != "trusted" || child.requires_arbiter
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
    let matches = |effect: &Value, grouped, self_entry| parse_create_role_token_spec(effect, 6).is_ok_and(|spec| {
        (spec.aura_target_ref == "$target.0" || (self_entry && !is_trigger)
            || (grouped && spec.role == RoleTokenKind::Wicked
            && spec.aura_target_ref == "$target_group.clause_1.0"))
            && matches!(spec.role, RoleTokenKind::Monster | RoleTokenKind::Royal | RoleTokenKind::Wicked
                | RoleTokenKind::Cursed | RoleTokenKind::Virtuous)
            && if is_trigger {
                spec.wicked_trigger_semantic_key.as_ref() == Some(&child.key)
                    && spec.wicked_trigger_ability_id.as_ref() == Some(&child.ability_id)
            } else { spec.static_semantic_key == child.key }
    });
    let mut found = None;
    for parent in &program.abilities {
        let Some(parent_line) = parent.source_line() else { continue };
        if parent.resolved_face_id() != Some(face) || parent.trust_level != "trusted" || parent.requires_arbiter
            || parent.key != format!("{}:{}", program.oracle_id, parent.ability_id)
            || !is_role_creator(parent)
            || !role_child_span_matches(parent, child)
        {
            continue;
        }
        let grouped = has_grouped_wicked_role(parent);
        let mut roots = parent.effects.iter().filter(|effect| matches(effect, grouped, is_cursed_self_entry(parent, effect))).count();
        if let Some(mode) = line.checked_sub(parent_line).and_then(|delta| delta.checked_sub(1)) {
            let mode_key = format!("mode_{}", mode + 1);
            roots += parent.target_schema.as_ref().and_then(|schema| schema.get("modes"))
                .and_then(|modes| modes.get(mode_key.as_str()))
                .and_then(|mode| mode.get("effects")).and_then(Value::as_array)
                .map_or(0, |effects| effects.iter().filter(|effect| matches(effect, false, false)).count());
        }
        if roots > 1 || (roots == 1 && found.replace(parent).is_some()) {
            return None;
        }
    }
    found
}

fn is_role_creator(parent: &AbilityIR) -> bool {
    parent.has_capability("token.creation.predefined_role")
        && (parent.event == "resolve" && parent.active_zone == "stack"
            || parent.event == "permanent.enter.self" && parent.active_zone == "battlefield"
            || is_self_entry_or_attack_creator(parent))
}

fn is_self_entry_or_attack_creator(parent: &AbilityIR) -> bool {
    parent.event == "permanent.enter" && parent.active_zone == "battlefield"
        && parent.has_capability("trigger.subscription.fixed_multi_event")
        && parent.modes.is_empty() && parent.cost_schema.is_none()
        && matches!(parent.effects.as_slice(), [effect] if
            effect["op"] == "create_role_token" && effect["name"] == "Virtuous"
                && effect["aura_target_ref"] == "$target.0")
        && parent.event_condition.as_ref() == Some(&serde_json::json!({
            "event_subscriptions": [
                {"event":"permanent.enter","condition":{"field":"card","op":"eq","value":"$source.ref"}},
                {"event":"creature.attacks","condition":{"field":"card","op":"eq","value":"$source.ref"}}
            ]
        }))
}

fn is_cursed_self_entry(parent: &AbilityIR, effect: &Value) -> bool {
    parent.event == "permanent.enter.self" && parent.active_zone == "battlefield"
        && parent.target_schema.is_none() && parent.cost_schema.is_none()
        && parent.trigger_limit.is_none() && parent.event_condition.is_none()
        && parent.destination.is_none() && parent.handlers.is_empty() && parent.modes.is_empty()
        && parent.effects.as_slice() == std::slice::from_ref(effect)
        && ["trigger.event.normalized_zone_change", "trigger.placement.apnap"].iter()
            .all(|cap| parent.has_capability(cap))
        && effect["op"] == "create_role_token" && effect["name"] == "Cursed"
        && effect["aura_target_ref"] == "$source.zone_object"
}

fn role_child_span_matches(parent: &AbilityIR, child: &AbilityIR) -> bool {
    let parent_span = &parent.provenance["source_span"];
    let child_span = &child.provenance["source_span"];
    if parent.source_line() == child.source_line() && parent_span == child_span {
        return parent_span["end"].as_u64().is_some();
    }
    if parent.source_line() == child.source_line() {
        if !has_grouped_wicked_role(parent) {
            return false;
        }
    } else if has_optional_wicked_role(parent) || has_control_then_wicked_role(parent) {
        if parent.source_line().and_then(|line| line.checked_add(1)) != child.source_line() {
            return false;
        }
    } else if parent.target_schema.as_ref().and_then(|schema| schema.get("modes")).is_none() {
        return false;
    }
    matches!((parent_span["start"].as_u64(), child_span["start"].as_u64(),
        parent_span["end"].as_u64(), child_span["end"].as_u64()),
        (Some(first), Some(start), Some(end), Some(last)) if first < start && start < last && last == end)
}

fn role_child_on_creation_line(ctx: &LoweringContext<'_>, parent: &AbilityIR, child: &AbilityIR) -> bool {
    ctx.current_mode.is_none_or(|mode| {
        parent.source_line().and_then(|line| line.checked_add(u32::from(mode) + 1))
            == child.source_line()
    })
}

pub(crate) fn has_grouped_wicked_role(parent: &AbilityIR) -> bool {
    is_role_creator(parent) && parent.event == "resolve" && parent.modes.is_empty()
        && matches!(parent.target_schema.as_ref().and_then(|schema| schema["groups"].as_array())
            .map(Vec::as_slice), Some([required, optional])
            if required["id"] == "clause_0" && optional["id"] == "clause_1")
        && (matches!(parent.effects.as_slice(), [_, role] if grouped_wicked_role_node(role))
            || has_control_then_wicked_role(parent))
}

fn grouped_wicked_role_node(role: &Value) -> bool {
    role["op"] == "create_role_token" && role["name"] == "Wicked"
        && role["aura_target_ref"] == "$target_group.clause_1.0"
}

pub(crate) fn has_control_then_wicked_role(parent: &AbilityIR) -> bool {
    use serde_json::json;
    is_role_creator(parent) && parent.event == "resolve"
        && parent.modes.is_empty() && parent.cost_schema.is_none()
        && ["continuous.control.fixed_resolution", "permanent.untap.effect",
            "combat.attack.haste", "target.revalidate_resolution"]
            .iter().all(|cap| parent.has_capability(cap))
        && matches!(parent.effects.as_slice(), [control, untap, haste, role]
            if *control == json!({"card":"$target_group.clause_0.0","controller":"$controller",
                "duration":"until_end_of_turn","op":"gain_control","source":"$source"})
                && *untap == json!({"card":"$target_group.clause_0.0","op":"untap"})
                && *haste == json!({"card":"$target_group.clause_0.0","keyword":"Haste",
                    "op":"grant_keyword_until_end_of_turn"})
                && grouped_wicked_role_node(role))
}

/// Role attachment is independent of the preceding optional discard and draw.
pub(crate) fn has_optional_wicked_role(parent: &AbilityIR) -> bool {
    is_role_creator(parent) && parent.event == "resolve" && parent.modes.is_empty()
        && parent.handlers.is_empty() && parent.event_condition.is_none()
        && parent.trigger_limit.is_none() && parent.destination.as_deref() == Some("graveyard")
        && ["choice.affected_player.fixed_discard", "effect.choice.optional_fixed_mana_payment",
            "zone.change.destination_replacement", "zone.draw.library_to_hand",
            "target.revalidate_resolution"].iter().all(|cap| parent.has_capability(cap))
        && parent.target_schema.as_ref() == Some(&serde_json::json!({
            "categories": ["permanent"], "controller_relation": "you",
            "max": 1, "min": 0, "types_any": ["creature"], "zones": ["battlefield"],
        }))
        && matches!(parent.effects.as_slice(), [payment, role]
            if *payment == serde_json::json!({
                "op": "offer_optional_mana_payment", "player": "$controller", "schema_version": 2,
                "payment": {"amount": 1, "kind": "discard", "schema_version": 2, "requirements": null,
                    "predicate": {"colors_all": [], "colors_any": [], "controller": null,
                        "exclude_ref": null, "excluded_types": [], "include_phased_out": false,
                        "keywords_all": [], "known_to_actor": true, "owner": "$controller",
                        "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null,
                        "types_all": [], "types_any": [], "zones": ["hand"]}},
                "effects": [{"op": "draw", "count": 2, "player": "$controller", "private": true}],
            }) && role["op"] == "create_role_token" && role["name"] == "Wicked"
                && role["aura_target_ref"] == "$target.0")
}

pub(crate) fn lower_optional_wicked_role(
    ctx: &LoweringContext<'_>, effect: &Value, groups: &[TargetGroup],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let invalid = || err("optional Wicked Role requires exact discard, draw and optional host");
    let parent = ctx.current_ability.filter(|parent| has_optional_wicked_role(parent)).ok_or_else(invalid)?;
    let [payment, role] = parent.effects.as_slice() else { return Err(invalid()) };
    let leading = np_card_program::artifacts::target_plan::optional_wicked_role_leading_effect(groups).ok_or_else(invalid)?;
    if ctx.current_mode.is_some() || ctx.has_instruction_children() {
        return Err(invalid());
    }
    match ctx.current_instruction_index {
        Some(0) if effect == payment => {
            let lowered = crate::lowering::choose_option::payments::lower_offer_optional_payment_w7(
                ctx, payment.as_object().ok_or_else(invalid)?, &[], derivatives,
            )?;
            if lowered != leading { return Err(invalid()); }
            Ok(lowered)
        }
        Some(1) if effect == role => lower_role_token(
            ctx, role.as_object().ok_or_else(invalid)?, true, Some(0), derivatives,
        ),
        _ => Err(invalid()),
    }
}

pub(crate) fn lower_grouped_wicked_role(
    ctx: &LoweringContext<'_>, effect: &Value, groups: &[TargetGroup], derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let invalid = || err("Grouped Wicked Role needs one exact mandatory result and a separate optional controlled creature");
    let parent = ctx.current_ability.filter(|parent| has_grouped_wicked_role(parent)).ok_or_else(invalid)?;
    let first = parent.effects.first().ok_or_else(invalid)?;
    let role = role_creation(parent, None, 1).ok_or_else(invalid)?;
    let leading = np_card_program::artifacts::target_plan::wicked_role_leading_effect(groups).ok_or_else(invalid)?;
    let leading_ok = match &leading {
        Operation::GainControlAnnouncedCreatures => has_control_then_wicked_role(parent),
        Operation::Destroy { target: 0 } => parent.has_capability("permanent.destroy.effect")
            && *first == serde_json::json!({"op":"destroy","card":"$target_group.clause_0.0"}),
        Operation::ChooseCardsApnap { selection } => {
            let exact_keys = ["actor", "count", "hidden", "op", "players", "predicate", "prompt", "target", "then", "zone"];
            first.as_object().is_some_and(|map| map.len() == exact_keys.len() && exact_keys.iter().all(|key| map.contains_key(*key)))
                && parent.has_capability("choice.affected_player.fixed_discard")
                && parent.has_capability("zone.change.destination_replacement")
                && first["op"] == "choose_cards_apnap" && first["actor"] == "$controller"
                && first["count"] == 2 && first["hidden"] == true
                && first["players"] == serde_json::json!(["$target_group.clause_0.0"])
                && first["target"] == "$target_group.clause_0.0"
                && first["then"] == "discard" && first["zone"] == "hand"
                && first["prompt"].as_str().is_some_and(|prompt| !prompt.trim().is_empty())
                && crate::lowering::predicates::lower_object_predicate_ext(
                    &first["predicate"], Some(&[np_game_types::object::Zone::Hand]),
                    None, None, ctx.schema_version, false, false, false,
                )? == selection.predicate
        }
        _ => false,
    };
    if !leading_ok || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || !parent.has_capability("target.revalidate_resolution")
    {
        return Err(invalid());
    }
    match ctx.current_instruction_index {
        Some(0) if effect == first => Ok(leading),
        Some(1) if effect == role => lower_role_token(
            ctx, role.as_object().ok_or_else(invalid)?, false, Some(1), derivatives,
        ),
        _ => Err(invalid()),
    }
}

pub(crate) fn lower_create_role_token(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let target_ok = match targets {
        [TargetRequirement::Creature] => true,
        [TargetRequirement::Object { predicate }] => {
            predicate.zones == [np_game_types::object::Zone::Battlefield]
                && (predicate.types_all.contains(&CardType::Creature)
                    || predicate.types_any == [CardType::Creature])
        }
        _ => false,
    };
    let source = targets.is_empty() && map.get("aura_target_ref").and_then(Value::as_str)
        == Some("$source.zone_object");
    lower_role_token(ctx, map, target_ok, (!source).then_some(0), derivatives)
}

fn lower_role_token(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, flat_target_ok: bool, target: Option<u8>,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let raw = Value::Object(map.clone());
    let spec = parse_create_role_token_spec(&raw, ctx.schema_version)?;
    let invalid = || err("Role needs a single creature target and its own trusted modifier");
    let parent = ctx.current_ability.ok_or_else(invalid)?;
    let target_ok = match target {
        None => is_cursed_self_entry(parent, &raw) && ctx.face.is_some_and(|face| {
            crate::lowering::input::parse_type_line(&face.type_line).1.iter()
                .any(|ty| ty == "creature")
        }),
        Some(0) => flat_target_ok && spec.aura_target_ref == "$target.0",
        Some(1) => spec.role == RoleTokenKind::Wicked && spec.aura_target_ref == "$target_group.clause_1.0",
        _ => false,
    };
    if !target_ok
        || !matches!(spec.role, RoleTokenKind::Monster | RoleTokenKind::Royal | RoleTokenKind::Wicked
                | RoleTokenKind::Cursed | RoleTokenKind::Virtuous)
        || !is_role_creator(parent) || ctx.has_instruction_children()
        || role_creation(parent, ctx.current_mode.map(usize::from),
            ctx.current_instruction_index.ok_or_else(invalid)?) != Some(&raw)
        || !["attachment.aura.simple_object", "state_based.role_attachment.uniqueness",
             "token.creation.fixed_definition", "token.creation.predefined_role"]
             .iter().all(|cap| parent.has_capability(cap))
        || (target.is_some() && !parent.has_capability("target.revalidate_resolution"))
    {
        return Err(invalid());
    }
    let mut children = ctx.program.abilities.iter().filter(|a| a.key == spec.static_semantic_key);
    let child = children.next().ok_or_else(invalid)?;
    if children.next().is_some() || child.requires_arbiter || child.trust_level != "trusted"
        || !ctx.is_current_face(child)
        || role_child_parent(ctx.program, child).map(|p| &p.key) != Some(&parent.key)
        || !role_child_on_creation_line(ctx, parent, child)
        || !child.has_capability(match spec.role {
            RoleTokenKind::Royal => "trigger.keyword.ward.fixed_generic",
            RoleTokenKind::Monster => "combat.damage.assignment.trample",
            RoleTokenKind::Wicked | RoleTokenKind::Cursed | RoleTokenKind::Virtuous =>
                "continuous.attached.fixed_characteristics",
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
            || !role_child_on_creation_line(ctx, parent, trigger)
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
    let token = super::register_token(derivatives, role);
    Ok(match target {
        None => Operation::CreateRoleOnSource { token },
        Some(target) => Operation::CreateAttachedRoleToken { token, target },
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
                  "template_id": "predefined-monster-role-stats-same-target-v1",
                  "source_span": {"line":1, "start":0, "end":100}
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
                  "source_span": {"line":1, "start":0, "end":100},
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
            let mut derivatives = Vec::new();
            let op = lower_create_role_token(&ctx, parent.effects[1].as_object().unwrap(),
                &[TargetRequirement::Creature], &mut derivatives)?;
            Ok::<_, crate::lowering::LoweringError>((op, derivatives))
        };
        let mut cursed = program.clone();
        cursed.abilities[0].effects[1]["name"] = json!("Cursed");
        let modifier = &mut cursed.abilities[1].handlers[0]["modifier"];
        modifier["add_abilities"] = json!([]);
        modifier["base_power"] = json!(1);
        modifier["base_toughness"] = json!(1);
        modifier["power"] = json!(0);
        modifier["toughness"] = json!(0);
        let (cursed_create, cursed_derivatives) = lower(&cursed).unwrap();
        assert!(matches!(cursed_create, Operation::CreateAttachedRoleToken { target: 0, .. }));
        assert_eq!(cursed_derivatives[0].name, "Cursed");
        assert!(cursed_derivatives[0].validate_for_pack(6));
        cursed.abilities[1].handlers[0]["modifier"]["base_toughness"] = json!(2);
        assert!(lower(&cursed).is_err());

        let (operation, mut derivatives) = lower(&program).unwrap();
        assert!(matches!(operation, Operation::CreateAttachedRoleToken { target: 0, .. }));
        let parent = &program.abilities[0];
        let ability = crate::lowering::make_ability(
            parent.key.clone(), crate::lowering::AbilityKind::Spell,
            vec![TargetRequirement::Creature], vec![operation], None, vec![], None,
        );
        let clause = "Create a Monster Role token attached to target creature.";
        let witness = |clause, derivatives: &[TokenDefinition]| {
            crate::lowering::keyword_dispatch::creates_bound_role(
                &record, &ability, parent, clause, derivatives,
            )
        };
        assert!(witness(clause, &derivatives));
        assert!(!witness(clause, &[]));
        assert!(!witness("Create a Royal Role token attached to target creature.", &derivatives));
        derivatives[0].parent_ability = "other-face".into();
        assert!(!witness(clause, &derivatives));
        let mut triggered = program.clone();
        triggered.abilities[0].event = "permanent.enter.self".into();
        triggered.abilities[0].active_zone = "battlefield".into();
        triggered.abilities[0].ability_id = "trigger:front:n1".into();
        triggered.abilities[0].key = "sample:trigger:front:n1".into();
        assert!(lower(&triggered).is_ok());

        let mut foreign_face = triggered.clone();
        foreign_face.abilities[1].face_id = Some("back".into());
        assert!(lower(&foreign_face).is_err());

        let mut duplicate_parent = triggered.clone();
        let mut other = duplicate_parent.abilities[0].clone();
        other.ability_id = "trigger:front:n2".into();
        other.key = "sample:trigger:front:n2".into();
        duplicate_parent.abilities.push(other);
        assert!(lower(&duplicate_parent).is_err());

        let modal = |mut variant: CardProgram, claimed_line: u32, actual_mode: u8| {
            variant.abilities[1].ability_id = format!("static:front:n{claimed_line}:role:1");
            variant.abilities[1].key = format!("sample:{}", variant.abilities[1].ability_id);
            variant.abilities[1].provenance["source_span"] =
                json!({"line":claimed_line,"start":20,"end":100});
            let mut operation = variant.abilities[0].effects.pop().unwrap();
            operation["characteristics"]["ability_fragments"][1]["value"]["semantic_key"] =
                json!(variant.abilities[1].key);
            variant.abilities[0].effects.clear();
            variant.abilities[0].target_schema = Some(json!({"modes":{
                "mode_1":{"effects":[operation]}
            }}));
            let parent = &variant.abilities[0];
            let ctx = LoweringContext::new(&record, &variant, 6).for_ability(parent)
                .unwrap().for_mode(actual_mode).unwrap().for_instruction(0);
            let raw = role_creation(parent, Some(0), 0).unwrap();
            lower_create_role_token(&ctx, raw.as_object().unwrap(), &[TargetRequirement::Creature],
                &mut Vec::new())
        };
        assert!(modal(triggered.clone(), 2, 0).is_ok());
        assert!(modal(triggered.clone(), 3, 0).is_err());
        assert!(modal(triggered, 2, 1).is_err());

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
