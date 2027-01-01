//! The Enlist cost and its reflexive effect share the same pinned source span.

use _np_rules_native::game::artifacts::{
    AbilityKind, LibraryInstruction, Operation, TargetRequirement, TriggerEvent,
    quantity::{AmountExpr, BoundAmountRef, ObjectRead, PaidObjectCharacteristic},
};
use _np_rules_native::game::events::{Cardinality, SourceRoster, Subscription, Timing};
use serde_json::{Value, json};

use super::context::{LoweringContext, LoweringResult, err};
use super::input::AbilityIR;

const HANDLER: &str = "ability.static.enlist.v1";
const REFLEXIVE: &str = "combat.enlist.reflexive";
const OBSERVER: &str = "combat.enlist";

pub(super) fn has_compiled_pair(
    abilities: &[_np_rules_native::game::artifacts::AbilityDefinition],
) -> bool {
    abilities.iter().any(|ability| {
        let AbilityKind::EnlistAsAttacks { linked_program } = &ability.kind else {
            return false;
        };
        abilities.iter().any(|trigger| {
            trigger.id == *linked_program
                && matches!(&trigger.kind,
                    AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::SelfEnlisted { reflexive: true },
                        cardinality: Cardinality::EachMember, limit: None, intervening: None,
                    }) })
                && !trigger.has_mode_shape()
                && trigger.targets.is_empty() && trigger.target_groups.is_empty()
                && trigger.costs.is_none()
                && matches!(trigger.instructions.as_slice(), [Operation::ModifySourceDynamic {
                    power: AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                        characteristic: PaidObjectCharacteristic::Power, read: ObjectRead::CurrentOrDeparture,
                    }),
                    toughness: AmountExpr::Fixed(0), keywords,
                }] if keywords.is_empty())
        })
    })
}

pub(super) fn is_static_handler(value: &Value) -> bool {
    value.get("handler_id").and_then(Value::as_str) == Some(HANDLER)
}

pub(super) fn is_event(event: &str) -> bool {
    matches!(event, REFLEXIVE | OBSERVER)
}

fn closed_frame(ability: &AbilityIR) -> bool {
    ability.active_zone == "battlefield"
        && ability.target_schema.is_none()
        && ability.cost_schema.is_none()
        && ability.destination.is_none()
        && ability.trigger_limit.is_none()
        && ability.modes.is_empty()
        && ability.has_capability("combat.attack.enlist")
}

fn is_static(ability: &AbilityIR) -> bool {
    closed_frame(ability)
        && ability.event == "characteristics.evaluate"
        && ability.event_condition.is_none()
        && ability.effects.is_empty()
        && ability.template_id() == Some("printed-enlist-attack-cost-v1")
        && ability.handlers
            == [json!({
                "handler_id": HANDLER, "event": "characteristics.evaluate", "schema_version": 1,
                "fragment": {"kind": "enlist", "value": {"schema_version": 1}}
            })]
}

fn growth() -> Value {
    json!({
        "op": "modify_stats_until_end_of_turn", "card": "$source.zone_object", "toughness": 0,
        "power": {"binding_id": null, "characteristic": "power", "coefficient": 1,
            "history_fact": null, "kind": "scalar_effect_amount",
            "origin": "event_object_characteristic", "schema_version": 1}
    })
}

fn is_reflexive(ability: &AbilityIR) -> bool {
    closed_frame(ability)
        && ability.event == REFLEXIVE
        && ability.event_condition.is_none()
        && ability.handlers.is_empty()
        && ability.template_id() == Some("printed-enlist-reflexive-growth-v1")
        && ability.has_capability("quantity_expression.scalar_effect_amount")
        && ability.effects == [growth()]
}

fn same_face(left: &AbilityIR, right: &AbilityIR) -> bool {
    left.resolved_face_id()
        .is_some_and(|face| Some(face) == right.resolved_face_id())
}

fn same_clause(left: &AbilityIR, right: &AbilityIR) -> bool {
    same_face(left, right)
        && left.source_line().is_some()
        && left.provenance.get("source_span") == right.provenance.get("source_span")
}

pub(super) fn lower_static(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 || !is_static(ability) {
        return Err(err("Enlist needs an exact battlefield static fragment"));
    }
    let mut companions = ctx
        .program
        .abilities
        .iter()
        .filter(|candidate| same_clause(ability, candidate) && is_reflexive(candidate));
    let Some(companion) = companions.next() else {
        return Err(err("Enlist cost lacks its matching reflexive clause"));
    };
    if companions.next().is_some()
        || companion.key.trim() != companion.key
        || companion.key.is_empty()
    {
        return Err(err("Enlist cost lacks a unique reflexive ability identity"));
    }
    Ok(AbilityKind::EnlistAsAttacks {
        linked_program: companion.key.clone(),
    })
}

pub(super) fn lower_trigger(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 || !closed_frame(ability) || !ability.handlers.is_empty() {
        return Err(err("invalid Enlist trigger frame"));
    }
    let timing = if is_reflexive(ability)
        && ctx
            .program
            .abilities
            .iter()
            .filter(|candidate| same_clause(ability, candidate) && is_static(candidate))
            .count()
            == 1
    {
        Timing::SelfEnlisted { reflexive: true }
    } else if ability.event == OBSERVER
        && ability.template_id() == Some("enlist-source-scry-v1")
        && ability.event_condition.as_ref()
            == Some(&json!({"field":"card","op":"eq","value":"$source.ref"}))
        && scry_count(ability).is_some()
        && ctx
            .program
            .abilities
            .iter()
            .any(|candidate| same_face(ability, candidate) && is_static(candidate))
        && [
            "trigger.event.normalized_public_action",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
            "library.scry.fixed_controller",
        ]
        .into_iter()
        .all(|cap| ability.has_capability(cap))
    {
        Timing::SelfEnlisted { reflexive: false }
    } else {
        return Err(err(
            "Enlist trigger must bind its own exact printed cost or scry observer",
        ));
    };
    Ok(AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing,
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        }),
    })
}

fn scry_count(ability: &AbilityIR) -> Option<u16> {
    let [effect] = ability.effects.as_slice() else {
        return None;
    };
    let count = effect.get("count")?.as_u64()?;
    ((1..=3).contains(&count)
        && *effect == json!({"op":"scry","player":"$controller","count":count}))
    .then_some(count as u16)
}

pub(super) fn lower_effect(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("missing Enlist ability"))?;
    if !targets.is_empty()
        || ctx.current_mode.is_some()
        || ctx.has_instruction_children()
        || ability.effects.as_slice() != std::slice::from_ref(effect)
    {
        return Err(err(
            "Enlist requires its own untargeted resolving instruction",
        ));
    }
    let AbilityKind::Triggered {
        event: TriggerEvent::Subscription(subscription),
    } = lower_trigger(ctx, ability)?
    else {
        return Err(err("Enlist requires a direct source subscription"));
    };
    match subscription.timing {
        Timing::SelfEnlisted { reflexive: true } => Ok(Operation::ModifySourceDynamic {
            power: AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                characteristic: PaidObjectCharacteristic::Power,
                read: ObjectRead::CurrentOrDeparture,
            }),
            toughness: AmountExpr::Fixed(0),
            keywords: Vec::new(),
        }),
        Timing::SelfEnlisted { reflexive: false } => Ok(Operation::Library {
            instruction: LibraryInstruction::Scry {
                count: scry_count(ability).ok_or_else(|| err("invalid Enlist scry count"))?,
            },
        }),
        _ => Err(err("unrelated Enlist timing")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};

    #[test]
    fn exact_enlist_source_span_pairs_cost_and_reflexive_program() {
        let span = json!({"start": 0, "end": 175, "line": 1});
        let make = |event: &str, template: &str| AbilityIR {
            key: format!("ability:{event}"),
            event: event.into(),
            active_zone: "battlefield".into(),
            face_id: Some("front".into()),
            capability_dependencies: vec!["combat.attack.enlist".into()],
            provenance: json!({"template_id": template, "source_span": span}),
            ..Default::default()
        };
        let mut cost = make("characteristics.evaluate", "printed-enlist-attack-cost-v1");
        cost.handlers = vec![
            json!({"handler_id": HANDLER, "event": "characteristics.evaluate", "schema_version": 1,
                "fragment": {"kind": "enlist", "value": {"schema_version": 1}}
            }),
        ];
        let mut child = make(REFLEXIVE, "printed-enlist-reflexive-growth-v1");
        child
            .capability_dependencies
            .push("quantity_expression.scalar_effect_amount".into());
        child.effects = vec![growth()];
        let record = CardRecord::default();
        let program = CardProgram {
            abilities: vec![cost.clone(), child.clone()],
            ..Default::default()
        };
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(
            matches!(lower_static(&ctx, &cost).unwrap(), AbilityKind::EnlistAsAttacks {
            linked_program,
        } if linked_program == child.key)
        );
        let mut wrong = child.clone();
        wrong.provenance["source_span"]["line"] = json!(2);
        assert!(lower_trigger(&ctx, &wrong).is_err());
        let broken = CardProgram {
            abilities: vec![cost.clone(), wrong],
            ..Default::default()
        };
        assert!(lower_static(&LoweringContext::new(&record, &broken, 6), &cost).is_err());
        let mut counterfeit = cost.clone();
        counterfeit.handlers[0]["fragment"]["value"]["schema_version"] = json!(2);
        assert!(lower_static(&ctx, &counterfeit).is_err());
        let mut nonreflexive = child;
        nonreflexive.effects[0]["power"]["coefficient"] = json!(2);
        assert!(lower_trigger(&ctx, &nonreflexive).is_err());
    }
}

#[cfg(test)]
mod keyword_tests {
    use super::*;
    use _np_rules_native::game::artifacts::AbilityDefinition;

    fn ability(id: &str, kind: AbilityKind, instructions: Vec<Operation>) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind,
            instructions,
            targets: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    #[test]
    fn enlist_printed_keyword_closure_requires_exact_linked_reflexive_body() {
        let cost = ability(
            "cost",
            AbilityKind::EnlistAsAttacks {
                linked_program: "growth".into(),
            },
            vec![],
        );
        let mut trigger = ability(
            "growth",
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SelfEnlisted { reflexive: true },
                    cardinality: Cardinality::EachMember,
                    intervening: None,
                    limit: None,
                }),
            },
            vec![Operation::ModifySourceDynamic {
                power: AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                    characteristic: PaidObjectCharacteristic::Power,
                    read: ObjectRead::CurrentOrDeparture,
                }),
                toughness: AmountExpr::Fixed(0),
                keywords: vec![],
            }],
        );
        assert!(has_compiled_pair(&[cost.clone(), trigger.clone()]));
        assert!(!has_compiled_pair(&[cost.clone()]));
        trigger.id = "other".into();
        assert!(!has_compiled_pair(&[cost.clone(), trigger.clone()]));
        trigger.id = "growth".into();
        trigger.instructions = vec![Operation::Draw { amount: 1 }];
        assert!(!has_compiled_pair(&[cost, trigger]));
    }
}
