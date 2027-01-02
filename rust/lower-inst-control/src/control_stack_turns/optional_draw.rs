//! Optional draw tied to the defender carried by a source's attack trigger.
use np_lowering_input::context::{LoweringContext, LoweringResult, err};
use crate::hooks::ControlHooks;
use np_card_program::artifacts::instruction::{
    Operation, RecipientRef, RemoveFromCombatSubject,
};
use np_card_program::artifacts::recipient::OptionalControlled;
use np_card_program::artifacts::{AbilityKind, TargetRequirement, TriggerEvent};
use np_card_program::event_spec::{
    AttackSubject, Cardinality, SourceRoster, Subscription, Timing,
};
use serde_json::{Map, Value, json};

pub(super) fn defender_draw_and_remove_source(
    ctx: &LoweringContext<'_>,
    raw: &Map<String, Value>,
    targets: &[TargetRequirement],
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    let invalid =
        || err("defender draw requires the exact untargeted self-attack and source removal");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let expected = json!({"op":"offer_draw","drawer":"$controller","player":"$context.defending_player",
        "count":1,"private":true,"event_optional_draw_version":5});
    if ctx.schema_version != 6
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || ctx.current_mode.is_some()
        || ctx.current_instruction_index != Some(0)
        || ctx.has_instruction_children()
        || ability.effects != [expected.clone()]
        || expected.as_object() != Some(raw)
        || ![
            "resolution.event_player.optional_draw",
            "combat.effect.remove_from_combat",
            "permanent.untap.effect",
            "zone.draw.library_to_hand",
        ]
        .iter()
        .all(|cap| ctx.has_capability(cap))
        || !matches!(
            (hooks.lower_trigger)(ctx, ability)?,
            Some(
                AbilityKind::Triggered {
                    event: TriggerEvent::SelfAttacked
                } | AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                        timing: Timing::Attack {
                            subject: AttackSubject::Source
                        },
                    })
                }
            )
        )
    {
        return Err(invalid());
    }
    Ok(Operation::OptionalControlled {
        optional: OptionalControlled {
            actor: RecipientRef::ContextPlayer,
            body: vec![
                Operation::Draw { amount: 1 },
                Operation::RemoveFromCombat {
                    subject: RemoveFromCombatSubject::AttackingSource,
                    untap_before: true,
                    untap_after: false,
                },
            ],
        },
    })
}

#[cfg(test)]
#[test]
#[ignore = "requires unextracted np-lowering::triggers::lower_trigger hook"]
fn attack_draw_choice_keeps_the_defender_as_chooser_and_the_controller_as_drawer() {
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
    let mut ability = AbilityIR {
        event: "creature.attacks".into(),
        active_zone: "battlefield".into(),
        trust_level: "trusted".into(),
        event_condition: Some(json!({"field":"card","op":"eq","value":"$source.ref"})),
        capability_dependencies: [
            "combat.effect.remove_from_combat",
            "permanent.untap.effect",
            "resolution.event_player.fixed_result",
            "resolution.event_player.optional_draw",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        ]
        .into_iter()
        .map(String::from)
        .collect(),
        effects: vec![
            json!({"op":"offer_draw","drawer":"$controller","player":"$context.defending_player",
            "count":1,"private":true,"event_optional_draw_version":5}),
        ],
        ..Default::default()
    };
    let record = CardRecord::default();
    let program = CardProgram::default();
    let lower = |ability: &AbilityIR| {
        let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
        ctx.current_ability = Some(ability);
        defender_draw_and_remove_source(&ctx, ability.effects[0].as_object().unwrap(), &[], &crate::hooks::test_stubs::STUB_HOOKS)
    };
    assert!(
        matches!(lower(&ability).unwrap(), Operation::OptionalControlled { optional }
        if optional.actor == RecipientRef::ContextPlayer && matches!(optional.body.as_slice(), [
            Operation::Draw { amount: 1 },
            Operation::RemoveFromCombat { subject: RemoveFromCombatSubject::AttackingSource,
                untap_before: true, untap_after: false },
        ]))
    );
    ability.effects[0]["drawer"] = json!("$context.defending_player");
    assert!(lower(&ability).is_err());
}

/// Lower closed player-scoped draw or matching token offers (CR 101.4, 121.2c).
pub(super) fn lower_seat_offer(
    ctx: &LoweringContext<'_>, raw: &Map<String, Value>, targets: &[TargetRequirement],
    derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
    hooks: &ControlHooks,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::instruction::{DrawOffer, DrawOfferResult, DrawOfferSeats};
    let invalid = || err("seat draw offer requires its exact affected players, result and source");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let index = ctx.current_instruction_index.ok_or_else(invalid)?;
    if ctx.schema_version != 6 || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || !ability.modes.is_empty() || ability.effects.get(index).and_then(Value::as_object) != Some(raw)
    {
        return Err(invalid());
    }
    let has = |caps: &[&str]| caps.iter().all(|cap| ctx.has_capability(cap));
    let ordinary_draw = json!({"op":"draw","player":"$controller","private":true,"count":1});
    let version = raw.get("event_optional_draw_version").and_then(Value::as_u64);
    let (seats,result) = match (ability.event.as_str(), ability.active_zone.as_str(), version) {
        ("spell.cast", "battlefield", Some(4))
            if targets.is_empty() && index == 0 && ability.effects.len() == 1
            && has(&["resolution.event_player.fixed_result","resolution.event_player.optional_draw",
                "trigger.effect.fixed_event","trigger.event.normalized_spell_cast",
                "trigger.placement.apnap","zone.draw.library_to_hand"])
            && ability.event_condition.as_ref() == Some(&json!({"not":{
                "field":"types","op":"contains_any","value":["creature"]
            }}))
            && json!({"op":"offer_draw","cast_participant":"$context.player","private":true,
                "count":1,"event_optional_draw_version":4}).as_object() == Some(raw) =>
            (DrawOfferSeats::CasterOpponents, DrawOfferResult::Draw),
        ("permanent.enter.self", "battlefield", Some(7))
            if targets == [TargetRequirement::OpponentPlayer] && index == 1
            && ability.effects.len() == 2 && ability.effects[0] == ordinary_draw
            && has(&["resolution.draw.source_entry_target_opponent","resolution.event_player.optional_draw",
                "target.revalidate_resolution","trigger.event.normalized_zone_change",
                "trigger.placement.apnap","zone.draw.library_to_hand"])
            && json!({"op":"offer_draw","player":"$target.0","drawer":"$target.0","private":true,
                "count":1,"event_optional_draw_version":7}).as_object() == Some(raw) =>
            (DrawOfferSeats::TargetOpponent, DrawOfferResult::Draw),
        ("activate", "battlefield", Some(10))
            if targets.is_empty() && index == 0 && ability.effects.len() == 1
            && has(&["life.change.effect","life.gain.fixed_public_scope","resolution.event_player.optional_draw",
                "resolution.optional_draw.selected_committed_life","zone.draw.library_to_hand",
                "zone.draw.result_generated_ordering"])
            && json!({"op":"offer_draw","reward_controller":"$controller","private":true,
                "count":1,"life_reward":1,"event_optional_draw_version":10}).as_object() == Some(raw) =>
            (DrawOfferSeats::All, DrawOfferResult::DrawThenGainLife),
        ("resolve", "stack", Some(8))
            if targets.is_empty() && index == 2 && ability.effects.len() == 3 && ability.effects[0] == ordinary_draw
            && has(&["resolution.event_player.optional_draw","token.creation.fixed_definition",
                "token.creation.fixed_distributed","zone.draw.library_to_hand"]) =>
        {
            let token = &raw["token"];
            if json!({"op":"offer_draw","cast_participant":"$controller","private":true,
                "count":1,"event_optional_draw_version":8,"token":token}).as_object() != Some(raw)
                || token != &ability.effects[1] || token["quantity"] != 1
            {
                return Err(invalid());
            }
            let token = (hooks.lower_fixed_token)(ctx, token)?;
            (DrawOfferSeats::ControllerOpponents, DrawOfferResult::MatchedDrawAndTokens {
                token: np_lower_tokens::tokens::register_token(derivatives, token),
            })
        }
        (event, zone, None)
            if targets.is_empty() && has(&["choice.opponents.tempt_draw_and_token",
                "token.creation.fixed_definition","token.creation.fixed_distributed"]) =>
        {
            let paid_x = match (event, zone, raw.get("tempt_draw_token_version").and_then(Value::as_u64)) {
                ("resolve","stack",Some(2)) if index == 1 && ability.effects.len() == 2
                    && has(&["quantity_expression.declared_effect_amount","combat.attack.haste","activation.tap_untap_cost.haste"]) => true,
                ("step.begin","battlefield",Some(3)) if index == 0 && ability.effects.len() == 1
                    && ability.event_condition.as_ref() == Some(&json!({"all":[
                        {"field":"player","op":"eq","value":"$source.controller"},
                        {"field":"step","op":"eq","value":"upkeep"}
                    ]}))
                    && has(&["mana.activated.fixed_output","trigger.effect.fixed_event","trigger.placement.apnap"]) => false,
                _ => return Err(invalid()),
            };
            let token = &raw["token"];
            if json!({"op":"offer_draw","beneficiary":"$controller",
                "tempt_draw_token_version":if paid_x { 2 } else { 3 },"token":token}).as_object() != Some(raw)
            {
                return Err(invalid());
            }
            if paid_x {
                (hooks.require_announced_x)(ctx)?;
                if token != &ability.effects[0] || token["quantity"] !=
                    json!({"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1})
                {
                    return Err(invalid());
                }
            } else if token["quantity"] != 1 {
                return Err(invalid());
            }
            let mut normalized = token.clone();
            normalized["quantity"] = json!(1);
            let token = (hooks.lower_fixed_token)(ctx, &normalized)?;
            (DrawOfferSeats::ControllerOpponents, DrawOfferResult::MatchedTokens {
                token: np_lower_tokens::tokens::register_token(derivatives, token), paid_x,
            })
        }
        _ => return Err(invalid()),
    };
    Ok(Operation::OfferSeatDraw { offer: DrawOffer { seats, result } })
}

/// Both audited spell shapes have a complete opening effect and a matching
/// opponent offer. Re-lower that exact same-face inventory and validate its
/// registered token definitions before the printed ability word is reconciled.
#[allow(clippy::too_many_arguments)]
pub fn reconcile_tempting_offer_keyword(
    record: &np_lowering_input::input::CardRecord,
    program: &np_lowering_input::input::CardProgram,
    schema_version: u16,
    face: &str,
    abilities: &[np_card_program::artifacts::AbilityDefinition],
    derivatives: &[np_card_program::artifacts::TokenDefinition],
    expected: &std::collections::BTreeSet<String>,
    actual: &mut std::collections::BTreeSet<String>,
    hooks: &ControlHooks,
) {
    const KEYWORD: &str = "tempting offer";
    if schema_version != 6 || !expected.contains(KEYWORD) || actual.contains(KEYWORD) {
        return;
    }
    let ctx = LoweringContext::new(record, program, schema_version);
    if abilities.iter().any(|native| {
        let matching = |source: &&np_lowering_input::input::AbilityIR| {
            source.key == native.id && source.resolved_face_id() == Some(face)
        };
        let mut sources = program.abilities.iter().filter(matching);
        let Some(source) = sources.next() else { return false; };
        sources.next().is_none() && ctx.for_ability(source).is_ok_and(|ctx| {
            matches_tempting_spell(&ctx, source, native, derivatives, hooks)
        })
    }) {
        actual.insert(KEYWORD.to_owned());
    }
}

fn matches_tempting_spell(
    ctx: &LoweringContext<'_>,
    source: &np_lowering_input::input::AbilityIR,
    native: &np_card_program::artifacts::AbilityDefinition,
    derivatives: &[np_card_program::artifacts::TokenDefinition],
    hooks: &ControlHooks,
) -> bool {
    use np_card_program::artifacts::instruction::{DrawOffer, DrawOfferResult, DrawOfferSeats};
    use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
    if !matches!(native.kind, AbilityKind::Spell) || native.has_mode_shape()
        || !native.targets.is_empty() || !native.target_groups.is_empty()
        || source.event != "resolve" || source.active_zone != "stack"
        || source.target_schema.is_some() || !source.modes.is_empty()
        || source.effects.len() != native.instructions.len()
    {
        return false;
    }
    let shape = match native.instructions.as_slice() {
        [Operation::Draw { amount: 1 },
         Operation::CreateToken { count: 1, recipient: None, tapped: false, attacking: false, cleanup: None, .. },
         Operation::OfferSeatDraw { offer: DrawOffer {
             seats: DrawOfferSeats::ControllerOpponents, result: DrawOfferResult::MatchedDrawAndTokens { .. },
         }}] => true,
        [Operation::CreateTokenAmount {
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            recipient: None, tapped: false, attacking: false, cleanup: None, ..
         }, Operation::OfferSeatDraw { offer: DrawOffer {
             seats: DrawOfferSeats::ControllerOpponents, result: DrawOfferResult::MatchedTokens { paid_x: true, .. },
         }}] => native.costs.as_ref().is_some_and(|cost| cost.x_units == 1),
        _ => false,
    };
    if !shape {
        return false;
    }

    let mut proven = Vec::new();
    let exact = source.effects.iter().zip(&native.instructions).enumerate().all(|(index, (effect, compiled))| {
        (hooks.lower_instruction)(
            &ctx.for_instruction(index), effect, &[], &mut proven,
        ).is_ok_and(|expected| expected == *compiled)
    });
    exact && !proven.is_empty() && proven.iter().all(|token| {
        let mut admitted = derivatives.iter().filter(|candidate| candidate.id == token.id);
        admitted.next() == Some(token) && admitted.next().is_none()
    })
}

#[cfg(test)]
mod seat_offer_tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use np_card_program::artifacts::instruction::{DrawOffer, DrawOfferResult, DrawOfferSeats};

    #[test]
    #[ignore = "requires full np-lowering::instructions::lower_instruction_with_derivatives"]
    fn tempting_offer_keyword_requires_the_entire_same_face_body_and_token_definitions() {
        use np_card_program::artifacts::{AbilityDefinition, AbilityKind};
        let id = "46000000-0000-4000-8000-0000000008e6";
        let key = format!("{id}:spell:front");
        let token = json!({"op":"create_token","controller":"$controller","name":"Offer Token","quantity":1,
            "characteristics":{"type_line":"Token Creature — Rabbit","colors":["W"],"power":"1",
                "toughness":"1","literal_token_name_version":1}});
        let program = CardProgram {
            oracle_id: id.into(),
            faces: vec![FaceIR { face_id: "front".into(), ..Default::default() }],
            abilities: vec![AbilityIR {
                key: key.clone(), face_id: Some("front".into()), event: "resolve".into(), active_zone:"stack".into(),
                capability_dependencies: ["resolution.event_player.optional_draw","token.creation.fixed_definition",
                    "token.creation.fixed_distributed","zone.draw.library_to_hand"].into_iter().map(str::to_owned).collect(),
                effects: vec![
                    json!({"op":"draw","player":"$controller","private":true,"count":1}),
                    token.clone(),
                    json!({"op":"offer_draw","cast_participant":"$controller","private":true,
                        "count":1,"event_optional_draw_version":8,"token":token}),
                ], ..Default::default()
            }], ..Default::default()
        };
        let record = CardRecord { oracle_id: id.into(), layout: "normal".into(), ..Default::default() };
        let source = &program.abilities[0];
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(source).unwrap();
        let mut derivatives = Vec::new();
        let instructions = source.effects.iter().enumerate().map(|(index, node)| {
            (crate::hooks::test_stubs::STUB_HOOKS.lower_instruction)(
                &ctx.for_instruction(index), node, &[], &mut derivatives,
            ).unwrap()
        }).collect();
        let mut native = AbilityDefinition {
            id: key, kind: AbilityKind::Spell, instructions, targets: vec![], costs: None,
            modes: vec![], mode_count: None, min_modes: None, max_modes: None,
            allow_repeat_modes: false, target_groups: vec![],
        };
        let check = |face: &str, native: &AbilityDefinition, tokens: &[np_card_program::artifacts::TokenDefinition]| {
            let expected = std::collections::BTreeSet::from(["tempting offer".to_owned()]);
            let mut actual = std::collections::BTreeSet::new();
            reconcile_tempting_offer_keyword(&record, &program, 6, face,
                std::slice::from_ref(native), tokens, &expected, &mut actual,
                &crate::hooks::test_stubs::STUB_HOOKS);
            actual == expected
        };
        assert!(check("front", &native, &derivatives));
        assert!(!check("back", &native, &derivatives));
        let mut malformed = derivatives.clone();
        malformed.last_mut().unwrap().power = Some(2);
        assert!(!check("front", &native, &malformed));
        let opening = native.instructions.remove(0);
        assert!(!check("front", &native, &derivatives));
        native.instructions.insert(0, opening);
        native.instructions.swap(1, 2);
        assert!(!check("front", &native, &derivatives));
    }

    #[test]
    fn caster_opponent_offer_rejects_unbound_participant_and_wrong_source() {
        let expected = json!({"op":"offer_draw","cast_participant":"$context.player","count":1,
            "event_optional_draw_version":4,"private":true});
        let mut program = CardProgram {
            faces:vec![FaceIR { face_id:"front".into(), ..Default::default() }],
            abilities:vec![AbilityIR {
                face_id:Some("front".into()), event:"spell.cast".into(), active_zone:"battlefield".into(),
                event_condition:Some(json!({"not":{"field":"types","op":"contains_any","value":["creature"]}})),
                capability_dependencies:["resolution.event_player.fixed_result","resolution.event_player.optional_draw",
                    "trigger.effect.fixed_event","trigger.event.normalized_spell_cast",
                    "trigger.placement.apnap","zone.draw.library_to_hand"].into_iter().map(str::to_owned).collect(),
                effects:vec![expected.clone()],
                ..Default::default()
            }],
            ..Default::default()
        };
        let record = CardRecord::default();
        let lower = |program:&CardProgram| {
            let ability = &program.abilities[0];
            let ctx = LoweringContext::new(&record,program,6).for_ability(ability).unwrap().for_instruction(0);
            lower_seat_offer(&ctx,ability.effects[0].as_object().unwrap(),&[],&mut Vec::new(),&crate::hooks::test_stubs::STUB_HOOKS)
        };
        assert!(matches!(lower(&program),Ok(Operation::OfferSeatDraw { offer:DrawOffer {
            seats:DrawOfferSeats::CasterOpponents, result:DrawOfferResult::Draw,
        }})));
        program.abilities[0].effects[0]["cast_participant"] = json!("$controller");
        assert!(lower(&program).is_err());
        program.abilities[0].effects[0] = expected;
        program.abilities[0].event = "card.drawn".into();
        assert!(lower(&program).is_err());
    }
}
