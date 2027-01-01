use super::{AbilityDefinition, AbilityIR, AbilityKind, BTreeSet, Operation, caption, exact_span};
use _np_rules_native::game::artifacts::continuous::{GrantedAbility, RecipientBinding};
use _np_rules_native::game::artifacts::instruction::{
    DelayedScheduleTiming, MultipliedStat, MultiplyStatsTarget, NextCastSpellScope,
    StackCopySource, StackCopyTargetMode,
};
use _np_rules_native::game::artifacts::{ControllerRelation, RecipientRef, TriggerEvent};
use _np_rules_native::game::events::{SourceRoster, SubjectRelation, Timing, ZoneTiming};
use _np_rules_native::game::state::Zone;

pub(super) fn reconcile(
    text: &str,
    line: &str,
    ability: &AbilityDefinition,
    source: &AbilityIR,
    face_abilities: &[AbilityDefinition],
    expected: &BTreeSet<String>,
    actual: &mut BTreeSet<String>,
) {
    if source.trust_level != "trusted" || source.requires_arbiter || source.template_id().is_none()
    {
        return;
    }
    if expected.contains("triple") && tiered_triple(text, line, ability, source) {
        actual.insert("triple".into());
    }
    if !exact_span(source, text, line.chars().count()) {
        return;
    }
    if expected.contains("detain") && opponent_detain(ability, source, line) {
        actual.insert("detain".into());
    }
    if expected.contains("venture into the dungeon") && venture_limit(ability, source, line) {
        actual.insert("venture into the dungeon".into());
    }
    if expected.contains("collect evidence") && ward_evidence(ability, source, line) {
        actual.insert("collect evidence".into());
    }
    if let Some((caption, clause)) = caption(line) {
        let label = caption.to_ascii_lowercase();
        if expected.contains(&label) && graveyard_caption(ability, source, clause) {
            actual.insert(label);
        }
    }
    for (label, count) in [("double", 1), ("triple", 2)] {
        if expected.contains(label) && chapter_copies(ability, source, line, face_abilities, count)
        {
            actual.insert(label.into());
        }
    }
}

fn opponent_detain(ability: &AbilityDefinition, source: &AbilityIR, line: &str) -> bool {
    let Some((_, clause)) = line.split_once(
        " enters, detain each nonland permanent your opponents control with mana value ",
    ) else {
        return false;
    };
    let Some(amount) = clause
        .split_once(" or less.")
        .and_then(|(amount, _)| amount.parse::<u16>().ok())
    else {
        return false;
    };
    line.starts_with("When ")
        && source.event == "permanent.enter.self"
        && source.has_capability("continuous.resolution.detain")
        && matches!(&ability.kind, AbilityKind::Triggered { event }
        if matches!(event, TriggerEvent::SelfEnteredBattlefield)
            || matches!(event.subscriptions(), [sub]
                if sub.source == SourceRoster::Battlefield
                    && matches!(sub.timing, Timing::Zone {
                        transition: ZoneTiming::Enter, subject: SubjectRelation::Source, ..
                    })))
        && ability.instructions
            == [Operation::DetainOpponentsNonlands {
                maximum_mana_value: amount,
            }]
}

fn venture_limit(ability: &AbilityDefinition, source: &AbilityIR, line: &str) -> bool {
    line == "Each opponent can't venture into the dungeon more than once each turn."
        && source.has_capability("variant.dungeon.venture_restriction")
        && matches!(source.handlers.as_slice(), [handler]
            if handler["handler_id"] == "ability.static.opponent-venture-limit.v1")
        && ability.kind == AbilityKind::OpponentVentureLimit
}

fn ward_evidence(ability: &AbilityDefinition, source: &AbilityIR, line: &str) -> bool {
    let Some(minimum) = line
        .strip_prefix("Ward—Collect evidence ")
        .and_then(|suffix| suffix.split_once('.'))
        .and_then(|(amount, _)| amount.parse::<u16>().ok())
    else {
        return false;
    };
    minimum > 0
        && source.has_capability("trigger.keyword.ward.fixed_nonmana")
        && matches!(source.handlers.as_slice(), [handler]
            if handler["handler_id"] == "ability.trigger.ward.fixed-nonmana.v1")
        && matches!(&ability.kind, AbilityKind::QualifiedContinuous { modifier }
            if modifier.condition.is_none()
                && matches!(&modifier.base.recipients, RecipientBinding::SourceObject { .. })
                && modifier.granted_abilities.contains(&GrantedAbility::WardCollectEvidence { minimum }))
}

fn graveyard_caption(ability: &AbilityDefinition, source: &AbilityIR, clause: &str) -> bool {
    let AbilityKind::Triggered { event } = &ability.kind else {
        return false;
    };
    let [sub] = event.subscriptions() else {
        return false;
    };
    if source.active_zone != "graveyard"
        || sub.source != SourceRoster::Graveyard
        || !ability.targets.is_empty()
        || !ability.target_groups.is_empty()
    {
        return false;
    }
    if clause
        == "Whenever you cast a spell from anywhere other than your hand, return this card from your graveyard to the battlefield tapped."
    {
        return source.has_capability("zone.return.triggered_self_graveyard_battlefield")
            && matches!(&sub.timing, Timing::SpellCast { predicate, exclude_from_zone: Some(Zone::Hand), .. }
                if predicate.controller == ControllerRelation::ContextController)
            && ability.instructions == [Operation::ReanimateSourceTapped];
    }
    let Some(printed_price) = clause
        .strip_prefix("Whenever a land you control enters, you may pay ")
        .and_then(|clause| {
            clause.strip_suffix(". If you do, return this card from your graveyard to your hand.")
        })
    else {
        return false;
    };
    let Ok((printed_price, complex)) =
        super::super::costs::parse_printed_mana_cost(Some(printed_price))
    else {
        return false;
    };
    complex.is_empty()
        && source.has_capability("zone.return.triggered_self_graveyard_hand")
        && matches!(&sub.timing, Timing::Zone { transition: ZoneTiming::Enter, predicate, .. }
            if predicate.controller == ControllerRelation::ContextController
                && (predicate.types_all.contains(&super::super::CardType::Land)
                    || predicate.types_any == [super::super::CardType::Land]))
        && matches!(ability.instructions.as_slice(), [Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller, price, then_body, else_body,
        }] if *price == printed_price && then_body.as_slice() == [Operation::ReturnSourceToHand]
            && else_body.is_empty())
}

fn chapter_copies(
    ability: &AbilityDefinition,
    source: &AbilityIR,
    line: &str,
    face_abilities: &[AbilityDefinition],
    copies: usize,
) -> bool {
    let (chapter, printed) = if copies == 1 {
        (
            2,
            "II — Double — When you next cast an instant or sorcery spell this turn, copy it. You may choose new targets for the copy.",
        )
    } else {
        (
            3,
            "III — Triple — When you next cast an instant or sorcery spell this turn, copy it twice. You may choose new targets for the copies.",
        )
    };
    if line != printed
        || !source.has_capability("trigger.delayed.next_cast_spell_copy")
        || !matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SagaChapter { chapter: actual } }
            if actual == chapter)
    {
        return false;
    }
    let [
        Operation::ScheduleDelayedTrigger {
            timing:
                DelayedScheduleTiming::SameTurnNextSpellCast {
                    scope: NextCastSpellScope::InstantOrSorcery,
                    maximum_mana_value: None,
                },
            ability_id,
            bind_source: false,
            object_binding: None,
        },
    ] = ability.instructions.as_slice()
    else {
        return false;
    };
    let mut companions = face_abilities
        .iter()
        .filter(|candidate| &candidate.id == ability_id);
    let Some(child) = companions.next() else {
        return false;
    };
    companions.next().is_none()
        && matches!(
            child.kind,
            AbilityKind::Triggered {
                event: TriggerEvent::DelayedBoundary
            }
        )
        && child.instructions.len() == copies
        && child.instructions.iter().all(|op| {
            matches!(
                op,
                Operation::CopyStackItem {
                    source: StackCopySource::EventSpellCopySource,
                    target_mode: StackCopyTargetMode::Retarget,
                }
            )
        })
}

fn tiered_triple(text: &str, line: &str, ability: &AbilityDefinition, source: &AbilityIR) -> bool {
    if line != "Tiered (Choose one additional cost.)"
        || !matches!(ability.kind, AbilityKind::Spell)
        || !source.has_capability("casting.additional_cost.tiered_fixed_modes")
        || !source.has_capability("continuous.resolution.fixed_stat_multiplier")
    {
        return false;
    }
    let Some(prices) = ability
        .costs
        .as_ref()
        .and_then(|cost| cost.mode_mana_prices.as_ref())
    else {
        return false;
    };
    if prices.max_modes != 1 || prices.mode_costs.len() != ability.modes.len() {
        return false;
    }
    let Some(header) = source.source_line() else {
        return false;
    };
    let bullets: Vec<_> = text
        .lines()
        .skip(header as usize)
        .take_while(|line| line.starts_with("• "))
        .collect();
    if bullets.len() != ability.modes.len()
        || !exact_span(
            source,
            text,
            line.chars().count()
                + bullets
                    .iter()
                    .map(|line| line.chars().count() + 1)
                    .sum::<usize>(),
        )
    {
        return false;
    }
    ability.modes.iter().zip(bullets).enumerate().any(|(index, (mode, bullet))| {
        let Some((_, body)) = caption(bullet.trim_start_matches("• ")) else { return false };
        let Some((printed_price, clause)) = body.split_once(" — ") else { return false };
        let Ok((price, complex)) = super::super::costs::parse_printed_mana_cost(Some(printed_price))
            else { return false };
        usize::from(mode.id.0) == index
            && clause == "Triple target creature's power and toughness until end of turn."
            && complex.is_empty() && prices.mode_costs[index] == price
            && matches!(mode.instructions.as_slice(), [Operation::MultiplyStats {
                target: MultiplyStatsTarget::Target { slot: 0 }, stat: MultipliedStat::PowerAndToughness,
                factor: 3, keywords,
            }] if keywords.is_empty())
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::make_ability;
    use _np_rules_native::game::artifacts::continuous::QualifiedContinuousModifier;
    use serde_json::json;

    #[test]
    fn printed_detain_requires_its_exact_opposing_nonland_threshold() {
        let source = AbilityIR {
            event: "permanent.enter.self".into(),
            capability_dependencies: vec!["continuous.resolution.detain".into()],
            ..Default::default()
        };
        let mut ability = make_ability(
            "detain".into(),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![Operation::DetainOpponentsNonlands {
                maximum_mana_value: 4,
            }],
            None,
            vec![],
            None,
        );
        let printed = "When this creature enters, detain each nonland permanent your opponents control with mana value 4 or less.";
        assert!(opponent_detain(&ability, &source, printed));
        assert!(!opponent_detain(
            &ability,
            &source,
            &printed.replace("value 4", "value 5")
        ));
        ability.kind = AbilityKind::Spell;
        assert!(!opponent_detain(&ability, &source, printed));
    }

    #[test]
    fn venture_restriction_keyword_requires_the_live_opponent_limit() {
        let source: AbilityIR = serde_json::from_value(json!({
            "capability_dependencies":["variant.dungeon.venture_restriction"],
            "handlers":[{"handler_id":"ability.static.opponent-venture-limit.v1"}]
        }))
        .unwrap();
        let ability = make_ability(
            "limit".into(),
            AbilityKind::OpponentVentureLimit,
            vec![],
            vec![],
            None,
            vec![],
            None,
        );
        let printed = "Each opponent can't venture into the dungeon more than once each turn.";
        assert!(venture_limit(&ability, &source, printed));
        assert!(!venture_limit(
            &ability,
            &source,
            &printed.replace("opponent", "player")
        ));
    }

    #[test]
    fn evidence_ward_keyword_requires_matching_payment_and_source_scope() {
        let source: AbilityIR = serde_json::from_value(json!({
            "capability_dependencies":["trigger.keyword.ward.fixed_nonmana"],
            "handlers":[{"handler_id":"ability.trigger.ward.fixed-nonmana.v1"}]
        }))
        .unwrap();
        let make = |kind, minimum| {
            let modifier: QualifiedContinuousModifier = serde_json::from_value(json!({
                "base":{"recipients":{"kind":kind,"predicate":{"zones":["battlefield"]}},
                    "modifier":{"power":0,"toughness":0}},
                "granted_abilities":[GrantedAbility::WardCollectEvidence { minimum }]
            }))
            .unwrap();
            make_ability(
                "ward".into(),
                AbilityKind::QualifiedContinuous { modifier },
                vec![],
                vec![],
                None,
                vec![],
                None,
            )
        };
        assert!(ward_evidence(
            &make("source_object", 4),
            &source,
            "Ward—Collect evidence 4."
        ));
        assert!(!ward_evidence(
            &make("source_object", 3),
            &source,
            "Ward—Collect evidence 4."
        ));
        assert!(!ward_evidence(
            &make("battlefield", 4),
            &source,
            "Ward—Collect evidence 4."
        ));
    }

    #[test]
    fn triple_tier_is_bound_to_its_paid_mode_and_not_a_neighbor() {
        use _np_rules_native::game::artifacts::cost::ModeManaPriceSpec;
        use _np_rules_native::game::artifacts::{
            CostSpec, ManaCost, ModeDefinition, ModeId, TargetRequirement,
        };
        let text = "Tiered (Choose one additional cost.)\n• Push — {0} — Target creature gets +2/+2 until end of turn.\n• Surge — {6}{G} — Triple target creature's power and toughness until end of turn.";
        let source: AbilityIR = serde_json::from_value(json!({
            "capability_dependencies":["casting.additional_cost.tiered_fixed_modes","continuous.resolution.fixed_stat_multiplier"],
            "provenance":{"source_span":{"line":1,"start":0,"end":text.chars().count()}}
        })).unwrap();
        let modes = [2, 3]
            .into_iter()
            .enumerate()
            .map(|(index, factor)| ModeDefinition {
                id: ModeId(index as u16),
                targets: vec![TargetRequirement::Creature],
                instructions: vec![Operation::MultiplyStats {
                    target: MultiplyStatsTarget::Target { slot: 0 },
                    stat: MultipliedStat::PowerAndToughness,
                    factor,
                    keywords: vec![],
                }],
                target_groups: vec![],
                distinct_this_turn: false,
            })
            .collect();
        let mut spell = make_ability(
            "tiered".into(),
            AbilityKind::Spell,
            vec![],
            vec![],
            Some(CostSpec {
                mode_mana_prices: Some(ModeManaPriceSpec {
                    mode_costs: vec![
                        ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        ManaCost {
                            generic: 6,
                            colored: [0, 0, 0, 0, 1, 0],
                        },
                    ],
                    max_modes: 1,
                }),
                ..Default::default()
            }),
            modes,
            None,
        );
        let header = text.lines().next().unwrap();
        assert!(tiered_triple(text, header, &spell, &source));
        spell.modes.swap(0, 1);
        assert!(!tiered_triple(text, header, &spell, &source));
        spell.modes.swap(0, 1);
        spell
            .costs
            .as_mut()
            .unwrap()
            .mode_mana_prices
            .as_mut()
            .unwrap()
            .mode_costs[1]
            .generic = 5;
        assert!(!tiered_triple(text, header, &spell, &source));
    }

    #[test]
    fn graveyard_caption_binds_receipt_scope_and_only_the_optional_payment_body() {
        use _np_rules_native::game::artifacts::{CardType, ManaCost, ObjectPredicate};
        use _np_rules_native::game::events::{Cardinality, Subscription};
        let source = AbilityIR {
            active_zone: "graveyard".into(),
            capability_dependencies: vec!["zone.return.triggered_self_graveyard_hand".into()],
            ..Default::default()
        };
        let mut ability = make_ability(
            "return".into(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Graveyard,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Land],
                            ..Default::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            },
            vec![],
            vec![Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                price: ManaCost {
                    generic: 2,
                    colored: [0, 0, 0, 0, 1, 0],
                },
                then_body: vec![Operation::ReturnSourceToHand],
                else_body: vec![],
            }],
            None,
            vec![],
            None,
        );
        let clause = "Whenever a land you control enters, you may pay {2}{G}. If you do, return this card from your graveyard to your hand.";
        assert!(graveyard_caption(&ability, &source, clause));
        assert!(!graveyard_caption(
            &ability,
            &source,
            &clause.replace("{2}{G}", "{1}{G}")
        ));
        let AbilityKind::Triggered {
            event: TriggerEvent::Subscription(sub),
        } = &mut ability.kind
        else {
            unreachable!()
        };
        sub.source = SourceRoster::Battlefield;
        assert!(!graveyard_caption(&ability, &source, clause));
    }

    #[test]
    fn copy_chapter_caption_requires_the_exact_delayed_companion_body() {
        let source = AbilityIR {
            capability_dependencies: vec!["trigger.delayed.next_cast_spell_copy".into()],
            ..Default::default()
        };
        let ability = make_ability(
            "chapter".into(),
            AbilityKind::Triggered {
                event: TriggerEvent::SagaChapter { chapter: 2 },
            },
            vec![],
            vec![Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::SameTurnNextSpellCast {
                    scope: NextCastSpellScope::InstantOrSorcery,
                    maximum_mana_value: None,
                },
                ability_id: "copy".into(),
                bind_source: false,
                object_binding: None,
            }],
            None,
            vec![],
            None,
        );
        let mut copy = make_ability(
            "copy".into(),
            AbilityKind::Triggered {
                event: TriggerEvent::DelayedBoundary,
            },
            vec![],
            vec![Operation::CopyStackItem {
                source: StackCopySource::EventSpellCopySource,
                target_mode: StackCopyTargetMode::Retarget,
            }],
            None,
            vec![],
            None,
        );
        let printed = "II — Double — When you next cast an instant or sorcery spell this turn, copy it. You may choose new targets for the copy.";
        assert!(chapter_copies(
            &ability,
            &source,
            printed,
            std::slice::from_ref(&copy),
            1
        ));
        assert!(!chapter_copies(&ability, &source, printed, &[], 1));
        copy.instructions.push(copy.instructions[0].clone());
        assert!(!chapter_copies(&ability, &source, printed, &[copy], 1));
    }
}
