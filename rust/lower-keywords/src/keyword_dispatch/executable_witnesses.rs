use super::{AbilityDefinition, AbilityIR, AbilityKind, BTreeSet, Operation, exact_span};
use np_card_program::artifacts::activation::{
    ActivationAccess, ActivationResult, ActivationTiming,
};
use np_card_program::artifacts::continuous::RecipientBinding;
use np_card_program::artifacts::deck_construction::{
    ConstructionGrant, DeckConstructionRuleKind,
};
use np_card_program::artifacts::instruction::{
    CreatureClauseAction, MultiTargetCounterAmount, SupportSourceContext,
};
use np_card_program::artifacts::quantity::{
    AmountExpr, BoundAmountRef, QueryDomain, QueryReduction,
};
use np_card_program::artifacts::{CounterKind, RecipientRef};

pub(super) fn reconcile(
    text: &str,
    line: &str,
    ability: &AbilityDefinition,
    source: &AbilityIR,
    expected: &BTreeSet<String>,
    actual: &mut BTreeSet<String>,
    hooks: &crate::KeywordDispatchHooks,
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
    if expected.contains("reinforce") && reinforce_x(ability, source, line, hooks) {
        actual.insert("reinforce".into());
    }
    if expected.contains("transform")
        && (counts_transformed_permanents(ability, source, line)
            || resolves_mass_subtype_transform(ability, source))
    {
        actual.insert("transform".into());
    }
    if let Some(keywords) = attached_fixed_growth_keywords(ability, source) {
        actual.extend(keywords.into_iter().filter(|keyword| expected.contains(keyword)));
    }
    if expected.contains("support") && support(ability, source, line, hooks) {
        actual.insert("support".into());
    }
    if expected.contains("domain") && saga_domain(ability, source, line) {
        actual.insert("domain".into());
    }
}

const ENTRY_CLASH_CLAUSE: &str =
    "When this creature enters, clash with an opponent. If you win, put a +1/+1 counter on this creature.";

pub(super) fn entry_clash(
    record: &super::CardRecord,
    program: &super::CardProgram,
    text: &str,
    line: &str,
    ability: &AbilityDefinition,
    source: &AbilityIR,
    hooks: &crate::KeywordDispatchHooks,
) -> bool {
    use np_lowering_input::context::LoweringContext;

    let clause = match line.split_once(" (") {
        Some((clause, reminder)) if reminder.ends_with(')') => clause,
        _ => line,
    };
    if clause != ENTRY_CLASH_CLAUSE
        || source.template_id() != Some("entry-clash-self-counter-v1")
        || source.trust_level != "trusted" || source.requires_arbiter
        || source.destination.is_some()
        || !exact_span(source, text, line.chars().count())
        || !ability.targets.is_empty() || !ability.target_groups.is_empty()
        || ability.has_mode_shape() || ability.costs.is_some()
    {
        return false;
    }
    let Ok(ctx) = LoweringContext::new(record, program, 6).for_ability(source) else { return false };
    (hooks.lower_entry_clash)(&ctx, source).is_some_and(|clash| ability.instructions.as_slice() == [clash])
        && (hooks.lower_trigger)(&ctx, source).is_ok_and(|kind| kind.as_ref() == Some(&ability.kind))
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

fn reinforce_x(ability: &AbilityDefinition, source: &AbilityIR, line: &str, hooks: &crate::KeywordDispatchHooks) -> bool {
    line.starts_with("Reinforce X—{X}")
        && line.ends_with(", Discard this card: Put X +1/+1 counters on target creature.)")
        && (hooks.is_variable_reinforce)(source)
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

fn resolves_mass_subtype_transform(ability: &AbilityDefinition, source: &AbilityIR) -> bool {
    use np_card_program::artifacts::instruction::{
        DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject,
    };
    use np_card_program::artifacts::DamagePreventionScope;
    source.template_id() == Some("fixed-effect-clause-sequence-v1")
        && source.event == "resolve" && source.active_zone == "stack"
        && ["damage.prevention.persistent_amount", "permanent.transform.face_change",
            "permanent.transform.fixed_subtype_set", "resolution.effect_sequence.fixed_clauses"]
            .iter().all(|cap| source.has_capability(cap))
        && matches!(ability.kind, AbilityKind::Spell)
        && ability.targets.is_empty() && ability.target_groups.is_empty() && !ability.has_mode_shape()
        && matches!(ability.instructions.as_slice(),
            [Operation::TransformSubtypeSet { subtype },
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any, mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat, application_group: None,
                scope: Some(scope), aftermath: None,
            }] if subtype == "human" && *scope == (DamagePreventionScope {
                source_characteristics_all: vec!["creature".into()],
                source_characteristics_none: vec!["werewolf".into(), "wolf".into()],
                ..Default::default()
            }))
}

/// A typed attachment grant may account for metadata without placing those
/// keywords on the enchantment itself.
fn attached_fixed_growth_keywords(ability: &AbilityDefinition, source: &AbilityIR) -> Option<Vec<String>> {
    use np_card_program::artifacts::continuous::AttachedFormChange;
    use np_card_program::artifacts::{CardType, ObjectPredicate};
    use np_game_types::object::Zone;
    let AbilityKind::QualifiedContinuous { modifier } = &ability.kind else { return None };
    let [handler] = source.handlers.as_slice() else { return None };
    if source.event != "characteristics.evaluate" || source.active_zone != "battlefield"
        || source.template_id() != Some("continuous-attached-fixed-characteristics-v1")
        || !source.has_capability("continuous.attached.fixed_characteristics")
        || handler["handler_id"] != "continuous.attached.fixed-characteristics.v1"
        || handler["condition"] != serde_json::json!({
            "relation":"source_attached_object","types_all":["creature"]
        })
        || !matches!(&modifier.base.recipients, RecipientBinding::AttachedObject { predicate }
            if *predicate == (ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                ..Default::default()
            }))
        || !matches!(modifier.form_changes.as_slice(), [AttachedFormChange::SetBasePowerToughness {
            base_power, base_toughness,
        }] if handler["modifier"]["base_power"] == *base_power
            && handler["modifier"]["base_toughness"] == *base_toughness)
        || modifier.base.modifier.power != 0 || modifier.base.modifier.toughness != 0
        || modifier.base.modifier.keywords.is_empty() || modifier.condition.is_some()
    {
        return None;
    }
    let printed = handler["modifier"]["add_abilities"].as_array()?;
    let native: Vec<_> = modifier.base.modifier.keywords.iter()
        .map(|keyword| keyword.label().to_ascii_lowercase()).collect();
    let supplied: BTreeSet<_> = printed.iter().map(|value| {
        value.as_str().map(str::to_ascii_lowercase)
    }).collect::<Option<_>>()?;
    let native_set: BTreeSet<_> = native.iter().cloned().collect();
    if printed.len() != native.len() || supplied != native_set {
        return None;
    }
    Some(native)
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
    use np_card_program::artifacts::action_targets::{TargetCount, TargetGroupId};
    use np_card_program::artifacts::{CardType, ObjectPredicate, TargetRequirement};
    use np_game_types::object::Zone;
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

fn support(ability: &AbilityDefinition, source: &AbilityIR, line: &str, hooks: &crate::KeywordDispatchHooks) -> bool {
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
    (hooks.nested_counter_target_group)(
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
    use np_card_program::artifacts::quantity::ZoneScope;
    use np_card_program::artifacts::{Keyword, TriggerEvent};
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
    use np_card_program::artifacts::cost::EscalateKind;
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
    use np_card_program::artifacts::DeckConstructionRule;
    use serde_json::json;

    #[test]
    fn clash_keyword_requires_the_same_face_source_and_exact_executable_trigger() {
        use np_lowering_input::context::LoweringContext;
        use np_lowering_input::input::{CardProgram, CardRecord, FaceIR};
        let mut hooks = crate::noop_hooks();
        hooks.lower_entry_clash = |ctx, src| {
            let effect_ok = src.effects.as_slice() == [
                json!({"entry_clash":1,"if_win":"source_counter","op":"choose_cards_apnap","player":"$controller"}),
                json!({"op":"place_counters","source":"$source","card":"$source.zone_object",
                    "counter":"+1/+1","amount":1}),
            ];
            (ctx.schema_version >= 6
                && src.event == "permanent.enter.self"
                && src.active_zone == "battlefield"
                && src.has_coverage("current_ability_fragment_required")
                && effect_ok)
                .then_some(Operation::Library {
                    instruction: np_card_program::artifacts::LibraryInstruction::Clash {
                        reward: np_card_program::artifacts::ClashReward::SourcePlusOneCounter,
                    },
                })
        };
        hooks.lower_trigger = |_, src| {
            Ok((src.event == "permanent.enter.self").then_some(AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            }))
        };
        let lower_entry_clash = hooks.lower_entry_clash;
        let lower_trigger = hooks.lower_trigger;
        use np_card_program::artifacts::{TargetRequirement, TriggerEvent};

        let line = format!("{ENTRY_CLASH_CLAUSE} (Clash reminder.)");
        let first_line = "This creature can't block.";
        let text = format!("{first_line}\n{line}");
        let hash = "f".repeat(64);
        let record = CardRecord {
            oracle_id: "10000000-0000-4000-8000-000000000001".into(),
            oracle_text: text.clone(),
            ..Default::default()
        };
        let key = format!("{}:trigger:front:n2", record.oracle_id);
        let source: AbilityIR = serde_json::from_value(json!({
            "ability_id":"trigger:front:n2", "key":key, "face_id":"front",
            "event":"permanent.enter.self","active_zone":"battlefield","trust_level":"trusted",
            "coverage":["current_ability_fragment_required","trigger-event-normalized-zone-change"],
            "capability_dependencies":["counter.producer.fixed_effect","trigger.effect.fixed_event",
                "trigger.entry.opponent_clash_self_counter","trigger.event.normalized_zone_change","trigger.placement.apnap"],
            "effects":[
                {"entry_clash":1,"if_win":"source_counter","op":"choose_cards_apnap","player":"$controller"},
                {"amount":1,"card":"$source.zone_object","counter":"+1/+1","op":"place_counters","source":"$source"}
            ],
            "provenance":{"source_oracle_hash":hash,"template_id":"entry-clash-self-counter-v1",
                "source_span":{"line":2,"start":first_line.chars().count()+1,"end":text.chars().count()}}
        })).unwrap();
        let program = CardProgram {
            oracle_id: record.oracle_id.clone(), oracle_source_hash: hash,
            abilities: vec![source],
            faces: vec![FaceIR { face_id: "front".into(), oracle_text: text, ..Default::default() }],
            ..Default::default()
        };
        let source = &program.abilities[0];
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(source).unwrap();
        let ability = crate::make_ability(
            source.key.clone(), lower_trigger(&ctx, source).unwrap().unwrap(), vec![],
            vec![lower_entry_clash(&ctx, source).unwrap()], None, vec![], None,
        );
        let committed = |record: &CardRecord, program: &CardProgram, ability: &AbilityDefinition| {
            let expected = BTreeSet::from(["clash".to_string()]);
            let mut actual = BTreeSet::new();
            super::super::reconcile(record, program, "front", "front",
                std::slice::from_ref(ability), &[], &expected, &mut actual, &hooks);
            actual == expected
        };
        assert!(committed(&record, &program, &ability));

        let mut different = ability.clone();
        different.kind = AbilityKind::Triggered { event: TriggerEvent::SelfAttacked };
        assert!(!committed(&record, &program, &different));
        different = ability.clone();
        different.targets.push(TargetRequirement::OpponentPlayer);
        assert!(!committed(&record, &program, &different));
        different = ability.clone();
        different.instructions.push(Operation::GainLife { amount: 1 });
        assert!(!committed(&record, &program, &different));

        let mut unbound = program.clone();
        unbound.abilities[0].provenance["source_span"]["start"] = json!(0);
        assert!(!committed(&record, &unbound, &ability));
        unbound = program.clone();
        unbound.abilities[0].provenance["source_oracle_hash"] = json!("another capture");
        assert!(!committed(&record, &unbound, &ability));
        unbound = program.clone();
        unbound.abilities[0].effects[1]["amount"] = json!(2);
        assert!(!committed(&record, &unbound, &ability));
        unbound = program.clone();
        unbound.abilities[0].face_id = Some("back".into());
        assert!(!committed(&record, &unbound, &ability));
        let mut changed = record.clone();
        changed.oracle_text = changed.oracle_text.replace("If you win", "If you tie");
        assert!(!committed(&changed, &program, &ability));
    }

    #[test]
    fn variable_reinforce_witness_binds_discard_and_announced_counter_amount() {
        use np_card_program::artifacts::{ActivationSpec, CostSpec, TargetRequirement};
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
        let mut ability = crate::make_ability(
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
        let mut hooks = crate::noop_hooks();
        hooks.is_variable_reinforce = |src| src.event == "activate";
        assert!(reinforce_x(&ability, &source, line, &hooks));
        ability.instructions[0] = Operation::AddCountersAmount {
            target: 0,
            kind: CounterKind::PlusOnePlusOne,
            amount: AmountExpr::Fixed(2),
        };
        assert!(!reinforce_x(&ability, &source, line, &hooks));
    }

    #[test]
    fn multiline_support_requires_separate_executed_creature_groups() {
        use np_card_program::artifacts::action_targets::{TargetCount, TargetGroup};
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
        let mut ability = crate::make_ability(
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
            crate::make_ability(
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
        let mut hooks = crate::noop_hooks();
        hooks.nested_counter_target_group = |_, _| true;
        assert!(support(&make(0), &source, line, &hooks));
        assert!(!support(&make(1), &source, line, &hooks));
    }

    #[test]
    fn mass_transform_witness_requires_the_completed_prevention_clause() {
        use np_card_program::artifacts::instruction::{
            DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject,
        };
        use np_card_program::artifacts::DamagePreventionScope;
        let source: AbilityIR = serde_json::from_value(json!({
            "event":"resolve","active_zone":"stack",
            "capability_dependencies":["damage.prevention.persistent_amount",
                "permanent.transform.face_change","permanent.transform.fixed_subtype_set",
                "resolution.effect_sequence.fixed_clauses"],
            "provenance":{"template_id":"fixed-effect-clause-sequence-v1"}
        })).unwrap();
        let mut ability = crate::make_ability(
            "fixture:spell".into(), AbilityKind::Spell, vec![], vec![
                Operation::TransformSubtypeSet { subtype: "human".into() },
                Operation::CreateDamagePreventionShield {
                    subject: DamagePreventionSubject::Any, mode: DamagePreventionMode::All,
                    damage_kind: DamagePreventionKind::Combat, application_group: None,
                    scope: Some(DamagePreventionScope {
                        source_characteristics_all: vec!["creature".into()],
                        source_characteristics_none: vec!["werewolf".into(), "wolf".into()],
                        ..Default::default()
                    }), aftermath: None,
                },
            ], None, vec![], None,
        );
        assert!(resolves_mass_subtype_transform(&ability, &source));
        ability.instructions.swap(0, 1);
        assert!(!resolves_mass_subtype_transform(&ability, &source));
    }

    #[test]
    fn attached_fixed_growth_witness_credits_only_the_exact_granted_keywords() {
        use np_card_program::artifacts::continuous::QualifiedContinuousModifier;
        let mut source: AbilityIR = serde_json::from_value(json!({
            "event":"characteristics.evaluate","active_zone":"battlefield",
            "capability_dependencies":["continuous.attached.fixed_characteristics"],
            "provenance":{"template_id":"continuous-attached-fixed-characteristics-v1"},
            "handlers":[{"handler_id":"continuous.attached.fixed-characteristics.v1",
                "condition":{"relation":"source_attached_object","types_all":["creature"]},
                "modifier":{"base_power":9,"base_toughness":9,
                    "add_abilities":["Flying","First Strike","Trample","Haste"]}}]
        })).unwrap();
        let modifier: QualifiedContinuousModifier = serde_json::from_value(json!({
            "base":{"recipients":{"kind":"attached_object",
                "predicate":{"zones":["battlefield"],"types_all":["creature"]}},
                "modifier":{"power":0,"toughness":0,"keywords":["flying","first_strike","trample","haste"]}},
            "form_changes":[{"kind":"set_base_power_toughness","base_power":9,"base_toughness":9}]
        })).unwrap();
        let ability = crate::make_ability(
            "fixture:attached".into(), AbilityKind::QualifiedContinuous { modifier },
            vec![], vec![], None, vec![], None,
        );
        assert_eq!(attached_fixed_growth_keywords(&ability, &source).unwrap(),
            ["flying", "first strike", "trample", "haste"]);
        source.handlers[0]["modifier"]["add_abilities"][1] = json!("Double Strike");
        assert!(attached_fixed_growth_keywords(&ability, &source).is_none());
    }

    #[test]
    fn transformed_query_witness_rejects_an_unfiltered_permanent_count() {
        use np_card_program::artifacts::continuous::QualifiedContinuousModifier;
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
            crate::make_ability(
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
        use np_card_program::artifacts::quantity::{ObjectRead, QueryQuantity, ZoneScope};
        use np_card_program::artifacts::{Keyword, ObjectPredicate, TriggerEvent};
        use np_card_program::layer_spec::Modifier;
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
            crate::make_ability(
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
        use np_card_program::artifacts::{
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
        let mut spell = crate::make_ability(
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
            crate::make_ability(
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


/// The reverse of an attachment-returning Aura may be a complete vanilla
/// creature with zero instructions. Its face declaration is the required proof.
pub fn vacant_reverse_attachment_transform(
    record: &super::CardRecord,
    program: &super::CardProgram,
    primary: &str,
    abilities: &[AbilityDefinition],
    reverse: &np_card_program::artifacts::CardFaceDefinition,
) -> bool {
    use np_card_program::artifacts::instruction::{AttachmentReturnGraveyardScope, AttachmentReturnTiming};
    if reverse.face_id == primary || reverse.card_types != [np_card_program::artifacts::CardType::Creature]
        || !reverse.abilities.is_empty() || !reverse.keywords.is_empty()
        || reverse.power.is_none() || reverse.toughness.is_none()
        || reverse.aura_enchant.is_some()
        || !record.faces.iter().any(|face| face.face_id == reverse.face_id && face.oracle_text.trim().is_empty())
    {
        return false;
    }
    let Some(text) = super::heading_face_oracle_text(record, primary, primary) else { return false; };
    let mut matches = abilities.iter().filter(|ability| {
        let Some((source, line)) = super::bound_source(record, program, primary, text, &ability.id) else {
            return false;
        };
        line == "When enchanted creature dies, return this card to the battlefield transformed under your control."
            && source.trust_level == "trusted" && !source.requires_arbiter
            && !program.oracle_source_hash.is_empty()
            && source.provenance["source_oracle_hash"].as_str() == Some(program.oracle_source_hash.as_str())
            && source.key == format!("{}:{}", record.oracle_id, source.ability_id)
            && super::exact_span(source, text, line.chars().count())
            && source.event == "creature.dies" && source.active_zone == "battlefield"
            && source.has_capability("attachment.reference.current_or_lki")
            && source.has_capability("permanent.transform.face_change")
            && source.has_capability("zone.return.attachment_departure_source")
            && !ability.has_mode_shape() && ability.targets.is_empty() && ability.target_groups.is_empty()
            && matches!(ability.kind, AbilityKind::Triggered { .. })
            && matches!(ability.instructions.as_slice(), [Operation::ReanimateAttachmentDeparture {
                graveyard_scope: AttachmentReturnGraveyardScope::Any,
                timing: AttachmentReturnTiming::Immediate, transformed: true,
            }])
    });
    matches.next().is_some() && matches.next().is_none()
}
