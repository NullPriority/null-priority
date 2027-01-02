//! A graveyard Aura observes one qualifying arrival and may enter on that same object.

use serde_json::json;

use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::object_predicate::ManaValueFilter;
use np_card_program::artifacts::recipient::OptionalControlled;
use np_card_program::artifacts::{AbilityDefinition, AbilityKind, CardType, ObjectPredicate, RecipientRef, TriggerEvent};
use np_card_program::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
use np_game_types::object::Zone;

use np_lowering_input::context::{LoweringContext, LoweringResult, err};
use np_lowering_input::input::{AbilityIR, parse_type_line};

const CAPABILITY: &str = "zone.return.triggered_graveyard_aura_entry";

pub fn lower(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> LoweringResult<Option<AbilityDefinition>> {
    if !ability.has_capability(CAPABILITY) {
        return Ok(None);
    }
    let invalid = || err("graveyard Aura return needs an untargeted and exact committed creature arrival");
    let printed_types = ctx.face.map(|face| face.type_line.as_str()).filter(|text| !text.is_empty())
        .unwrap_or(&ctx.record.type_line);
    let (_, types, subtypes) = parse_type_line(printed_types);
    let checked = ability.event_condition.as_ref().ok_or_else(invalid)?;
    let minimum = checked.pointer("/all/1/value").and_then(|raw| raw.as_u64())
        .and_then(|raw| u32::try_from(raw).ok()).filter(|&raw| raw > 0).ok_or_else(invalid)?;
    if ctx.schema_version != 6 || !types.iter().any(|ty| ty == "enchantment")
        || !subtypes.iter().any(|ty| ty == "aura")
        || ability.active_zone != "graveyard" || ability.event != "permanent.enter"
        || ability.template_id() != Some("fixed-graveyard-aura-attached-entry-v1")
        || ability.requires_arbiter || ability.trust_level != "trusted"
        || !ability.handlers.is_empty() || !ability.modes.is_empty()
        || ability.target_schema.is_some() || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some() || ability.destination.is_some()
        || !["attachment.aura.simple_object", "effect.choice.optional_fixed", "trigger.event.normalized_zone_change",
            "trigger.placement.apnap", "zone.change.destination_replacement", "zone.self_move.activated"]
            .iter().all(|cap| ability.has_capability(cap))
        || *checked != json!({"all":[
            {"field":"types","op":"contains_any","value":["creature"]},
            {"field":"mana_value","op":"gte","value":minimum}
        ]})
        || ability.effects != [json!({"op":"offer_optional_effect","player":"$controller","effects":[{
            "op":"self_zone_move","origin":"graveyard","destination":"battlefield","source_form":"card","tapped":false,
            "graveyard_aura_entry":{"logical_object_id":"$context.card_object_identity","ref":"$context.card"}
        }]})]
    {
        return Err(invalid());
    }
    Ok(Some(AbilityDefinition {
        id: ability.key.clone(),
        kind: AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Graveyard, cardinality: Cardinality::EachMember, limit: None, intervening: None,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter, subject: SubjectRelation::Any, token: None,
                    mana_value_at_most: None, equipped: None,
                    predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature], mana_value: Some(ManaValueFilter::AtLeast(minimum)),
                        ..Default::default() },
                },
            }),
        },
        targets: vec![],
        instructions: vec![Operation::OptionalControlled {
            optional: OptionalControlled { actor: RecipientRef::Controller,
                body: vec![Operation::ReturnGraveyardAuraAttached { minimum_mana_value: minimum }] },
        }],
        costs: None,
        modes: vec![],
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord};

    #[test]
    fn graveyard_aura_lowering_refuses_targeting_and_unbound_arrival_refs() {
        let record = CardRecord { type_line: "Enchantment — Aura".into(), ..Default::default() };
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut source: AbilityIR = serde_json::from_value(json!({
            "key":"fixture:aura-trigger","event":"permanent.enter","active_zone":"graveyard","trust_level":"trusted",
            "provenance":{"template_id":"fixed-graveyard-aura-attached-entry-v1"},
            "capability_dependencies":[CAPABILITY,"attachment.aura.simple_object","effect.choice.optional_fixed",
                "trigger.event.normalized_zone_change","trigger.placement.apnap",
                "zone.change.destination_replacement","zone.self_move.activated"],
            "event_condition":{"all":[{"field":"types","op":"contains_any","value":["creature"]},
                {"field":"mana_value","op":"gte","value":6}]},
            "effects":[{"op":"offer_optional_effect","player":"$controller","effects":[{
                "op":"self_zone_move","origin":"graveyard","destination":"battlefield","source_form":"card","tapped":false,
                "graveyard_aura_entry":{"logical_object_id":"$context.card_object_identity","ref":"$context.card"}
            }]}]
        })).unwrap();
        assert!(lower(&ctx,&source).unwrap().is_some());
        let mut targeted = source.clone();
        targeted.target_schema=Some(json!({"count":1,"types_any":["creature"]}));
        assert!(lower(&ctx,&targeted).is_err());
        source.effects[0]["effects"][0]["graveyard_aura_entry"]["ref"] = json!("$source");
        assert!(lower(&ctx,&source).is_err());
    }
}
