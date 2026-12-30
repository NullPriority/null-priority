//! Select values from already-issued policy choice domains.

use super::super::actions::target_index;
use super::super::state::SeatId;
use super::super::view::Observation;
use super::super::wire::{Action, ChoiceSlot, ChoiceValue, ManaModeId, Offer, Target};
use super::priority;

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
) -> Option<Vec<ChoiceValue>> {
    let index = target_index(&slot.id)?;
    if slot.max != 1 || slot.min > slot.max {
        return None;
    }
    let best = slot
        .options
        .iter()
        .filter_map(|value| match value {
            ChoiceValue::Target { target } => {
                priority::target_score(view, seat, offer, index, *target)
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
