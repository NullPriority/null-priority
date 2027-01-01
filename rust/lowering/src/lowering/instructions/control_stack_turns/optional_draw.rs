//! Optional draw tied to the defender carried by a source's attack trigger.
use crate::lowering::context::{LoweringContext, LoweringResult, err};
use _np_rules_native::game::artifacts::instruction::{
    Operation, RecipientRef, RemoveFromCombatSubject,
};
use _np_rules_native::game::artifacts::recipient::OptionalControlled;
use _np_rules_native::game::artifacts::{AbilityKind, TargetRequirement, TriggerEvent};
use _np_rules_native::game::events::{
    AttackSubject, Cardinality, SourceRoster, Subscription, Timing,
};
use serde_json::{Map, Value, json};

pub(super) fn defender_draw_and_remove_source(
    ctx: &LoweringContext<'_>,
    raw: &Map<String, Value>,
    targets: &[TargetRequirement],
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
            crate::lowering::triggers::lower_trigger(ctx, ability)?,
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
fn attack_draw_choice_keeps_the_defender_as_chooser_and_the_controller_as_drawer() {
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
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
        defender_draw_and_remove_source(&ctx, ability.effects[0].as_object().unwrap(), &[])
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
