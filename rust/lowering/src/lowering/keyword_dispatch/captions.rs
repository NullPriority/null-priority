use super::super::{CardType, Keyword};
use super::{AbilityDefinition, AbilityIR, AbilityKind, Operation, caption, exact_span};
use _np_rules_native::game::artifacts::ControllerRelation;
use _np_rules_native::game::artifacts::action_targets::{AffectedSpellController, CastPriceRule};
use _np_rules_native::game::artifacts::activation::{ActivationResult, ActivationSpec};
use _np_rules_native::game::artifacts::activation_requirements::{
    ActivationUseLimit, AttachmentActivation,
};
use _np_rules_native::game::artifacts::continuous::{
    GrantedAbility, RecipientBinding, RecipientQuantityKind,
};
use _np_rules_native::game::artifacts::protection::ProtectionQuality;
use _np_rules_native::game::artifacts::quantity::ZoneScope;
use _np_rules_native::game::artifacts::quantity::{
    ConditionSubject, PublicCondition, QueryDomain, TurnMetric,
};
use _np_rules_native::game::events::{LifeReplacementPlayerScope, LifeReplacementRule};
use std::collections::BTreeSet;

pub(super) fn reconcile(
    text: &str,
    line: &str,
    ability: &AbilityDefinition,
    source: &AbilityIR,
    expected: &BTreeSet<String>,
    actual: &mut BTreeSet<String>,
) {
    if source.requires_arbiter
        || source.trust_level != "trusted"
        || source.template_id().is_none()
        || !exact_span(source, text, line.chars().count())
    {
        return;
    }
    reconcile_scoped_grants(line, ability, source, expected, actual);
    let Some((label, clause)) = caption(line) else {
        return;
    };
    let label = label.to_ascii_lowercase();
    if !expected.contains(&label) || actual.contains(&label) {
        return;
    }
    let executable = match &ability.kind {
        AbilityKind::Activated { activation } if label == "gift of chaos" => {
            gift_of_chaos_caption(ability, activation, source, line, clause)
        }
        _ if label == "gift of chaos" => false,
        AbilityKind::Activated { activation } => {
            activation_caption(ability, activation, source, line, clause)
                || checked_reminder_caption(ability, activation, source, line, clause)
        }
        _ => static_caption(ability, source, clause),
    };
    if executable {
        actual.insert(label);
    }
}

fn reconcile_scoped_grants(
    line: &str,
    ability: &AbilityDefinition,
    source: &AbilityIR,
    expected: &BTreeSet<String>,
    actual: &mut BTreeSet<String>,
) {
    if expected.contains("lifelink")
        && line == "Enchantment creatures you control have deathtouch, lifelink, and hexproof."
        && source.handlers.len() == 1
        && source.handlers[0]["handler_id"] == "continuous.ability.fixed-query-keyword-grant.v1"
        && matches!(&ability.kind, AbilityKind::Continuous { modifier }
            if matches!(&modifier.recipients, RecipientBinding::Battlefield { predicate }
                if predicate.controller == ControllerRelation::ContextController
                    && predicate.types_all.len() == 2
                    && predicate.types_all.contains(&CardType::Creature)
                    && predicate.types_all.contains(&CardType::Enchantment))
                && modifier.modifier.keywords.len() == 3
                && [Keyword::Deathtouch, Keyword::Lifelink, Keyword::Hexproof]
                    .into_iter().all(|keyword| modifier.modifier.keywords.contains(&keyword)))
    {
        actual.insert("lifelink".into());
    }

    if expected.contains("flying")
        && let Some((_, clause)) = caption(line)
        && clause.starts_with("As long as two or more nonland permanents entered the battlefield under your control this turn, ")
        && clause.contains(", flying, and ")
        && let AbilityKind::QualifiedContinuousGroup { modifiers } = &ability.kind
        && modifiers.iter().any(|modifier| {
            matches!(&modifier.base.recipients, RecipientBinding::SourceObject { .. })
                && modifier.base.modifier.keywords.contains(&Keyword::Flying)
                && matches!(&modifier.condition, Some(PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source, minimum: 2, quantity,
                }) if quantity.domain == QueryDomain::TurnHistory(TurnMetric::PermanentsEntered {
                    scope: ZoneScope::Controller, card_type: None, exclude_lands: true,
                }))
        })
    {
        actual.insert("flying".into());
    }
}

// The activation catalog strips the reminder but the checked Oracle span
// includes it. This single caption uses that exact executable and price.
const CASCADE_REMINDER: &str = " (When you cast that spell, exile cards from the top of your library until you exile a nonland card that costs less. You may cast it without paying its mana cost. Put the exiled cards on the bottom in a random order.)";
const NEXT_NONCREATURE_PRICE: &str = "{3}, {T}";
const NEXT_NONCREATURE_CASCADE: &str = "The next noncreature spell you cast this turn has cascade.";

fn gift_of_chaos_caption(
    ability: &AbilityDefinition,
    activation: &ActivationSpec,
    source: &AbilityIR,
    line: &str,
    clause: &str,
) -> bool {
    use _np_rules_native::game::artifacts::activation::{ActivationCost, ActivationTiming};
    use _np_rules_native::game::artifacts::instruction::CastBenefit;
    use _np_rules_native::game::artifacts::{ActivationAccess, ManaCost};
    use serde_json::json;

    let Some(catalog_line) = line.strip_suffix(CASCADE_REMINDER) else {
        return false;
    };
    let Some(catalog_clause) = clause.strip_suffix(CASCADE_REMINDER) else {
        return false;
    };
    if catalog_clause != format!("{NEXT_NONCREATURE_PRICE}: {NEXT_NONCREATURE_CASCADE}")
        || source.template_id() != Some("temporary-cast-cascade-grant-v1")
        || !source.has_capability("casting.ability.temporary_cascade_grant")
        || !source.has_capability("trigger.keyword.cascade")
        || ability.id != source.key
        || source.handlers.len() != 1
        || !ability.targets.is_empty()
        || !ability.target_groups.is_empty()
        || ability.costs.is_some()
        || source.effects.as_slice()
            != [json!({
                "op":"grant_cast_cascade","player":"$controller","schema_version":1,
                "scopes":["noncreature"]
            })]
        || !matches!(ability.instructions.as_slice(),
            [Operation::GrantCastBenefits { benefits }] if benefits == &[CastBenefit::NoncreatureCascade])
    {
        return false;
    }

    let cost = ActivationCost {
        mana: ManaCost {
            generic: 3,
            colored: [0; 6],
        },
        tap_source: true,
        untap_source: false,
        sacrifice_source: false,
        exile_source: false,
        discard_source: false,
        life_payment: 0,
        energy_payment: 0,
        loyalty_delta: None,
        crew_power: None,
        selected_cost: None,
        station: None,
    };
    let raw = &source.handlers[0]["ability"];
    let price = json!({"W":0,"U":0,"B":0,"R":0,"G":0,"C":0,"GENERIC":3});
    activation.access == ActivationAccess::BattlefieldController
        && activation.timing == ActivationTiming::Priority
        && activation.result == ActivationResult::Stack
        && activation.cost == cost
        && activation.requirements.is_empty()
        && activation.spend_restriction.is_none()
        && raw["builtin_semantic_key"].as_str() == Some(source.key.as_str())
        && raw["ability_id"]
            .as_str()
            .is_some_and(|id| source.ability_id == format!("ability:{id}"))
        && raw["mana"] == price
        && raw["tap_source"] == true
        && source.cost_schema.as_ref().is_some_and(|source_cost| {
            source_cost["mana"] == price
                && source_cost["tap_source"] == true
                && source_cost["text"] == NEXT_NONCREATURE_PRICE
        })
        && activation_caption(ability, activation, source, catalog_line, catalog_clause)
}

/// A catalog may omit only the reminder text of these executable scoped activations.
fn checked_reminder_caption(
    ability: &AbilityDefinition, activation: &ActivationSpec, source: &AbilityIR,
    line: &str, clause: &str,
) -> bool {
    use _np_rules_native::game::artifacts::instruction::CastBenefit;
    const GOAD_REMINDER: &str = " (Until your next turn, that creature attacks each combat if able and attacks a player other than you if able.)";
    const CREATURE_CASCADE_REMINDER: &str = " (When you next cast a creature spell, exile cards from the top of your library until you exile a nonland card that costs less. You may cast it without paying its mana cost. Put the exiled cards on the bottom in a random order.)";
    let reminder = match ability.instructions.as_slice() {
        [Operation::Goad { target: 0, rest_of_game: false }]
            if source.has_capability("combat.goad.fixed_instruction")
                && clause.ends_with(GOAD_REMINDER) => GOAD_REMINDER,
        [Operation::GrantCastBenefits { benefits }]
            if benefits == &[CastBenefit::CreatureCascade]
                && source.has_capability("casting.ability.temporary_cascade_grant")
                && source.has_capability("trigger.keyword.cascade")
                && clause.ends_with(CREATURE_CASCADE_REMINDER) => CREATURE_CASCADE_REMINDER,
        _ => return false,
    };
    let (Some(catalog_line), Some(catalog_clause)) =
        (line.strip_suffix(reminder), clause.strip_suffix(reminder)) else { return false };
    activation_caption(ability, activation, source, catalog_line, catalog_clause)
}

fn activation_caption(
    ability: &AbilityDefinition,
    activation: &ActivationSpec,
    source: &AbilityIR,
    line: &str,
    clause: &str,
) -> bool {
    if source.event != "activate" || source.active_zone != "battlefield" || ability.has_mode_shape()
    {
        return false;
    }
    let mut handlers = source
        .handlers
        .iter()
        .filter(|handler| handler["handler_id"] == "activation.catalog.pinned.v1");
    let Some(catalog) = handlers.next() else {
        return false;
    };
    let raw = &catalog["ability"];
    if handlers.next().is_some()
        || catalog["event"] != "activate"
        || catalog["schema_version"].as_u64() != Some(1)
        || raw["oracle_line"].as_str() != Some(line)
        || raw["line_index"]
            .as_u64()
            .and_then(|index| index.checked_add(1))
            != source.source_line().map(u64::from)
    {
        return false;
    }
    if let Some((price, body)) = clause.split_once(": ") {
        return raw["cost_text"].as_str() == Some(price)
            && raw["effect_text"].as_str() == Some(body)
            && match activation.result {
                ActivationResult::Mana(_) => {
                    raw["mana_ability"] == true
                        && ability.instructions.is_empty()
                        && ability.targets.is_empty()
                }
                ActivationResult::Stack => {
                    raw["mana_ability"] == false
                        && !source.effects.is_empty()
                        && !ability.instructions.is_empty()
                }
            };
    }
    let Some(life) = clause
        .strip_prefix("Equip—Pay ")
        .and_then(|rest| rest.strip_suffix(" life. Activate only once each turn."))
        .and_then(|amount| amount.parse::<u32>().ok())
    else {
        return false;
    };
    life > 0
        && activation.cost.life_payment == life
        && activation.requirements.attachment == Some(AttachmentActivation::Equip)
        && activation.requirements.limit == Some(ActivationUseLimit::OncePerTurn)
        && matches!(
            ability.instructions.as_slice(),
            [Operation::AttachSource { .. }]
        )
}

fn static_caption(ability: &AbilityDefinition, source: &AbilityIR, clause: &str) -> bool {
    let handler = |id: &str| source.handlers.len() == 1 && source.handlers[0]["handler_id"] == id;
    match &ability.kind {
        AbilityKind::LifeReplacement {
            rule:
                LifeReplacementRule::GainToLoss {
                    scope: LifeReplacementPlayerScope::Opponent,
                },
        } => {
            handler("replacement.life.gain.to_loss.opponent.v1")
                && clause
                    == "If an opponent would gain life, that player loses that much life instead."
        }
        AbilityKind::CastCost { modifier } => {
            if let Some(CastPriceRule::OptionalLifeColoredReduction { color }) = modifier.rule {
                use crate::lowering::costs::optional_life_color::{HANDLER, printed_clause};
                return handler(HANDLER)
                    && printed_clause(color).as_deref() == Some(clause)
                    && modifier.validate().is_ok();
            }
            if let Some(amount) = clause
                .strip_prefix("The second spell you cast each turn costs {")
                .and_then(|rest| rest.strip_suffix("} less to cast."))
                .and_then(|amount| amount.parse::<u16>().ok())
            {
                return amount > 0
                    && handler("modification.cast-cost.fixed-query.v1")
                    && modifier.rule == Some(CastPriceRule::SecondSpell)
                    && modifier.affected_controller == AffectedSpellController::SourceController
                    && modifier.generic_reduction == amount
                    && modifier.generic_increase == 0;
            }
            let Some(amount) = clause
                .strip_prefix("This spell costs {")
                .and_then(|rest| {
                    rest.strip_suffix("} less to cast for each opponent you attacked this turn.")
                })
                .and_then(|amount| amount.parse::<u16>().ok())
            else {
                return false;
            };
            amount > 0
                && handler("modification.cast-cost.self-public.v1")
                && modifier.applies_to_self
                && modifier.generic_reduction == amount
                && modifier.generic_increase == 0
                && modifier.quantity.as_ref().is_some_and(|quantity| {
                    quantity.domain == QueryDomain::TurnHistory(TurnMetric::OpponentsAttacked)
                })
        }
        AbilityKind::QualifiedContinuous { modifier } => {
            if let Some(maximum) = clause
                .strip_prefix("Protection from mana value ")
                .and_then(|rest| rest.strip_suffix(" or less"))
                .and_then(|amount| amount.parse::<u32>().ok())
            {
                return handler("ability.static.protection.v1")
                    && modifier.condition.is_none()
                    && matches!(
                        &modifier.base.recipients,
                        RecipientBinding::SourceObject { .. }
                    )
                    && matches!(modifier.protection.as_slice(), [ProtectionQuality::Predicate(predicate)]
                        if predicate.maximum_mana_value == Some(maximum)
                            && predicate.minimum_mana_value.is_none() && predicate.color_count.is_none()
                            && predicate.types_all.is_empty() && predicate.subtypes_all.is_empty()
                            && predicate.excluded_subtypes.is_empty() && predicate.supertypes_all.is_empty());
            }
            if clause
                == "Equipped creature has menace and gets +X/+0, where X is the exiled card's power."
            {
                return handler("continuous.characteristics.linked-exile-modifier.v1")
                    && matches!(
                        &modifier.base.recipients,
                        RecipientBinding::AttachedObject { .. }
                    )
                    && modifier.base.modifier.keywords == [super::super::Keyword::Menace]
                    && modifier
                        .recipient_quantity
                        .as_ref()
                        .is_some_and(|quantity| {
                            matches!(
                                quantity.kind,
                                RecipientQuantityKind::LinkedExileStats { .. }
                            ) && quantity.power_per == 1
                                && quantity.toughness_per == 0
                        });
            }
            let Some((_, trailing)) = clause.strip_prefix("As long as ").and_then(|rest| {
                rest.split_once(" is untapped, other legendary creatures you control have ward {")
            }) else {
                return false;
            };
            let Some(cost) = trailing
                .strip_suffix("}.")
                .and_then(|cost| cost.parse::<u16>().ok())
            else {
                return false;
            };
            handler("continuous.characteristics.public-state-keywords.v1")
                && matches!(&modifier.condition, Some(PublicCondition::ObjectMatches {
                    subject: ConditionSubject::Source, predicate,
                }) if predicate.tapped == Some(false))
                && matches!(&modifier.base.recipients, RecipientBinding::Battlefield { predicate }
                    if predicate.exclude_source && predicate.supertypes_all == ["legendary"])
                && matches!(modifier.granted_abilities.as_slice(),
                    [GrantedAbility::WardGeneric { mana_cost }] if *mana_cost == u32::from(cost))
        }
        _ => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::make_ability;
    use serde_json::json;

    #[test]
    fn activation_caption_needs_the_exact_catalog_price_effect_and_source_line() {
        let line = "Survey — {2}: Draw a card.";
        let mut source: AbilityIR = serde_json::from_value(json!({
            "event":"activate", "active_zone":"battlefield", "effects":[{"op":"draw","count":1}],
            "provenance":{"template_id":"activated-ability-catalog-v1","source_span":{
                "line":1,"start":0,"end":line.chars().count()
            }},
            "handlers":[{"handler_id":"activation.catalog.pinned.v1","event":"activate","schema_version":1,
                "ability":{"oracle_line":line,"line_index":0,"cost_text":"{2}",
                    "effect_text":"Draw a card.","mana_ability":false}
            }]
        })).unwrap();
        let activation: ActivationSpec = serde_json::from_value(json!({
            "timing":"priority",
            "cost":{"mana":{"generic":2,"colored":[0,0,0,0,0,0]},
                "tap_source":false,"sacrifice_source":false},
            "result":{"kind":"stack"}
        }))
        .unwrap();
        let mut ability = make_ability(
            "survey".into(),
            AbilityKind::Activated { activation },
            vec![],
            vec![Operation::Draw { amount: 1 }],
            None,
            vec![],
            None,
        );
        let check = |source: &AbilityIR, ability: &AbilityDefinition| {
            let mut actual = BTreeSet::new();
            reconcile(
                line,
                line,
                ability,
                source,
                &BTreeSet::from(["survey".into()]),
                &mut actual,
            );
            actual.contains("survey")
        };
        assert!(check(&source, &ability));
        source.handlers[0]["ability"]["cost_text"] = json!("{1}");
        assert!(!check(&source, &ability));
        source.handlers[0]["ability"]["cost_text"] = json!("{2}");
        source.handlers[0]["ability"]["line_index"] = json!(1);
        assert!(!check(&source, &ability));
        source.handlers[0]["ability"]["line_index"] = json!(0);
        ability.instructions.clear();
        assert!(!check(&source, &ability));
    }

    #[test]
    fn reminder_caption_keeps_catalog_price_and_exact_goad_duration() {
        use crate::lowering::make_ability;
        use _np_rules_native::game::artifacts::TargetRequirement;
        use serde_json::json;
        let short = "Challenge — {1}: Goad target creature.";
        let reminder = " (Until your next turn, that creature attacks each combat if able and attacks a player other than you if able.)";
        let line = format!("{short}{reminder}");
        let (_, clause) = caption(&line).unwrap();
        let activation: ActivationSpec = serde_json::from_value(json!({
            "timing":"priority","cost":{"mana":{"generic":1,"colored":[0,0,0,0,0,0]},
                "tap_source":false,"sacrifice_source":false},"result":{"kind":"stack"}
        })).unwrap();
        let source: AbilityIR = serde_json::from_value(json!({
            "event":"activate","active_zone":"battlefield","effects":[{"op":"goad","card":"$target.0"}],
            "provenance":{"source_span":{"line":1}},
            "capability_dependencies":["combat.goad.fixed_instruction"],
            "handlers":[{"handler_id":"activation.catalog.pinned.v1","event":"activate","schema_version":1,
                "ability":{"line_index":0,"oracle_line":short,"cost_text":"{1}",
                    "effect_text":"Goad target creature.","mana_ability":false}}]
        })).unwrap();
        let mut ability = make_ability(
            "goad".into(), AbilityKind::Activated { activation: activation.clone() },
            vec![TargetRequirement::Creature], vec![Operation::Goad { target:0, rest_of_game:false }],
            None, vec![], None,
        );
        assert!(checked_reminder_caption(&ability, &activation, &source, &line, clause));
        ability.instructions = vec![Operation::Goad { target:0, rest_of_game:true }];
        assert!(!checked_reminder_caption(&ability, &activation, &source, &line, clause));
    }

    #[test]
    fn gift_of_chaos_caption_binds_exact_tap_price_and_noncreature_cascade() {
        use _np_rules_native::game::artifacts::instruction::CastBenefit;
        let catalog_line =
            format!("Gift of Chaos — {NEXT_NONCREATURE_PRICE}: {NEXT_NONCREATURE_CASCADE}");
        let line = format!("{catalog_line}{CASCADE_REMINDER}");
        let price = json!({"W":0,"U":0,"B":0,"R":0,"G":0,"C":0,"GENERIC":3});
        let mut source: AbilityIR = serde_json::from_value(json!({
            "key":"test:ability:ab1", "ability_id":"ability:ab1",
            "event":"activate","active_zone":"battlefield","trust_level":"trusted",
            "capability_dependencies":["casting.ability.temporary_cascade_grant","trigger.keyword.cascade"],
            "effects":[{"op":"grant_cast_cascade","player":"$controller","schema_version":1,
                "scopes":["noncreature"]}],
            "cost_schema":{"mana":price,"tap_source":true,"text":NEXT_NONCREATURE_PRICE},
            "provenance":{"template_id":"temporary-cast-cascade-grant-v1",
                "source_span":{"line":1,"start":0,"end":line.chars().count()}},
            "handlers":[{"handler_id":"activation.catalog.pinned.v1","event":"activate","schema_version":1,
                "ability":{"ability_id":"ab1","builtin_semantic_key":"test:ability:ab1",
                    "oracle_line":catalog_line,"line_index":0,"cost_text":NEXT_NONCREATURE_PRICE,
                    "effect_text":NEXT_NONCREATURE_CASCADE,
                    "mana_ability":false,"mana":price,"tap_source":true}}]
        })).unwrap();
        let activation: ActivationSpec = serde_json::from_value(json!({
            "timing":"priority",
            "cost":{"mana":{"generic":3,"colored":[0,0,0,0,0,0]},
                "tap_source":true,"sacrifice_source":false},
            "result":{"kind":"stack"}
        }))
        .unwrap();
        let mut ability = make_ability(
            source.key.clone(),
            AbilityKind::Activated { activation },
            vec![],
            vec![Operation::GrantCastBenefits {
                benefits: vec![CastBenefit::NoncreatureCascade],
            }],
            None,
            vec![],
            None,
        );
        let check = |source: &AbilityIR, ability: &AbilityDefinition| {
            let mut actual = BTreeSet::new();
            reconcile(
                &line,
                &line,
                ability,
                source,
                &BTreeSet::from(["gift of chaos".into()]),
                &mut actual,
            );
            actual.contains("gift of chaos")
        };
        assert!(check(&source, &ability));
        source.handlers[0]["ability"]["oracle_line"] = json!("Gift of Chaos — {2}, {T}: Wrong.");
        assert!(!check(&source, &ability));
        source.handlers[0]["ability"]["oracle_line"] = json!(catalog_line);
        let AbilityKind::Activated { activation } = &mut ability.kind else {
            unreachable!()
        };
        activation.cost.mana.generic = 2;
        assert!(!check(&source, &ability));
        let AbilityKind::Activated { activation } = &mut ability.kind else {
            unreachable!()
        };
        activation.cost.mana.generic = 3;
        ability.instructions = vec![Operation::GrantCastBenefits {
            benefits: vec![CastBenefit::CreatureCascade],
        }];
        assert!(!check(&source, &ability));
        ability.instructions = vec![Operation::GrantCastBenefits {
            benefits: vec![CastBenefit::NoncreatureCascade],
        }];
        source.effects[0]["player"] = json!("$opponent");
        assert!(!check(&source, &ability));
    }

    #[test]
    fn cost_caption_distinguishes_second_spell_from_self_attack_history() {
        use _np_rules_native::game::artifacts::quantity::{QueryQuantity, QueryReduction};
        use _np_rules_native::game::artifacts::{
            ObjectPredicate, action_targets::CastCostModifier,
        };

        let source = |id| AbilityIR {
            handlers: vec![json!({"handler_id":id})],
            ..Default::default()
        };
        let second = source("modification.cast-cost.fixed-query.v1");
        let self_price = source("modification.cast-cost.self-public.v1");
        let phrase = "The second spell you cast each turn costs {2} less to cast.";
        let combat = "This spell costs {1} less to cast for each opponent you attacked this turn.";
        let mut price = CastCostModifier {
            rule: Some(CastPriceRule::SecondSpell),
            predicate: ObjectPredicate::default(),
            generic_reduction: 2,
            generic_increase: 0,
            affected_controller: AffectedSpellController::SourceController,
            quantity: None,
            applies_to_self: false,
            condition: None,
            target_condition: None,
        };
        let make = |modifier| {
            make_ability(
                "price".into(),
                AbilityKind::CastCost { modifier },
                vec![],
                vec![],
                None,
                vec![],
                None,
            )
        };
        assert!(static_caption(&make(price.clone()), &second, phrase));
        assert!(!static_caption(&make(price.clone()), &self_price, combat));
        price.rule = Some(CastPriceRule::FirstMatchingSpell);
        assert!(!static_caption(&make(price.clone()), &second, phrase));

        price.rule = None;
        price.applies_to_self = true;
        price.generic_reduction = 1;
        price.quantity = Some(QueryQuantity {
            domain: QueryDomain::TurnHistory(TurnMetric::OpponentsAttacked),
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        });
        assert!(static_caption(&make(price.clone()), &self_price, combat));
        price.applies_to_self = false;
        assert!(!static_caption(&make(price), &self_price, combat));
    }

    #[test]
    fn scoped_keyword_evidence_does_not_borrow_an_unrelated_live_grant() {
        use _np_rules_native::game::artifacts::{ContinuousModifier, ObjectPredicate};
        use _np_rules_native::game::layers::Modifier;
        use _np_rules_native::game::state::Zone;

        let line = "Enchantment creatures you control have deathtouch, lifelink, and hexproof.";
        let source = AbilityIR {
            handlers: vec![json!({"handler_id":"continuous.ability.fixed-query-keyword-grant.v1"})],
            ..Default::default()
        };
        let make = |controller, types_all| {
            make_ability(
                "grant".into(),
                AbilityKind::Continuous {
                    modifier: ContinuousModifier {
                        recipients: RecipientBinding::Battlefield {
                            predicate: ObjectPredicate {
                                controller,
                                types_all,
                                zones: vec![Zone::Battlefield],
                                ..Default::default()
                            },
                        },
                        modifier: Modifier {
                            keywords: vec![
                                Keyword::Deathtouch,
                                Keyword::Lifelink,
                                Keyword::Hexproof,
                            ],
                            ..Default::default()
                        },
                    },
                },
                vec![],
                vec![],
                None,
                vec![],
                None,
            )
        };
        let check = |ability| {
            let mut actual = BTreeSet::new();
            reconcile_scoped_grants(
                line,
                &ability,
                &source,
                &BTreeSet::from(["lifelink".into()]),
                &mut actual,
            );
            actual.contains("lifelink")
        };
        assert!(check(make(
            ControllerRelation::ContextController,
            vec![CardType::Creature, CardType::Enchantment]
        )));
        assert!(!check(make(
            ControllerRelation::Any,
            vec![CardType::Creature, CardType::Enchantment]
        )));
        assert!(!check(make(
            ControllerRelation::ContextController,
            vec![CardType::Creature]
        )));
    }

    #[test]
    fn protection_caption_preserves_its_exact_upper_mana_value_bound() {
        use _np_rules_native::game::artifacts::continuous::QualifiedContinuousModifier;
        let source = AbilityIR {
            handlers: vec![json!({"handler_id":"ability.static.protection.v1"})],
            ..Default::default()
        };
        let modifier: QualifiedContinuousModifier = serde_json::from_value(json!({
            "base":{"recipients":{"kind":"source_object","predicate":{"zones":["battlefield"]}},
                "modifier":{"power":0,"toughness":0}},
            "protection":[ProtectionQuality::Predicate(Box::new(
                _np_rules_native::game::artifacts::protection::ProtectionPredicate {
                    maximum_mana_value: Some(3), ..Default::default()
                }
            ))]
        }))
        .unwrap();
        let ability = make_ability(
            "protection".into(),
            AbilityKind::QualifiedContinuous { modifier },
            vec![],
            vec![],
            None,
            vec![],
            None,
        );
        assert!(static_caption(
            &ability,
            &source,
            "Protection from mana value 3 or less"
        ));
        assert!(!static_caption(
            &ability,
            &source,
            "Protection from mana value 4 or less"
        ));
        assert!(!static_caption(
            &ability,
            &source,
            "Protection from mana value 3 or greater"
        ));
    }

    #[test]
    fn replacement_caption_requires_the_matching_executable_opponent_rule() {
        let line =
            "Inverse — If an opponent would gain life, that player loses that much life instead.";
        let source: AbilityIR = serde_json::from_value(json!({
            "event":"life.change", "active_zone":"battlefield",
            "provenance":{"template_id":"opponent-gain-to-loss-v1","source_span":{
                "line":1,"start":0,"end":line.chars().count()
            }},
            "handlers":[{"handler_id":"replacement.life.gain.to_loss.opponent.v1"}]
        }))
        .unwrap();
        let mut ability = make_ability(
            "replacement".into(),
            AbilityKind::LifeReplacement {
                rule: LifeReplacementRule::GainToLoss {
                    scope: LifeReplacementPlayerScope::Opponent,
                },
            },
            vec![],
            vec![],
            None,
            vec![],
            None,
        );
        let check = |ability: &AbilityDefinition| {
            let mut actual = BTreeSet::new();
            reconcile(
                line,
                line,
                ability,
                &source,
                &BTreeSet::from(["inverse".into()]),
                &mut actual,
            );
            actual.contains("inverse")
        };
        assert!(check(&ability));
        ability.kind = AbilityKind::Spell;
        assert!(!check(&ability));
    }
}


/// Reconcile a printed caption only when the compiled untapped source
/// grants the exact Ward cost to the exact other legendary creatures.
pub(super) fn reconcile_untapped_legendary_ward(
    record: &super::CardRecord,
    text: &str,
    line: &str,
    ability: &AbilityDefinition,
    source: &AbilityIR,
    expected: &BTreeSet<String>,
    actual: &mut BTreeSet<String>,
) {
    let Some((label, clause)) = caption(line) else { return; };
    let label = label.to_ascii_lowercase();
    if !expected.contains(&label) || source.trust_level != "trusted" || source.requires_arbiter
        || !exact_span(source, text, line.chars().count())
        || !source.has_capability("trigger.keyword.ward.fixed_generic")
        || !matches!(source.handlers.as_slice(), [handler]
            if handler["handler_id"] == "continuous.characteristics.public-state-keywords.v1")
    {
        return;
    }
    let Some((source_ref, cost)) = clause.strip_prefix("As long as ")
        .and_then(|rest| rest.split_once(" is untapped, other legendary creatures you control have ward {"))
    else { return; };
    if source_ref != record.name
        && !record.name.split_once(", ").is_some_and(|(first, _)| first == source_ref)
    {
        return;
    }
    let Some(cost) = cost.strip_suffix("}.").and_then(|raw| {
        let value = raw.parse::<u32>().ok()?;
        (value > 0 && value.to_string() == raw).then_some(value)
    }) else { return; };
    if has_untapped_legendary_ward(ability, cost) {
        actual.insert(label);
    }
}

fn has_untapped_legendary_ward(ability: &AbilityDefinition, cost: u32) -> bool {
    use _np_rules_native::game::artifacts::ObjectPredicate;
    use _np_rules_native::game::state::Zone;
    let source_state = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        tapped: Some(false),
        ..Default::default()
    };
    let recipients = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Creature],
        legendary: Some(true),
        exclude_source: true,
        ..Default::default()
    };
    matches!(&ability.kind, AbilityKind::QualifiedContinuous { modifier }
        if modifier.condition == Some(PublicCondition::ObjectMatches {
            subject: ConditionSubject::Source, predicate: source_state,
        }) && modifier.base.recipients == (RecipientBinding::Battlefield { predicate: recipients })
            && modifier.granted_abilities == [GrantedAbility::WardGeneric { mana_cost: cost }])
}

#[cfg(test)]
#[test]
fn ward_caption_uses_the_compiled_legendary_field_and_denies_self_or_tapped_scope() {
    use _np_rules_native::game::artifacts::ObjectPredicate;
    use _np_rules_native::game::state::Zone;
    use serde_json::json;
    let kind: AbilityKind = serde_json::from_value(json!({"kind":"qualified_continuous","modifier":{
        "base":{"recipients":{"kind":"battlefield","predicate":{"zones":["battlefield"],
            "controller":"context_controller","types_all":["creature"],"exclude_source":true,"legendary":true}},
            "modifier":{"power":0,"toughness":0}},
        "condition":{"kind":"object_matches","subject":"source","predicate":{"zones":["battlefield"],"tapped":false}},
        "granted_abilities":[{"kind":"ward_generic","mana_cost":1}]
    }})).unwrap();
    let mut host = crate::lowering::make_ability("fixture:ward".into(),kind,vec![],vec![],None,vec![],None);
    assert!(has_untapped_legendary_ward(&host,1));
    let AbilityKind::QualifiedContinuous { modifier } = &mut host.kind else { unreachable!(); };
    let RecipientBinding::Battlefield { predicate } = &mut modifier.base.recipients else { unreachable!(); };
    predicate.exclude_source = false;
    assert!(!has_untapped_legendary_ward(&host,1));
    let AbilityKind::QualifiedContinuous { modifier } = &mut host.kind else { unreachable!(); };
    let RecipientBinding::Battlefield { predicate } = &mut modifier.base.recipients else { unreachable!(); };
    predicate.exclude_source = true;
    modifier.condition = Some(PublicCondition::ObjectMatches {
        subject:ConditionSubject::Source,predicate:ObjectPredicate {
            zones:vec![Zone::Battlefield],tapped:Some(true),..Default::default()
        }
    });
    assert!(!has_untapped_legendary_ward(&host,1));
}
