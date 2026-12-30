//! Select values from already-issued policy choice domains.

use std::collections::BTreeSet;

use super::super::actions::target_index;
use super::super::artifacts::{CardType, Operation};
use super::super::state::SeatId;
use super::super::view::Observation;
use super::super::wire::{Action, ChoiceSlot, ChoiceValue, ManaModeId, Offer, Target};
use super::{MAX_ADVICE_OPERATIONS, priority};

pub(super) fn is_target_slot(action: &Action, slot: &ChoiceSlot) -> bool {
    matches!(
        action,
        Action::Cast { .. } | Action::Activate { .. } | Action::ChooseTriggerTargets { .. }
    ) && target_index(&slot.id).is_some()
}

pub(super) fn targets(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    slot: &ChoiceSlot,
    tactical: bool,
    extended: bool,
    factorized: bool,
) -> Option<Vec<ChoiceValue>> {
    let index = target_index(&slot.id)?;
    if tactical {
        let mandatory = matches!(offer.action, Action::ChooseTriggerTargets { .. });
        let mut candidates: Vec<_> = slot
            .options
            .iter()
            .filter_map(|value| {
                let ChoiceValue::Target { target } = value else {
                    return None;
                };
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
                Some((score, *target, value))
            })
            .collect();
        candidates.sort_by_key(|(score, _, _)| std::cmp::Reverse(*score));
        let mut distinct = BTreeSet::new();
        let count = usize::from(slot.min.max(1).min(slot.max));
        let selected: Vec<_> = candidates
            .into_iter()
            .filter(|(_, target, _)| distinct.insert(*target))
            .take(count)
            .map(|(_, _, value)| value.clone())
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
    for effect in effects {
        match effect {
            Operation::Draw { amount } => draw = draw.saturating_add(u64::from(*amount)),
            Operation::GainLife { amount } => gain = gain.saturating_add(u64::from(*amount)),
            _ => return Some(decline),
        }
    }
    Some(
        if (draw > 0 || gain > 0) && draw <= player.library_count as u64 {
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
        .filter_map(|value| match value {
            ChoiceValue::Target {
                target: Target::Object { object },
            } => {
                let card = view
                    .visible_card(*object)
                    .filter(|card| card.controller == seat)?;
                Some((priority::card_value(card), value))
            }
            _ => None,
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
