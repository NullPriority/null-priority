//! Select values from already-issued policy choice domains.

use std::collections::BTreeSet;

use _np_rules_native::game::actions::{mode_target_index, target_index};
use _np_rules_native::game::artifacts::instruction::RecipientRef;
use _np_rules_native::game::artifacts::{CardType, Operation};
use _np_rules_native::game::state::SeatId;
use _np_rules_native::game::view::Observation;
use _np_rules_native::game::wire::{Action, ChoiceSlot, ChoiceValue, ManaModeId, Offer, Target};
use super::{MAX_ADVICE_OPERATIONS, priority};

pub(super) fn is_target_slot(action: &Action, slot: &ChoiceSlot) -> bool {
    matches!(
        action,
        Action::Cast { .. } | Action::Activate { .. } | Action::ChooseTriggerTargets { .. }
    ) && target_index(&slot.id).is_some()
}

pub(super) fn is_grouped_or_modal_target_slot(slot: &ChoiceSlot) -> bool {
    use _np_rules_native::game::actions::{DeclarationSlot, declaration_slot};

    if matches!(
        declaration_slot(&slot.id),
        Some(DeclarationSlot::TargetGroup(_))
    ) || mode_target_index(&slot.id).is_some()
    {
        return true;
    }
    if let Some((mode, rest)) = slot
        .id
        .strip_prefix("mode_")
        .and_then(|s| s.split_once('_'))
        && let Ok(parsed) = mode.parse::<u16>()
        && mode == parsed.to_string()
    {
        return matches!(
            declaration_slot(rest),
            Some(DeclarationSlot::TargetGroup(_))
        );
    }
    false
}

pub(super) fn distinct_target_options(
    slot: &ChoiceSlot,
    count: usize,
    excluded: &BTreeSet<Target>,
) -> Vec<ChoiceValue> {
    let mut seen = BTreeSet::new();
    let mut preferred = Vec::new();
    let mut fallback = Vec::new();
    for value in &slot.options {
        let ChoiceValue::Target { target } = value else {
            continue;
        };
        if !seen.insert(*target) {
            continue;
        }
        if excluded.contains(target) {
            fallback.push(value.clone());
        } else {
            preferred.push(value.clone());
        }
    }
    preferred.extend(fallback);
    preferred.truncate(count);
    preferred
}

pub(super) fn targets(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    slot: &ChoiceSlot,
    tactical: bool,
    extended: bool,
    factorized: bool,
    version: super::PolicyVersion,
    slot_index: usize,
    mut details: Option<&mut Vec<super::DecisionDetail>>,
) -> Option<Vec<ChoiceValue>> {
    let index = target_index(&slot.id)?;
    if tactical {
        let mandatory = matches!(offer.action, Action::ChooseTriggerTargets { .. });
        let plan = (version.level() >= 8)
            .then(|| super::strategy::plan(view, seat, offer, version))
            .flatten();
        let mut candidates: Vec<_> = slot
            .options
            .iter()
            .enumerate()
            .filter_map(|(candidate, value)| {
                let ChoiceValue::Target { target } = value else {
                    return None;
                };
                let (score, reason) = if let Some(plan) = &plan {
                    plan.evaluate(*target)?
                } else {
                    let score = priority::target_score(view, seat, offer, index, *target, true)
                        .or_else(|| {
                            extended
                                .then(|| {
                                    priority::extended_target_score(
                                        view, seat, offer, index, *target, factorized,
                                    )
                                })
                                .flatten()
                        })
                        .or_else(|| (mandatory && slot.min > 0).then_some(i32::MIN))?;
                    (
                        score,
                        if score == i32::MIN {
                            "required_target_fallback"
                        } else {
                            "tactical_target"
                        },
                    )
                };
                if let Some(log) = details.as_deref_mut() {
                    log.push(
                        super::DecisionDetail::new(
                            "target",
                            candidate,
                            i64::from(score),
                            false,
                            reason,
                        )
                        .in_slot(slot_index),
                    );
                }
                Some((score, *target, value, candidate))
            })
            .collect();
        candidates.sort_by_key(|(score, ..)| std::cmp::Reverse(*score));
        let mut distinct = BTreeSet::new();
        let count = usize::from(slot.min.max(1).min(slot.max));
        let selected: Vec<_> = candidates
            .into_iter()
            .filter(|(_, target, ..)| distinct.insert(*target))
            .take(count)
            .map(|(_, _, value, candidate)| {
                if let Some(log) = details.as_deref_mut()
                    && let Some(row) = log.iter_mut().rev().find(|r| {
                        r.slot == Some(slot_index)
                            && r.candidate == candidate
                            && r.stage == "target"
                    })
                {
                    row.selected = true;
                }
                value.clone()
            })
            .collect();
        return (selected.len() >= usize::from(slot.min)).then_some(selected);
    }
    if slot.max != 1 || slot.min > slot.max {
        return None;
    }
    let best = slot
        .options
        .iter()
        .filter_map(|value| match value {
            ChoiceValue::Target { target } => {
                priority::target_score(view, seat, offer, index, *target, false)
                    .map(|score| (score, value))
            }
            _ => None,
        })
        .max_by_key(|(score, _)| *score)
        .map(|(_, choice)| choice.clone());
    // A triggered target nomination is mandatory and already legal. If the
    // source has no public strategic hint, use the first issued target.
    let chosen = best.or_else(|| {
        if matches!(offer.action, Action::ChooseTriggerTargets { .. }) && slot.min == 1 {
            return slot
                .options
                .iter()
                .find(|value| matches!(value, ChoiceValue::Target { .. }))
                .cloned();
        }
        None
    });
    if chosen.is_none() && slot.min != 0 {
        return None;
    }
    Some(chosen.into_iter().collect())
}

pub(super) fn is_cost_object(slot: &ChoiceSlot) -> bool {
    !slot.options.is_empty()
        && slot
            .options
            .iter()
            .all(|value| matches!(value, ChoiceValue::CostObject { .. }))
}

pub(super) fn cost_objects(
    view: &Observation,
    seat: SeatId,
    slot: &ChoiceSlot,
) -> Option<Vec<ChoiceValue>> {
    let mut candidates: Vec<_> = slot
        .options
        .iter()
        .filter_map(|value| {
            let ChoiceValue::CostObject { object } = value else {
                return None;
            };
            Some((cost_value(view, seat, *object), *object, value))
        })
        .collect();
    candidates.sort_by_key(|(score, _, _)| *score);
    let mut distinct = BTreeSet::new();
    let selected: Vec<_> = candidates
        .into_iter()
        .filter(|(_, object, _)| distinct.insert(*object))
        .take(usize::from(slot.min))
        .map(|(_, _, value)| value.clone())
        .collect();
    (selected.len() == usize::from(slot.min)).then_some(selected)
}

pub(super) fn cost_value(view: &Observation, seat: SeatId, object: super::ObjectRef) -> i32 {
    view.visible_card(object)
        .filter(|card| card.controller == seat)
        .map_or(30, |card| {
            priority::card_value(card)
                + if card.card_types.contains(&CardType::Land) {
                    20
                } else {
                    0
                }
        })
}

pub(super) fn optional_effect(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    slot: &ChoiceSlot,
) -> Option<ChoiceValue> {
    if slot.min != 1 || slot.max != 1 || slot.options.len() != 2 {
        return None;
    }
    let apply = super::option(slot, "apply")?;
    let decline = super::option(slot, "decline")?;
    let Some(player) = view.player(seat) else {
        return Some(decline);
    };
    let Some(effects) = view.offer_effects(offer.id) else {
        return Some(decline);
    };
    if effects.len() > MAX_ADVICE_OPERATIONS {
        return Some(decline);
    }
    let mut draw = 0u64;
    let mut gain = 0u64;
    let mut benefit = false;
    for effect in effects {
        match effect {
            Operation::Draw { amount } => draw = draw.saturating_add(u64::from(*amount)),
            Operation::DrawFor {
                amount,
                recipient: RecipientRef::Controller,
            } => draw = draw.saturating_add(u64::from(*amount)),
            Operation::DrawEachPlayer { amount } => {
                draw = draw.saturating_add(u64::from(*amount));
            }
            Operation::GainLife { amount } => gain = gain.saturating_add(u64::from(*amount)),
            Operation::GainLifeAmount {
                recipient: RecipientRef::Controller,
                ..
            } => benefit = true,
            Operation::AdditionalLandPlay | Operation::AdditionalLandPlays { .. } => {
                if view.turn.active == seat && super::land_count(&player.hand) > 0 {
                    benefit = true;
                } else {
                    return Some(decline);
                }
            }
            Operation::AddOneMana
            | Operation::UntapSource
            | Operation::ReanimateSourceTapped
            | Operation::ReanimateSourceUntapped
            | Operation::UnearthSource => {
                benefit = true;
            }
            Operation::CreateToken {
                count,
                recipient: None | Some(RecipientRef::Controller),
                ..
            } if *count > 0 => benefit = true,
            Operation::CreateTokenAmount {
                recipient: None | Some(RecipientRef::Controller),
                ..
            }
            | Operation::CreateTokenDynamicPT {
                recipient: None | Some(RecipientRef::Controller),
                ..
            }
            | Operation::CreateTokenAttackThisCombat { .. }
            | Operation::CreateTokenThenAttachSource { .. }
            | Operation::CreateTokenFightOpponents { .. } => benefit = true,
            _ => return Some(decline),
        }
    }
    Some(
        if (draw > 0 || gain > 0 || benefit) && draw <= player.library_count as u64 {
            apply
        } else {
            decline
        },
    )
}

pub(super) fn is_mana_output(slot: &ChoiceSlot) -> bool {
    !slot.options.is_empty()
        && slot
            .options
            .iter()
            .all(|value| matches!(value, ChoiceValue::ManaOutput { .. }))
}

pub(super) fn has_mana_output(offer: &Offer) -> bool {
    offer.choices.iter().any(is_mana_output)
}

pub(super) fn mana_output(view: &Observation, seat: SeatId, slot: &ChoiceSlot) -> Vec<ChoiceValue> {
    if slot.max != 1 || slot.min > slot.max {
        return Vec::new();
    }
    let Some(player) = view.player(seat) else {
        return Vec::new();
    };
    slot.options
        .iter()
        .filter_map(|value| match value {
            ChoiceValue::ManaOutput {
                mode: ManaModeId::Color(color),
            } => Some(((1, u32::MAX - player.mana[color.index()]), value)),
            ChoiceValue::ManaOutput {
                mode: ManaModeId::Bundle(bundle),
            } => {
                let total = bundle.iter().copied().fold(0u32, u32::saturating_add);
                let max_existing = bundle
                    .iter()
                    .enumerate()
                    .filter(|(_, amount)| **amount > 0)
                    .map(|(idx, _)| player.mana[idx])
                    .max()
                    .unwrap_or(0);
                Some(((total, u32::MAX - max_existing), value))
            }
            ChoiceValue::ManaOutput {
                mode: ManaModeId::Fixed,
            } => Some(((1, 0), value)),
            ChoiceValue::ManaOutput {
                mode: ManaModeId::Zero,
            } => Some(((0, 0), value)),
            _ => None,
        })
        .max_by_key(|(score, _)| *score)
        .map(|(_, choice)| choice.clone())
        .into_iter()
        .collect()
}

pub(super) fn keep_legend(view: &Observation, seat: SeatId, slot: &ChoiceSlot) -> Vec<ChoiceValue> {
    slot.options
        .iter()
        .filter_map(|value| {
            let object = super::choice_object(value)?;
            let card = view
                .visible_card(object)
                .filter(|card| card.controller == seat)?;
            Some((priority::card_value(card), value))
        })
        .max_by_key(|(score, _)| *score)
        .map(|(_, choice)| choice.clone())
        .into_iter()
        .collect()
}

pub(super) fn trigger_order(slot: &ChoiceSlot) -> Option<Vec<ChoiceValue>> {
    (slot.min == slot.max
        && usize::from(slot.min) == slot.options.len()
        && slot
            .options
            .iter()
            .all(|value| matches!(value, ChoiceValue::Option { .. })))
    .then(|| slot.options.clone())
}
