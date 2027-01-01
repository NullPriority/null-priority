//! Self-zone-move return helpers, pending energy/X cost parsers, and aura self-bounce checks.

use serde_json::{Map, Value, json};
use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult};
use crate::lowering::input::{AbilityIR, parse_type_line};
use _np_rules_native::game::artifacts::activation::ActivationAccess;
use _np_rules_native::game::artifacts::activation_requirements::ActivationRequirements;
use _np_rules_native::game::artifacts::cost::CostSpec;
use _np_rules_native::game::artifacts::{CounterKind, ManaCost};
use _np_rules_native::game::artifacts::instruction::LinkedEntryCounter;

use super::catalog::{ActivationFlags, SELF_ZONE_MOVE, mana_is_nonzero};

/// The fixed entry counter is duplicated in the effect and in the bound
/// activation authority. Validate both copies before evaluating either side.
pub(crate) fn fixed_graveyard_entry_counter(
    ability: &AbilityIR,
    effect: &Value,
) -> Option<(bool, LinkedEntryCounter)> {
    let map = effect.as_object()?;
    let counter = map.get("self_entry_counter")?;
    let tapped = map.get("tapped")?.as_bool()?;
    if ability.event != "activate" || ability.active_zone != "graveyard"
        || !matches!(ability.template_id(), Some("activated-self-zone-move-v1" | "activated-self-zone-entry-counter-v3"))
        || !["zone.self_move.activated", "zone.self_move.fixed_entry_counter",
            "counter.producer.effect_entry"].iter().all(|cap| ability.has_capability(cap))
        || ability.effects.as_slice() != [effect.clone()]
        || *effect != json!({
            "op":"self_zone_move","origin":"graveyard","destination":"battlefield",
            "source_form":"card","tapped":tapped,"self_entry_counter":counter
        })
    {
        return None;
    }
    let count = counter.get("amount")?.as_u64()
        .and_then(|n| u32::try_from(n).ok()).filter(|count| *count > 0)?;
    let kind = if *counter == json!({"amount":count,"counter_name":"+1/+1","version":1}) {
        CounterKind::PlusOnePlusOne
    } else if *counter == json!({"amount":1,"counter_name":"finality","version":2})
        && ability.has_capability("counter.rule.finality")
    {
        CounterKind::Finality
    } else {
        return None;
    };
    let mut handlers = ability.handlers.iter().filter(|handler|
        handler.get("handler_id").and_then(Value::as_str) == Some(SELF_ZONE_MOVE));
    let handler = handlers.next()?;
    if handlers.next().is_some() {
        return None;
    }
    let stock = handler.pointer("/move/ability")?;
    if *handler != json!({
        "event":"activate","handler_id":SELF_ZONE_MOVE,"requires_complete_card_program":true,
        "schema_version":1,"move":{
            "ability":stock,"origin":"graveyard","destination":"battlefield",
            "requires_complete_card_program":true,"schema_version":3,"source_form":"card",
            "tapped":tapped,"entry_counter":counter
        }
    }) {
        return None;
    }
    Some((tapped, LinkedEntryCounter { kind, count }))
}

pub(crate) fn graveyard_return_has_fixed_followup(ability: &AbilityIR, first: &Value) -> bool {
    let [departure, followup] = ability.effects.as_slice() else { return false };
    let kind = if *followup == json!({
        "op":"schedule_turn_skip","player":"$controller","spec":{
            "boundary":"turn","count":1,"scope":"next"
        }
    }) && ability.has_capability("turn.boundary.scheduled_skip") {
        "skip_next_turn"
    } else if *followup == json!({"op":"lose_life","player":"$controller","amount":1})
        && ability.has_capability("life.change.effect")
    {
        "lose_one_life"
    } else {
        return false;
    };
    if ability.event != "activate" || ability.active_zone != "graveyard"
        || !matches!(ability.template_id(), Some("activated-self-zone-move-v1" | "activated-self-zone-move-followup-v2"))
        || !ability.has_capability("zone.self_move.activated")
        || !ability.has_capability("zone.self_move.fixed_player_followup")
        || first != departure
        || *departure != json!({
            "op":"self_zone_move","origin":"graveyard","destination":"battlefield",
            "source_form":"card","tapped":true,"self_entry_followup":{"kind":kind,"version":1}
        })
    {
        return false;
    }
    let mut handlers = ability.handlers.iter().filter(|handler|
        handler.get("handler_id").and_then(Value::as_str) == Some(SELF_ZONE_MOVE));
    let Some(handler) = handlers.next() else { return false };
    let Some(stock) = handler.pointer("/move/ability") else { return false };
    handlers.next().is_none() && *handler == json!({
        "event":"activate","handler_id":SELF_ZONE_MOVE,"requires_complete_card_program":true,
        "schema_version":1,"move":{
            "ability":stock,"origin":"graveyard","destination":"battlefield",
            "requires_complete_card_program":true,"schema_version":2,"source_form":"card",
            "tapped":true,"followup":kind
        }
    })
}

pub(super) fn own_graveyard_return(
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    mana: ManaCost,
    schema_version: u16,
    has_supplemental: bool,
    exile_source: bool,
    life_payment: u32,
    has_price_options: bool,
) -> LoweringResult<ActivationAccess> {
    if let Ok(access) = own_graveyard_hand_return_carrier(
        ability,
        descriptor,
        raw,
        mana,
        schema_version,
        has_supplemental,
        exile_source,
        life_payment,
    ) {
        return Ok(access);
    }
    let mut stock_shadow = raw.clone();
    stock_shadow.insert("builtin_semantic_key".into(), Value::Null);
    let expected_tapped = json!({
        "event": "activate",
        "handler_id": SELF_ZONE_MOVE,
        "requires_complete_card_program": true,
        "schema_version": 1,
        "move": {
            "ability": stock_shadow.clone(),
            "origin": "graveyard",
            "destination": "battlefield",
            "requires_complete_card_program": true,
            "schema_version": 1,
            "source_form": "card",
            "tapped": true,
        },
    });
    let effect = ability.effects.first();
    let fixed_counter_bound = schema_version >= 6 && effect.is_some_and(|effect| {
        fixed_graveyard_entry_counter(ability, effect).is_some()
            && descriptor.pointer("/move/ability") == Some(&Value::Object(stock_shadow.clone()))
    });
    let expected_untapped = json!({
        "event": "activate",
        "handler_id": SELF_ZONE_MOVE,
        "requires_complete_card_program": true,
        "schema_version": 1,
        "move": {
            "ability": stock_shadow,
            "origin": "graveyard",
            "destination": "battlefield",
            "requires_complete_card_program": true,
            "schema_version": 1,
            "source_form": "card",
            "tapped": false,
        },
    });
    let fixed_followup_bound = schema_version >= 6 && effect.is_some_and(|effect| {
        graveyard_return_has_fixed_followup(ability, effect)
            && descriptor.pointer("/move/ability") == expected_tapped.pointer("/move/ability")
    });
    let descriptor_ok = fixed_counter_bound || fixed_followup_bound
        || descriptor == &expected_tapped || descriptor == &expected_untapped;
    let sorcery_ok = raw.get("sorcery_speed") == Some(&json!(false))
        || (schema_version >= 6 && raw.get("sorcery_speed") == Some(&json!(true)));
    let payment_ok = mana_is_nonzero(mana)
        || (schema_version >= 6
            && (has_supplemental || exile_source || life_payment > 0 || has_price_options));
    if !descriptor_ok
        || ability.event != "activate"
        || ability.active_zone != "graveyard"
        || !(ability.template_id() == Some("activated-self-zone-move-v1")
            || fixed_counter_bound || fixed_followup_bound)
        || raw.get("zones") != Some(&json!(["graveyard"]))
        || raw.get("mana_ability") != Some(&json!(false))
        || !sorcery_ok
        || raw.get("tap_source") != Some(&json!(false))
        || raw.get("sacrifice_source") != Some(&json!(false))
        || raw.get("discard_source") != Some(&json!(false))
        || !payment_ok
        || ability.target_schema.is_some()
        || raw.get("target_schema") != Some(&Value::Null)
        || (ability.effects.len() != 1 && !fixed_followup_bound)
        || ability.effects[0].get("op").and_then(Value::as_str) != Some("self_zone_move")
    {
        return Err(LoweringError::native(
            "other-zone activation requires the exact owned graveyard return carrier",
        ));
    }
    Ok(ActivationAccess::OwnGraveyard)
}

/// Lowering helper for `graveyard -> hand` self-zone-move activations
/// (e.g. *Merchant of Many Hats* `23820b45`, *Eternal Dragon* `04d8615c`,
/// *The Sound of Drums* `0afcc646`). Matches both the legacy omitted-flag
/// envelope and the `oracle-ir-v1301` `requires_complete_card_program: false`
/// envelope, emitting `GraveyardOwner` when `life_payment > 0` and
/// `OwnGraveyard` otherwise.
#[allow(clippy::too_many_arguments)]
pub(super) fn own_graveyard_hand_return_carrier(
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    mana: ManaCost,
    schema_version: u16,
    has_supplemental: bool,
    exile_source: bool,
    life_payment: u32,
) -> LoweringResult<ActivationAccess> {
    let mut stock_shadow = raw.clone();
    stock_shadow.insert("builtin_semantic_key".into(), Value::Null);
    let expected_plain = json!({
        "event": "activate",
        "handler_id": SELF_ZONE_MOVE,
        "schema_version": 1,
        "move": {
            "ability": stock_shadow.clone(),
            "origin": "graveyard",
            "destination": "hand",
            "schema_version": 1,
            "source_form": "card",
            "tapped": false,
        },
    });
    let expected_rccp_false = json!({
        "event": "activate",
        "handler_id": SELF_ZONE_MOVE,
        "requires_complete_card_program": false,
        "schema_version": 1,
        "move": {
            "ability": stock_shadow,
            "origin": "graveyard",
            "destination": "hand",
            "requires_complete_card_program": false,
            "schema_version": 1,
            "source_form": "card",
            "tapped": false,
        },
    });
    let descriptor_ok = descriptor == &expected_plain || descriptor == &expected_rccp_false;
    let sorcery_ok = raw.get("sorcery_speed") == Some(&json!(false))
        || (schema_version >= 6 && raw.get("sorcery_speed") == Some(&json!(true)));
    let payment_ok = mana_is_nonzero(mana)
        || (schema_version >= 6 && (has_supplemental || exile_source || life_payment > 0));
    if schema_version < 6
        || !descriptor_ok
        || ability.event != "activate"
        || ability.active_zone != "graveyard"
        || ability.template_id() != Some("activated-self-zone-move-v1")
        || raw.get("zones") != Some(&json!(["graveyard"]))
        || raw.get("mana_ability") != Some(&json!(false))
        || !sorcery_ok
        || raw.get("tap_source") != Some(&json!(false))
        || raw.get("sacrifice_source") != Some(&json!(false))
        || raw.get("discard_source") != Some(&json!(false))
        || !payment_ok
        || ability.target_schema.is_some()
        || raw.get("target_schema") != Some(&Value::Null)
        || ability.effects.len() != 1
        || ability.effects[0]
            != json!({
                "op": "self_zone_move",
                "origin": "graveyard",
                "destination": "hand",
                "source_form": "card",
                "tapped": false,
            })
    {
        return Err(LoweringError::native(
            "graveyard->hand activation requires the exact owned graveyard return-to-hand carrier",
        ));
    }
    if life_payment > 0 {
        Ok(ActivationAccess::GraveyardOwner)
    } else {
        Ok(ActivationAccess::OwnGraveyard)
    }
}

/// Pending lowering helper for `command -> battlefield` self-zone-move activations
/// (*Derevi, Empyrial Tactician* `afa49a09`).
/// Ready to return `ActivationAccess::CommandOwner` once that variant is added
/// to `rules-runtime/src/game/artifacts/activation.rs`.
#[allow(dead_code)]
pub(super) fn command_owner_battlefield_return_carrier(
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    mana: ManaCost,
) -> LoweringResult<()> {
    let mut stock_shadow = raw.clone();
    stock_shadow.insert("builtin_semantic_key".into(), Value::Null);
    let expected = json!({
        "event": "activate",
        "handler_id": SELF_ZONE_MOVE,
        "schema_version": 1,
        "move": {
            "ability": stock_shadow,
            "origin": "command",
            "destination": "battlefield",
            "schema_version": 1,
            "source_form": "card",
            "tapped": false,
        },
    });
    if descriptor != &expected
        || ability.event != "activate"
        || ability.active_zone != "command"
        || ability.template_id() != Some("activated-self-zone-move-v1")
        || raw.get("zones") != Some(&json!(["command"]))
        || raw.get("mana_ability") != Some(&json!(false))
        || raw.get("sorcery_speed") != Some(&json!(false))
        || raw.get("tap_source") != Some(&json!(false))
        || raw.get("sacrifice_source") != Some(&json!(false))
        || raw.get("discard_source") != Some(&json!(false))
        || !mana_is_nonzero(mana)
        || ability.target_schema.is_some()
        || raw.get("target_schema") != Some(&Value::Null)
        || ability.effects.len() != 1
        || ability.effects[0]
            != json!({
                "op": "self_zone_move",
                "origin": "command",
                "destination": "battlefield",
                "source_form": "card",
                "tapped": false,
            })
    {
        return Err(LoweringError::native(
            "command->battlefield activation requires the exact command-owner return carrier",
        ));
    }
    Ok(())
}

/// Lowering helper delegating `energy_payment` validation to
/// `w8_energy_payment::parse_activation_energy_cost_spec` for schema-v6
/// `ActivationCost::energy_payment` activations.
pub(super) fn parse_pending_energy_activation_cost(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<crate::lowering::costs::energy::ActivationEnergyCostSpec> {
    let cost_schema = ability.cost_schema.as_ref().ok_or_else(|| {
        LoweringError::native("energy_payment activation requires ability.cost_schema")
    })?;
    crate::lowering::costs::energy::parse_activation_energy_cost_spec(ctx.schema_version, cost_schema)
}

/// Lowering helper delegating `announced_x_symbols` validation to
/// `w8_ext_x_costs::parse_announced_x_activation_cost` for schema-v6
/// `CostSpec { x_units }` activations.
pub(super) fn parse_pending_announced_x_activation_cost(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<crate::lowering::costs::announced_x::AnnouncedXActivationCostSpec> {
    let cost_schema = ability
        .cost_schema
        .as_ref()
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native(
                "announced_x_symbols activation requires an object ability.cost_schema",
            )
        })?;
    crate::lowering::costs::announced_x::parse_announced_x_activation_cost(ctx.schema_version, cost_schema)
}

#[allow(clippy::too_many_arguments)]
pub(super) fn is_aura_self_bounce_return(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    mana: ManaCost,
    flags: ActivationFlags,
    exile_source: bool,
    life_payment: u32,
    loyalty_delta: Option<i32>,
    requirements: &ActivationRequirements,
    supplemental: Option<&CostSpec>,
) -> bool {
    if ctx.schema_version < 6
        || ability.event != "activate"
        || ability.active_zone != "battlefield"
        || !ability.has_capability("zone.self_move.activated")
        || !ctx.face.is_some_and(|face| {
            let (_, _, subtypes) = parse_type_line(&face.type_line);
            subtypes.iter().any(|st| st == "aura")
        })
        || flags.mana_ability
        || flags.sorcery_speed
        || flags.tap_source
        || flags.sacrifice_source
        || exile_source
        || life_payment != 0
        || loyalty_delta.is_some()
        || !mana_is_nonzero(mana)
        || !requirements.is_empty()
        || supplemental.is_some()
        || ability.target_schema.is_some()
        || raw.get("zones") != Some(&json!(["battlefield"]))
        || raw.get("target_schema") != Some(&Value::Null)
        || raw.get("fixed_mana_outputs") != Some(&json!([]))
        || raw.get("color_set_mana_output") != Some(&Value::Null)
        || ability.effects.len() != 1
        || ability.effects[0]
            != json!({
                "op": "self_zone_move",
                "origin": "battlefield",
                "destination": "hand",
                "source_form": "aura",
                "tapped": false,
            })
    {
        return false;
    }
    let mut stock_shadow = raw.clone();
    stock_shadow.insert("builtin_semantic_key".into(), Value::Null);
    let expected = json!({
        "event": "activate",
        "handler_id": SELF_ZONE_MOVE,
        "requires_complete_card_program": false,
        "schema_version": 1,
        "move": {
            "ability": stock_shadow,
            "origin": "battlefield",
            "destination": "hand",
            "requires_complete_card_program": false,
            "schema_version": 1,
            "source_form": "aura",
            "tapped": false,
        },
    });
    descriptor == &expected
}

#[cfg(test)]
mod exact_return_carrier_tests {
    use super::*;

    #[test]
    fn owned_graveyard_activation_keeps_versioned_entry_and_followup_authority() {
        let stock = json!({"builtin_semantic_key":null,"zones":["graveyard"],
            "mana_ability":false,"sorcery_speed":false,"tap_source":false,
            "sacrifice_source":false,"discard_source":false,"target_schema":null});
        let mana = ManaCost { generic: 3, colored: [0, 0, 1, 0, 0, 0] };
        for with_counter in [false, true] {
            let (effect, extra, template, capability, version) = if with_counter {
                let counter = json!({"amount":2,"counter_name":"+1/+1","version":1});
                (json!({"self_entry_counter":counter}), json!({"entry_counter":counter}),
                    "activated-self-zone-entry-counter-v3", "zone.self_move.fixed_entry_counter", 3)
            } else {
                (json!({"self_entry_followup":{"kind":"skip_next_turn","version":1}}),
                    json!({"followup":"skip_next_turn"}), "activated-self-zone-move-followup-v2",
                    "zone.self_move.fixed_player_followup", 2)
            };
            let mut body = json!({"op":"self_zone_move","origin":"graveyard","destination":"battlefield",
                "source_form":"card","tapped":true});
            body.as_object_mut().unwrap().extend(effect.as_object().unwrap().clone());
            let mut authority = json!({"ability":stock,"origin":"graveyard","destination":"battlefield",
                "requires_complete_card_program":true,"schema_version":version,"source_form":"card","tapped":true});
            authority.as_object_mut().unwrap().extend(extra.as_object().unwrap().clone());
            let handler = json!({"event":"activate","handler_id":SELF_ZONE_MOVE,
                "requires_complete_card_program":true,"schema_version":1,"move":authority});
            let mut ability = AbilityIR {
                event:"activate".into(), active_zone:"graveyard".into(),
                provenance:json!({"template_id":template}),
                capability_dependencies:vec!["zone.self_move.activated".into(),capability.into(),
                    "counter.producer.effect_entry".into(),"turn.boundary.scheduled_skip".into()],
                effects:vec![body], handlers:vec![handler.clone()], ..Default::default()
            };
            if !with_counter {
                ability.effects.push(json!({"op":"schedule_turn_skip","player":"$controller","spec":{
                    "boundary":"turn","count":1,"scope":"next"
                }}));
            }
            let check = |ability: &AbilityIR, handler: &Value| own_graveyard_return(
                ability,handler,stock.as_object().unwrap(),mana,6,false,false,0,false,
            );
            assert_eq!(check(&ability,&handler).unwrap(),ActivationAccess::OwnGraveyard);
            let mut wrong = handler.clone();
            wrong["move"]["ability"]["sorcery_speed"] = json!(true);
            assert!(check(&ability,&wrong).is_err());
            ability.provenance["template_id"] = json!("unrelated");
            assert!(check(&ability,&handler).is_err());
        }
    }
}
