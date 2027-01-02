mod airbend;
mod captions;
mod executable_witnesses;
mod execution_labels;
mod executable_results;
mod ripple;
mod token_results;

pub use token_results::permanent_token_gift;
pub use executable_witnesses::vacant_reverse_attachment_transform;

use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
use super::printed_heading::{heading_face_oracle_text, resolved_heading_face_id};
use crate::KeywordDispatchHooks;
use np_card_program::artifacts::activation::{ActivationResult, ActivationTiming};
use np_card_program::artifacts::activation_requirements::ActivationUseLimit;
use np_card_program::artifacts::cost::ObjectCost;
use np_card_program::artifacts::entry::EntryRule;
use np_card_program::artifacts::instruction_path::{
    EffectCondition, visit_instruction_paths,
};
use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef, PublicCondition};
use np_card_program::artifacts::trigger::PlayerRelation;
use np_card_program::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, CounterKind, HandSelection, Operation,
    TokenDefinition,
};
use np_card_program::event_spec::{
    InterveningCondition, LibraryTiming, SourceRoster, SubjectRelation, Timing, ZoneTiming,
};
use serde_json::Value;
use std::collections::BTreeSet;

/// Reconcile card metadata against the source clause and the already lowered ability on its
/// own face. This does not add combat keywords or synthesize a missing rule.
pub fn reconcile(
    record: &CardRecord,
    program: &CardProgram,
    primary_face_id: &str,
    face_id: &str,
    abilities: &[AbilityDefinition],
    derivatives: &[TokenDefinition],
    expected: &BTreeSet<String>,
    actual: &mut BTreeSet<String>,
    hooks: &KeywordDispatchHooks,
) {
    if expected.is_subset(actual) {
        return;
    }
    let Some(text) = heading_face_oracle_text(record, face_id, primary_face_id) else {
        return;
    };
    let bound = |ability: &AbilityDefinition| {
        bound_source(record, program, face_id, text, ability.id.as_str())
    };
    if expected.contains("ripple")
        && abilities.iter().filter(|ability| bound(ability).is_some_and(|(source, line)|
            ripple::printed_ripple_four(record, ability, source, line, hooks))).count() == 1
    {
        actual.insert("ripple".into());
    }
    for ability in abilities {
        let Some((source, line)) = bound(ability) else {
            continue;
        };
        if expected.contains("airbend")
            && (closes_airbend_draw(record, program, ability, source, hooks)
                || airbend::closes_bound_airbend(record, program, ability, source, hooks))
        {
            actual.insert("airbend".to_owned());
        }
        if expected.contains("vanishing")
            && closes_counted_hold_vanishing(
                record, program, ability, source, line, abilities, &bound, hooks,
            )
        {
            actual.insert("vanishing".to_owned());
        }
        if expected.contains("double")
            && (doubles_named_counters(ability, source, line)
                || (hooks.closes_double)(record, program, source, ability))
        {
            actual.insert("double".to_owned());
        }
        let role_line = if np_lower_tokens::tokens::roles::has_optional_wicked_role(source)
            || np_lower_tokens::tokens::roles::has_control_then_wicked_role(source)
        {
            source
                .source_line()
                .and_then(|line| text.lines().nth(line as usize))
        } else {
            Some(line)
        };
        if expected.contains("role token")
            && (role_line
                .is_some_and(|line| creates_bound_role(record, ability, source, line, derivatives))
                || creates_bound_modal_role(record, ability, source, derivatives))
        {
            actual.insert("role token".to_owned());
        }
        reconcile_mechanic(
            ability,
            source,
            line,
            abilities,
            derivatives,
            &bound,
            expected,
            actual,
        );
        if !program.oracle_source_hash.is_empty()
            && source.provenance["source_oracle_hash"].as_str()
                == Some(program.oracle_source_hash.as_str())
            && source.key == format!("{}:{}", record.oracle_id, source.ability_id)
        {
            reconcile_trigger_captions(text, line, ability, source, expected, actual);
            captions::reconcile(text, line, ability, source, expected, actual);
            captions::reconcile_untapped_legendary_ward(record, text, line, ability, source, expected, actual);
            executable_witnesses::reconcile(text, line, ability, source, expected, actual, hooks);
            if expected.contains("clash")
                && executable_witnesses::entry_clash(record, program, text, line, ability, source, hooks)
            {
                actual.insert("clash".into());
            }
            executable_results::reconcile(text, line, ability, source, expected, actual, hooks);
            token_results::reconcile_replacement_map(text, line, ability, source, expected, actual);
            token_results::reconcile_granted_food(record, text, line, ability, source, derivatives, expected, actual);
            execution_labels::reconcile(text, line, ability, source, abilities, expected, actual);
            token_results::reconcile_saga_token(record, text, line, ability, source, derivatives, expected, actual);
            if expected.contains("escalate") && executable_witnesses::tap_escalate(text, ability, source) {
                actual.insert("escalate".into());
            }

        }
        if expected.contains("manifest dread")
            && room_manifest_dread(record, program, ability, source, line)
        {
            actual.insert("manifest dread".to_owned());
            if expected.contains("manifest") {
                actual.insert("manifest".to_owned());
            }
        }
        reconcile_compiled_action_keywords(
            record,
            program,
            face_id,
            ability,
            source,
            line,
            derivatives,
            expected,
            actual,
        );
        let label = match &ability.kind {
            AbilityKind::Activated { activation }
                if activation.access == ActivationAccess::BattlefieldController
                    && activation.result == ActivationResult::Stack
                    && source.event == "activate"
                    && source.active_zone == "battlefield" =>
            {
                if activation.timing == ActivationTiming::Priority
                    && activation.requirements.limit == Some(ActivationUseLimit::OncePerTurn)
                    && activation.requirements.condition
                        == Some(PublicCondition::SourceAttackedThisTurn)
                    && !ability.instructions.is_empty()
                    && source.has_capability("activation.boast.fixed_restrictions")
                    && printed_boast_cost(line, source)
                {
                    "boast"
                } else if activation.timing == ActivationTiming::Sorcery
                    && activation
                        .requirements
                        .saddle_threshold
                        .is_some_and(|amount| printed_number(line, "Saddle ") == Some(amount))
                    && ability.instructions == [Operation::BecomeSaddled]
                    && source.has_capability("activation.saddle.fixed_power")
                {
                    "saddle"
                } else {
                    continue;
                }
            }
            AbilityKind::Spell
                if source.has_capability("player.designation.citys_blessing")
                    && line
                        == "Ascend (If you control ten or more permanents, you get the city's blessing for the rest of the game.)"
                    && matches!(&ability.instructions[..], [
                        Operation::SpellAscend,
                        Operation::Conditional {
                            condition: EffectCondition::PublicCondition(
                                PublicCondition::ControllerHasCitysBlessing
                            ),
                            then_body, else_body,
                        }
                    ] if !then_body.is_empty() && !else_body.is_empty()) =>
            {
                "ascend"
            }
            AbilityKind::Entry {
                rule: EntryRule::Tribute { amount, link_id },
            } if link_id == "tribute"
                && source.has_capability("counter.producer.tribute_entry")
                && printed_number(line, "Tribute ") == Some(*amount)
                && abilities.iter().any(|trigger| {
                    matches!(&trigger.kind, AbilityKind::Triggered { event }
                    if matches!(event.subscriptions(), [subscription]
                        if subscription.intervening == Some(InterveningCondition::TributeUnpaid)
                            && subscription.source == SourceRoster::Battlefield
                            && matches!(subscription.timing, Timing::Zone {
                                transition: ZoneTiming::Enter, subject: SubjectRelation::Source, ..
                            })))
                        && !trigger.instructions.is_empty()
                        && bound(trigger).is_some_and(|(trigger_source, trigger_line)| {
                            trigger_source.event == "permanent.enter.self"
                                && trigger_source.has_capability("counter.producer.tribute_entry")
                                && trigger_line.contains("enters, if tribute wasn't paid, ")
                        })
                }) =>
            {
                "tribute"
            }
            _ => continue,
        };
        if expected.contains(label) {
            actual.insert(label.to_owned());
        }
    }
}

/// Match each printed keyword line to its unique source-only child and actual level band.
/// A band keyword contributes to metadata closure without entering the base keyword roster.
pub fn reconcile_leveler_keywords(
    record: &CardRecord,
    program: &CardProgram,
    primary_face: &str,
    abilities: &[AbilityDefinition],
    expected: &BTreeSet<String>,
    actual: &mut BTreeSet<String>,
) {
    if record.layout != "leveler" || !record.faces.is_empty() {
        return;
    }
    let lines: Vec<_> = record.oracle_text.lines().collect();
    for owner in abilities {
        let AbilityKind::QualifiedContinuous { modifier } = &owner.kind else {
            continue;
        };
        let Some(bands) = modifier.leveler_bands.as_ref() else {
            continue;
        };
        let Some((source, _)) = bound_source(
            record,
            program,
            primary_face,
            &record.oracle_text,
            &owner.id,
        ) else {
            continue;
        };
        if source.template_id() != Some("leveler-bands-v1")
            || source.requires_arbiter
            || source.trust_level != "trusted"
            || bands.validate(6).is_err()
        {
            continue;
        }
        let Some(first) = source.source_line().and_then(|line| line.checked_sub(1)) else {
            continue;
        };
        let first = first as usize;
        let level_lines: Vec<_> = lines
            .iter()
            .enumerate()
            .skip(first)
            .filter(|(_, text)| text.starts_with("LEVEL "))
            .map(|(index, _)| index)
            .collect();
        let [lower, upper] = level_lines.as_slice() else {
            continue;
        };
        if *lower != first {
            continue;
        }
        let bounds = [(*lower, *upper), (*upper, lines.len())];
        for (band, (start, end)) in bands.bands.iter().zip(bounds) {
            let header = match band.maximum_level {
                Some(max) => format!("LEVEL {}-{max}", band.minimum_level),
                None => format!("LEVEL {}+", band.minimum_level),
            };
            let stats = format!("{}/{}", band.power, band.toughness);
            if lines.get(start) != Some(&header.as_str())
                || lines.get(start + 1) != Some(&stats.as_str())
                || start + 2 > end
            {
                continue;
            }
            for key in &band.semantic_keys {
                let Some((child, line)) =
                    bound_source(record, program, primary_face, &record.oracle_text, key)
                else {
                    continue;
                };
                let Some(index) = child.source_line().and_then(|line| line.checked_sub(1)) else {
                    continue;
                };
                if child.template_id() != Some("printed-keyword-list-v1")
                    || child.trust_level != "trusted"
                    || child.requires_arbiter
                    || !child.has_coverage("cr-711-leveler-cards")
                    || !(start + 2..end).contains(&(index as usize))
                    || !printed_leveler_keywords(line).is_some_and(|keywords| {
                        keywords.len() == band.keywords.len()
                            && keywords
                                .iter()
                                .all(|keyword| band.keywords.contains(keyword))
                    })
                {
                    continue;
                }
                for keyword in &band.keywords {
                    let label = keyword.label().to_ascii_lowercase();
                    if expected.contains(&label) {
                        actual.insert(label);
                    }
                    if crate::is_basic_landwalk(*keyword) && expected.contains("landwalk") {
                        actual.insert("landwalk".into());
                    }
                }
            }
        }
    }
}

fn printed_leveler_keywords(line: &str) -> Option<Vec<np_card_program::artifacts::Keyword>> {
    let clause = line.split(" (").next()?;
    let mut words = clause
        .split(',')
        .map(|label| np_lowering_input::context::keyword_from_name(label.trim()))
        .collect::<Option<Vec<_>>>()?;
    words.sort();
    (!words.is_empty() && !words.windows(2).any(|pair| pair[0] == pair[1])).then_some(words)
}

/// The printed Airbend action is executable only with the exact draw
/// sibling and the same face's authorized target and permission.
fn closes_airbend_draw(
    record: &CardRecord,
    program: &CardProgram,
    ability: &AbilityDefinition,
    source: &AbilityIR,
    hooks: &KeywordDispatchHooks,
) -> bool {
    use np_lowering_input::context::LoweringContext;
    use np_card_program::artifacts::instruction::AirbendSubjects;

    let [
        airbend @ Operation::AirbendTargets {
            subjects: AirbendSubjects::Nonland,
        },
        Operation::Draw { amount: 1 },
    ] = ability.instructions.as_slice()
    else {
        return false;
    };
    if ability.kind != AbilityKind::Spell
        || ability.has_mode_shape()
        || ability.costs.is_some()
        || !ability.target_groups.is_empty()
    {
        return false;
    }
    let [effect, _] = source.effects.as_slice() else {
        return false;
    };
    let Some(effect) = effect.as_object() else {
        return false;
    };
    let Ok(ctx) = LoweringContext::new(record, program, 6).for_ability(source) else {
        return false;
    };
    (hooks.lower_exile_all)(
        &ctx.for_instruction(0),
        effect,
        &ability.targets,
        &mut Vec::new(),
    )
    .is_ok_and(|rebound| rebound == *airbend)
}

/// Numberless vanishing has the two counter triggers but does not give the
/// permanent entry counters. This form needs the separately authorized count
/// of creatures that the same face phased out.
fn closes_counted_hold_vanishing<'a>(
    record: &CardRecord,
    program: &CardProgram,
    ability: &AbilityDefinition,
    source: &AbilityIR,
    line: &str,
    abilities: &[AbilityDefinition],
    bound: &impl Fn(&AbilityDefinition) -> Option<(&'a AbilityIR, &'a str)>,
    hooks: &KeywordDispatchHooks,
) -> bool {
    use np_lowering_input::context::LoweringContext;
    use np_card_program::artifacts::{ObjectPredicate, TriggerEvent};
    use np_card_program::event_spec::{Cardinality, StepPlayer, Subscription};
    use np_game_types::turn::Step;
    use np_game_types::object::Zone;
    use serde_json::json;

    let action = |source: &AbilityIR, name: &str, event: &str| {
        source.active_zone == "battlefield"
            && source.event == event
            && source.target_schema.is_none()
            && source.cost_schema.is_none()
            && source.trigger_limit.is_none()
            && source.modes.is_empty()
            && source.handlers.is_empty()
            && source.key == format!("{}:{}", record.oracle_id, source.ability_id)
            && source.has_capability("counter.lifecycle.vanishing")
            && source.has_capability("counter.placement.quantity_replacement")
            && source.effects.as_slice()
                == [json!({"op":"fixed_self_counter_keyword_action",
                "action":name,"source":"$source","amount":1})]
    };
    let untargeted = |ability: &AbilityDefinition| {
        ability.targets.is_empty()
            && ability.target_groups.is_empty()
            && !ability.has_mode_shape()
            && ability.costs.is_none()
    };
    let Some(line_no) = source.source_line() else {
        return false;
    };
    const REMINDER: &str = concat!(
        "Vanishing (At the beginning of your upkeep, remove a time counter from this enchantment. ",
        "When the last is removed, sacrifice it.)",
    );
    let numberless_creature = line == concat!(
        "Vanishing (At the beginning of your upkeep, remove a time counter from this creature. ",
        "When the last is removed, sacrifice it.)",
    );
    if !(matches!(line, "Vanishing" | REMINDER) || numberless_creature)
        || source.ability_id != format!("trigger:front:n{line_no}")
        || !action(source, "vanishing_upkeep", "step.begin")
        || !untargeted(ability)
        || ability.instructions.as_slice()
            != [Operation::RemoveCounters {
                target: None,
                kind: CounterKind::Time,
                count: 1,
            }]
        || !matches!(&ability.kind, AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step { step: Step::Upkeep,
                    player: StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false },
                cardinality: Cardinality::EachMember,
                limit: None, intervening: Some(InterveningCondition::SourceCounterAtLeast { counter, minimum: 1 }),
            }),
        } if counter == "time")
    {
        return false;
    }

    let has_sacrifice = abilities.iter().any(|sacrifice| {
        let Some((original, printed_line)) = bound(sacrifice) else {
            return false;
        };
        original.source_line() == Some(line_no)
            && printed_line == line
            && original.ability_id == format!("{}:last-time-counter", source.ability_id)
            && action(original, "vanishing_sacrifice", "counter.removed")
            && untargeted(sacrifice)
            && sacrifice.instructions.as_slice() == [Operation::SacrificeSource]
            && matches!(&sacrifice.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::CounterRemoved { subject: SubjectRelation::Source, predicate,
                        counter: Some(counter), last_only: true, exile_source: false, owner_only: false },
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                }),
            } if counter == "time" && predicate == &ObjectPredicate {
                zones: vec![Zone::Battlefield], ..ObjectPredicate::default()
            })
    });
    if numberless_creature {
        use np_card_program::artifacts::quantity::{QueryDomain, QueryReduction};
        return has_sacrifice && abilities.iter().any(|producer| {
            let Some((entry_source, entry_line)) = bound(producer) else { return false };
            entry_line == "This creature enters with a time counter on it for each Island you control."
                && entry_source.has_capability("counter.producer.dynamic_self_entry")
                && matches!(&producer.kind, AbilityKind::Entry { rule: EntryRule::DynamicCounters {
                    counter: CounterKind::Time,
                    amount: AmountExpr::PublicQuery { quantity, .. },
                    coefficient: 1, offset: 0,
                }} if quantity.domain == QueryDomain::Battlefield
                    && quantity.reduction == QueryReduction::Count
                    && quantity.predicate.controller == np_card_program::artifacts::ControllerRelation::ContextController
                    && quantity.predicate.types_all == [np_card_program::artifacts::CardType::Land]
                    && quantity.predicate.subtypes_all == ["island"])
        });
    }
    has_sacrifice
        && abilities.iter().any(|producer| {
            let Some((original, _)) = bound(producer) else {
                return false;
            };
            let [effect] = original.effects.as_slice() else {
                return false;
            };
            let Some(effect) = effect.as_object() else {
                return false;
            };
            let Ok(ctx) = LoweringContext::new(record, program, 6).for_ability(original) else {
                return false;
            };
            untargeted(producer)
                && producer.kind
                    == (AbilityKind::Triggered {
                        event: TriggerEvent::SelfEnteredBattlefield,
                    })
                && producer.instructions.as_slice()
                    == [Operation::UntapAndHoldCreaturesWithTimeCounters]
                && (hooks.lower_phase_out_permanent)(
                    &ctx.for_instruction(0),
                    effect,
                    &producer.targets,
                    &mut Vec::new(),
                )
                .is_ok_and(|operation| {
                    operation == Operation::UntapAndHoldCreaturesWithTimeCounters
                })
        })
}

fn reconcile_compiled_action_keywords(
    record: &CardRecord,
    program: &CardProgram,
    face_id: &str,
    ability: &AbilityDefinition,
    source: &AbilityIR,
    line: &str,
    derivatives: &[TokenDefinition],
    expected: &BTreeSet<String>,
    actual: &mut BTreeSet<String>,
) {
    use np_card_program::artifacts::{ApnapAction, LibraryInstruction};

    let wants = |keyword: &str| expected.contains(keyword);
    if !wants("surveil") && !wants("goad") && !wants("mill") && !wants("proliferate") {
        return;
    }
    let printed = line.to_ascii_lowercase();
    for body in ability.all_instruction_bodies() {
        let _ = visit_instruction_paths(body, |_, op| {
            if wants("proliferate")
                && printed.starts_with("proliferate, then ")
                && source.has_capability("counter.producer.proliferate")
                && matches!(op, Operation::ProliferateThenPhaseOut)
            {
                actual.insert("proliferate".into());
            }
            if wants("surveil")
                && printed.contains("surveil x")
                && source.has_capability("library.surveil.fixed_controller")
                && source.has_capability("quantity_expression.public_query_effect_amount")
                && matches!(
                    op,
                    Operation::Library {
                        instruction: LibraryInstruction::SurveilControlledArtifacts
                            | LibraryInstruction::SurveilAttackedOpponents
                    }
                )
            {
                actual.insert("surveil".into());
            }
            if wants("goad") && printed.contains("goad ") && source.has_capability("combat.goad.fixed_instruction")
                && (matches!(op, Operation::GoadAttackTargets)
                        && matches!(ability.kind, AbilityKind::Triggered { event: np_card_program::artifacts::TriggerEvent::SelfAttacked })
                        && ability.target_groups == [np_card_program::artifacts::action_targets::TargetGroup::attack_history_creatures(false)]
                    || matches!(op, Operation::ChooseCardsApnap { selection }
                        if selection.action == (ApnapAction::CounterAttackChoice { goad: true })
                            && source.has_capability("choice.apnap.optional_counter_goad")))
            {
                actual.insert("goad".into());
            }
            let Operation::CreateToken { token, .. } = op else {
                return;
            };
            let Some(derivative) = derivatives.iter().find(|def| {
                &def.id == token
                    && def.parent_card == record.oracle_id
                    && def.parent_ability == ability.id
            }) else {
                return;
            };
            for child in &derivative.abilities {
                let Some(source_key) = child.id.strip_prefix(&format!("{token}:granted:")) else {
                    continue;
                };
                let mut sources = program
                    .abilities
                    .iter()
                    .filter(|ability| ability.key == source_key);
                let Some(granted) = sources.next() else {
                    continue;
                };
                if sources.next().is_some()
                    || resolved_heading_face_id(record, program, granted) != Some(face_id)
                    || granted.source_line() != source.source_line()
                    || granted.provenance["source_span"] != source.provenance["source_span"]
                    || granted.requires_arbiter
                    || granted.trust_level != "trusted"
                    || granted.provenance["granted_only"] != true
                    || !matches!(child.kind, AbilityKind::Triggered { .. })
                {
                    continue;
                }
                for child_body in child.all_instruction_bodies() {
                    let _ = visit_instruction_paths(child_body, |_, op| {
                        let keyword = match op {
                            Operation::Library {
                                instruction: LibraryInstruction::Surveil { count },
                            } if *count > 0
                                && printed.contains("surveil ")
                                && granted.has_capability("library.surveil.fixed_controller") =>
                            {
                                "surveil"
                            }
                            Operation::Library {
                                instruction: LibraryInstruction::Mill { count, .. },
                            } if *count > 0
                                && printed.contains("mill ")
                                && granted.has_capability("zone.mill.fixed") =>
                            {
                                "mill"
                            }
                            _ => return,
                        };
                        if wants(keyword) {
                            actual.insert(keyword.into());
                        }
                    });
                }
            }
        });
    }
}

fn is_source_entry_receipt(ability: &AbilityDefinition, condition: InterveningCondition) -> bool {
    matches!(&ability.kind, AbilityKind::Triggered { event }
    if matches!(event.subscriptions(), [sub]
        if sub.source == SourceRoster::Battlefield
            && sub.intervening == Some(condition)
            && matches!(sub.timing, Timing::Zone {
                transition: ZoneTiming::Enter, subject: SubjectRelation::Source, ..
            })))
}

fn reconcile_mechanic<'a>(
    ability: &AbilityDefinition,
    source: &AbilityIR,
    line: &str,
    same_face: &[AbilityDefinition],
    derivatives: &[TokenDefinition],
    bound: &impl Fn(&AbilityDefinition) -> Option<(&'a AbilityIR, &'a str)>,
    expected: &BTreeSet<String>,
    actual: &mut BTreeSet<String>,
) {
    let label = match &ability.kind {
        AbilityKind::Triggered { .. } if ability.is_recover_trigger()
            && source.active_zone == "graveyard"
            && recover_price_matches(ability, source, line) => "recover",
        AbilityKind::Entry {
            rule: EntryRule::DynamicCounters {
                counter: CounterKind::PlusOnePlusOne,
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                coefficient: 1,
                offset: 0,
            }
        } if line == "Ravenous (This creature enters with X +1/+1 counters on it. If X is 5 or more, draw a card when it enters.)" && source.has_capability("keyword.ravenous.entry_x_and_draw")
            && same_face.iter().any(|trigger| {
                trigger.instructions == [Operation::Draw { amount: 1 }]
                    && is_source_entry_receipt(trigger, InterveningCondition::RavenousEntry)
                    && bound(trigger).is_some_and(|(observer, observer_line)| {
                        observer_line == line && observer.source_line() == source.source_line()
                            && observer.has_capability("keyword.ravenous.entry_x_and_draw")
                    })
            }) => "ravenous",
        AbilityKind::Triggered { event } if matches!(event.subscriptions(), [sub]
            if sub.timing == Timing::increment_cast())
            && line == "Increment (Whenever you cast a spell, if the amount of mana you spent is greater than this creature's power or toughness, put a +1/+1 counter on this creature.)" && source.has_capability("counter.producer.increment")
            && ability.instructions == [Operation::AddSourceCounters {
                kind: CounterKind::PlusOnePlusOne, count: 1,
            }] => "increment",
        AbilityKind::Triggered { event } if matches!(event.subscriptions(), [sub]
            if sub.source == SourceRoster::Battlefield && matches!(sub.timing,
                Timing::Library { action: LibraryTiming::ExploringCreatureController, player: PlayerRelation::Controller }))
            && line.starts_with("Whenever a creature you control explores, ")
            && source.event == "creature.explores" && source.has_capability("trigger.event.creature_explores")
            && !ability.instructions.is_empty() => "explore",
        AbilityKind::Triggered { .. } if source.has_capability("hand.recruit.fixed_controller")
            && line.split(" (").next().is_some_and(|clause| {
                clause.ends_with(", recruit.") || clause.ends_with(", you recruit.")
            })
            && matches!(ability.instructions.as_slice(), [Operation::Sequence { body }]
                if matches!(body.as_slice(), [
                    Operation::Draw { amount: 1 },
                    Operation::SelectFromHand { instruction: HandSelection::RecruitDiscard { token } }
                ] if derivatives.iter().any(|def| &def.id == token && def.parent_ability == ability.id
                    && def.subtypes == ["human", "soldier"]
                    && def.card_types == [np_card_program::artifacts::CardType::Creature]
                    && def.colors == [np_card_program::artifacts::ManaColor::White]
                    && def.power == Some(1) && def.toughness == Some(1))))
            => "recruit",
        AbilityKind::Activated { activation } if activation.result == ActivationResult::Stack
            && source.has_capability("activation.blight.fixed")
            && !ability.instructions.is_empty()
            && ability.costs.as_ref().is_some_and(|price| {
                let Some((printed_cost, _)) = line.split_once(": ") else { return false };
                let mut terms = printed_cost.split(", ").filter(|term| term.starts_with("Blight "));
                let Some(amount) = terms.next().and_then(|term| printed_number(term, "Blight ")) else { return false };
                terms.next().is_none()
                    && price.objects.iter().any(|obj| matches!(obj, ObjectCost::Blight { amount: typed, .. } if *typed == amount))
            }) => "blight",
        _ => return,
    };
    if expected.contains(label) {
        actual.insert(label.to_owned());
    }
}

fn recover_price_matches(ability: &AbilityDefinition, source: &AbilityIR, line: &str) -> bool {
    match ability.instructions.as_slice() {
        [Operation::OfferOptionalManaPayment { price, .. }] => {
            line.strip_prefix("Recover ").and_then(|clause| clause.split_once(" ("))
                .and_then(|(printed, _)| np_lower_costs::costs::parse_printed_mana_cost(Some(printed)).ok())
                .is_some_and(|(printed, complex)| printed == *price && complex.is_empty())
                && source.has_capability("keyword.recover.fixed_mana")
        }
        [Operation::OfferOptionalPayment { cost: np_card_program::artifacts::instruction::OptionalPaymentCost::PayHalfCurrentLifeRoundedUp, .. }] => {
            line.starts_with("Recover—Pay half your life, rounded up.")
                && source.has_capability("keyword.recover.half_current_life")
        }
        _ => false,
    }
}

pub fn exact_span(source: &AbilityIR, text: &str, length: usize) -> bool {
    let Some(line) = source.source_line().and_then(|n| n.checked_sub(1)) else {
        return false;
    };
    let begin = text
        .split_inclusive('\n')
        .take(line as usize)
        .map(|line| line.chars().count())
        .sum::<usize>();
    let span = &source.provenance["source_span"];
    span["start"].as_u64() == Some(begin as u64)
        && span["end"].as_u64() == Some((begin + length) as u64)
}

fn caption(line: &str) -> Option<(&str, &str)> {
    let (name, body) = line.split_once(" — ")?;
    (!name.is_empty() && name.trim() == name && !body.is_empty() && body.trim_start() == body)
        .then_some((name, body))
}

/// Bind printed trigger or choose-one spell captions through their executable source span.
fn reconcile_trigger_captions(
    text: &str,
    line: &str,
    ability: &AbilityDefinition,
    source: &AbilityIR,
    expected: &BTreeSet<String>,
    actual: &mut BTreeSet<String>,
) {
    let triggered = matches!(ability.kind, AbilityKind::Triggered { .. })
        && source.active_zone == "battlefield";
    let modal_spell = matches!(ability.kind, AbilityKind::Spell)
        && source.event == "resolve"
        && source.active_zone == "stack"
        && !ability.modes.is_empty();
    if !(triggered || modal_spell)
        || source.trust_level != "trusted"
        || source.requires_arbiter
        || source.template_id().is_none()
    {
        return;
    }
    if ability.modes.is_empty() {
        let Some((label, body)) = caption(line) else {
            return;
        };
        if line.starts_with('•')
            || source.effects.is_empty()
            || ability.instructions.is_empty()
            || !["When ", "Whenever ", "At "]
                .iter()
                .any(|prefix| body.starts_with(*prefix))
            || !exact_span(source, text, line.chars().count())
        {
            return;
        }
        let label = label.to_ascii_lowercase();
        if expected.contains(&label) {
            actual.insert(label);
        }
        return;
    }
    if !line.to_ascii_lowercase().ends_with("choose one —")
        || !ability.instructions.is_empty()
        || ability.effective_mode_bounds() != Some((1, 1))
        || ability.allow_repeat_modes
    {
        return;
    }
    let Some(header) = source.source_line() else {
        return;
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
                    .map(|line| 1 + line.chars().count())
                    .sum::<usize>(),
        )
    {
        return;
    }
    let Some(schema) = source.target_schema.as_ref() else {
        return;
    };
    if schema["mode_count"].as_u64() != Some(1)
        || schema["modes"].as_object().map(|modes| modes.len()) != Some(bullets.len())
    {
        return;
    }
    let mut labels = BTreeSet::new();
    for (i, (mode, bullet)) in ability.modes.iter().zip(bullets).enumerate() {
        let Some((label, _)) = bullet.strip_prefix("• ").and_then(caption) else {
            return;
        };
        let label = label.to_ascii_lowercase();
        if usize::from(mode.id.0) != i
            || mode.instructions.is_empty()
            || !schema["modes"]
                .get(format!("mode_{}", i + 1).as_str())
                .and_then(|mode| mode.get("effects"))
                .and_then(Value::as_array)
                .is_some_and(|effects| !effects.is_empty())
            || !expected.contains(&label)
            || !labels.insert(label)
        {
            return;
        }
    }
    actual.extend(labels);
}

fn doubles_named_counters(ability: &AbilityDefinition, source: &AbilityIR, line: &str) -> bool {
    if !source.has_capability("counter.producer.named_doubling") {
        return false;
    }
    let clause = line.split(" (").next().unwrap_or(line).to_ascii_lowercase();
    if !clause.split_ascii_whitespace().any(|word| word == "double") {
        return false;
    }
    ability.all_instruction_bodies().any(|body| {
        let mut witnessed = false;
        let valid = visit_instruction_paths(body, |_, operation| {
            witnessed |= matches!(
                operation,
                Operation::DoubleEnchantedPlusCounters
                    | Operation::DoubleCountersOnSet { .. }
                    | Operation::DoubleCountersOnTargets { .. }
            );
        });
        valid.is_ok() && witnessed
    })
}

fn creates_bound_modal_role(
    record: &CardRecord,
    ability: &AbilityDefinition,
    source: &AbilityIR,
    derivatives: &[TokenDefinition],
) -> bool {
    use np_card_program::artifacts::projection::DerivativeAbilityKind;
    use np_lower_tokens::tokens::{parse_create_role_token_spec, roles::role_creation};

    if !ability.has_mode_shape() || !source.has_capability("token.creation.predefined_role") {
        return false;
    }
    derivatives.iter().any(|token| {
        if token.parent_card != record.oracle_id || token.parent_ability != ability.id
            || token.subtypes != ["aura", "role"]
            || DerivativeAbilityKind::RoleModifier.child_index(token, "").is_none()
        {
            return false;
        }
        let Some((Some(mode), root)) = DerivativeAbilityKind::role_creator_address(ability, &token.id)
        else { return false; };
        let Some(node) = role_creation(source, Some(mode), root) else { return false; };
        node["name"].as_str() == Some(token.name.as_str())
            && parse_create_role_token_spec(node, 6)
                .is_ok_and(|spec| spec.aura_target_ref == "$target.0")
    })
}

pub(super) fn creates_bound_role(
    record: &CardRecord,
    ability: &AbilityDefinition,
    source: &AbilityIR,
    line: &str,
    derivatives: &[TokenDefinition],
) -> bool {
    source.has_capability("token.creation.predefined_role")
        && ability.instructions.iter().any(|operation| {
            use np_card_program::artifacts::projection::DerivativeAbilityKind;
            let token = match operation {
                Operation::CreateAttachedRoleToken { token, target: 0 } => token,
                Operation::CreateAttachedRoleToken { token, target: 1 }
                    if np_lower_tokens::tokens::roles::has_grouped_wicked_role(source)
                        && DerivativeAbilityKind::role_creator_address(ability, token)
                            == Some((None, 1)) =>
                {
                    token
                }
                Operation::CreateRoleOnSource { token }
                    if DerivativeAbilityKind::role_creator_address(ability, token)
                        == Some((None, 0)) =>
                {
                    token
                }
                _ => return false,
            };
            derivatives.iter().any(|def| {
                &def.id == token
                    && def.parent_card == record.oracle_id
                    && def.parent_ability == ability.id
                    && def.subtypes == ["aura", "role"]
                    && !def.abilities.is_empty()
                    && line.contains(&format!("{} Role token attached to ", def.name))
            })
        })
}

fn bound_source<'a>(
    record: &CardRecord,
    program: &'a CardProgram,
    face_id: &str,
    text: &'a str,
    id: &str,
) -> Option<(&'a AbilityIR, &'a str)> {
    if id.is_empty() {
        return None;
    }
    let mut sources = program.abilities.iter().filter(|source| source.key == id);
    let source = sources.next()?;
    if sources.next().is_some()
        || resolved_heading_face_id(record, program, source) != Some(face_id)
    {
        return None;
    }
    let index = source.source_line()?.checked_sub(1)? as usize;
    Some((source, text.lines().nth(index)?.trim()))
}

fn room_manifest_dread(
    record: &CardRecord,
    program: &CardProgram,
    ability: &AbilityDefinition,
    source: &AbilityIR,
    line: &str,
) -> bool {
    use np_lowering_input::context::LoweringContext;
    use np_lower_layouts::layouts_extra::{EVENT_ROOM_DOOR_UNLOCKED, lower_room_unlock_trigger};
    use np_card_program::artifacts::TriggerEvent;

    if record.layout != "split"
        || source.event != EVENT_ROOM_DOOR_UNLOCKED
        || source.target_schema.is_some()
        || !ability.targets.is_empty()
        || !ability.target_groups.is_empty()
        || ability.has_mode_shape()
        || !source.has_capability("keyword_action.manifest.card")
        || !source.has_capability("keyword_action.manifest_dread")
    {
        return false;
    }
    let (count, compiled) = match line.strip_prefix("When you unlock this door, manifest dread") {
        Some(".") => (None, Operation::ManifestDread),
        Some(", then put a +1/+1 counter on that creature.") => {
            (Some(1), Operation::ManifestDreadWithCounters { count: 1 })
        }
        Some(", then put three +1/+1 counters on that creature.") => {
            (Some(3), Operation::ManifestDreadWithCounters { count: 3 })
        }
        _ => return false,
    };
    let mut effect = serde_json::json!({
        "op": "manifest_card", "mode": "dread", "player": "$controller"
    });
    if let Some(count) = count {
        if !source.has_capability("keyword_action.manifest.result_counters") {
            return false;
        }
        effect["manifest_result_counters"] = serde_json::json!({"schema_version":1,"count":count});
    }
    let ctx = LoweringContext::new(record, program, 6);
    source.effects == [effect]
        && ability.instructions == [compiled]
        && matches!(
            lower_room_unlock_trigger(&ctx, source),
            Ok(Some(kind @ AbilityKind::Triggered { event: TriggerEvent::SelfRoomUnlocked { door: Some(_) } }))
                if kind == ability.kind
        )
}

fn printed_boast_cost(line: &str, source: &AbilityIR) -> bool {
    let Some((price, body)) = line
        .strip_prefix("Boast — ")
        .and_then(|clause| clause.split_once(": "))
    else {
        return false;
    };
    !price.is_empty()
        && !body.is_empty()
        && source.handlers.iter().any(|handler| {
            handler.get("handler_id").and_then(Value::as_str)
                == Some("activation.catalog.pinned.v1")
                && handler["ability"]["boast"].as_bool() == Some(true)
                && handler["ability"]["cost_text"].as_str() == Some(price)
        })
}

fn printed_number(line: &str, prefix: &str) -> Option<u32> {
    let tail = line.strip_prefix(prefix)?;
    let token = match tail.split_once(" (") {
        Some((number, reminder))
            if reminder
                .strip_suffix(')')
                .is_some_and(|text| !text.is_empty()) =>
        {
            number
        }
        Some(_) => return None,
        None => tail,
    };
    let amount = token.parse::<u32>().ok()?;
    (amount > 0 && token == amount.to_string()).then_some(amount)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::{from_value, json};

    fn closure_rule(
        id: &str,
        kind: AbilityKind,
        instructions: Vec<Operation>,
    ) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind,
            instructions,
            targets: vec![],
            target_groups: vec![],
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
        }
    }

    #[test]
    fn ripple_keyword_requires_the_bound_cast_trigger_count_and_face_line() {
        use np_card_program::artifacts::{TriggerEvent, instruction::TopLibraryCast};

        let mut record: CardRecord = from_value(json!({
            "oracle_id":"ripple-proof", "name":"Ripple Fixture", "layout":"normal",
            "type_line":"Instant", "oracle_text":"Ripple 4 (Reminder text.)",
        })).unwrap();
        let mut program: CardProgram = from_value(json!({
            "oracle_id":record.oracle_id, "faces":[{"face_id":"front"}],
            "abilities":[{
                "key":"ripple-proof:trigger:front:n1","ability_id":"trigger:front:n1","face_id":"front",
                "event":"spell.cast","active_zone":"stack","provenance":{"source_span":{"line":1}},
                "event_condition":{"all":[
                    {"field":"controller","op":"eq","value":"$source.controller"},
                    {"field":"card","op":"eq","value":"$source.ref"}
                ]},
                "capability_dependencies":["keyword.ripple.fixed_count","trigger.effect.fixed_event",
                    "trigger.event.normalized_spell_cast","trigger.placement.apnap"],
                "effects":[{"op":"choose_objects","player":"$controller",
                    "cast_snapshot":"$context.ripple_cast_snapshot","ripple":{"count":4,"schema_version":1}}]
            }],
        })).unwrap();
        let mut native = closure_rule(&program.abilities[0].key,
            AbilityKind::Triggered { event: TriggerEvent::SelfSpellCast },
            vec![Operation::CastFromTopLibrary { plan: TopLibraryCast::RevealFourSharedName }]);
        let expected = BTreeSet::from(["ripple".into()]);
        let closes = |record: &CardRecord, program: &CardProgram, native: &AbilityDefinition| {
            let mut actual = BTreeSet::new();
            let mut hooks = crate::noop_hooks();
        hooks.top_library_cast_plan = |src| {
            (src.event == "spell.cast"
                && src.active_zone == "stack"
                && !src.capability_dependencies.is_empty())
                .then_some(np_card_program::artifacts::instruction::TopLibraryCast::RevealFourSharedName)
        };
        reconcile(record, program, "front", "front", std::slice::from_ref(native), &[], &expected, &mut actual, &hooks);
            actual == expected
        };
        assert!(closes(&record, &program, &native));
        record.oracle_text = "Ripple 40 (Reminder text.)".into();
        assert!(!closes(&record, &program, &native));
        record.oracle_text = "Draw a card.\nRipple 4 (Reminder text.)".into();
        assert!(!closes(&record, &program, &native));
        program.abilities[0].provenance["source_span"]["line"] = json!(2);
        assert!(!closes(&record, &program, &native));
        program.abilities[0].ability_id = "trigger:front:n2".into();
        program.abilities[0].key = "ripple-proof:trigger:front:n2".into();
        native.id = program.abilities[0].key.clone();
        assert!(closes(&record, &program, &native));
        native.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        assert!(!closes(&record, &program, &native));
    }

    #[test]
    fn airbend_keyword_requires_the_bound_exile_permission_and_draw() {
        use np_lowering_input::context::LoweringContext;
        use np_card_program::artifacts::instruction::AirbendSubjects;
        let record: CardRecord = from_value(json!({
            "oracle_id":"airbend-closure", "name":"Airbend Draw Fixture", "layout":"normal",
            "type_line":"Instant", "oracle_text":"Airbend target nonland permanent.\nDraw a card.",
        }))
        .unwrap();
        let mut program: CardProgram = from_value(json!({
            "oracle_id":record.oracle_id, "faces":[{"face_id":"front","oracle_text":record.oracle_text}],
            "abilities":[{
                "key":"airbend-closure:spell:front","ability_id":"spell:front","face_id":"front",
                "event":"resolve","active_zone":"stack","provenance":{"source_span":{"line":1}},
                "capability_dependencies":[
                    "casting.lifecycle.airbend_exile_incarnation","keyword_action.airbend_targeted_permanent_set",
                    "target.revalidate_resolution","zone.change.destination_replacement","zone.move.fixed_public_set"
                ],
                "target_schema":{"categories":["permanent"],"count":1,"types_none":["land"],"zones":["battlefield"]},
                "effects":[{"op":"exile_all","airbend_selected_permanents":4,"cards":"$targets"},
                    {"op":"draw","count":1,"player":"$controller","private":true}],
            }],
        })).unwrap();
        let source = &program.abilities[0];
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(source)
            .unwrap();
        let mut ability = closure_rule(
            &source.key,
            AbilityKind::Spell,
            vec![
                Operation::AirbendTargets {
                    subjects: AirbendSubjects::Nonland,
                },
                Operation::Draw { amount: 1 },
            ],
        );
        ability.targets = vec![np_card_program::artifacts::TargetRequirement::Object {
            predicate: np_card_program::artifacts::ObjectPredicate {
                zones: vec![np_game_types::object::Zone::Battlefield],
                types_none: vec![np_card_program::artifacts::CardType::Land],
                ..Default::default()
            },
        }];
        let _ = ctx;
        let mut hooks = crate::noop_hooks();
        hooks.lower_exile_all = |ctx, effect, targets, _| {
            let source_ok = ctx.program.abilities.first().is_some_and(|a| {
                a.has_capability("casting.lifecycle.airbend_exile_incarnation")
                    && a.has_capability("keyword_action.airbend_targeted_permanent_set")
                    && a.provenance["source_span"]["line"] == 1
            });
            if source_ok
                && targets.len() == 1
                && effect.get("airbend_selected_permanents") == Some(&json!(4))
            {
                Ok(Operation::AirbendTargets {
                    subjects: AirbendSubjects::Nonland,
                })
            } else {
                Err(np_lowering_input::context::LoweringError::native("not airbend"))
            }
        };
        let supports = |program: &CardProgram, ability: &AbilityDefinition| {
            let mut actual = BTreeSet::new();
            reconcile(
                &record,
                program,
                "front",
                "front",
                std::slice::from_ref(ability),
                &[],
                &BTreeSet::from(["airbend".into()]),
                &mut actual,
                &hooks,
            );
            actual.contains("airbend")
        };
        assert!(supports(&program, &ability));
        let mut wrong_body = ability.clone();
        wrong_body.instructions[0] = Operation::Exile { target: 0 };
        assert!(!supports(&program, &wrong_body));
        wrong_body = ability.clone();
        wrong_body.instructions.pop();
        assert!(!supports(&program, &wrong_body));
        let mut wrong_line = program.clone();
        wrong_line.abilities[0].provenance["source_span"]["line"] = json!(2);
        assert!(!supports(&wrong_line, &ability));
        program.abilities[0]
            .capability_dependencies
            .retain(|cap| cap != "casting.lifecycle.airbend_exile_incarnation");
        assert!(!supports(&program, &ability));
    }

    #[test]
    fn numberless_vanishing_requires_both_same_face_triggers_and_counted_hold() {
        use np_lowering_input::context::LoweringContext;
        let text = concat!(
            "When this enchantment enters, untap all creatures, then those creatures phase out ",
            "until this enchantment leaves the battlefield. Put a time counter on this enchantment ",
            "for each creature that phased out this way.\nVanishing",
        );
        let record: CardRecord = from_value(json!({
            "oracle_id":"counted-hold-closure", "name":"Counted Hold Fixture", "layout":"normal",
            "type_line":"Enchantment","oracle_text":text,
        }))
        .unwrap();
        let mut program: CardProgram = from_value(json!({
            "oracle_id":record.oracle_id, "faces":[{"face_id":"front","oracle_text":text}],
            "abilities":[{
                "key":"counted-hold-closure:trigger:front:n1","ability_id":"trigger:front:n1",
                "face_id":"front","event":"permanent.enter.self","active_zone":"battlefield",
                "provenance":{"source_span":{"line":1}},
                "coverage":["current_ability_fragment_required"],
                "capability_dependencies":[
                    "counter.placement.quantity_replacement","counter.producer.fixed_effect",
                    "permanent.phasing.fixed_phase_out","permanent.phasing.untap_creature_set_until_battlefield_departure",
                    "permanent.phasing.until_battlefield_departure","permanent.tap_state.fixed_set",
                    "trigger.effect.fixed_event","trigger.event.normalized_zone_change",
                    "trigger.placement.apnap","untap.phasing.keyword",
                ],
                "effects":[{"op":"phase_out_permanent","schema_version":11,"subject":"untap_and_count_held_creatures"}],
            },{
                "key":"counted-hold-closure:trigger:front:n2","ability_id":"trigger:front:n2",
                "face_id":"front","event":"step.begin","active_zone":"battlefield",
                "provenance":{"source_span":{"line":2}},
                "coverage":["current_ability_fragment_required","intervening_condition","fixed_public_state_intervening_condition"],
                "capability_dependencies":["counter.lifecycle.vanishing","counter.placement.quantity_replacement"],
                "event_condition":{"all":[
                    {"field":"player","op":"eq","value":"$source.controller"},
                    {"field":"step","op":"eq","value":"upkeep"},
                    {"condition":{"amount":1,"counter_name":"time","kind":"source_counter_at_least","schema_version":1},
                        "field":"fixed_public_state_condition","op":"truthy","value":true},
                ]},
                "effects":[{"op":"fixed_self_counter_keyword_action","action":"vanishing_upkeep","source":"$source","amount":1}],
            },{
                "key":"counted-hold-closure:trigger:front:n2:last-time-counter","ability_id":"trigger:front:n2:last-time-counter",
                "face_id":"front","event":"counter.removed","active_zone":"battlefield",
                "provenance":{"source_span":{"line":2}},
                "coverage":["current_ability_fragment_required"],
                "capability_dependencies":["counter.lifecycle.vanishing","counter.placement.quantity_replacement"],
                "event_condition":{"all":[
                    {"field":"card","op":"eq","value":"$source.ref"},
                    {"field":"counter","op":"eq","value":"time"},
                    {"field":"counter_before","op":"gt","value":0},
                    {"field":"counter_after","op":"eq","value":0},
                ]},
                "effects":[{"op":"fixed_self_counter_keyword_action","action":"vanishing_sacrifice","source":"$source","amount":1}],
            }],
        })).unwrap();
        let bodies = [
            Operation::UntapAndHoldCreaturesWithTimeCounters,
            Operation::RemoveCounters {
                target: None,
                kind: CounterKind::Time,
                count: 1,
            },
            Operation::SacrificeSource,
        ];
        let abilities: Vec<_> = program
            .abilities
            .iter()
            .zip(bodies)
            .map(|(source, op)| {
                let ctx = LoweringContext::new(&record, &program, 6)
                    .for_ability(source)
                    .unwrap();
                let trigger_hooks = np_lower_triggers::TriggerHooks {
                    is_departing_creature_token_result: |_, _| false,
                    has_source_death_power: |_| false,
                    lower_source_death_power_trigger: |_, _| {
                        Err(np_lowering_input::context::LoweringError::native("noop"))
                    },
                    try_lower_die_token_trigger: |_, _| Ok(None),
                    lower_first_draw_reveal_trigger: |_, _| {
                        Err(np_lowering_input::context::LoweringError::native("noop"))
                    },
                    haunt_pair_count: |_, _| 0,
                    is_enlist_event: |_| false,
                    lower_enlist_trigger: |_, _| {
                        Err(np_lowering_input::context::LoweringError::native("noop"))
                    },
                    top_library_cast_plan: |_| None,
                    damaged_death_reanimation: |_, _| Ok(false),
                    is_turned_face_up_creature_growth: |_| false,
                    optional_main_phase_land_mana: |_| false,
                    matches_tapped_creature_end_step: |_| false,
                };
                let kind = np_lower_triggers::lower_trigger(&ctx, source, &trigger_hooks)
                    .unwrap()
                    .unwrap();
                closure_rule(&source.key, kind, vec![op])
            })
            .collect();
        let mut hooks = crate::noop_hooks();
        hooks.lower_phase_out_permanent = |ctx, _, _, _| {
            if ctx.program.abilities.first().is_some_and(|a| {
                a.has_capability("permanent.phasing.until_battlefield_departure")
            }) {
                Ok(Operation::UntapAndHoldCreaturesWithTimeCounters)
            } else {
                Err(np_lowering_input::context::LoweringError::native("missing phasing cap"))
            }
        };
        let supports = |program: &CardProgram, abilities: &[AbilityDefinition]| {
            let mut actual = BTreeSet::new();
            reconcile(
                &record,
                program,
                "front",
                "front",
                abilities,
                &[],
                &BTreeSet::from(["vanishing".into()]),
                &mut actual,
                &hooks,
            );
            actual.contains("vanishing")
        };
        assert!(supports(&program, &abilities));
        // A separate dynamic entry rule supplies time counters for a creature
        // with the two printed numberless Vanishing triggers.
        use np_card_program::artifacts::{CardType, ControllerRelation, ObjectPredicate};
        use np_card_program::artifacts::quantity::{ObjectRead, QueryDomain, QueryQuantity, QueryReduction};
        use np_game_types::object::Zone;
        let mut island_record = record.clone();
        island_record.type_line = "Creature — Illusion".into();
        island_record.oracle_text = concat!(
            "This creature enters with a time counter on it for each Island you control.\n",
            "Vanishing (At the beginning of your upkeep, remove a time counter from this creature. ",
            "When the last is removed, sacrifice it.)",
        ).into();
        let mut island_program = program.clone();
        island_program.faces[0].oracle_text.clone_from(&island_record.oracle_text);
        island_program.abilities[0].capability_dependencies =
            vec!["counter.producer.dynamic_self_entry".into()];
        let mut island_abilities = abilities.clone();
        let quantity = |controller| AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], controller,
                    types_all: vec![CardType::Land], subtypes_all: vec!["island".into()],
                    ..Default::default()
                },
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        };
        let entry = |controller| AbilityKind::Entry { rule: EntryRule::DynamicCounters {
            counter: CounterKind::Time, amount: quantity(controller), coefficient: 1, offset: 0,
        }};
        island_abilities[0].kind = entry(ControllerRelation::ContextController);
        island_abilities[0].instructions.clear();
        let check_islands = |abilities: &[AbilityDefinition]| {
            let mut actual = BTreeSet::new();
            reconcile(&island_record, &island_program, "front", "front", abilities, &[],
                &BTreeSet::from(["vanishing".into()]), &mut actual, &crate::noop_hooks());
            actual.contains("vanishing")
        };
        assert!(check_islands(&island_abilities));
        island_abilities[0].kind = entry(ControllerRelation::Any);
        assert!(!check_islands(&island_abilities));

        assert!(!supports(&program, &abilities[1..]));
        assert!(!supports(&program, &abilities[..2]));
        let mut wrong_line = program.clone();
        wrong_line.abilities[2].provenance["source_span"]["line"] = json!(1);
        assert!(!supports(&wrong_line, &abilities));
        let wrong_face = np_lowering_input::input::FaceIR {
            face_id: "back".into(),
            oracle_text: text.into(),
            ..Default::default()
        };
        program.faces.push(wrong_face);
        let mut mixed = program.clone();
        mixed.abilities[2].face_id = Some("back".into());
        assert!(!supports(&mixed, &abilities));
        program.abilities[0]
            .capability_dependencies
            .retain(|cap| cap != "permanent.phasing.until_battlefield_departure");
        assert!(!supports(&program, &abilities));
    }

    #[test]
    fn saddle_keyword_requires_exact_bound_face_amount_and_stack_operation() {
        let record: CardRecord = from_value(json!({
            "faces": [
                {"face_id":"front","oracle_text":"Saddle 7"},
                {"face_id":"back","oracle_text":"Flying\nSaddle 3 (Tap other creatures.)"}
            ]
        }))
        .unwrap();
        let mut program: CardProgram = from_value(json!({
            "faces": [{"face_id":"front"},{"face_id":"back"}],
            "abilities": [{
                "key":"mount",
                "event":"activate",
                "face_id":"back",
                "active_zone":"battlefield",
                "capability_dependencies":["activation.saddle.fixed_power"],
                "provenance":{"source_span":{"line":2}}
            }]
        }))
        .unwrap();
        let mut rule: AbilityDefinition = from_value(json!({
            "id":"mount",
            "kind":{
                "kind":"activated",
                "activation":{
                    "access":"battlefield_controller",
                    "timing":"sorcery",
                    "cost": {"mana":{"generic":0,"colored":[0,0,0,0,0,0]},"tap_source":false,"sacrifice_source":false},
                    "result":{"kind":"stack"},
                    "requirements":{"saddle_threshold":3}
                }
            },
            "targets":[],
            "instructions":[{"op":"become_saddled"}]
        })).unwrap();
        let check = |program: &CardProgram, face_id, rule: &AbilityDefinition| {
            let mut actual = BTreeSet::new();
            reconcile(
                &record,
                program,
                "front",
                face_id,
                std::slice::from_ref(rule),
                &[],
                &BTreeSet::from(["saddle".into()]),
                &mut actual,
                &crate::noop_hooks(),
            );
            actual.contains("saddle")
        };
        assert!(check(&program, "back", &rule));
        assert!(!check(&program, "front", &rule));
        let mut wrong_line = program.clone();
        wrong_line.abilities[0].provenance["source_span"]["line"] = json!(1);
        assert!(!check(&wrong_line, "back", &rule));
        program.abilities.push(program.abilities[0].clone());
        assert!(!check(&program, "back", &rule));
        program.abilities.pop();
        let AbilityKind::Activated { activation } = &mut rule.kind else {
            unreachable!()
        };
        activation.requirements.saddle_threshold = Some(7);
        assert!(!check(&program, "back", &rule));
        let AbilityKind::Activated { activation } = &mut rule.kind else {
            unreachable!()
        };
        activation.requirements.saddle_threshold = Some(3);
        rule.instructions.clear();
        assert!(!check(&program, "back", &rule));
    }

    #[test]
    fn counter_doubling_requires_executable_doubling_under_the_printed_clause() {
        let source = AbilityIR {
            capability_dependencies: vec!["counter.producer.named_doubling".into()],
            ..Default::default()
        };
        let mut ability = crate::make_ability(
            "upkeep".into(),
            AbilityKind::Triggered {
                event: np_card_program::artifacts::TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![Operation::DoubleEnchantedPlusCounters],
            None,
            vec![],
            None,
        );
        let line = "When this enters, double the number of +1/+1 counters on enchanted creature.";
        assert!(doubles_named_counters(&ability, &source, line));
        assert!(!doubles_named_counters(
            &ability,
            &source,
            "Put a +1/+1 counter on it."
        ));
        assert!(!doubles_named_counters(
            &ability,
            &AbilityIR::default(),
            line
        ));
        ability.instructions = vec![Operation::Draw { amount: 1 }];
        assert!(!doubles_named_counters(&ability, &source, line));
    }

    #[test]
    fn spell_ascend_keyword_requires_ordered_blessing_and_both_effect_branches() {
        let record: CardRecord = from_value(json!({
            "oracle_text": "Ascend (If you control ten or more permanents, you get the city's blessing for the rest of the game.)"
        })).unwrap();
        let program: CardProgram = from_value(json!({
            "faces":[{"face_id":"front"}],
            "abilities":[{
                "key":"spell",
                "face_id":"front",
                "capability_dependencies":["player.designation.citys_blessing"],
                "provenance":{"source_span":{"line":1}}
            }]
        }))
        .unwrap();
        let mut spell = crate::make_ability(
            "spell".into(),
            AbilityKind::Spell,
            vec![],
            vec![
                Operation::SpellAscend,
                Operation::Conditional {
                    condition: EffectCondition::PublicCondition(
                        PublicCondition::ControllerHasCitysBlessing,
                    ),
                    then_body: vec![Operation::Draw { amount: 3 }],
                    else_body: vec![Operation::Draw { amount: 2 }],
                },
            ],
            None,
            vec![],
            None,
        );
        let check = |spell: &AbilityDefinition| {
            let mut actual = BTreeSet::new();
            reconcile(
                &record,
                &program,
                "front",
                "front",
                std::slice::from_ref(spell),
                &[],
                &BTreeSet::from(["ascend".into()]),
                &mut actual,
                &crate::noop_hooks(),
            );
            actual.contains("ascend")
        };
        assert!(check(&spell));
        spell.instructions.swap(0, 1);
        assert!(!check(&spell));
        spell.instructions.swap(0, 1);
        let Operation::Conditional { else_body, .. } = &mut spell.instructions[1] else {
            unreachable!()
        };
        else_body.clear();
        assert!(!check(&spell));
    }

    #[test]
    fn tribute_keyword_needs_same_face_declined_entry_receipt_and_printed_amount() {
        use np_card_program::artifacts::{ObjectPredicate, TriggerEvent};
        use np_card_program::event_spec::{Cardinality, Subscription};
        use np_game_types::object::Zone;

        let record: CardRecord = from_value(json!({
            "oracle_text": "Tribute 2\nWhen this creature enters, if tribute wasn't paid, draw a card."
        })).unwrap();
        let program: CardProgram = from_value(json!({
            "faces":[{"face_id":"front"}],
            "abilities":[
                {"key":"entry","face_id":"front","capability_dependencies":["counter.producer.tribute_entry"],
                 "provenance":{"source_span":{"line":1}}},
                {"key":"trigger","face_id":"front","event":"permanent.enter.self",
                 "capability_dependencies":["counter.producer.tribute_entry"],
                 "provenance":{"source_span":{"line":2}}}
            ]
        })).unwrap();
        let mut entry = crate::make_ability(
            "entry".into(),
            AbilityKind::Entry {
                rule: EntryRule::Tribute {
                    amount: 2,
                    link_id: "tribute".into(),
                },
            },
            vec![],
            vec![],
            None,
            vec![],
            None,
        );
        let mut trigger = crate::make_ability(
            "trigger".into(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..Default::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::TributeUnpaid),
                }),
            },
            vec![],
            vec![Operation::Draw { amount: 1 }],
            None,
            vec![],
            None,
        );
        let check = |abilities: &[AbilityDefinition]| {
            let mut actual = BTreeSet::new();
            reconcile(
                &record,
                &program,
                "front",
                "front",
                abilities,
                &[],
                &BTreeSet::from(["tribute".into()]),
                &mut actual,
                &crate::noop_hooks(),
            );
            actual.contains("tribute")
        };
        assert!(check(&[entry.clone(), trigger.clone()]));
        assert!(!check(std::slice::from_ref(&entry)));
        let AbilityKind::Entry {
            rule: EntryRule::Tribute { amount, .. },
        } = &mut entry.kind
        else {
            unreachable!()
        };
        *amount = 3;
        assert!(!check(&[entry.clone(), trigger.clone()]));
        let AbilityKind::Entry {
            rule: EntryRule::Tribute { amount, .. },
        } = &mut entry.kind
        else {
            unreachable!()
        };
        *amount = 2;
        let AbilityKind::Triggered {
            event: TriggerEvent::Subscription(subscription),
        } = &mut trigger.kind
        else {
            unreachable!()
        };
        subscription.intervening = None;
        assert!(!check(&[entry, trigger]));
    }

    #[test]
    fn caption_requires_exact_source_span_and_executable_body() {
        use np_card_program::artifacts::TriggerEvent;

        let text = "First strike\nResearch — When this enters, draw a card.";
        let line = text.lines().nth(1).unwrap();
        let mut source = AbilityIR {
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            effects: vec![json!({"op":"draw","count":1})],
            provenance: json!({"template_id":"fixed-typed-event-effect-v1","source_span":{
                "line":2, "start":13, "end":text.chars().count()
            }}),
            ..Default::default()
        };
        let mut trigger = crate::make_ability(
            "trigger".into(),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![Operation::Draw { amount: 1 }],
            None,
            vec![],
            None,
        );
        let check = |source: &AbilityIR, trigger: &AbilityDefinition| {
            let mut actual = BTreeSet::new();
            reconcile_trigger_captions(
                text,
                line,
                trigger,
                source,
                &BTreeSet::from(["research".into()]),
                &mut actual,
            );
            actual.contains("research")
        };
        assert!(check(&source, &trigger));
        source.trust_level = "untrusted".into();
        assert!(!check(&source, &trigger));
        source.trust_level = "trusted".into();
        source.requires_arbiter = true;
        assert!(!check(&source, &trigger));
        source.requires_arbiter = false;
        source.provenance["source_span"]["start"] = json!(0);
        assert!(!check(&source, &trigger));
        source.provenance["source_span"]["start"] = json!(13);
        trigger.instructions.clear();
        assert!(!check(&source, &trigger));
    }

    #[test]
    fn modal_caption_binding_requires_every_ordered_executable_branch() {
        use np_card_program::artifacts::{ModeDefinition, ModeId, TriggerEvent};

        let text =
            "When this enters, choose one —\n• Research — Draw a card.\n• Report — Draw two cards.";
        let mut source = AbilityIR {
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            target_schema: Some(json!({"mode_count":1,"modes":{
                "mode_1":{"effects":[{"op":"draw","count":1}]},
                "mode_2":{"effects":[{"op":"draw","count":2}]}
            }})),
            provenance: json!({"template_id":"fixed-nonrepeating-modal-v1","source_span":{
                "line":1, "start":0, "end":text.chars().count()
            }}),
            ..Default::default()
        };
        let modes = [1, 2]
            .into_iter()
            .enumerate()
            .map(|(id, amount)| ModeDefinition {
                id: ModeId(id as u16),
                targets: vec![],
                target_groups: vec![],
                instructions: vec![Operation::Draw { amount }],
                distinct_this_turn: false,
            })
            .collect();
        let mut trigger = crate::make_ability(
            "trigger".into(),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![],
            None,
            modes,
            Some(1),
        );
        let check = |source: &AbilityIR, trigger: &AbilityDefinition| {
            let mut actual = BTreeSet::new();
            reconcile_trigger_captions(
                text,
                text.lines().next().unwrap(),
                trigger,
                source,
                &BTreeSet::from(["research".into(), "report".into()]),
                &mut actual,
            );
            actual.len()
        };
        assert_eq!(check(&source, &trigger), 2);
        trigger.mode_count = Some(2);
        assert_eq!(check(&source, &trigger), 0);
        trigger.mode_count = Some(1);
        trigger.modes.swap(0, 1);
        assert_eq!(check(&source, &trigger), 0);
        trigger.modes.swap(0, 1);
        source.target_schema.as_mut().unwrap()["modes"]["mode_2"]["effects"] = json!([]);
        assert_eq!(check(&source, &trigger), 0);
    }

    #[test]
    fn spell_captions_preserve_the_exact_ordered_nonrepeating_choice() {
        let text = "Choose one —\n• Survey — Draw a card.\n• Recover — Draw two cards.";
        let mut source = AbilityIR {
            event: "resolve".into(),
            active_zone: "stack".into(),
            trust_level: "trusted".into(),
            target_schema: Some(json!({"mode_count":1,"modes":{
                "mode_1":{"effects":[{"op":"draw","count":1}]},
                "mode_2":{"effects":[{"op":"draw","count":2}]}
            }})),
            provenance: json!({"template_id":"fixed-choose-one-modal-v1","source_span":{
                "line":1,"start":0,"end":text.chars().count()
            }}),
            ..Default::default()
        };
        let modes = [1, 2]
            .into_iter()
            .enumerate()
            .map(|(index, amount)| np_card_program::artifacts::ModeDefinition {
                id: np_card_program::artifacts::ModeId(index as u16),
                targets: vec![],
                target_groups: vec![],
                instructions: vec![Operation::Draw { amount }],
                distinct_this_turn: false,
            })
            .collect();
        let mut spell = crate::make_ability(
            "modal".into(),
            AbilityKind::Spell,
            vec![],
            vec![],
            None,
            modes,
            None,
        );
        let check = |source: &AbilityIR, spell: &AbilityDefinition| {
            let mut actual = BTreeSet::new();
            reconcile_trigger_captions(
                text,
                text.lines().next().unwrap(),
                spell,
                source,
                &BTreeSet::from(["survey".into(), "recover".into()]),
                &mut actual,
            );
            actual.len()
        };
        assert_eq!(check(&source, &spell), 2);
        spell.allow_repeat_modes = true;
        assert_eq!(check(&source, &spell), 0);
        spell.allow_repeat_modes = false;
        spell.modes.swap(0, 1);
        assert_eq!(check(&source, &spell), 0);
        spell.modes.swap(0, 1);
        source.trust_level.clear();
        assert_eq!(check(&source, &spell), 0);
        source.trust_level = "trusted".into();
        source.active_zone = "battlefield".into();
        assert_eq!(check(&source, &spell), 0);
    }

    #[test]
    fn proliferate_phase_rider_closes_only_its_executable_source_action() {
        let source = AbilityIR {
            capability_dependencies: vec!["counter.producer.proliferate".into()],
            ..Default::default()
        };
        let line = "Proliferate, then choose any number of permanents you control that had a counter put on them this way.";
        let mut spell = crate::make_ability(
            "proliferate".into(),
            AbilityKind::Spell,
            vec![],
            vec![Operation::ProliferateThenPhaseOut],
            None,
            vec![],
            None,
        );
        let check = |spell: &AbilityDefinition, clause: &str| {
            let mut actual = BTreeSet::new();
            reconcile_compiled_action_keywords(
                &CardRecord::default(),
                &CardProgram::default(),
                "front",
                spell,
                &source,
                clause,
                &[],
                &BTreeSet::from(["proliferate".into()]),
                &mut actual,
            );
            actual.contains("proliferate")
        };
        assert!(check(&spell, line));
        assert!(!check(
            &spell,
            "Choose any number of permanents you control."
        ));
        spell.instructions[0] = Operation::Draw { amount: 1 };
        assert!(!check(&spell, line));
    }

    #[test]
    fn dynamic_surveil_closure_requires_the_bound_query_operation_and_clause() {
        use np_card_program::artifacts::LibraryInstruction;

        let record = CardRecord::default();
        let program = CardProgram::default();
        let source = AbilityIR {
            capability_dependencies: vec![
                "library.surveil.fixed_controller".into(),
                "quantity_expression.public_query_effect_amount".into(),
            ],
            ..Default::default()
        };
        let line =
            "Surveil X, where X is the number of artifacts you control. Then draw three cards.";
        let mut spell = crate::make_ability(
            "spell".into(),
            AbilityKind::Spell,
            vec![],
            vec![
                Operation::Library {
                    instruction: LibraryInstruction::SurveilControlledArtifacts,
                },
                Operation::Draw { amount: 3 },
            ],
            None,
            vec![],
            None,
        );
        let check = |source: &AbilityIR, spell: &AbilityDefinition, line| {
            let mut actual = BTreeSet::new();
            reconcile_compiled_action_keywords(
                &record,
                &program,
                "front",
                spell,
                source,
                line,
                &[],
                &BTreeSet::from(["surveil".into()]),
                &mut actual,
            );
            actual.contains("surveil")
        };
        assert!(check(&source, &spell, line));
        assert!(!check(&AbilityIR::default(), &spell, line));
        assert!(!check(
            &source,
            &spell,
            "Look at the top X cards of your library."
        ));
        spell.instructions[0] = Operation::Library {
            instruction: LibraryInstruction::Scry { count: 1 },
        };
        assert!(!check(&source, &spell, line));
    }

    #[test]
    fn granted_token_keyword_requires_its_creator_face_and_executable_child() {
        use np_card_program::artifacts::{LibraryInstruction, TriggerEvent};
        let record = CardRecord {
            oracle_id: "fixture".into(),
            ..Default::default()
        };
        let source = AbilityIR {
            provenance: json!({"source_span":{"line":1,"start":0,"end":73}}),
            ..Default::default()
        };
        let mut program: CardProgram = from_value(json!({
            "faces":[{"face_id":"front"},{"face_id":"back"}],
            "abilities":[{
                "key":"fixture:child", "face_id":"front",
                "capability_dependencies":["library.surveil.fixed_controller"],
                "provenance":{"source_span":{"line":1,"start":0,"end":73},"granted_only":true}
            }]
        }))
        .unwrap();
        let creator = crate::make_ability(
            "fixture:creator".into(),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            vec![],
            vec![Operation::CreateToken {
                token: "token".into(),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
            None,
            vec![],
            None,
        );
        let child = crate::make_ability(
            "token:granted:fixture:child".into(),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![],
            vec![Operation::Library {
                instruction: LibraryInstruction::Surveil { count: 1 },
            }],
            None,
            vec![],
            None,
        );
        let mut token = TokenDefinition {
            id: "token".into(),
            parent_card: "fixture".into(),
            parent_ability: creator.id.clone(),
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Bird".into(),
            legendary: false,
            card_types: vec![np_card_program::artifacts::CardType::Creature],
            subtypes: vec!["bird".into()],
            colors: vec![],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![],
            abilities: vec![child],
        };
        let check = |program: &CardProgram, token: &TokenDefinition| {
            let mut actual = BTreeSet::new();
            reconcile_compiled_action_keywords(
                &record,
                program,
                "front",
                &creator,
                &source,
                r#"Create a Bird with "Whenever it attacks, surveil 1.""#,
                std::slice::from_ref(token),
                &BTreeSet::from(["surveil".into()]),
                &mut actual,
            );
            actual.contains("surveil")
        };
        assert!(check(&program, &token));
        program.abilities[0].face_id = Some("back".into());
        assert!(!check(&program, &token));
        program.abilities[0].face_id = Some("front".into());
        token.parent_ability = "fixture:other".into();
        assert!(!check(&program, &token));
        token.parent_ability = creator.id.clone();
        token.abilities[0].instructions.clear();
        assert!(!check(&program, &token));
    }

    #[test]
    fn goad_closure_requires_the_executable_attack_target_route() {
        use np_card_program::artifacts::TriggerEvent;

        let source = AbilityIR {
            capability_dependencies: vec!["combat.goad.fixed_instruction".into()],
            ..Default::default()
        };
        let mut attack = crate::make_ability(
            "trigger".into(),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![],
            vec![Operation::GoadAttackTargets],
            None,
            vec![],
            None,
        );
        use np_card_program::artifacts::action_targets::TargetGroup;
        attack.target_groups = vec![TargetGroup::attack_history_creatures(false)];
        let check = |attack: &AbilityDefinition, line| {
            let mut actual = BTreeSet::new();
            reconcile_compiled_action_keywords(
                &CardRecord::default(),
                &CardProgram::default(),
                "front",
                attack,
                &source,
                line,
                &[],
                &BTreeSet::from(["goad".into()]),
                &mut actual,
            );
            actual.contains("goad")
        };
        let clause = "Whenever this creature attacks, goad up to X target creatures.";
        assert!(check(&attack, clause));
        assert!(!check(
            &attack,
            "Whenever this creature attacks, draw a card."
        ));
        attack.target_groups = vec![TargetGroup::attack_history_creatures(true)];
        assert!(!check(&attack, clause));
        attack.target_groups = vec![TargetGroup::attack_history_creatures(false)];
        attack.instructions[0] = Operation::Draw { amount: 1 };
        assert!(!check(&attack, clause));
    }

    #[test]
    fn printed_boast_price_cannot_be_borrowed_from_another_clause() {
        let mut ability = AbilityIR {
            handlers: vec![json!({
                "handler_id":"activation.catalog.pinned.v1",
                "ability":{"boast":true,"cost_text":"{2}{W}"}
            })],
            ..Default::default()
        };
        assert!(printed_boast_cost("Boast — {2}{W}: Draw a card.", &ability));
        for line in [
            "Boast — {W}: Draw a card.",
            "Boast — {2}{W}: ",
            "Boastful — {2}{W}: Draw a card.",
            "This creature has Boast — {2}{W}: Draw a card.",
        ] {
            assert!(!printed_boast_cost(line, &ability));
        }
        ability.handlers[0]["ability"]["boast"] = json!(false);
        assert!(!printed_boast_cost(
            "Boast — {2}{W}: Draw a card.",
            &ability
        ));
    }
}


pub fn lower_investigate_observer(
    schema: u16, ability: &AbilityIR,
) -> Result<np_card_program::artifacts::AbilityKind, np_lowering_input::context::LoweringError> {
    use np_card_program::artifacts::{AbilityKind, TriggerEvent};
    use np_card_program::event_spec::{Cardinality, SourceRoster, Subscription, Timing};
    use serde_json::json;
    use np_lowering_input::context::LoweringError;
    if schema != 6 || ability.event != "keyword_action.investigate"
        || ability.active_zone != "battlefield" || ability.target_schema.is_some()
        || ability.cost_schema.is_some() || ability.destination.is_some()
        || ability.requires_arbiter || ability.trust_level != "trusted"
        || !ability.modes.is_empty() || !ability.handlers.is_empty()
        || ability.effects.len() != 1 || !is_fixed_clue_investigation(&ability.effects[0])
        || !ability.has_coverage("current_ability_fragment_required")
        || !["keyword_action.investigate.fixed", "trigger.investigate.first_time_each_turn_additional",
            "trigger.placement.apnap", "trigger.usage.once_per_turn"].iter().all(|cap| ability.has_capability(cap))
        || ability.event_condition.as_ref() != Some(&json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"first_time_this_turn","op":"truthy","value":true},
        ]}))
        || ability.trigger_limit.as_ref() != Some(&json!({"kind":"once_per_turn","schema_version":1}))
    {
        return Err(LoweringError::native("unsupported first investigation observer"));
    }
    Ok(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::FirstInvestigation,
        cardinality: Cardinality::EachMember,
        limit: None, intervening: None,
    }) })
}

pub fn lower_combat_investigation_observer(
    schema: u16, ability: &AbilityIR,
) -> Result<np_card_program::artifacts::AbilityKind, np_lowering_input::context::LoweringError> {
    use np_card_program::artifacts::{AbilityKind, TriggerEvent, trigger::PlayerRelation};
    use np_card_program::event_spec::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    use np_game_types::turn::Step;
    use serde_json::json;
    use np_lowering_input::context::LoweringError;
    if schema != 6 || ability.event != "step.begin" || ability.active_zone != "battlefield"
        || ability.target_schema.is_some() || ability.cost_schema.is_some() || ability.destination.is_some()
        || ability.requires_arbiter || ability.trust_level != "trusted"
        || ability.trigger_limit.is_some() || !ability.modes.is_empty() || !ability.handlers.is_empty()
        || ability.effects != [json!({"op":"p2_b1_24_serene_sleuth_combat_investigate_ungoad",
            "p2_b1_24_version":1})]
        || !ability.has_coverage("current_ability_fragment_required")
        || !["keyword_action.investigate.fixed", "token.creation.fixed_definition",
            "trigger.beginning_combat.investigate_per_goaded_then_ungoad", "trigger.placement.apnap"]
            .iter().all(|cap| ability.has_capability(cap))
        || ability.event_condition.as_ref() != Some(&json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"beginning_combat"},
        ]}))
    {
        return Err(LoweringError::native("unsupported ordered combat investigation observer"));
    }
    Ok(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Step { step: Step::BeginningCombat,
            player: StepPlayer::Controller(PlayerRelation::Controller),
            only_first_postcombat_main: false },
        cardinality: Cardinality::EachMember,
        limit: None, intervening: None,
    }) })
}

pub fn is_fixed_clue_investigation(node: &serde_json::Value) -> bool {
    use serde_json::json;
    node == &json!({
        "op":"create_token","controller":"$controller","name":"Clue Token","quantity":1,
        "characteristics":{"activated_ability_profile":"two_sac_draw_card_v1",
            "display_text":"{2}, Sacrifice this token: Draw a card.",
            "literal_token_name_version":1,"type_line":"Token Artifact — Clue"},
    })
}

#[cfg(test)]
#[test]
fn role_keyword_requires_the_exact_executable_modal_branch() {
    use np_card_program::artifacts::{
        AbilityKind, CardType, ControllerRelation, Keyword, ModeDefinition, ModeId,
        TargetRequirement, TriggerEvent,
        attachment::creature_predicate,
        continuous::{ContinuousModifier, RecipientBinding},
        instruction_path::InstructionPath,
        projection::modal_derivative_id,
    };
    use np_card_program::layer_spec::Modifier;
    use serde_json::json;

    let record = CardRecord {
        oracle_id: "fixture".into(),
        ..Default::default()
    };
    let creator_id = "fixture:trigger:front:n1";
    let path = InstructionPath::flat(0).unwrap();
    let token_id = modal_derivative_id(creator_id, 1, &path).unwrap();
    let mut source = AbilityIR {
        capability_dependencies: vec!["token.creation.predefined_role".into()],
        target_schema: Some(json!({"modes":{"mode_2":{"effects":[{
            "op":"create_role_token","name":"Monster","controller":"$controller","quantity":1,
            "aura_target_ref":"$target.0","characteristics":{
                "type_line":"Token Enchantment — Aura Role","colors":[],"ability_fragments":[
                    {"kind":"enchant","value":{"schema_version":1,"controller_relation":"any","object_kind":"creature"}},
                    {"kind":"static_component","value":{"schema_version":1,"semantic_key":"fixture:static:front:n3:role:1"}}
                ]
            }
        }]}}})),
        ..Default::default()
    };
    let creator = crate::make_ability(
        creator_id.into(),
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![],
        vec![],
        None,
        vec![
            ModeDefinition {
                id: ModeId(0),
                targets: vec![],
                target_groups: vec![],
                instructions: vec![Operation::Draw { amount: 1 }],
                distinct_this_turn: false,
            },
            ModeDefinition {
                id: ModeId(1),
                targets: vec![TargetRequirement::Creature],
                target_groups: vec![],
                instructions: vec![Operation::CreateAttachedRoleToken {
                    token: token_id.clone(),
                    target: 0,
                }],
                distinct_this_turn: false,
            },
        ],
        Some(1),
    );
    let token = TokenDefinition {
        id: token_id.clone(),
        parent_card: record.oracle_id.clone(),
        parent_ability: creator_id.into(),
        instruction_path: Some(path),
        definition_sha256: String::new(),
        name: "Monster".into(),
        card_types: vec![CardType::Enchantment],
        legendary: false,
        subtypes: vec!["aura".into(), "role".into()],
        colors: vec![],
        power: None,
        toughness: None,
        keywords: vec![],
        abilities: vec![crate::make_ability(
            format!("{token_id}:role:modifier"),
            AbilityKind::Continuous {
                modifier: ContinuousModifier {
                    recipients: RecipientBinding::AttachedObject {
                        predicate: creature_predicate(ControllerRelation::Any, false),
                    },
                    modifier: Modifier {
                        power: 1,
                        toughness: 1,
                        keywords: vec![Keyword::Trample],
                        ..Default::default()
                    },
                },
            },
            vec![],
            vec![],
            None,
            vec![],
            None,
        )],
    };
    assert!(creates_bound_modal_role(
        &record,
        &creator,
        &source,
        std::slice::from_ref(&token)
    ));
    let mut wrong = creator.clone();
    wrong.modes.swap(0, 1);
    assert!(!creates_bound_modal_role(
        &record,
        &wrong,
        &source,
        std::slice::from_ref(&token)
    ));
    source.target_schema.as_mut().unwrap()["modes"]["mode_2"]["effects"][0]["name"] =
        json!("Royal");
    assert!(!creates_bound_modal_role(
        &record,
        &creator,
        &source,
        &[token]
    ));
}
