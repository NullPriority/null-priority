use super::{AbilityDefinition, AbilityIR, AbilityKind, BTreeSet, Operation, exact_span};
use _np_rules_native::game::artifacts::activation::{
    ActivationAccess, ActivationResult, ActivationTiming,
};
use _np_rules_native::game::artifacts::continuous::RecipientBinding;
use _np_rules_native::game::artifacts::deck_construction::{
    ConstructionGrant, DeckConstructionRuleKind,
};
use _np_rules_native::game::artifacts::instruction::{
    CreatureClauseAction, MultiTargetCounterAmount, SupportSourceContext,
};
use _np_rules_native::game::artifacts::quantity::{
    AmountExpr, BoundAmountRef, QueryDomain, QueryReduction,
};
use _np_rules_native::game::artifacts::{CounterKind, RecipientRef};

pub(super) fn reconcile(
    text: &str,
    line: &str,
    ability: &AbilityDefinition,
    source: &AbilityIR,
    expected: &BTreeSet<String>,
    actual: &mut BTreeSet<String>,
) {
    if expected.contains("support") && closes_support_control_spell(text, line, ability, source) {
        actual.insert("support".into());
    }
    if source.trust_level != "trusted"
        || source.requires_arbiter
        || source.template_id().is_none()
        || !exact_span(source, text, line.chars().count())
    {
        return;
    }
    if expected.contains("rulebreaker") && deck_rule(ability, source, line) {
        actual.insert("rulebreaker".into());
    }
    if expected.contains("reinforce") && reinforce_x(ability, source, line) {
        actual.insert("reinforce".into());
    }
    if expected.contains("transform") && counts_transformed_permanents(ability, source, line) {
        actual.insert("transform".into());
    }
    if expected.contains("support") && support(ability, source, line) {
        actual.insert("support".into());
    }
    if expected.contains("domain") && saga_domain(ability, source, line) {
        actual.insert("domain".into());
    }
}

fn deck_rule(ability: &AbilityDefinition, source: &AbilityIR, line: &str) -> bool {
    let AbilityKind::DeckConstructionRule { rule } = &ability.kind else {
        return false;
    };
    let DeckConstructionRuleKind::Designated { grant } = rule.rule else {
        return false;
    };
    let [handler] = source.handlers.as_slice() else {
        return false;
    };
    if handler["handler_id"] != "deck.construction.designated.v1"
        || !source.has_capability("format.commander.designated_construction")
    {
        return false;
    }
    let Some(clause) = line.strip_prefix("Rulebreaker — ") else {
        return false;
    };
    match grant {
        ConstructionGrant::Angel =>
            clause == "A deck with this commander can have Angel cards of any color identity and any basic land cards.",
        ConstructionGrant::Phyrexian =>
            clause == "A deck with this commander can have Phyrexian cards of any color identity and any basic land cards.",
        ConstructionGrant::SharedSpellColor => clause.starts_with("If ")
            && clause.ends_with(" is your commander, the color identity of instant and sorcery cards in your deck can include one color of your choice not in your commander's color identity, and your deck can have any basic land cards."),
        _ => false,
    }
}

fn reinforce_x(ability: &AbilityDefinition, source: &AbilityIR, line: &str) -> bool {
    line.starts_with("Reinforce X—{X}")
        && line.ends_with(", Discard this card: Put X +1/+1 counters on target creature.)")
        && super::super::activations::is_variable_reinforce(source)
        && matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.access == ActivationAccess::HandOwner
                && activation.timing == ActivationTiming::Priority
                && activation.result == ActivationResult::Stack
                && activation.cost.discard_source && !activation.cost.exile_source
                && !activation.cost.tap_source && !activation.cost.sacrifice_source)
        && ability.costs.as_ref().is_some_and(|cost| cost.x_units == 1)
        && ability.targets.len() == 1
        && ability.target_groups.is_empty()
        && ability.instructions
            == [Operation::AddCountersAmount {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            }]
}

fn counts_transformed_permanents(
    ability: &AbilityDefinition,
    source: &AbilityIR,
    line: &str,
) -> bool {
    line == "This creature gets +1/+0 for each transformed permanent you control."
        && source.has_capability("continuous.characteristics.query_count_modifier")
        && source.has_capability("quantity_expression.controlled_transformed_permanents")
        && matches!(&ability.kind, AbilityKind::QualifiedContinuous { modifier }
        if modifier.condition.is_none()
            && matches!(&modifier.base.recipients, RecipientBinding::SourceObject { .. })
            && modifier.quantity.as_ref().is_some_and(|quantity| {
                quantity.power_per == 1 && quantity.toughness_per == 0
                    && quantity.quantity.domain == QueryDomain::ControllerTransformedPermanents
                    && quantity.quantity.reduction == QueryReduction::Count
            }))
}

fn closes_support_control_spell(
    text: &str, line: &str, ability: &AbilityDefinition, source: &AbilityIR,
) -> bool {
    use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroupId};
    use _np_rules_native::game::artifacts::{CardType, ObjectPredicate, TargetRequirement};
    use _np_rules_native::game::state::Zone;
    const SUPPORT: &str = "Support 2. (Put a +1/+1 counter on each of up to two target creatures.)";
    const CONTROL: &str = "Gain control of target creature until end of turn. Untap that creature. It gains haste until end of turn.";
    if line != SUPPORT
        || text.lines().nth(source.source_line().unwrap_or(0) as usize) != Some(CONTROL)
        || !exact_span(source, text, SUPPORT.chars().count() + 1 + CONTROL.chars().count())
        || source.trust_level != "trusted" || source.requires_arbiter || source.event != "resolve"
        || !source.has_capability("counter.producer.support")
        || !matches!(ability.kind, AbilityKind::Spell) || ability.has_mode_shape()
        || !ability.targets.is_empty()
    { return false; }
    let [support_group, control_group] = ability.target_groups.as_slice() else { return false; };
    let creature = |requirement: &TargetRequirement| {
        *requirement == TargetRequirement::Creature
            || matches!(requirement, TargetRequirement::Object { predicate }
                if *predicate == (ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature], ..Default::default()
                }) || *predicate == (ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
                }))
    };
    support_group.id == TargetGroupId(0)
        && control_group.id == TargetGroupId(1)
        && support_group.count == TargetCount::up_to(2)
        && control_group.count == TargetCount::Fixed(1)
        && creature(&support_group.requirement) && creature(&control_group.requirement)
        && source.target_schema.as_ref().and_then(|schema| schema["groups"].as_array())
            .is_some_and(|groups| matches!(groups.as_slice(), [support, control]
                if support["id"] == "clause_0" && support["min"] == 0 && support["max"] == 2
                    && support["support_source_context"] == "spell"
                    && control["id"] == "clause_1" && control["min"] == 1 && control["max"] == 1))
        && matches!(ability.instructions.as_slice(), [
            Operation::ApplyCreatureClause { group: 0,
                action: CreatureClauseAction::PlacePlusOneCounters { amount: 1 } },
            Operation::ApplyCreatureClause { group: 1, action: CreatureClauseAction::GainControlUntilEndOfTurn },
            Operation::ApplyCreatureClause { group: 1, action: CreatureClauseAction::Untap },
            Operation::ApplyCreatureClause { group: 1, action: CreatureClauseAction::HasteUntilEndOfTurn },
        ])
}

fn support(ability: &AbilityDefinition, source: &AbilityIR, line: &str) -> bool {
    if !source.has_capability("counter.producer.support") {
        return false;
    }
    if matches!(ability.kind, AbilityKind::Spell)
        && line.starts_with("Support 2. (")
        && matches!(
            ability.instructions.first(),
            Some(Operation::ApplyCreatureClause {
                group: 0,
                action: CreatureClauseAction::PlacePlusOneCounters { amount: 1 },
            })
        )
    {
        let Some(schema) = &source.target_schema else {
            return false;
        };
        return schema["groups"].as_array().is_some_and(|groups| matches!(groups.as_slice(),
            [group, _] if group["id"] == "clause_0"
                && group["max"] == 2 && group["min"] == 0 && group["support_source_context"] == "spell"));
    }

    if !matches!(ability.kind, AbilityKind::Triggered { .. })
        || !line.contains(" If you do, support 2. (")
    {
        return false;
    }
    let Some(schema) = &source.target_schema else {
        return false;
    };
    let [
        Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            then_body,
            else_body,
            ..
        },
    ] = ability.instructions.as_slice()
    else {
        return false;
    };
    super::super::instructions::counters_tokens::sets::nested_counter_target_group(
        schema,
        &source.effects,
    ) && else_body.is_empty()
        && matches!(
            then_body.as_slice(),
            [Operation::AddCountersToTargets {
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::Fixed(1),
                support_source_context: Some(SupportSourceContext::Permanent),
                ..
            }]
        )
}

fn saga_domain(ability: &AbilityDefinition, source: &AbilityIR, line: &str) -> bool {
    use _np_rules_native::game::artifacts::quantity::ZoneScope;
    use _np_rules_native::game::artifacts::{Keyword, TriggerEvent};
    if line
        != "III — Domain — Target creature you control gets +X/+X and gains trample until end of turn, where X is the number of basic land types among lands you control."
        || !source.has_capability("counter.producer.saga_lore")
        || !source.has_capability("quantity_expression.public_query_effect_amount")
        || !matches!(
            ability.kind,
            AbilityKind::Triggered {
                event: TriggerEvent::SagaChapter { chapter: 3 }
            }
        )
    {
        return false;
    }
    matches!(ability.instructions.as_slice(), [
        Operation::ModifyTargetDynamic {
            target: 0, power, toughness, keywords, up_to: None, condition: None,
        },
        Operation::ModifyTarget { target: 0, modifier, condition: None },
    ] if power == toughness && keywords.is_empty() && modifier.keywords == [Keyword::Trample]
        && matches!(power, AmountExpr::PublicQuery { quantity, .. }
            if quantity.domain == (QueryDomain::BasicLandTypes { scope: ZoneScope::Controller })
                && quantity.reduction == QueryReduction::Count))
}

pub(super) fn tap_escalate(text: &str, ability: &AbilityDefinition, source: &AbilityIR) -> bool {
    use _np_rules_native::game::artifacts::cost::EscalateKind;
    if !matches!(ability.kind, AbilityKind::Spell) || source.event != "resolve" || source.active_zone != "stack"
        || source.trust_level != "trusted" || source.requires_arbiter
        || !text.lines().any(|line| line == "Escalate—Tap an untapped creature you control. (Pay this cost for each mode chosen beyond the first.)")
    {
        return false;
    }
    let Some(raw_ids) = source
        .cost_schema
        .as_ref()
        .and_then(|schema| schema["escalate_tap"]["mode_ids"].as_array())
    else {
        return false;
    };
    let Some(escalate) = ability
        .costs
        .as_ref()
        .and_then(|cost| cost.escalate.as_ref())
    else {
        return false;
    };
    escalate.kind == EscalateKind::TapCreature
        && usize::from(escalate.mode_count) == ability.modes.len()
        && raw_ids.len() == ability.modes.len()
        && ability.modes.iter().enumerate().all(|(index, mode)| {
            usize::from(mode.id.0) == index
                && raw_ids[index].as_str() == Some(format!("mode_{}", index + 1).as_str())
                && !mode.instructions.is_empty()
        })
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::DeckConstructionRule;
    use serde_json::json;

    #[test]
    fn variable_reinforce_witness_binds_discard_and_announced_counter_amount() {
        use _np_rules_native::game::artifacts::{ActivationSpec, CostSpec, TargetRequirement};
        let source: AbilityIR = serde_json::from_value(json!({
            "event":"activate", "active_zone":"hand",
            "capability_dependencies":[
                "activation.mana_cost.announced_x","activation.mana_cost.announced_x_source_discard",
                "activation.source_zone_change.fixed","quantity_expression.declared_effect_amount",
                "counter.producer.fixed_effect","target.revalidate_resolution"
            ],
            "target_schema":{"categories":["permanent"],"count":1,"types_any":["creature"],"zones":["battlefield"]},
            "cost_schema":{"announced_x_symbols":1,"discard_source":true},
            "effects":[{
                "op":"place_counters","source":"$source","counter":"+1/+1","card":"$target.0",
                "amount":{"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}
            }]
        })).unwrap();
        let activation: ActivationSpec = serde_json::from_value(json!({
            "access":"hand_owner","timing":"priority",
            "cost":{"mana":{"generic":0,"colored":[2,0,0,0,0,0]},
                    "tap_source":false,"sacrifice_source":false,"discard_source":true},
            "result":{"kind":"stack"},
        }))
        .unwrap();
        let mut ability = super::super::super::make_ability(
            "reinforce".into(),
            AbilityKind::Activated { activation },
            vec![TargetRequirement::Creature],
            vec![Operation::AddCountersAmount {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            }],
            Some(CostSpec {
                x_units: 1,
                ..Default::default()
            }),
            vec![],
            None,
        );
        let line = "Reinforce X—{X}{W}{W} ({X}{W}{W}, Discard this card: Put X +1/+1 counters on target creature.)";
        assert!(reinforce_x(&ability, &source, line));
        ability.instructions[0] = Operation::AddCountersAmount {
            target: 0,
            kind: CounterKind::PlusOnePlusOne,
            amount: AmountExpr::Fixed(2),
        };
        assert!(!reinforce_x(&ability, &source, line));
    }

    #[test]
    fn multiline_support_requires_separate_executed_creature_groups() {
        use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroup};
        let support_line = "Support 2. (Put a +1/+1 counter on each of up to two target creatures.)";
        let text = format!("{support_line}
Gain control of target creature until end of turn. Untap that creature. It gains haste until end of turn.");
        let source: AbilityIR = serde_json::from_value(json!({
            "event":"resolve","trust_level":"trusted",
            "capability_dependencies":["counter.producer.support"],
            "provenance":{"source_span":{"line":1,"start":0,"end":text.chars().count()}},
            "target_schema":{"groups":[
                {"id":"clause_0","min":0,"max":2,"support_source_context":"spell"},
                {"id":"clause_1","min":1,"max":1}
            ]}
        })).unwrap();
        let mut ability = super::super::super::make_ability(
            "fixture:spell".into(), AbilityKind::Spell, vec![], vec![
                Operation::ApplyCreatureClause { group: 0, action: CreatureClauseAction::PlacePlusOneCounters { amount: 1 } },
                Operation::ApplyCreatureClause { group: 1, action: CreatureClauseAction::GainControlUntilEndOfTurn },
                Operation::ApplyCreatureClause { group: 1, action: CreatureClauseAction::Untap },
                Operation::ApplyCreatureClause { group: 1, action: CreatureClauseAction::HasteUntilEndOfTurn },
            ], None, vec![], None,
        );
        let group = |id, count: TargetCount| -> TargetGroup {
            serde_json::from_value(json!({"id":id,"requirement":"creature","count":count})).unwrap()
        };
        ability.target_groups = vec![group(0,TargetCount::up_to(2)), group(1,TargetCount::Fixed(1))];
        assert!(closes_support_control_spell(&text,support_line,&ability,&source));
        ability.instructions[2] = Operation::ApplyCreatureClause { group: 0, action: CreatureClauseAction::Untap };
        assert!(!closes_support_control_spell(&text,support_line,&ability,&source));
    }

    #[test]
    fn support_witness_requires_the_original_counter_group() {
        let source: AbilityIR = serde_json::from_value(json!({
            "capability_dependencies":["counter.producer.support"],
            "target_schema":{"groups":[
                {"id":"clause_0","min":0,"max":2,"support_source_context":"spell"},
                {"id":"clause_1","min":1,"max":1}
            ]}
        }))
        .unwrap();
        let make = |group| {
            super::super::super::make_ability(
                "support".into(),
                AbilityKind::Spell,
                vec![],
                vec![Operation::ApplyCreatureClause {
                    group,
                    action: CreatureClauseAction::PlacePlusOneCounters { amount: 1 },
                }],
                None,
                vec![],
                None,
            )
        };
        let line = "Support 2. (Put a +1/+1 counter on each of up to two target creatures.)";
        assert!(support(&make(0), &source, line));
        assert!(!support(&make(1), &source, line));
    }

    #[test]
    fn transformed_query_witness_rejects_an_unfiltered_permanent_count() {
        use _np_rules_native::game::artifacts::continuous::QualifiedContinuousModifier;
        let source: AbilityIR = serde_json::from_value(json!({"capability_dependencies":[
            "continuous.characteristics.query_count_modifier","quantity_expression.controlled_transformed_permanents"
        ]})).unwrap();
        let make = |domain| {
            let modifier: QualifiedContinuousModifier = serde_json::from_value(json!({
                "base":{"recipients":{"kind":"source_object","predicate":{"zones":["battlefield"]}},
                       "modifier":{"power":0,"toughness":0}},
                "quantity":{"quantity":{"domain":domain,"predicate":{},"reduction":QueryReduction::Count},
                    "power_per":1,"toughness_per":0}
            })).unwrap();
            super::super::super::make_ability(
                "transformed".into(),
                AbilityKind::QualifiedContinuous { modifier },
                vec![],
                vec![],
                None,
                vec![],
                None,
            )
        };
        let line = "This creature gets +1/+0 for each transformed permanent you control.";
        assert!(counts_transformed_permanents(
            &make(QueryDomain::ControllerTransformedPermanents),
            &source,
            line
        ));
        assert!(!counts_transformed_permanents(
            &make(QueryDomain::Battlefield),
            &source,
            line
        ));
    }

    #[test]
    fn saga_domain_witness_binds_both_stat_axes_and_the_chapter() {
        use _np_rules_native::game::artifacts::quantity::{ObjectRead, QueryQuantity, ZoneScope};
        use _np_rules_native::game::artifacts::{Keyword, ObjectPredicate, TriggerEvent};
        use _np_rules_native::game::layers::Modifier;
        let source: AbilityIR = serde_json::from_value(json!({"capability_dependencies":[
            "counter.producer.saga_lore","quantity_expression.public_query_effect_amount"
        ]}))
        .unwrap();
        let amount = AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::BasicLandTypes {
                    scope: ZoneScope::Controller,
                },
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        };
        let make = |chapter, toughness| {
            super::super::super::make_ability(
                "domain".into(),
                AbilityKind::Triggered {
                    event: TriggerEvent::SagaChapter { chapter },
                },
                vec![],
                vec![
                    Operation::ModifyTargetDynamic {
                        target: 0,
                        power: amount.clone(),
                        toughness,
                        keywords: vec![],
                        up_to: None,
                        condition: None,
                    },
                    Operation::ModifyTarget {
                        target: 0,
                        modifier: Modifier {
                            keywords: vec![Keyword::Trample],
                            ..Default::default()
                        },
                        condition: None,
                    },
                ],
                None,
                vec![],
                None,
            )
        };
        let line = "III — Domain — Target creature you control gets +X/+X and gains trample until end of turn, where X is the number of basic land types among lands you control.";
        assert!(saga_domain(&make(3, amount.clone()), &source, line));
        assert!(!saga_domain(&make(2, amount.clone()), &source, line));
        assert!(!saga_domain(&make(3, AmountExpr::Fixed(2)), &source, line));
    }

    #[test]
    fn tap_escalate_proves_the_inline_price_and_all_executable_modes() {
        use _np_rules_native::game::artifacts::{
            CostSpec, ModeDefinition, ModeId,
            cost::{EscalateCostSpec, EscalateKind},
        };

        let text = "Escalate—Tap an untapped creature you control. (Pay this cost for each mode chosen beyond the first.)";
        let source = AbilityIR {
            event: "resolve".into(),
            active_zone: "stack".into(),
            trust_level: "trusted".into(),
            cost_schema: Some(
                json!({"escalate_tap":{"mode_ids":["mode_1","mode_2"],"schema_version":1}}),
            ),
            ..Default::default()
        };
        let modes = [1u16, 2]
            .into_iter()
            .enumerate()
            .map(|(index, amount)| ModeDefinition {
                id: ModeId(index as u16),
                targets: vec![],
                target_groups: vec![],
                instructions: vec![Operation::Draw { amount: u32::from(amount) }],
                distinct_this_turn: false,
            })
            .collect();
        let mut spell = super::super::super::make_ability(
            "escalate".into(),
            AbilityKind::Spell,
            vec![],
            vec![],
            Some(CostSpec {
                escalate: Some(EscalateCostSpec {
                    kind: EscalateKind::TapCreature,
                    mode_count: 2,
                }),
                ..Default::default()
            }),
            modes,
            None,
        );
        assert!(tap_escalate(text, &spell, &source));
        spell.modes.swap(0, 1);
        assert!(!tap_escalate(text, &spell, &source));
        spell.modes.swap(0, 1);
        spell
            .costs
            .as_mut()
            .unwrap()
            .escalate
            .as_mut()
            .unwrap()
            .kind = EscalateKind::Discard;
        assert!(!tap_escalate(text, &spell, &source));
    }

    #[test]
    fn rulebreaker_requires_the_matching_native_construction_permission() {
        let clause = "Rulebreaker — A deck with this commander can have Angel cards of any color identity and any basic land cards.";
        let source = AbilityIR {
            handlers: vec![json!({"handler_id":"deck.construction.designated.v1"})],
            capability_dependencies: vec!["format.commander.designated_construction".into()],
            ..Default::default()
        };
        let make = |grant| {
            super::super::super::make_ability(
                "restriction".into(),
                AbilityKind::DeckConstructionRule {
                    rule: DeckConstructionRule::designated(grant),
                },
                vec![],
                vec![],
                None,
                vec![],
                None,
            )
        };
        assert!(deck_rule(&make(ConstructionGrant::Angel), &source, clause));
        assert!(!deck_rule(
            &make(ConstructionGrant::Phyrexian),
            &source,
            clause
        ));
        assert!(!deck_rule(
            &make(ConstructionGrant::Angel),
            &source,
            "Rulebreaker — A deck with this commander can have any off-color cards."
        ));
    }
}
