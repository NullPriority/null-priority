//! Reconcile printed keyword claims against their lowered executable evidence.

use std::collections::BTreeSet;

use _np_rules_native::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, CardType, CastPermission, Keyword,
    LibraryInstruction, Operation, TokenDefinition, TriggerEvent,
};
use _np_rules_native::game::state::Zone;
use serde_json::Value;

use super::context::{LoweringError, LoweringResult};
use super::input::{AbilityIR, CardProgram, CardRecord};
use super::printed_heading::{
    composite_face_oracle_text, heading_face_oracle_text, modal_bullet_line_matches,
    printed_heading_line_matches, resolved_heading_face_id,
};
use super::{tokens, triggers};

pub(super) fn merge_keyword_evidence(dst: &mut LoweredKeywordEvidence, src: LoweredKeywordEvidence) {
    dst.has_scry |= src.has_scry;
    dst.has_surveil |= src.has_surveil;
    dst.has_mill |= src.has_mill;
    dst.has_explore |= src.has_explore;
    dst.has_parley |= src.has_parley;
    dst.has_fight |= src.has_fight;
    dst.has_regenerate |= src.has_regenerate;
    dst.has_proliferate |= src.has_proliferate;
    dst.has_time_travel |= src.has_time_travel;
    dst.has_bolster |= src.has_bolster;
    dst.has_cumulative_upkeep |= src.has_cumulative_upkeep;
    dst.has_blight |= src.has_blight;
    dst.has_adapt |= src.has_adapt;
    dst.has_modular |= src.has_modular;
    dst.has_myriad |= src.has_myriad;
    dst.has_extort |= src.has_extort;
    dst.created_token_subtypes.extend(src.created_token_subtypes);
}

#[derive(Default)]
pub(super) struct LoweredKeywordEvidence {
    pub(super) has_scry: bool,
    pub(super) has_surveil: bool,
    pub(super) has_mill: bool,
    pub(super) has_explore: bool,
    pub(super) has_parley: bool,
    pub(super) has_fight: bool,
    pub(super) has_regenerate: bool,
    pub(super) has_proliferate: bool,
    pub(super) has_time_travel: bool,
    pub(super) has_bolster: bool,
    pub(super) has_cumulative_upkeep: bool,
    pub(super) has_blight: bool,
    pub(super) has_adapt: bool,
    pub(super) has_modular: bool,
    pub(super) has_myriad: bool,
    pub(super) has_extort: bool,
    pub(super) created_token_subtypes: BTreeSet<String>,
}

pub(super) fn collect_lowered_keyword_evidence(
    abilities: &[AbilityDefinition],
    derivatives: &[TokenDefinition],
) -> LoweringResult<LoweredKeywordEvidence> {
    let mut evidence = LoweredKeywordEvidence::default();
    for ability in abilities {
        for body in ability.all_instruction_bodies() {
            _np_rules_native::game::artifacts::instruction_path::visit_instruction_paths(
                body,
                |_, operation| {
                    match operation {
                        Operation::Library {
                            instruction: LibraryInstruction::Scry { count },
                        } if *count > 0 => evidence.has_scry = true,
                        Operation::Library {
                            instruction: LibraryInstruction::ScryAmount { .. },
                        } => evidence.has_scry = true,
                        Operation::ReanimateWithFollowup { followup, .. }
                            if followup.indestructible_own_turn_scry =>
                        {
                            evidence.has_scry = true;
                        }
                        Operation::Library {
                            instruction: LibraryInstruction::Surveil { count },
                        } if *count > 0 => evidence.has_surveil = true,
                        Operation::Library {
                            instruction: LibraryInstruction::SurveilAmount { .. },
                        } => evidence.has_surveil = true,
                        Operation::Library {
                            instruction: LibraryInstruction::Mill { count, .. },
                        } if *count > 0 => evidence.has_mill = true,
                        Operation::Library {
                            instruction: LibraryInstruction::MillEnchantedPlayerByTurnGraveyardArrivals,
                        } => evidence.has_mill = true,
                        Operation::Explore
                        | Operation::Library {
                            instruction: LibraryInstruction::Explore { .. } | LibraryInstruction::ExploreEntrant,
                        } => evidence.has_explore = true,
                        Operation::Library { instruction: LibraryInstruction::Parley { .. } } =>
                            evidence.has_parley = true,
                        Operation::CreaturePowerDamage {
                            mode: _np_rules_native::game::combat::creature_damage::CreatureDamageMode::Fight,
                            ..
                        }
                        | Operation::CreateTokenFightOpponents { .. }
                        | Operation::FightWithEnchantedCreature { .. } => {
                            evidence.has_fight = true;
                        }
                        Operation::Regenerate { .. }
                        | Operation::RegenerateSource
                        | Operation::RegenerateSourceAttachment { .. } => {
                            evidence.has_regenerate = true;
                        }
                        Operation::ChooseCreatureType {
                            effect:
                                _np_rules_native::game::artifacts::instruction::CreatureTypeChoiceEffect::Result {
                                    kind:
                                        _np_rules_native::game::artifacts::instruction::ChosenCreatureTypeResult::ControlledCreatureTreasure,
                                    ..
                                },
                            ..
                        } => {
                            evidence
                                .created_token_subtypes
                                .insert("treasure".to_string());
                        }
                        Operation::Proliferate | Operation::ProliferateForCreatureArrivals => evidence.has_proliferate = true,
                        Operation::TimeTravel => evidence.has_time_travel = true,
                        Operation::Bolster { .. }
                        | Operation::BolsterArtifactTokenNames
                        | Operation::BolsterTappedCreatures => evidence.has_bolster = true,
                        Operation::CumulativeUpkeep { .. } | Operation::CumulativeUpkeepLife { .. }
                            | Operation::CumulativeUpkeepAddMana { .. }
                            | Operation::CumulativeUpkeepHybrid { .. }
                            | Operation::CumulativeUpkeepUnits { .. }
                            | Operation::CumulativeUpkeepObjects { .. } => {
                            evidence.has_cumulative_upkeep = true;
                        }
                        Operation::OfferOptionalPayment {
                            cost: _np_rules_native::game::artifacts::instruction::OptionalPaymentCost::Blight { .. },
                            ..
                        } => evidence.has_blight = true,
                        Operation::ChooseCardsApnap { selection }
                            if *selection == _np_rules_native::game::artifacts::ApnapSelection::controller_blight_one() =>
                        {
                            evidence.has_blight = true;
                        }
                        Operation::Conditional {
                            condition:
                                _np_rules_native::game::artifacts::instruction_path::EffectCondition::PublicCondition(
                                    _np_rules_native::game::artifacts::quantity::PublicCondition::SourceCounterAtLeast {
                                        counter: _np_rules_native::game::artifacts::CounterKind::PlusOnePlusOne,
                                        minimum: 1,
                                    },
                                ),
                            then_body,
                            else_body,
                        } if then_body.is_empty()
                            && matches!(
                                else_body.as_slice(),
                                [Operation::AddSourceCounters {
                                    kind: _np_rules_native::game::artifacts::CounterKind::PlusOnePlusOne,
                                    count,
                                }] if *count > 0
                            ) =>
                        {
                            evidence.has_adapt = true;
                        }
                        Operation::OfferModularCounterTransfer { .. } => {
                            evidence.has_modular = true;
                        }
                        Operation::ChooseMyriadTokenDestinations => {
                            evidence.has_myriad = true;
                        }
                        Operation::Extort => {
                            evidence.has_extort = true;
                        }
                        _ => {}
                    }
                    if let Some(token_id) = operation.token_definition() {
                        if let Some(token) = derivatives.iter().find(|d| d.id == *token_id) {
                            for subtype in &token.subtypes {
                                evidence
                                    .created_token_subtypes
                                    .insert(subtype.to_ascii_lowercase());
                            }
                        }
                    }
                },
            )
            .map_err(LoweringError::native)?;
        }
    }
    Ok(evidence)
}

pub(super) fn oracle_has_ability_word_label(record: &CardRecord, word: &str) -> bool {
    record.oracle_text.lines().any(|line| {
        let trimmed = line.trim_start();
        let Some(rest) = trimmed
            .get(..word.len())
            .filter(|prefix| prefix.eq_ignore_ascii_case(word))
            .and_then(|_| trimmed.get(word.len()..))
        else {
            return false;
        };
        if !rest.starts_with(|c: char| c.is_ascii_whitespace()) {
            return false;
        }
        let mut after = rest.trim_start_matches(|c: char| c.is_ascii_whitespace());
        // Allow optional numeric parameter (e.g., "Descend 4 — ...").
        if let Some(after_digits) = after.strip_prefix(|c: char| c.is_ascii_digit()) {
            let stripped = after_digits.trim_start_matches(|c: char| c.is_ascii_digit());
            if stripped.starts_with(|c: char| c.is_ascii_whitespace()) {
                after = stripped.trim_start_matches(|c: char| c.is_ascii_whitespace());
            } else {
                return false;
            }
        }
        let Some(body) = after
            .strip_prefix('\u{2014}')
            .or_else(|| after.strip_prefix('-'))
        else {
            return false;
        };
        body.starts_with(|c: char| c.is_ascii_whitespace()) && !body.trim().is_empty()
    })
}

pub(super) fn operation_name(op: &Operation) -> Option<String> {
    serde_json::to_value(op)
        .ok()
        .and_then(|value| value.get("op").and_then(Value::as_str).map(str::to_string))
}

/// Double-locked keyword closure reconciliation for the 48 Gate 1 newly exposed
/// keywords: Power-up (21), Learn (16), and Vanishing (11).
///
/// Never matches by printed name, dash punctuation, or an unrelated lowered ability.
/// None of these belong in `enum Keyword` or `is_v6_non_creature_keyword_allowed`;
/// they stay strictly in the `actual_keywords: BTreeSet<String>` closure.
/// Prepared (28 unchanged cards) is intentionally NOT reconciled here until runtime
/// Prepared tracking exists.
pub(super) fn reconcile_power_up_learn_vanishing_keywords(
    schema_version: u16,
    expected_keywords: &BTreeSet<String>,
    source_abilities: &[AbilityIR],
    primary_abilities: &[AbilityDefinition],
    secondary_abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    use _np_rules_native::game::artifacts::activation_requirements::ActivationUseLimit;
    use _np_rules_native::game::artifacts::entry::EntryRule;
    use _np_rules_native::game::artifacts::instruction::{CounterKind, OptionalPaymentCost};
    use _np_rules_native::game::artifacts::instruction_path::visit_instruction_paths;
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use _np_rules_native::game::artifacts::recipient::RecipientRef;
    use _np_rules_native::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
    use _np_rules_native::game::events::{
        InterveningCondition, StepPlayer, SubjectRelation, Timing,
    };
    use _np_rules_native::game::scheduler::Step;

    let ability_has_op = |ability: &AbilityDefinition, pred: &dyn Fn(&Operation) -> bool| -> bool {
        let mut found = false;
        for body in ability.all_instruction_bodies() {
            let _ = visit_instruction_paths(body, |_, op| {
                if pred(op) {
                    found = true;
                }
            });
            if found {
                return true;
            }
        }
        false
    };

    // 1. Power-up: schema v6+ battlefield controller activation with PowerUpOnce limit.
    if schema_version >= 6 && expected_keywords.contains("power-up") {
        let has_power_up = primary_abilities
            .iter()
            .chain(secondary_abilities.iter())
            .any(|ability| {
                matches!(
                    &ability.kind,
                    AbilityKind::Activated { activation }
                        if activation.access == ActivationAccess::BattlefieldController
                            && (activation.requirements.limit
                                == Some(ActivationUseLimit::PowerUpOnce)
                                || activation
                                    .requirements
                                    .extra_limits
                                    .contains(&ActivationUseLimit::PowerUpOnce))
                )
            });
        if has_power_up {
            actual_keywords.insert("power-up".to_string());
        }
    }

    // 2. Learn: double-locked on BOTH exact compiled OfferOptionalPayment AST shape
    //    AND matching source AbilityIR (same ability_id + action="learn" +
    //    rules_scope="commander" + schema_version=5) so the 24 non-Learn rummage cards
    //    (e.g., Keldon Raider) can never falsely reconcile "learn".
    if expected_keywords.contains("learn") {
        let expected_learn_predicate = ObjectPredicate {
            zones: vec![Zone::Hand],
            ..ObjectPredicate::default()
        };
        let is_learn_source_effect = |effect: &Value| {
            effect.get("op").and_then(Value::as_str) == Some("offer_optional_mana_payment")
                && effect.get("action").and_then(Value::as_str) == Some("learn")
                && effect.get("player").and_then(Value::as_str) == Some("$controller")
                && effect.get("rules_scope").and_then(Value::as_str) == Some("commander")
                && effect.get("schema_version").and_then(Value::as_u64) == Some(5)
        };
        let learn_source_ability_ids: BTreeSet<&str> = source_abilities
            .iter()
            .filter(|src| src.effects.iter().any(is_learn_source_effect))
            .map(|src| {
                if src.key.is_empty() {
                    src.ability_id.as_str()
                } else {
                    src.key.as_str()
                }
            })
            .collect();
        let has_learn = primary_abilities
            .iter()
            .chain(secondary_abilities.iter())
            .any(|ability| {
                learn_source_ability_ids.contains(ability.id.as_str())
                    && ability_has_op(ability, &|op| {
                        matches!(
                            op,
                            Operation::OfferOptionalPayment {
                                payer: RecipientRef::Controller,
                                cost: OptionalPaymentCost::Discard {
                                    predicate,
                                    amount: 1,
                                },
                                then_body,
                                else_body,
                                mandatory: false,
                            } if predicate == &expected_learn_predicate
                                && then_body.as_slice() == [Operation::Draw { amount: 1 }]
                                && else_body.is_empty()
                        )
                    })
            });
        if has_learn {
            actual_keywords.insert("learn".to_string());
        }
    }

    // 3. Vanishing (CR 702.63a): all 3 legs must be present on the SAME face:
    //    (a) EntryRule::Counters { counter: Time, amount > 0 }
    //    (b) Upkeep controller trigger with SourceCounterAtLeast("time", 1)
    //        removing 1 Time counter from self
    //    (c) CounterRemoved(Source, "time", last_only: true) sacrificing self
    if expected_keywords.contains("vanishing") {
        let face_has_vanishing = |abilities: &[AbilityDefinition]| -> bool {
            let has_entry = abilities.iter().any(|ability| {
                matches!(
                    &ability.kind,
                    AbilityKind::Entry {
                        rule: EntryRule::Counters {
                            counter: CounterKind::Time,
                            amount,
                        }
                    } if *amount > 0
                )
            });
            let has_upkeep = abilities.iter().any(|ability| {
                let timing_ok = matches!(
                    &ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub),
                    } if matches!(
                        &sub.timing,
                        Timing::Step {
                            step: Step::Upkeep,
                            player: StepPlayer::Controller(PlayerRelation::Controller),
                            ..
                        }
                    ) && sub.intervening
                        == Some(InterveningCondition::SourceCounterAtLeast {
                            counter: "time".to_string(),
                            minimum: 1,
                        })
                );
                timing_ok
                    && matches!(
                        ability.instructions.as_slice(),
                        [Operation::RemoveCounters {
                            target: None,
                            kind: CounterKind::Time,
                            count: 1,
                        }]
                    )
            });
            let has_sacrifice = abilities.iter().any(|ability| {
                let timing_ok = matches!(
                    &ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub),
                    } if matches!(
                        &sub.timing,
                        Timing::CounterRemoved {
                            subject: SubjectRelation::Source,
                            counter: Some(counter),
                            last_only: true,
                            ..
                        } if counter == "time"
                    )
                );
                timing_ok
                    && matches!(ability.instructions.as_slice(), [Operation::SacrificeSource])
            });
            has_entry && has_upkeep && has_sacrifice
        };
        if face_has_vanishing(primary_abilities) || face_has_vanishing(secondary_abilities) {
            actual_keywords.insert("vanishing".to_string());
        }
    }

    // 4. Fading (CR 702.32a): double-locked on the SAME face AND matching source AbilityIR:
    //    (a) EntryRule::Counters { counter: Fade, amount > 0 }
    //    (b) Upkeep controller trigger (intervening: None) whose body is mandatory
    //        OfferOptionalPayment removing 1 Fade counter from source with empty
    //        then_body and [SacrificeSource] else_body, matching source AbilityIR
    //        with op="fixed_self_counter_keyword_action", action="fading", amount=1, source="$source".
    if expected_keywords.contains("fading") {
        let is_fading_source_effect = |effect: &Value| {
            effect.get("op").and_then(Value::as_str)
                == Some("fixed_self_counter_keyword_action")
                && effect.get("action").and_then(Value::as_str) == Some("fading")
                && effect.get("amount").and_then(Value::as_u64) == Some(1)
                && effect.get("source").and_then(Value::as_str) == Some("$source")
        };
        let fading_source_ability_ids: BTreeSet<&str> = source_abilities
            .iter()
            .filter(|src| src.effects.iter().any(is_fading_source_effect))
            .map(|src| {
                if src.key.is_empty() {
                    src.ability_id.as_str()
                } else {
                    src.key.as_str()
                }
            })
            .collect();
        let face_has_fading = |abilities: &[AbilityDefinition]| -> bool {
            let has_entry = abilities.iter().any(|ability| {
                matches!(
                    &ability.kind,
                    AbilityKind::Entry {
                        rule: EntryRule::Counters {
                            counter: CounterKind::Fade,
                            amount,
                        }
                    } if *amount > 0
                )
            });
            let has_upkeep = abilities.iter().any(|ability| {
                if !fading_source_ability_ids.contains(ability.id.as_str()) {
                    return false;
                }
                let timing_ok = matches!(
                    &ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub),
                    } if matches!(
                        &sub.timing,
                        Timing::Step {
                            step: Step::Upkeep,
                            player: StepPlayer::Controller(PlayerRelation::Controller),
                            ..
                        }
                    ) && sub.intervening.is_none()
                );
                timing_ok
                    && matches!(
                        ability.instructions.as_slice(),
                        [Operation::OfferOptionalPayment {
                            payer: RecipientRef::Controller,
                            cost: OptionalPaymentCost::RemoveSourceCounter {
                                counter: CounterKind::Fade,
                                amount: 1,
                            },
                            then_body,
                            else_body,
                            mandatory: true,
                        }] if then_body.is_empty()
                            && else_body.as_slice() == [Operation::SacrificeSource]
                    )
            });
            has_entry && has_upkeep
        };
        if face_has_fading(primary_abilities) || face_has_fading(secondary_abilities) {
            actual_keywords.insert("fading".to_string());
        }
    }

    // 5. Support (CR 701.37): double-locked on matching source AbilityIR + exact
    //    Operation::AddCountersToTargets shape (distinguished from generic multi-target
    //    +1/+1 counter spells via support_source_context + up_to + Fixed(1)).
    if expected_keywords.contains("support") {
        use _np_rules_native::game::artifacts::instruction::{
            MultiTargetCounterAmount, SupportSourceContext,
        };
        let support_source_ids: Vec<(&str, SupportSourceContext)> = source_abilities
            .iter()
            .filter(|src| {
                src.capability_dependencies
                    .iter()
                    .any(|c| c == "counter.producer.support")
            })
            .filter_map(|src| {
                let ctx_str = src
                    .target_schema
                    .as_ref()
                    .and_then(Value::as_object)
                    .and_then(|o| o.get("support_source_context"))
                    .and_then(Value::as_str)?;
                let ctx_kind = match ctx_str {
                    "permanent" => SupportSourceContext::Permanent,
                    "spell" => SupportSourceContext::Spell,
                    _ => return None,
                };
                let has_effect = src.effects.iter().any(|effect| {
                    effect.get("op").and_then(Value::as_str) == Some("place_counters_on_targets")
                        && effect.get("counter").and_then(Value::as_str) == Some("+1/+1")
                        && effect.get("amount").and_then(Value::as_u64) == Some(1)
                        && effect.get("source").and_then(Value::as_str) == Some("$source")
                        && effect.get("cards").and_then(Value::as_str) == Some("$targets")
                });
                has_effect.then_some((
                    if src.key.is_empty() {
                        src.ability_id.as_str()
                    } else {
                        src.key.as_str()
                    },
                    ctx_kind,
                ))
            })
            .collect();
        let has_support = primary_abilities
            .iter()
            .chain(secondary_abilities.iter())
            .any(|ability| {
                let expected_ctx = support_source_ids
                    .iter()
                    .find(|(id, _)| *id == ability.id.as_str())
                    .map(|(_, c)| *c);
                let Some(expected_ctx) = expected_ctx else {
                    return false;
                };
                ability_has_op(ability, &|op| {
                    matches!(
                        op,
                        Operation::AddCountersToTargets {
                            targets,
                            kind: CounterKind::PlusOnePlusOne,
                            count: MultiTargetCounterAmount::Fixed(1),
                            up_to: Some(n),
                            support_source_context: Some(ctx),
                            announced_target_count: false,
                        } if *ctx == expected_ctx
                            && *n >= 1
                            && targets.len() == *n as usize
                            && targets
                                .iter()
                                .copied()
                                .eq(0..u8::try_from(*n).unwrap_or(0))
                    )
                })
            });
        if has_support {
            actual_keywords.insert("support".to_string());
        }
    }

    // 6. Double (all-kind counter doubling): double-locked on matching source AbilityIR
    //    (counter.producer.all_kind_doubling + no "counter" filter) AND
    //    Operation::DoubleCountersOnTargets { kind: None, .. } (rejects single-kind doubling).
    if expected_keywords.contains("double") {
        let double_source_ids: BTreeSet<&str> = source_abilities
            .iter()
            .filter(|src| {
                src.capability_dependencies
                    .iter()
                    .any(|c| c == "counter.producer.all_kind_doubling")
                    && src.effects.iter().any(|effect| {
                        matches!(
                            effect.get("op").and_then(Value::as_str),
                            Some("double_counters_on_targets" | "double_counters")
                        ) && effect.get("source").and_then(Value::as_str) == Some("$source")
                            && effect.get("cards").and_then(Value::as_str) == Some("$targets")
                            && effect.get("schema_version").and_then(Value::as_u64) == Some(1)
                            && effect.get("counter").is_none()
                    })
            })
            .map(|src| {
                if src.key.is_empty() {
                    src.ability_id.as_str()
                } else {
                    src.key.as_str()
                }
            })
            .collect();
        let has_double = primary_abilities
            .iter()
            .chain(secondary_abilities.iter())
            .any(|ability| {
                double_source_ids.contains(ability.id.as_str())
                    && ability_has_op(ability, &|op| {
                        matches!(op, Operation::DoubleCountersOnTargets { kind: None, .. })
                    })
            });
        if has_double {
            actual_keywords.insert("double".to_string());
        }
    }
}

/// Double-locked printed keyword reconciliation for Reinforce (8) and Provoke (8).
/// Both runtime fixes landed in `7b441dafa` (`discard_source` hand departure without
/// `EventKind::Cycled` for Reinforce; fail-closed `cause` before untap for Provoke).
/// Matches strictly on exact unique `src.key == "{oracle_id}:{ability_id}"`, same face,
/// closed source `AbilityIR` shape, and exact lowered host `AbilityDefinition`.
/// Keeps both labels strictly in `actual_keywords: BTreeSet<String>` (zero `enum Keyword` widening).
/// Caller MUST gate on `schema_version >= 6`.
pub(super) fn reconcile_reinforce_and_provoke_keywords(
    record: &CardRecord,
    program: &CardProgram,
    primary_face_id: &str,
    expected_keywords: &BTreeSet<String>,
    primary_abilities: &[AbilityDefinition],
    secondary_abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    use _np_rules_native::game::artifacts::activation::{ActivationResult, ActivationTiming};
    use _np_rules_native::game::artifacts::instruction::CounterKind;
    use _np_rules_native::game::artifacts::recipient::RecipientRef;

    let unique_key_and_face = |src: &AbilityIR| -> Option<String> {
        if src.key.is_empty() || src.ability_id.is_empty() {
            return None;
        }
        let expected_key = format!("{}:{}", record.oracle_id, src.ability_id);
        if src.key != expected_key {
            return None;
        }
        let mut key_matches = program
            .abilities
            .iter()
            .filter(|cand| cand.key == src.key);
        let first = key_matches.next()?;
        if key_matches.next().is_some() || !std::ptr::eq(first, src) {
            return None;
        }
        resolved_heading_face_id(record, program, src).map(str::to_string)
    };

    let unique_lowered_host = |face_id: &str, key: &str| -> Option<&AbilityDefinition> {
        let face_abilities = if face_id == primary_face_id {
            primary_abilities
        } else {
            secondary_abilities
        };
        let mut matches = face_abilities.iter().filter(|ab| ab.id == key);
        let host = matches.next()?;
        matches.next().is_none().then_some(host)
    };

    // 1. Provoke: optional attacker-source trigger that untaps and requires blocking this combat.
    if expected_keywords.contains("provoke") {
        let is_provoke_source_effect = |effect: &Value| {
            let Some(map) = effect.as_object() else {
                return false;
            };
            if map.get("op").and_then(Value::as_str) != Some("offer_optional_effect") {
                return false;
            }
            let Some(children) = map.get("effects").and_then(Value::as_array) else {
                return false;
            };
            matches!(
                children.as_slice(),
                [child]
                    if child.get("op").and_then(Value::as_str)
                        == Some("require_blocking_this_combat")
                        && child.get("attacker").and_then(Value::as_str)
                            == Some("$source.zone_object")
                        && child.get("blocker").and_then(Value::as_str) == Some("$target.0")
                        && child.get("untap_blocker").and_then(Value::as_bool) == Some(true)
            )
        };
        let has_provoke = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.event != "creature.attacks"
                || src.active_zone != "battlefield"
                || !src.has_capability("trigger.keyword.provoke.fixed")
                || !src.has_capability("combat.block.requirement_this_combat")
                || !src.has_capability("permanent.untap.effect")
                || !src.has_capability("effect.choice.optional_fixed")
                || !src.effects.iter().any(is_provoke_source_effect)
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                host.kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::SelfAttacked
                }
            ) && host.targets.len() == 1
                && matches!(
                    host.instructions.as_slice(),
                    [Operation::OptionalControlled { optional }]
                        if optional.actor == RecipientRef::Controller
                            && matches!(
                                optional.body.as_slice(),
                                [Operation::RequireBlockingThisCombat {
                                    blocker: 0,
                                    untap_blocker: true,
                                }]
                            )
                )
        });
        if has_provoke {
            actual_keywords.insert("provoke".to_string());
        }
    }

    // 2. Reinforce: hand-owner priority stack activation with `discard_source: true`
    //    and exact `AddCounters(+1/+1, amount)` on `$target.0`.
    if expected_keywords.contains("reinforce") {
        let reinforce_amount = |src: &AbilityIR| -> Option<u32> {
            let mut matched = src.handlers.iter().filter_map(|handler| {
                let map = handler.as_object()?;
                if map.get("handler_id").and_then(Value::as_str)
                    != Some("ability.activated.fixed-counter-keyword.v1")
                    || map.get("schema_version").and_then(Value::as_u64) != Some(1)
                    || map.get("event").and_then(Value::as_str) != Some("activate")
                {
                    return None;
                }
                let ability = map.get("ability")?.as_object()?;
                if ability.get("mechanic").and_then(Value::as_str) != Some("reinforce") {
                    return None;
                }
                let amount = u32::try_from(ability.get("amount")?.as_u64()?).ok()?;
                (amount > 0).then_some(amount)
            });
            let amount = matched.next()?;
            matched.next().is_none().then_some(amount)
        };
        let has_reinforce = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.event != "activate"
                || src.active_zone != "hand"
                || !src.has_capability("activation.counter_keyword.fixed")
                || src
                    .cost_schema
                    .as_ref()
                    .and_then(|c| c.get("discard_source"))
                    .and_then(Value::as_bool)
                    != Some(true)
            {
                return false;
            }
            let Some(amount) = reinforce_amount(src) else {
                return false;
            };
            let source_effect_ok = matches!(
                src.effects.as_slice(),
                [effect]
                    if effect.get("op").and_then(Value::as_str) == Some("place_counters")
                        && effect.get("counter").and_then(Value::as_str) == Some("+1/+1")
                        && effect.get("amount").and_then(Value::as_u64) == Some(u64::from(amount))
                        && effect.get("card").and_then(Value::as_str) == Some("$target.0")
                        && effect.get("source").and_then(Value::as_str) == Some("$source")
            );
            if !source_effect_ok {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                &host.kind,
                AbilityKind::Activated { activation }
                    if activation.access == ActivationAccess::HandOwner
                        && activation.timing == ActivationTiming::Priority
                        && activation.result == ActivationResult::Stack
                        && activation.cost.discard_source
                        && !activation.cost.exile_source
                        && !activation.cost.sacrifice_source
                        && !activation.cost.tap_source
            ) && host.targets.len() == 1
                && matches!(
                    host.instructions.as_slice(),
                    [Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::PlusOnePlusOne,
                        count,
                    }] if *count == amount
                )
        });
        if has_reinforce {
            actual_keywords.insert("reinforce".to_string());
        }
    }

    // 3. Scavenge: graveyard-owner sorcery stack activation with `exile_source: true`
    //    and exact `AddCounters(+1/+1, amount)` on `$target.0`.
    if expected_keywords.contains("scavenge") {
        let scavenge_amount = |src: &AbilityIR| -> Option<u32> {
            let mut matched = src.handlers.iter().filter_map(|handler| {
                let map = handler.as_object()?;
                if map.get("handler_id").and_then(Value::as_str)
                    != Some("ability.activated.fixed-counter-keyword.v1")
                    || map.get("schema_version").and_then(Value::as_u64) != Some(1)
                    || map.get("event").and_then(Value::as_str) != Some("activate")
                {
                    return None;
                }
                let ability = map.get("ability")?.as_object()?;
                if ability.get("mechanic").and_then(Value::as_str) != Some("scavenge") {
                    return None;
                }
                let amount = u32::try_from(ability.get("amount")?.as_u64()?).ok()?;
                (amount > 0).then_some(amount)
            });
            let amount = matched.next()?;
            matched.next().is_none().then_some(amount)
        };
        let has_scavenge = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.event != "activate"
                || src.active_zone != "graveyard"
                || !src.has_capability("activation.counter_keyword.fixed")
                || src
                    .cost_schema
                    .as_ref()
                    .and_then(|c| c.get("exile_source"))
                    .and_then(Value::as_bool)
                    != Some(true)
            {
                return false;
            }
            let Some(amount) = scavenge_amount(src) else {
                return false;
            };
            let source_effect_ok = matches!(
                src.effects.as_slice(),
                [effect]
                    if effect.get("op").and_then(Value::as_str) == Some("place_counters")
                        && effect.get("counter").and_then(Value::as_str) == Some("+1/+1")
                        && effect.get("amount").and_then(Value::as_u64) == Some(u64::from(amount))
                        && effect.get("card").and_then(Value::as_str) == Some("$target.0")
                        && effect.get("source").and_then(Value::as_str) == Some("$source")
            );
            if !source_effect_ok {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                &host.kind,
                AbilityKind::Activated { activation }
                    if activation.access == ActivationAccess::GraveyardOwner
                        && activation.timing == ActivationTiming::Sorcery
                        && activation.result == ActivationResult::Stack
                        && activation.cost.exile_source
                        && !activation.cost.discard_source
                        && !activation.cost.sacrifice_source
                        && !activation.cost.tap_source
            ) && host.targets.len() == 1
                && matches!(
                    host.instructions.as_slice(),
                    [Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::PlusOnePlusOne,
                        count,
                    }] if *count == amount
                )
        });
        if has_scavenge {
            actual_keywords.insert("scavenge".to_string());
        }
    }
}

/// Strict double-locked keyword closure reconciliation for Wave 4B keyword packets:
/// - Dredge (+ paired mill): 11 cards (`dredge-keyword-replacement-v1` + `DrawReplacementRule::Dredge`)
/// - Evolve: 13 clean cards (`counter.producer.evolve` + `InterveningCondition::EvolveEntrantLarger` + `AddSourceCounters(+1/+1, 1)`); *Tyranid Prime* stays held on `"synapse creature"`
/// - Start your engines! / Max speed: 8 cards (`variant.speed.player` + `AbilityKind::StartYourEngines` / `PublicCondition::ControllerMaxSpeed`)
/// - Undaunted: 4 cards (`self-spell-cost-public-reduction-v1:undaunted` + `CastCostModifier` with `QueryDomain::OpponentCount`)
/// - Behold: 5 cards (`casting.additional_cost.fixed_behold` + `AlternativeCostOption::Behold`)
/// - Blight (alternative cast cost): 2 cards (`casting.additional_cost.fixed_blight` + `AlternativeCostOption::CounterPlacement` `-1/-1`)
/// - Gift: 2 cards (`casting.additional_cost.gift_card_spell` + `CostSpec.gift` `GiftKind::Card`)
/// - Formidable: 9 cards (strict `Formidable — ` line + `condition.characteristics.public_power_aggregate` + `PublicCondition::PublicPowerAggregateAtLeast(Power, Sum, 8)`)
/// - Endure (*Warden of the Grove*): `entrant-endure-original-source-counter-total-v1` + `Operation::Endure`
/// - Mobilize (*Avenger of the Fallen*): `mobilize-controller-graveyard-creature-count-v1` + `TriggerEvent::SelfAttacked` + `Operation::ChooseAttackingTokenDestinations`
/// - Landfall (composite DFC/MDFC faces, *Kazandu Mammoth // Kazandu Valley*): face-local `Landfall — ` line + `land.enter` + `Timing::Zone(Enter, Land)`
///
/// Matches strictly on unique `src.key == "{oracle_id}:{ability_id}"`, same face,
/// source `AbilityIR` evidence, and exact lowered host `AbilityDefinition`.
/// Keeps all labels strictly in `actual_keywords: BTreeSet<String>` (zero `enum Keyword` widening).
/// Caller MUST gate on `schema_version >= 6`.
pub(super) fn reconcile_wave4b_keywords(
    record: &CardRecord,
    program: &CardProgram,
    primary_face_id: &str,
    expected_keywords: &BTreeSet<String>,
    primary_abilities: &[AbilityDefinition],
    secondary_abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    use _np_rules_native::game::artifacts::cost::{AlternativeCostOption, GiftKind, ObjectCost};
    use _np_rules_native::game::artifacts::entry::{DrawReplacementRule, EntryRule};
    use _np_rules_native::game::artifacts::instruction::CounterKind;
    use _np_rules_native::game::artifacts::instruction_path::visit_instruction_paths;
    use _np_rules_native::game::artifacts::quantity::{
        EffectiveStat, PowerAggregateReduction, PublicCondition, QueryDomain,
    };
    use _np_rules_native::game::events::{InterveningCondition, Timing, ZoneTiming};

    let unique_key_and_face = |src: &AbilityIR| -> Option<String> {
        if src.key.is_empty() || src.ability_id.is_empty() {
            return None;
        }
        if src.key != format!("{}:{}", record.oracle_id, src.ability_id) {
            return None;
        }
        let mut matches = program
            .abilities
            .iter()
            .filter(|cand| cand.key == src.key);
        let _ = matches.next()?;
        if matches.next().is_some() {
            return None;
        }
        resolved_heading_face_id(record, program, src).map(str::to_owned)
    };

    let unique_lowered_host = |face_id: &str, key: &str| -> Option<&AbilityDefinition> {
        let face_abilities = if face_id == primary_face_id {
            primary_abilities
        } else {
            secondary_abilities
        };
        let mut matched = face_abilities.iter().filter(|ab| ab.id == key);
        let host = matched.next()?;
        matched.next().is_none().then_some(host)
    };

    let has_op = |ability: &AbilityDefinition, pred: &dyn Fn(&Operation) -> bool| -> bool {
        let mut found = false;
        for body in ability.all_instruction_bodies() {
            let _ = visit_instruction_paths(body, |_, op| {
                if pred(op) {
                    found = true;
                }
            });
            if found {
                return true;
            }
        }
        false
    };

    // 1. Dredge (+ paired mill): CR 702.52a.
    if expected_keywords.contains("dredge") {
        let has_dredge = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.event != "draw"
                || src.template_id() != Some("dredge-keyword-replacement-v1")
                || !src.has_capability("zone.draw.library_to_hand")
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                host.kind,
                AbilityKind::Entry {
                    rule: EntryRule::DrawReplacement {
                        rule: DrawReplacementRule::Dredge { mill_count },
                    },
                } if mill_count > 0
            )
        });
        if has_dredge {
            actual_keywords.insert("dredge".to_string());
            if expected_keywords.contains("mill") {
                actual_keywords.insert("mill".to_string());
            }
        }
    }

    // 2. Evolve: CR 702.100a.
    if expected_keywords.contains("evolve") {
        let has_evolve = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.event != "creature.enter"
                || !src.has_capability("counter.producer.evolve")
                || !src.has_capability("counter.producer.fixed_effect")
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            let trigger_ok = matches!(
                &host.kind,
                AbilityKind::Triggered { event }
                    if event
                        .subscriptions()
                        .iter()
                        .any(|sub| sub.intervening == Some(InterveningCondition::EvolveEntrantLarger))
            );
            trigger_ok
                && has_op(host, &|op| {
                    matches!(
                        op,
                        Operation::AddSourceCounters {
                            kind: CounterKind::PlusOnePlusOne,
                            count: 1,
                        }
                    )
                })
        });
        if has_evolve {
            actual_keywords.insert("evolve".to_string());
        }
    }

    // 3. Start your engines! & Max speed: CR 702.179.
    if expected_keywords.contains("start your engines!") {
        let has_sye = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.template_id() != Some("start-engines-player-speed-v1")
                || !src.has_capability("variant.speed.player")
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(host.kind, AbilityKind::StartYourEngines)
        });
        if has_sye {
            actual_keywords.insert("start your engines!".to_string());
        }
    }
    if expected_keywords.contains("max speed") {
        let has_max_speed = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("variant.speed.player") {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            match &host.kind {
                AbilityKind::MaxSpeedScope { child_ability_id } => {
                    unique_lowered_host(&face_id, child_ability_id).is_some()
                }
                AbilityKind::QualifiedContinuous { modifier } => {
                    modifier.condition == Some(PublicCondition::ControllerMaxSpeed)
                }
                AbilityKind::Activated { activation } => {
                    activation.requirements.condition == Some(PublicCondition::ControllerMaxSpeed)
                }
                AbilityKind::Triggered { event } => event.subscriptions().iter().any(|sub| {
                    sub.intervening
                        == Some(InterveningCondition::Public {
                            condition: PublicCondition::ControllerMaxSpeed,
                        })
                }),
                _ => false,
            }
        });
        if has_max_speed {
            actual_keywords.insert("max speed".to_string());
        }
    }

    // 4. Undaunted: CR 702.125a.
    if expected_keywords.contains("undaunted") {
        let has_undaunted = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.template_id() != Some("self-spell-cost-public-reduction-v1:undaunted")
                || !src.has_capability("casting.cost.undaunted")
                || !src.has_capability("casting.cost.self_public_reduction")
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                &host.kind,
                AbilityKind::CastCost { modifier }
                    if modifier.applies_to_self
                        && modifier.generic_reduction == 1
                        && modifier.generic_increase == 0
                        && modifier
                            .quantity
                            .as_ref()
                            .is_some_and(|qty| qty.domain == QueryDomain::OpponentCount)
            )
        });
        if has_undaunted {
            actual_keywords.insert("undaunted".to_string());
        }
    }

    // 5. Behold (additional cast cost): CR 701.62.
    if expected_keywords.contains("behold") {
        let has_behold = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("casting.additional_cost.fixed_behold") {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            host.costs.as_ref().is_some_and(|costs| {
                costs.objects.iter().any(|obj| {
                    matches!(
                        obj,
                        ObjectCost::Alternative { options }
                            if options
                                .iter()
                                .any(|opt| matches!(opt, AlternativeCostOption::Behold { .. }))
                    )
                })
            })
        });
        if has_behold {
            actual_keywords.insert("behold".to_string());
        }
    }

    // 6. Blight (alternative additional cast cost placing -1/-1 counters).
    if expected_keywords.contains("blight") {
        let has_blight_cost = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("casting.additional_cost.fixed_blight") {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            host.costs.as_ref().is_some_and(|costs| {
                costs.objects.iter().any(|obj| {
                    matches!(
                        obj,
                        ObjectCost::Alternative { options }
                            if options.iter().any(|opt| matches!(
                                opt,
                                AlternativeCostOption::CounterPlacement {
                                    amount,
                                    counter: CounterKind::MinusOneMinusOne,
                                    ..
                                } if *amount > 0
                            ))
                    )
                })
            })
        });
        if has_blight_cost {
            actual_keywords.insert("blight".to_string());
        }
    }

    // 7. Gift a card: CR 702.174a.
    if expected_keywords.contains("gift") {
        let has_gift = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("casting.additional_cost.gift_card_spell") {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            host.costs
                .as_ref()
                .and_then(|c| c.gift.as_ref())
                .is_some_and(|gift| gift.kind == GiftKind::Card)
        });
        if has_gift {
            actual_keywords.insert("gift".to_string());
        }
    }

    // 8. Formidable: CR 207.2c ability word paired with power sum >= 8 condition.
    if expected_keywords.contains("formidable") {
        let is_formidable_cond = |cond: &PublicCondition| {
            matches!(
                cond,
                PublicCondition::PublicPowerAggregateAtLeast {
                    characteristic: EffectiveStat::Power,
                    reduction: PowerAggregateReduction::Sum,
                    minimum: 8,
                }
            )
        };
        let has_formidable = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            let Some(line) = src.source_line() else {
                return false;
            };
            if !src.has_capability("condition.characteristics.public_power_aggregate")
                || !src.has_capability("quantity_expression.public_characteristic_aggregate")
            {
                return false;
            }
            let Some(face_text) = heading_face_oracle_text(record, &face_id, primary_face_id)
            else {
                return false;
            };
            if !printed_heading_line_matches(face_text, line, "formidable", false) {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            match &host.kind {
                AbilityKind::Activated { activation } => activation
                    .requirements
                    .condition
                    .as_ref()
                    .is_some_and(is_formidable_cond),
                AbilityKind::Triggered { event } => event.subscriptions().iter().any(|sub| {
                    matches!(
                        &sub.intervening,
                        Some(InterveningCondition::Public { condition })
                            if is_formidable_cond(condition)
                    )
                }),
                _ => false,
            }
        });
        if has_formidable {
            actual_keywords.insert("formidable".to_string());
        }
    }

    // 9. Endure (dynamic `Operation::Endure` form, e.g. Warden of the Grove).
    if expected_keywords.contains("endure") {
        let has_endure = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.template_id() != Some("entrant-endure-original-source-counter-total-v1")
                || !src
                    .effects
                    .iter()
                    .any(|fx| fx.get("op").and_then(Value::as_str) == Some("endure"))
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            has_op(host, &|op| matches!(op, Operation::Endure { .. }))
        });
        if has_endure {
            actual_keywords.insert("endure".to_string());
        }
    }

    // 10. Mobilize (graveyard-count form, e.g. Avenger of the Fallen).
    // Uses `..` wildcard on `ChooseAttackingTokenDestinations` so it remains
    // compatible with `W4A-Repair-Attacking`'s `destination_scope` field.
    if expected_keywords.contains("mobilize") {
        let has_mobilize = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if let Some(count) = tokens::myriad::fixed_mobilize_count(src) {
                let Some(host) = unique_lowered_host(&face_id, &src.key) else { return false; };
                let Some(companion) = host.created_group_sacrifice_companion() else { return false; };
                return matches!(host.instructions.as_slice(), [Operation::ChooseAttackingTokenDestinations {
                    amount: _np_rules_native::game::artifacts::quantity::AmountExpr::Fixed(actual), ..
                }] if *actual == count)
                    && unique_lowered_host(&face_id, &companion).is_some_and(|child| child.is_created_group_sacrifice());
            }
            if src.template_id() != Some("mobilize-controller-graveyard-creature-count-v1")
                || !src.effects.iter().any(|fx| {
                    fx.get("op").and_then(Value::as_str)
                        == Some("choose_fixed_attacking_token_destinations")
                })
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                host.kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::SelfAttacked,
                }
            ) && has_op(host, &|op| {
                matches!(op, Operation::ChooseAttackingTokenDestinations { .. })
            })
        });
        if has_mobilize {
            actual_keywords.insert("mobilize".to_string());
        }
    }

    // 11. Landfall on composite DFC/MDFC oracle text (where `record.faces` is empty
    // and each section starts with `"{face_id}: "`, e.g. Kazandu Mammoth // Kazandu Valley).
    if expected_keywords.contains("landfall") && !actual_keywords.contains("landfall") {
        let has_composite_landfall = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            let Some(line) = src.source_line() else {
                return false;
            };
            if src.event != "land.enter" {
                return false;
            }
            let Some(face_text) = composite_face_oracle_text(record, &face_id).or_else(|| {
                heading_face_oracle_text(record, &face_id, primary_face_id).map(str::to_owned)
            }) else {
                return false;
            };
            if !printed_heading_line_matches(&face_text, line, "landfall", false) {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                &host.kind,
                AbilityKind::Triggered { event }
                    if event.subscriptions().iter().any(|sub| {
                        matches!(
                            &sub.timing,
                            Timing::Zone {
                                transition: ZoneTiming::Enter,
                                predicate,
                                ..
                            } if predicate.types_all.contains(&CardType::Land)
                        )
                    })
            )
        });
        if has_composite_landfall {
            actual_keywords.insert("landfall".to_string());
        }
    }
}

/// Strict double-locked keyword closure reconciliation for Wave 5A keyword packets:
/// - Prepared (28 cards): `preparation-enters-prepared-v1` + `replacement.zone.prepared-entry.v1` + `EntryRule::EntersPrepared`
/// - Daybound / Nightbound / Transform (21 cards): distinct faces carrying `daybound-static-v1` / `nightbound-static-v1` + `AbilityKind::Daybound` / `AbilityKind::Nightbound`
/// - Incubate (+ paired Transform, 18 cards): `token.creation.incubate` + `permanent.transform.face_change` + `op: "incubate"` + `Operation::Incubate`
/// - Spree (8 cards): `casting.additional_cost.spree_fixed_modes` + `CostSpec.mode_mana_prices` with `max_modes == modes.len()`
/// - Tiered (+ bullet labels, 3 cards): `casting.additional_cost.tiered_fixed_modes` + contiguous `mode_labels` + anchored bullet lines + `CostSpec.mode_mana_prices` with `max_modes == 1`
/// - Escalate (1 card): `casting.escalate.fixed_mana` + `CostSpec.escalate` matching `modes.len()`
/// - Qualified hexproof (`hexproof` / `hexproof from`, 1 card): `target.protection.hexproof_qualified` + `QualifiedContinuousModifier.hexproof_from{,_qualities}`
/// - Synapse creature (1 card): `continuous-fixed-keyword-event-grant-v1` + anchored heading line + `QualifiedContinuousModifier.granted_abilities`
/// - Kal-if-fee (1 card): `entry-optional-fight-watched-death-draw-v1` + anchored heading line + `Triggered` + `Operation::OptionalControlled`
/// - Granted/token/choice keywords (5 cards): `first strike` (`Continuous`), `indestructible` (`ModifySelectionCharacteristics`), `lifelink` (`CreateToken` derivative), `vigilance` (`ChooseOption`)
/// - Library keyword search filter (`hexproof` / `reach`, 1 card): `library.search.creature_keyword_top` + `LibrarySelection::SearchLibrary { filter.keywords_any }`
///
/// Explicitly holds out upstream/uncompiled items (`no-host`, `random-modes`, `blitz`, `no-mode`,
/// `escape`, `mill`, `toxic`), `siege` (11 cards awaiting defeat-transform trigger), and `paradigm`
/// (3 cards awaiting recurring-copy artifact).
/// Caller MUST gate on `schema_version >= 6`.
pub(super) fn reconcile_wave5a_keywords(
    record: &CardRecord,
    program: &CardProgram,
    primary_face_id: &str,
    expected_keywords: &BTreeSet<String>,
    primary_abilities: &[AbilityDefinition],
    secondary_abilities: &[AbilityDefinition],
    derivatives: &[TokenDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    use _np_rules_native::game::artifacts::entry::EntryRule;
    use _np_rules_native::game::artifacts::instruction_path::visit_instruction_paths;
    use _np_rules_native::game::artifacts::LibrarySelection;

    let unique_key_and_face = |src: &AbilityIR| -> Option<String> {
        if src.key.is_empty() || src.ability_id.is_empty() {
            return None;
        }
        if src.key != format!("{}:{}", record.oracle_id, src.ability_id) {
            return None;
        }
        let mut matches = program
            .abilities
            .iter()
            .filter(|cand| cand.key == src.key);
        let first = matches.next()?;
        if matches.next().is_some() || !std::ptr::eq(first, src) {
            return None;
        }
        resolved_heading_face_id(record, program, src).map(str::to_owned)
    };

    let unique_lowered_host = |face_id: &str, key: &str| -> Option<&AbilityDefinition> {
        let face_abilities = if face_id == primary_face_id {
            primary_abilities
        } else {
            secondary_abilities
        };
        let mut matched = face_abilities.iter().filter(|ab| ab.id == key);
        let host = matched.next()?;
        matched.next().is_none().then_some(host)
    };

    let has_op = |ability: &AbilityDefinition, pred: &dyn Fn(&Operation) -> bool| -> bool {
        let mut found = false;
        for body in ability.all_instruction_bodies() {
            let _ = visit_instruction_paths(body, |_, op| {
                if pred(op) {
                    found = true;
                }
            });
            if found {
                return true;
            }
        }
        false
    };

    // 1. Prepared (28 cards): `preparation-enters-prepared-v1` + `EntryRule::EntersPrepared`.
    if expected_keywords.contains("prepared") {
        let has_prepared = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            let has_handler = src.handlers.iter().any(|h| {
                h.get("handler_id").and_then(Value::as_str)
                    == Some("replacement.zone.prepared-entry.v1")
            });
            if src.template_id() != Some("preparation-enters-prepared-v1")
                || !src.has_capability("card.preparation.fixed_entry_spell")
                || src.active_zone != "all"
                || !has_handler
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                host.kind,
                AbilityKind::Entry {
                    rule: EntryRule::EntersPrepared,
                }
            )
        });
        if has_prepared {
            actual_keywords.insert("prepared".to_string());
        }
    }

    // 2. Daybound / Nightbound / Transform (21 cards): CR 702.145.
    if expected_keywords.contains("daybound") || expected_keywords.contains("nightbound") {
        let daybound_face = program.abilities.iter().find_map(|src| {
            let face_id = unique_key_and_face(src)?;
            if src.event != "continuous"
                || src.active_zone != "battlefield"
                || src.template_id() != Some("daybound-static-v1")
                || !src.has_capability("card_form.day_night")
            {
                return None;
            }
            let host = unique_lowered_host(&face_id, &src.key)?;
            matches!(host.kind, AbilityKind::Daybound).then_some(face_id)
        });
        let nightbound_face = program.abilities.iter().find_map(|src| {
            let face_id = unique_key_and_face(src)?;
            if src.event != "continuous"
                || src.active_zone != "battlefield"
                || src.template_id() != Some("nightbound-static-v1")
                || !src.has_capability("card_form.day_night")
            {
                return None;
            }
            let host = unique_lowered_host(&face_id, &src.key)?;
            matches!(host.kind, AbilityKind::Nightbound).then_some(face_id)
        });
        if daybound_face.is_some() && expected_keywords.contains("daybound") {
            actual_keywords.insert("daybound".to_string());
        }
        if nightbound_face.is_some() && expected_keywords.contains("nightbound") {
            actual_keywords.insert("nightbound".to_string());
        }
        if let (Some(day_f), Some(night_f)) = (daybound_face, nightbound_face) {
            if day_f != night_f
                && !secondary_abilities.is_empty()
                && expected_keywords.contains("transform")
            {
                actual_keywords.insert("transform".to_string());
            }
        }
    }

    // 3. Incubate (+ paired transform, 18 cards): CR 701.51a.
    if expected_keywords.contains("incubate") {
        let has_incubate = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if let Ok(Some((event, operations))) = triggers::cast_results::lower(6, src)
                && matches!(operations.as_slice(), [Operation::Incubate { .. }])
            {
                return unique_lowered_host(&face_id, &src.key).is_some_and(|host|
                    host.kind == (AbilityKind::Triggered { event }) && host.instructions == operations);
            }
            if !src.has_capability("token.creation.incubate")
                || !src.has_capability("permanent.transform.face_change")
                || !src
                    .effects
                    .iter()
                    .any(|fx| fx.get("op").and_then(Value::as_str) == Some("incubate"))
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            has_op(host, &|op| matches!(op, Operation::Incubate { .. }))
        });
        if has_incubate {
            actual_keywords.insert("incubate".to_string());
            if expected_keywords.contains("transform") {
                actual_keywords.insert("transform".to_string());
            }
        }
    }

    // 4. Spree (8 cards): CR 702.172.
    if expected_keywords.contains("spree") {
        let has_spree = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("casting.additional_cost.spree_fixed_modes")
                || !src.has_capability("choice.modal.fixed_nonrepeating")
                || src
                    .cost_schema
                    .as_ref()
                    .and_then(|c| c.get("spree"))
                    .is_none()
                || src
                    .target_schema
                    .as_ref()
                    .and_then(|t| t.get("modes"))
                    .is_none()
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(host.kind, AbilityKind::Spell)
                && host.modes.len() >= 2
                && host
                    .costs
                    .as_ref()
                    .and_then(|c| c.mode_mana_prices.as_ref())
                    .is_some_and(|m| {
                        m.mode_costs.len() == host.modes.len()
                            && usize::from(m.max_modes) == host.modes.len()
                    })
        });
        if has_spree {
            actual_keywords.insert("spree".to_string());
        }
    }

    // 5. Tiered (+ bullet labels, 3 cards): CR 702.181.
    if expected_keywords.contains("tiered") {
        for src in &program.abilities {
            let Some(face_id) = unique_key_and_face(src) else {
                continue;
            };
            let Some(header_line) = src.source_line() else {
                continue;
            };
            if !src.has_capability("casting.additional_cost.tiered_fixed_modes")
                || !src.has_capability("choice.modal.fixed_nonrepeating")
            {
                continue;
            }
            let Some(labels_map) = src
                .cost_schema
                .as_ref()
                .and_then(|c| c.get("tiered"))
                .and_then(|t| t.get("mode_labels"))
                .and_then(Value::as_object)
            else {
                continue;
            };
            if labels_map.len() < 2 {
                continue;
            }
            let Some(face_text) = heading_face_oracle_text(record, &face_id, primary_face_id)
            else {
                continue;
            };
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                continue;
            };
            if !matches!(host.kind, AbilityKind::Spell)
                || host.modes.len() != labels_map.len()
                || !host
                    .costs
                    .as_ref()
                    .and_then(|c| c.mode_mana_prices.as_ref())
                    .is_some_and(|m| m.mode_costs.len() == host.modes.len() && m.max_modes == 1)
            {
                continue;
            }
            let mut verified_labels = Vec::with_capacity(labels_map.len());
            let mut all_ok = true;
            for idx in 1..=labels_map.len() {
                let Some(label) = labels_map
                    .get(&format!("mode_{idx}"))
                    .and_then(Value::as_str)
                else {
                    all_ok = false;
                    break;
                };
                if !modal_bullet_line_matches(face_text, header_line.saturating_add(idx as u32), label)
                {
                    all_ok = false;
                    break;
                }
                verified_labels.push(label.to_ascii_lowercase());
            }
            if all_ok {
                actual_keywords.insert("tiered".to_string());
                for label in verified_labels {
                    if expected_keywords.contains(&label) {
                        actual_keywords.insert(label);
                    }
                }
                break;
            }
        }
    }

    // 6. Escalate (1 card): CR 702.120a.
    if expected_keywords.contains("escalate") {
        let has_escalate = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            let has_cost_carrier = src.cost_schema.as_ref().and_then(Value::as_object).is_some_and(
                |c| {
                    c.contains_key("escalate_mana")
                        || c.contains_key("escalate_tap")
                        || c.contains_key("escalate_discard")
                },
            );
            if !src.has_capability("casting.escalate.fixed_mana")
                || !src.has_capability("choice.modal.fixed_nonrepeating")
                || !has_cost_carrier
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(host.kind, AbilityKind::Spell)
                && host.modes.len() >= 2
                && host
                    .costs
                    .as_ref()
                    .and_then(|c| c.escalate.as_ref())
                    .is_some_and(|e| usize::from(e.mode_count) == host.modes.len())
        });
        if has_escalate {
            actual_keywords.insert("escalate".to_string());
        }
    }

    // 6b. Entwine (20 cards): CR 702.42a.
    if expected_keywords.contains("entwine") {
        let has_entwine = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            let has_cost_carrier = src
                .cost_schema
                .as_ref()
                .and_then(Value::as_object)
                .is_some_and(|c| c.contains_key("entwine"));
            if !src.has_capability("casting.additional_cost.entwine_fixed_modes")
                || !src.has_capability("choice.modal.fixed_nonrepeating")
                || !has_cost_carrier
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(host.kind, AbilityKind::Spell)
                && host.modes.len() >= 2
                && host
                    .costs
                    .as_ref()
                    .and_then(|c| c.entwine.as_ref())
                    .is_some_and(|e| e.mode_ids.len() == host.modes.len())
        });
        if has_entwine {
            actual_keywords.insert("entwine".to_string());
        }
    }

    // 6c. Conspire (10 cards): CR 702.78.
    if expected_keywords.contains("conspire") {
        let has_conspire = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.event != "cast.cost"
                || !src.has_capability("casting.additional_cost.conspire_fixed_tap")
            {
                return false;
            }
            let Some(instance_id) = src.handlers.iter().find_map(|row| {
                if row.get("handler_id").and_then(Value::as_str)
                    != Some("casting.conspire.fixed-tap.v1")
                {
                    return None;
                }
                row.get("conspire")
                    .and_then(|c| c.get("instance_id"))
                    .and_then(Value::as_str)
            }) else {
                return false;
            };
            let face_abilities = if face_id == primary_face_id {
                primary_abilities
            } else {
                secondary_abilities
            };
            face_abilities.iter().any(|ab| {
                matches!(ab.kind, AbilityKind::Spell)
                    && ab.costs.as_ref().is_some_and(|c| {
                        c.conspire.iter().any(|spec| spec.instance_id == instance_id)
                    })
            })
        });
        if has_conspire {
            actual_keywords.insert("conspire".to_string());
        }
    }

    // 7. Qualified hexproof (`hexproof` / `hexproof from`, CR 702.11d).
    if expected_keywords.contains("hexproof") || expected_keywords.contains("hexproof from") {
        let has_qualified_hexproof = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if src.event != "continuous"
                || src.template_id() != Some("printed-keyword-list-v1")
                || !src.has_capability("target.protection.hexproof_qualified")
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                &host.kind,
                AbilityKind::QualifiedContinuous { modifier }
                    if !modifier.hexproof_from.is_empty()
                        || !modifier.hexproof_from_qualities.is_empty()
            )
        });
        if has_qualified_hexproof {
            if expected_keywords.contains("hexproof") {
                actual_keywords.insert("hexproof".to_string());
            }
            if expected_keywords.contains("hexproof from") {
                actual_keywords.insert("hexproof from".to_string());
            }
        }
    }

    // 8. Synapse creature (keyword-event grant heading, e.g. Tyranid Prime).
    if expected_keywords.contains("synapse creature") {
        let has_synapse = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            let Some(line) = src.source_line() else {
                return false;
            };
            if src.event != "characteristics.evaluate"
                || src.template_id() != Some("continuous-fixed-keyword-event-grant-v1")
                || !src.has_capability("continuous.ability.fixed_keyword_event_grant")
                || !src.has_capability("counter.producer.evolve")
            {
                return false;
            }
            let Some(face_text) = heading_face_oracle_text(record, &face_id, primary_face_id)
            else {
                return false;
            };
            if !printed_heading_line_matches(face_text, line, "synapse creature", false) {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                &host.kind,
                AbilityKind::QualifiedContinuous { modifier }
                    if !modifier.granted_abilities.is_empty()
            )
        });
        if has_synapse {
            actual_keywords.insert("synapse creature".to_string());
        }
    }

    // 9. Kal-if-fee (T'Pring, Never Parted): held fail-closed until admission/header.rs
    // and runtime delayed death-draw represent both optional fight and watched-death draw.
    let _ = expected_keywords.contains("kal-if-fee");

    // 10. Granted / token / choice keywords (5 cards): exact lowered keyword witness.
    if expected_keywords.contains("first strike") {
        let has_first_strike_grant = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("combat.damage.participation.strike_steps")
                || !src.has_capability("continuous.attached.fixed_characteristics")
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            matches!(
                &host.kind,
                AbilityKind::Continuous { modifier }
                    if modifier.modifier.keywords.contains(&Keyword::FirstStrike)
            )
        });
        if has_first_strike_grant {
            actual_keywords.insert("first strike".to_string());
        }
    }
    if expected_keywords.contains("indestructible") {
        let has_indestructible_grant = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("permanent.indestructible.ordinary") {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            has_op(host, &|op| {
                matches!(
                    op,
                    Operation::ModifySelectionCharacteristics { keywords, .. }
                        if keywords.contains(&Keyword::Indestructible)
                )
            })
        });
        if has_indestructible_grant {
            actual_keywords.insert("indestructible".to_string());
        }
    }
    if expected_keywords.contains("lifelink") {
        let has_lifelink_token = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("damage.result.lifelink")
                || !src.has_capability("token.creation.fixed_definition")
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            has_op(host, &|op| {
                matches!(
                    op,
                    Operation::CreateToken { token, .. }
                        if derivatives
                            .iter()
                            .any(|tok| tok.id == *token && tok.keywords.contains(&Keyword::Lifelink))
                )
            })
        });
        if has_lifelink_token {
            actual_keywords.insert("lifelink".to_string());
        }
    }
    if expected_keywords.contains("vigilance") {
        let has_vigilance_choice = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("combat.attack.vigilance") {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            has_op(host, &|op| {
                matches!(
                    op,
                    Operation::ChooseOption { options, .. }
                        if options.iter().flatten().any(|inner| match inner {
                            Operation::ModifySelection { modifier, .. }
                            | Operation::ModifyTarget { modifier, .. } => {
                                modifier.keywords.contains(&Keyword::Vigilance)
                            }
                            _ => false,
                        })
                )
            })
        });
        if has_vigilance_choice {
            actual_keywords.insert("vigilance".to_string());
        }
    }

    // 11. Qualified creature keyword library search filter (e.g. Mwonvuli Beast Tracker).
    for kw in ["hexproof", "reach"] {
        if !expected_keywords.contains(kw) || actual_keywords.contains(kw) {
            continue;
        }
        let has_search_filter = program.abilities.iter().any(|src| {
            let Some(face_id) = unique_key_and_face(src) else {
                return false;
            };
            if !src.has_capability("library.search.creature_keyword_top")
                || !src.has_capability("library.search.qualified_card")
            {
                return false;
            }
            let Some(host) = unique_lowered_host(&face_id, &src.key) else {
                return false;
            };
            has_op(host, &|op| {
                matches!(
                    op,
                    Operation::Library {
                        instruction: LibraryInstruction::Selection {
                            selection: LibrarySelection::SearchLibrary { filter, .. },
                        },
                    } if filter.keywords_any.iter().any(|k| k.eq_ignore_ascii_case(kw))
                )
            })
        });
        if has_search_filter {
            actual_keywords.insert(kw.to_string());
        }
    }
}

/// Strict AST-witnessed keyword closure reconciliation for Wave 7A keywords (schema-v6 gated).
///
/// Every keyword is added ONLY when the card's actual lowered typed `AbilityDefinition` /
/// `Operation` / `TriggerEvent` / `ActivationSpec` / `EntryRule` / `DamageRule` /
/// `TokenCreationReplacementRule` / `CastPermission` proves that exact mechanic is compiled:
/// - `transform`: `CastPermission::Disturb` (distinct faces, with secondary face) or
///   `Operation::ReanimateAttachmentDeparture { transformed: true }` (with secondary face).
///   Siege defeat-transform (11 cards) remains deferred.
/// - `splice`: `AbilityKind::Splice { .. }`
/// - `ascend`: `AbilityKind::Ascend`
/// - `encore`: `ActivationAccess::GraveyardOwner` + `Operation::EncoreTokens`
/// - `exploit`: `Operation::Exploit` or `Timing::SelfExploited` subscription
/// - `monstrosity`: `Operation::Monstrosity { .. }`
/// - `renown`: `Operation::Renown { .. }`
/// - `unleash`: `EntryRule::OptionalCounters { +1/+1, 1 }` AND `QualifiedContinuous`
///   `CantBlock` guarded by `SourceCounterAtLeast { +1/+1, 1 }` on `SourceObject`
/// - `graft`: `EntryRule::PlusOneCounters { amount > 0 }` AND `Operation::OfferGraftCounterMovement`
/// - `equip`: `ActivationSpec.requirements.attachment == Some(AttachmentActivation::Equip)`
/// - `kinship`: `Operation::KinshipReveal { .. }`
/// - `reconfigure`: both `ReconfigureAttach` and `ReconfigureUnattach` activations
/// - `forecast`: `ActivationAccess::HandOwner` + `activation.requirements.forecast`
/// - `mill`: `DamageRule::PreventAllWithAftermath { MillRecipient | MillOpponents }` or
///   `DamageRule::ReplaceWithCountersAndMill` (positive factor)
/// - `treasure` / `food`: `TokenCreationReplacement` adding a matching subtype or
///   `TokenReplacementEffect::ReplacePredefinedArtifactSet`
///
/// Read Ahead is checked separately against the complete Saga chapter and entry rules.
/// 11 Siege `transform` cards (awaiting defeat-transform trigger), `Typhoid Mary, Fractured` (`treasure`).
pub(super) fn reconcile_wave7a_keywords(
    expected_keywords: &BTreeSet<String>,
    primary_abilities: &[AbilityDefinition],
    secondary_abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    use _np_rules_native::game::artifacts::activation_requirements::AttachmentActivation;
    use _np_rules_native::game::artifacts::continuous::RecipientBinding;
    use _np_rules_native::game::artifacts::damage_rules::{DamagePreventionAftermath, DamageRule};
    use _np_rules_native::game::artifacts::entry::EntryRule;
    use _np_rules_native::game::artifacts::instruction::CounterKind;
    use _np_rules_native::game::artifacts::instruction_path::visit_instruction_paths;
    use _np_rules_native::game::artifacts::TokenReplacementEffect;
    use _np_rules_native::game::artifacts::quantity::PublicCondition;
    use _np_rules_native::game::combat::declaration_rules::DeclarationRestriction;
    use _np_rules_native::game::events::Timing;

    let has_op = |ability: &AbilityDefinition, pred: &dyn Fn(&Operation) -> bool| -> bool {
        let mut found = false;
        for body in ability.all_instruction_bodies() {
            let _ = visit_instruction_paths(body, |_, op| {
                if pred(op) {
                    found = true;
                }
            });
            if found {
                return true;
            }
        }
        false
    };

    let all_abilities = || primary_abilities.iter().chain(secondary_abilities.iter());

    if expected_keywords.contains("transform")
        && !actual_keywords.contains("transform")
        && !secondary_abilities.is_empty()
    {
        let has_disturb_transform = all_abilities().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::CastPermission {
                    permission: CastPermission::Disturb {
                        front_face,
                        back_face,
                        ..
                    },
                } if front_face != back_face
            )
        });
        let has_attachment_return_transform = all_abilities().any(|ab| {
            has_op(ab, &|op| {
                matches!(
                    op,
                    Operation::ReanimateAttachmentDeparture {
                        transformed: true,
                        ..
                    }
                )
            })
        });
        if has_disturb_transform || has_attachment_return_transform {
            actual_keywords.insert("transform".to_string());
        }
    }

    if expected_keywords.contains("splice")
        && all_abilities().any(|ab| matches!(ab.kind, AbilityKind::Splice { .. }))
    {
        actual_keywords.insert("splice".to_string());
    }

    if expected_keywords.contains("ascend")
        && all_abilities().any(|ab| matches!(ab.kind, AbilityKind::Ascend))
    {
        actual_keywords.insert("ascend".to_string());
    }

    if expected_keywords.contains("encore")
        && all_abilities().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::Activated { activation }
                    if activation.access == ActivationAccess::GraveyardOwner
            ) && has_op(ab, &|op| matches!(op, Operation::EncoreTokens))
        })
    {
        actual_keywords.insert("encore".to_string());
    }

    if expected_keywords.contains("exploit")
        && all_abilities().any(|ab| {
            has_op(ab, &|op| matches!(op, Operation::Exploit))
                || matches!(
                    &ab.kind,
                    AbilityKind::Triggered { event }
                        if event
                            .subscriptions()
                            .iter()
                            .any(|sub| matches!(sub.timing, Timing::SelfExploited))
                )
        })
    {
        actual_keywords.insert("exploit".to_string());
    }

    if expected_keywords.contains("monstrosity")
        && all_abilities().any(|ab| has_op(ab, &|op| matches!(op,
            Operation::Monstrosity { .. } | Operation::MonstrosityFromControlledCreatureCounters)))
    {
        actual_keywords.insert("monstrosity".to_string());
    }

    if expected_keywords.contains("renown")
        && all_abilities().any(|ab| has_op(ab, &|op| matches!(op, Operation::Renown { .. })))
    {
        actual_keywords.insert("renown".to_string());
    }

    if expected_keywords.contains("unleash") {
        let has_entry = all_abilities().any(|ab| {
            matches!(
                ab.kind,
                AbilityKind::Entry {
                    rule: EntryRule::OptionalCounters {
                        counter: CounterKind::PlusOnePlusOne,
                        amount: 1,
                    },
                }
            )
        });
        let has_cant_block = all_abilities().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::QualifiedContinuous { modifier }
                    if matches!(modifier.base.recipients, RecipientBinding::SourceObject { .. })
                        && modifier.condition
                            == Some(PublicCondition::SourceCounterAtLeast {
                                counter: CounterKind::PlusOnePlusOne,
                                minimum: 1,
                            })
                        && modifier
                            .declaration_rules
                            .contains(&DeclarationRestriction::CantBlock)
            )
        });
        if has_entry && has_cant_block {
            actual_keywords.insert("unleash".to_string());
        }
    }

    if expected_keywords.contains("graft") {
        let has_entry = all_abilities().any(|ab| {
            matches!(
                ab.kind,
                AbilityKind::Entry {
                    rule: EntryRule::PlusOneCounters { amount },
                } if amount > 0
            )
        });
        let has_move = all_abilities()
            .any(|ab| has_op(ab, &|op| matches!(op, Operation::OfferGraftCounterMovement)));
        if has_entry && has_move {
            actual_keywords.insert("graft".to_string());
        }
    }

    if expected_keywords.contains("equip")
        && all_abilities().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::Activated { activation }
                    if activation.requirements.attachment == Some(AttachmentActivation::Equip)
            )
        })
    {
        actual_keywords.insert("equip".to_string());
    }

    if expected_keywords.contains("kinship")
        && all_abilities().any(|ab| has_op(ab, &|op| matches!(op, Operation::KinshipReveal { .. })))
    {
        actual_keywords.insert("kinship".to_string());
    }

    if expected_keywords.contains("reconfigure") {
        let has_attach = all_abilities().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::Activated { activation }
                    if activation.requirements.attachment
                        == Some(AttachmentActivation::ReconfigureAttach)
            )
        });
        let has_unattach = all_abilities().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::Activated { activation }
                    if activation.requirements.attachment
                        == Some(AttachmentActivation::ReconfigureUnattach)
            )
        });
        if has_attach && has_unattach {
            actual_keywords.insert("reconfigure".to_string());
        }
    }

    if expected_keywords.contains("forecast")
        && all_abilities().any(|ab| {
            matches!(
                &ab.kind,
                AbilityKind::Activated { activation }
                    if activation.access == ActivationAccess::HandOwner
                        && activation.requirements.forecast
            )
        })
    {
        actual_keywords.insert("forecast".to_string());
    }

    if expected_keywords.contains("mill")
        && !actual_keywords.contains("mill")
        && all_abilities().any(|ab| match &ab.kind {
            AbilityKind::DamageRule { rule } => match rule {
                DamageRule::PreventAllWithAftermath {
                    aftermath:
                        DamagePreventionAftermath::MillRecipient { factor }
                        | DamagePreventionAftermath::MillOpponents { factor },
                    ..
                } => *factor > 0,
                DamageRule::ReplaceWithCountersAndMill { mill_factor, .. } => *mill_factor > 0,
                _ => false,
            },
            _ => false,
        })
    {
        actual_keywords.insert("mill".to_string());
    }

    for subtype in ["treasure", "food"] {
        if expected_keywords.contains(subtype)
            && !actual_keywords.contains(subtype)
            && all_abilities().any(|ab| match &ab.kind {
                AbilityKind::TokenCreationReplacement { rule } => match &rule.effect {
                    TokenReplacementEffect::AddTokens { token, .. } => token
                        .subtypes
                        .iter()
                        .any(|s| s.eq_ignore_ascii_case(subtype)),
                    TokenReplacementEffect::ReplacePredefinedArtifactSet => true,
                    _ => false,
                },
                _ => false,
            })
        {
            actual_keywords.insert(subtype.to_string());
        }
    }
}
