//! Closed lowering helpers for `sacrifice`, `sacrifice_all`, and `edict`
//! (split from `w9_bounce_exile_destroy.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{
    LoweringContext, LoweringResult, err,
    require_exact_keys_for_op as require_exact_keys,
};

use super::destruction::{is_source_binding, req_str};

use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
use _np_rules_native::game::artifacts::recipient::RegenerationPolicy;

pub(crate) fn verse_destruction(
    ability: &crate::lowering::input::AbilityIR,
) -> LoweringResult<(TargetGroup, RegenerationPolicy)> {
    use _np_rules_native::game::artifacts::{CardType, ManaColor, ObjectPredicate};
    use _np_rules_native::game::state::Zone;
    use serde_json::json;
    let invalid = || err("unsupported verse sacrifice destruction envelope");
    let [effect] = ability.effects.as_slice() else { return Err(invalid()) };
    let spec = &effect["verse_counter_sacrifice_spec"];
    let mode = spec["mode"].as_str().ok_or_else(invalid)?;
    let (types, labels, price, color, generic, regen) = match mode {
        "destroy_lands" => (vec![CardType::Land], json!(["land"]), "{R}", "R", 0, RegenerationPolicy::Allowed),
        "destroy_artifacts_or_enchantments" => (vec![CardType::Artifact, CardType::Enchantment],
            json!(["artifact","enchantment"]), "{W}", "W", 0, RegenerationPolicy::Allowed),
        "destroy_nonblack_no_regen" => (vec![CardType::Creature], json!(["creature"]),
            "{1}{B}", "B", 1, RegenerationPolicy::Prohibited),
        _ => return Err(invalid()),
    };
    let mut schema = json!({
        "categories":["permanent"], "zones":["battlefield"], "types_any":labels,
        "count_parameter":{"parameter":"x","schema_version":1,"selection":"up_to"}
    });
    let mut mana = json!({"GENERIC":generic,"W":0,"U":0,"B":0,"R":0,"G":0,"C":0});
    mana[color] = json!(1);
    let mut predicate = ObjectPredicate {
        zones:vec![Zone::Battlefield], types_any:types, ..Default::default()
    };
    if regen == RegenerationPolicy::Prohibited {
        schema["colors_none"] = json!(["B"]);
        if !ability.has_capability("permanent.destroy.regeneration_prohibition") {
            return Err(invalid());
        }
        predicate.colors_none.push(ManaColor::Black);
    }
    let template = format!("verse-counter-sac-{}-v1", mode.replace('_', "-"));
    if effect != &json!({
        "op":"verse_counter_sacrifice_resolve", "verse_counter_sacrifice_version":1,
        "verse_counter_sacrifice_spec":{"counter_kind":"verse","mana_cost":price,
            "mode":mode,"requires_sacrifice":true}
    }) || ability.template_id() != Some(template.as_str())
        || ability.event != "activate" || ability.active_zone != "battlefield"
        || ability.trust_level != "trusted" || ability.requires_arbiter
        || ability.target_schema.as_ref() != Some(&schema)
        || ability.handlers.len() != 1 || ability.handlers[0]["handler_id"] != "activation.catalog.pinned.v1"
        || !ability.cost_schema.as_ref().is_some_and(|cost| cost["sacrifice_source"] == true
            && cost["tap_source"] == false && cost["mana"] == mana)
        || !["activation.source_zone_change.fixed","cost.sacrifice.fixed_source_resolution",
            "permanent.destroy.effect","permanent.destroy.fixed_set","zone.change.destination_replacement"]
            .iter().all(|cap| ability.has_capability(cap))
    {
        return Err(invalid());
    }
    Ok((TargetGroup::new(TargetGroupId(0), TargetRequirement::Object {predicate},
        TargetCount::UpToSourceVerse), regen))
}

/// The ordinary activation owner checks the pinned price. This node binds
/// only the private, controller-chosen discard to the source payment receipt.
pub(crate) fn lower_verse_sacrifice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::ObjectPredicate;
    use _np_rules_native::game::artifacts::instruction::{
        HandChooser, HandInspectionAction, HandInspectionTarget, HandVisibility,
    };
    use _np_rules_native::game::state::Zone;
    use serde_json::json;
    ctx.require_version(6, "verse sacrifice")?;
    let ability = ctx.current_ability.ok_or_else(|| err("missing verse activation"))?;
    let expected = json!({
        "op":"verse_counter_sacrifice_resolve", "verse_counter_sacrifice_version":1,
        "verse_counter_sacrifice_spec":{
            "counter_kind":"verse","mana_cost":"{B}","mode":"look_hand_discard_up_to",
            "requires_sacrifice":true
        }
    });
    if map != expected.as_object().unwrap()
        || ability.template_id() != Some("verse-counter-sac-look-hand-discard-up-to-v1")
        || ability.active_zone != "battlefield" || ability.event != "activate"
        || ability.trust_level != "trusted" || ability.requires_arbiter
        || ability.effects.as_slice() != [expected]
        || ability.handlers.len() != 1
        || ability.handlers[0]["handler_id"] != "activation.catalog.pinned.v1"
        || !["activation.source_zone_change.fixed", "choice.target_hand.selected_reveal_discard",
            "cost.sacrifice.fixed_source_resolution"].iter().all(|cap| ability.has_capability(cap))
        || targets != [TargetRequirement::OpponentPlayer]
        || !ability.cost_schema.as_ref().is_some_and(|price| {
            price["sacrifice_source"] == true && price["tap_source"] == false
                && price["mana"] == json!({"GENERIC":0,"W":0,"U":0,"B":1,"R":0,"G":0,"C":0})
        })
    {
        return Err(err("unsupported verse sacrifice instruction or source payment"));
    }
    let operation = Operation::InspectHandAndAct {
        target: HandInspectionTarget::TargetSlot { slot: 0 },
        visibility: HandVisibility::Look,
        chooser: HandChooser::Controller,
        action: HandInspectionAction::DiscardUpToVerse,
        predicate: Some(ObjectPredicate { zones: vec![Zone::Hand], ..Default::default() }),
        optional_owner_play_tax: None,
    };
    operation.validate().map_err(|error| err(error.to_string()))?;
    Ok(operation)
}

/// Closed lowerer for `"sacrifice"`.
///
/// Only source self-sacrifice (`card == "$source" | "$source.zone_object"`) is
/// representable on `Operation::SacrificeSource`. All other targets, player-chosen
/// sacrifices, and reveal followups fail closed.
pub(crate) fn lower_sacrifice(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"], "sacrifice")?;
    let card = req_str(map, "card", "sacrifice")?;
    if is_source_binding(card) && targets.is_empty() {
        return Ok(Operation::SacrificeSource);
    }
    Err(err(format!(
        "`sacrifice` only supports source self-sacrifice (`Operation::SacrificeSource`); binding `{card}` has no native Operation variant"
    )))
}

/// Fail-closed lowerer for `"sacrifice_all"`.
///
/// No native mass-sacrifice `Operation` variant exists yet.
pub(crate) fn lower_sacrifice_all(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "`sacrifice_all` is blocked: no native mass-sacrifice Operation variant exists",
    ))
}

/// Fail-closed lowerer for `"edict"`.
///
/// No native opponent/player-chooses-permanent-to-sacrifice `Operation` variant exists yet.
pub(crate) fn lower_edict(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "`edict` is blocked: no native player-choice sacrifice Operation variant exists",
    ))
}


#[cfg(test)]
mod verse_tests {
    use super::*;
    use serde_json::json;
    use crate::lowering::input::{AbilityIR, CardRecord, CardProgram, FaceIR};
    use crate::lowering::instructions::lower_instruction_with_derivatives;

    #[test]
    fn verse_destruction_seals_count_price_filters_and_regeneration() {
        for (mode, price, symbol, generic, types) in [
            ("destroy_lands", "{R}", "R", 0, json!(["land"])),
            ("destroy_artifacts_or_enchantments","{W}","W",0,json!(["artifact","enchantment"])),
            ("destroy_nonblack_no_regen","{1}{B}","B",1,json!(["creature"])),
        ] {
            let mut schema = json!({"categories":["permanent"],"zones":["battlefield"],
                "types_any":types,"count_parameter":{"parameter":"x","selection":"up_to","schema_version":1}});
            if symbol == "B" { schema["colors_none"] = json!(["B"]); }
            let mut mana = json!({"GENERIC":generic,"W":0,"U":0,"B":0,"R":0,"G":0,"C":0});
            mana[symbol] = json!(1);
            let mut ability = AbilityIR {
                event:"activate".into(), active_zone:"battlefield".into(), trust_level:"trusted".into(),
                target_schema:Some(schema), handlers:vec![json!({"handler_id":"activation.catalog.pinned.v1"})],
                cost_schema:Some(json!({"mana":mana,"tap_source":false,"sacrifice_source":true})),
                provenance:json!({"template_id":format!("verse-counter-sac-{}-v1",mode.replace('_',"-"))}),
                capability_dependencies:["activation.source_zone_change.fixed","cost.sacrifice.fixed_source_resolution",
                    "permanent.destroy.effect","permanent.destroy.fixed_set","zone.change.destination_replacement"]
                    .into_iter().map(str::to_owned).collect(),
                effects:vec![json!({"op":"verse_counter_sacrifice_resolve","verse_counter_sacrifice_version":1,
                    "verse_counter_sacrifice_spec":{"counter_kind":"verse","mana_cost":price,
                        "mode":mode,"requires_sacrifice":true}})], ..Default::default()
            };
            if symbol == "B" {
                assert!(verse_destruction(&ability).is_err());
                ability.capability_dependencies.push("permanent.destroy.regeneration_prohibition".into());
            }
            let (group,regeneration) = verse_destruction(&ability).unwrap();
            assert_eq!(group.count,TargetCount::UpToSourceVerse);
            assert_eq!(regeneration == RegenerationPolicy::Prohibited, symbol == "B");
            assert_eq!(serde_json::from_slice::<TargetGroup>(&serde_json::to_vec(&group).unwrap()).unwrap(),group);
            let mut forged = ability.clone();
            forged.cost_schema.as_mut().unwrap()["sacrifice_source"] = json!(false);
            assert!(verse_destruction(&forged).is_err());
            ability.target_schema.as_mut().unwrap()["count_parameter"]["selection"] = json!("exact");
            assert!(verse_destruction(&ability).is_err());
        }
    }

    #[test]
    fn verse_discard_requires_matching_source_cost_and_opponent() {
        let record = CardRecord::default();
        let effect = json!({
            "op":"verse_counter_sacrifice_resolve","verse_counter_sacrifice_version":1,
            "verse_counter_sacrifice_spec":{"counter_kind":"verse","mana_cost":"{B}",
                "mode":"look_hand_discard_up_to","requires_sacrifice":true}
        });
        let mut program = CardProgram {
            faces: vec![FaceIR { face_id:"front".into(), ..Default::default() }],
            abilities: vec![AbilityIR {
                active_zone:"battlefield".into(), event:"activate".into(), trust_level:"trusted".into(),
                face_id:Some("front".into()), effects:vec![effect.clone()],
                provenance:json!({"template_id":"verse-counter-sac-look-hand-discard-up-to-v1"}),
                handlers:vec![json!({"handler_id":"activation.catalog.pinned.v1"})],
                cost_schema:Some(json!({"sacrifice_source":true,"tap_source":false,
                    "mana":{"GENERIC":0,"W":0,"U":0,"B":1,"R":0,"G":0,"C":0}})),
                capability_dependencies:vec!["activation.source_zone_change.fixed".into(),
                    "choice.target_hand.selected_reveal_discard".into(),
                    "cost.sacrifice.fixed_source_resolution".into()],
                ..Default::default()
            }], ..Default::default()
        };
        let lower = |program: &CardProgram, version, targets: &[TargetRequirement]| {
            let ability = &program.abilities[0];
            let ctx = LoweringContext::new(&record, program, version).for_ability(ability).unwrap();
            lower_instruction_with_derivatives(&ctx, &ability.effects[0], targets, &mut vec![])
        };
        let targets = [TargetRequirement::OpponentPlayer];
        let ok = lower(&program, 6, &targets).unwrap();
        assert_eq!(serde_json::from_slice::<Operation>(&serde_json::to_vec(&ok).unwrap()).unwrap(), ok);
        assert!(lower(&program, 5, &targets).is_err());
        assert!(lower(&program, 6, &[TargetRequirement::Player]).is_err());
        program.abilities[0].effects[0]["verse_counter_sacrifice_spec"]["mode"] = json!("destroy_lands");
        assert!(lower(&program, 6, &targets).is_err());
        program.abilities[0].effects[0] = effect;
        program.abilities[0].cost_schema.as_mut().unwrap()["sacrifice_source"] = json!(false);
        assert!(lower(&program, 6, &targets).is_err());
    }
}

/// Self-entry offers the controller exactly one random discard. The ordinary
/// source movement executor handles a declined or unpayable offer.
pub(crate) fn lower_entry_random_discard(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::{RecipientRef, instruction::OptionalPaymentCost};
    let ability = ctx.current_ability.ok_or_else(|| err("random discard lacks its entry trigger"))?;
    ctx.require_version(6, "entry random discard")?;
    let expected = serde_json::json!({
        "op":"etb_sacrifice_unless_random_discard",
        "etb_sacrifice_unless_random_discard_version":1,
        "etb_sacrifice_unless_random_discard":{"controller":"$controller","discard_count":1}
    });
    if ability.event != "permanent.enter.self" || ability.active_zone != "battlefield"
        || ability.template_id() != Some("etb-sacrifice-unless-random-discard-v1")
        || !targets.is_empty() || ability.target_schema.is_some() || ability.cost_schema.is_some()
        || ability.event_condition.is_some() || ability.trigger_limit.is_some()
        || !ability.handlers.is_empty() || !ability.modes.is_empty()
        || map != expected.as_object().unwrap() || ability.effects.as_slice() != [expected]
        || !["choice.affected_player.fixed_sacrifice","permanent.sacrifice.fixed_source",
            "trigger.event.normalized_zone_change","trigger.placement.apnap",
            "zone.change.destination_replacement","zone.discard.fixed_random"]
            .iter().all(|cap| ability.has_capability(cap))
    {
        return Err(err("unsupported entry sacrifice unless random discard"));
    }
    Ok(Operation::OfferOptionalPayment {
        payer: RecipientRef::Controller, cost:OptionalPaymentCost::DiscardOneAtRandom,
        mandatory:false, then_body: vec![], else_body:vec![Operation::SacrificeSource],
    })
}

pub(crate) fn lower_opponent_entry_payment(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::{ObjectPredicate, RecipientRef};
    use _np_rules_native::game::artifacts::{ApnapAction, ApnapSelection, ApnapZone};
    use _np_rules_native::game::state::Zone;
    use serde_json::json;
    let ability = ctx.current_ability.ok_or_else(|| err("missing self-entry trigger"))?;
    ctx.require_version(6, "opponent sacrifice unless paid")?;
    let generic = map.get("etb_opponent_sacrifice_unless_pay")
        .and_then(|v| v.get("generic_mana_cost")).and_then(Value::as_u64)
        .filter(|n| matches!(*n,1..=3))
        .ok_or_else(|| err("unsupported opponent payment amount"))? as u16;
    let expected = json!({
        "op":"etb_opponent_sacrifice_unless_pay","etb_opponent_sacrifice_unless_pay_version":1,
        "etb_opponent_sacrifice_unless_pay":{
            "controller":"$controller","permanent_type":"permanent","generic_mana_cost":generic
        }
    });
    if ability.event != "permanent.enter.self" || ability.active_zone != "battlefield"
        || ability.template_id() != Some("etb-opponent-sacrifice-unless-pay-v1")
        || !targets.is_empty() || ability.target_schema.is_some() || ability.cost_schema.is_some()
        || ability.event_condition.as_ref() != Some(&json!({"field":"card","op":"eq","value":"$source.ref"}))
        || ability.trigger_limit.is_some() || !ability.handlers.is_empty() || !ability.modes.is_empty()
        || map != expected.as_object().unwrap() || ability.effects.as_slice() != [expected]
        || !["choice.affected_player.fixed_sacrifice","effect.choice.optional_fixed_mana_payment",
            "trigger.event.normalized_zone_change","trigger.placement.apnap",
            "zone.change.destination_replacement"].iter().all(|cap| ability.has_capability(cap))
    {
        return Err(err("unsupported opponent sacrifice unless paid"));
    }
    Ok(Operation::ChooseCardsApnap {selection:ApnapSelection {
        players:RecipientRef::Opponents, zone:ApnapZone::Battlefield,
        predicate:ObjectPredicate {zones:vec![Zone::Battlefield], ..Default::default()},
        count:1, count_expr:None, minimum:None, alternative_discard:None, hidden:false,
        action:ApnapAction::SacrificeUnlessPay {generic},
    }})
}

#[cfg(test)]
mod entry_payment_tests {
    use super::*;
    use crate::lowering::input::{AbilityIR,CardRecord,CardProgram,FaceIR};
    use crate::lowering::instructions::lower_instruction_with_derivatives;
    use serde_json::json;

    #[test]
    fn entry_payments_require_exact_receiver_count_and_type() {
        let rec = CardRecord::default();
        let mut prog = CardProgram { faces:vec![FaceIR {face_id:"front".into(),..Default::default()}],
            ..Default::default() };
        for tax in [0,1,2,3] {
            let (template,effect) = if tax == 0 {
                ("etb-sacrifice-unless-random-discard-v1",json!({
                    "op":"etb_sacrifice_unless_random_discard",
                    "etb_sacrifice_unless_random_discard_version":1,
                    "etb_sacrifice_unless_random_discard":{"controller":"$controller","discard_count":1}
                }))
            } else {
                ("etb-opponent-sacrifice-unless-pay-v1",json!({
                    "op":"etb_opponent_sacrifice_unless_pay","etb_opponent_sacrifice_unless_pay_version":1,
                    "etb_opponent_sacrifice_unless_pay":{
                        "controller":"$controller","permanent_type":"permanent","generic_mana_cost":tax
                    }
                }))
            };
            prog.abilities = vec![AbilityIR {
                event:"permanent.enter.self".into(), active_zone:"battlefield".into(),
                face_id:Some("front".into()), effects:vec![effect.clone()],
                event_condition:(tax!=0).then(|| json!({"field":"card","op":"eq","value":"$source.ref"})),
                provenance:json!({"template_id":template}),
                capability_dependencies:["choice.affected_player.fixed_sacrifice",
                    "effect.choice.optional_fixed_mana_payment","permanent.sacrifice.fixed_source",
                    "trigger.event.normalized_zone_change","trigger.placement.apnap",
                    "zone.change.destination_replacement","zone.discard.fixed_random"]
                    .into_iter().map(str::to_owned).collect(),
                ..Default::default()
            }];
            let lower = |program:&CardProgram,version| {
                let a=&program.abilities[0];
                let ctx = LoweringContext::new(&rec,program,version).for_ability(a).unwrap();
                lower_instruction_with_derivatives(&ctx,&a.effects[0],&[],&mut vec![])
            };
            let op = lower(&prog,6).unwrap();
            op.validate().unwrap();
            assert_eq!(serde_json::from_slice::<Operation>(&serde_json::to_vec(&op).unwrap()).unwrap(),op);
            assert!(lower(&prog,5).is_err());
            prog.abilities[0].effects[0]["extra"]=json!(true);
            assert!(lower(&prog,6).is_err());
            prog.abilities[0].effects[0]=effect;
            prog.abilities[0].event="activate".into();
            assert!(lower(&prog,6).is_err());
        }
    }
}
