//! Bounded strategic replies over current, explicitly issued V5 domains.

use super::super::artifacts::library::LibraryInstruction;
use super::super::artifacts::private_selection::{
    HandSelection, LandPlacement, LandSearch, LibrarySelection,
};
use super::super::artifacts::{CardType, Keyword, ManaColor, Operation};
use super::super::effects::PrivateOperand;
use super::super::events::ZoneChoiceKind;
use super::super::scheduler::Step;
use super::super::state::SeatId;
use super::super::view::Observation;
use super::super::wire::{Action, ChoiceInput, ChoiceSlot, ChoiceValue, Offer, Selection};

pub(super) fn selection(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    factorized: bool,
) -> Option<Option<Selection>> {
    if offer.action != Action::Choose {
        return None;
    }
    if let Some(advice) = view
        .private_selection_advice()
        .filter(|advice| advice.offer == offer.id)
    {
        let [slot] = offer.choices.as_slice() else {
            return Some(None);
        };
        if !factorized
            && matches!(
                advice.operand,
                PrivateOperand::Library(LibrarySelection::TopToHand { look: 3 })
                    | PrivateOperand::Hand(HandSelection::PutLandTapped)
            )
        {
            return Some(None);
        }
        let ordered = matches!(
            advice.operand,
            PrivateOperand::Library(
                LibrarySelection::OrderTop { .. }
                    | LibrarySelection::TopToHand { look: 3 }
                    | LibrarySelection::SearchLand {
                        search: LandSearch {
                            placement: LandPlacement::FirstTappedSecondToHand,
                            ..
                        },
                    }
            )
        );
        if advice.ordered != ordered {
            return Some(None);
        }
        return Some(view.player(seat).and_then(|player| {
            super::library::private_selection(player, advice.operand, slot, &advice.options)
        }));
    }
    if let Some(advice) = view
        .entry_advice()
        .filter(|advice| advice.offer == offer.id)
    {
        let [slot] = offer.choices.as_slice() else {
            return Some(None);
        };
        let selected = match advice.kind {
            ZoneChoiceKind::EntryColor { .. } if slot.id == "entry_color" => {
                entry_color(view, seat, slot)
            }
            ZoneChoiceKind::EntryPayLife { .. } if slot.id == "entry_life" => {
                // Paying requires a supported immediate benefit. A normal tapped
                // entry preserves life when the current scope cannot establish one.
                super::option(slot, "enter_tapped")
            }
            _ => None,
        };
        return Some(selected.and_then(|choice| singleton(slot, choice)));
    }
    if factorized
        && let [slot] = offer.choices.as_slice()
        && slot.id == "effect_mana_color"
    {
        return Some(entry_color(view, seat, slot).and_then(|choice| singleton(slot, choice)));
    }
    if let [slot] = offer.choices.as_slice()
        && slot.id == "optional_effect"
    {
        return Some(optional_effect(view, seat, offer, slot));
    }
    offer
        .choices
        .iter()
        .any(|slot| {
            matches!(
                slot.id.as_str(),
                "entry_color" | "entry_life" | "selection_cards"
            )
        })
        .then_some(None)
}

fn optional_effect(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
    slot: &ChoiceSlot,
) -> Option<Selection> {
    let declined = super::option(slot, "decline")?;
    let player = view.player(seat)?;
    let target = |index: u8| {
        view.stack
            .last()
            .filter(|frame| frame.controller == seat)
            .and_then(|frame| frame.targets.get(usize::from(index)))
            .copied()
    };
    let useful = match view.offer_effects(offer.id).unwrap_or_default() {
        [
            Operation::Library {
                instruction:
                    LibraryInstruction::SearchBasicLand { .. } | LibraryInstruction::Selection { .. },
            },
        ] => player.library_count > 0,
        [
            Operation::Library {
                instruction: LibraryInstruction::Shuffle,
            },
        ] => false,
        [
            Operation::Draw { amount },
            Operation::SelectFromHand {
                instruction: HandSelection::Discard { count },
            },
        ] => *amount > u32::from(*count) && (*amount as usize) < player.library_count,
        [
            operation @ (Operation::ReturnToHand { target: index }
            | Operation::Damage { target: index, .. }),
        ] => target(*index).is_some_and(|target| {
            super::priority::score_effect(view, seat, offer, operation, target).is_some()
        }),
        [Operation::DestructionBatch { batch }] => batch
            .recipients
            .announced_slot()
            .and_then(|slot| u8::try_from(slot).ok())
            .and_then(target)
            .is_some_and(|target| {
                super::priority::score_effect(
                    view,
                    seat,
                    offer,
                    &Operation::Destroy { target: 0 },
                    target,
                )
                .is_some()
            }),
        _ => {
            return super::choices::optional_effect(view, seat, offer, slot)
                .and_then(|value| singleton(slot, value));
        }
    };
    let preferred = if useful {
        super::option(slot, "apply").unwrap_or(declined)
    } else {
        declined
    };
    singleton(slot, preferred)
}

pub(super) fn resolution_payment(offer: &Offer) -> bool {
    offer.action == Action::Choose && super::has_slot(offer, "resolution_payment")
}

pub(super) fn singleton(slot: &ChoiceSlot, choice: ChoiceValue) -> Option<Selection> {
    (slot.min <= 1 && slot.max == 1 && slot.accepts(&choice)).then(|| Selection {
        choices: vec![ChoiceInput {
            slot: slot.id.clone(),
            values: vec![choice],
        }],
    })
}

fn entry_color(view: &Observation, seat: SeatId, slot: &ChoiceSlot) -> Option<ChoiceValue> {
    let player = view.player(seat)?;
    slot.options
        .iter()
        .filter_map(|choice| {
            let ChoiceValue::Option { id } = choice else {
                return None;
            };
            let color = match id.as_str() {
                "W" => ManaColor::White,
                "U" => ManaColor::Blue,
                "B" => ManaColor::Black,
                "R" => ManaColor::Red,
                "G" => ManaColor::Green,
                _ => return None,
            };
            let hand = player
                .hand
                .iter()
                .filter(|card| card.colors.contains(&color))
                .count();
            let creatures = player
                .battlefield
                .iter()
                .filter(|card| {
                    card.card_types.contains(&CardType::Creature) && card.colors.contains(&color)
                })
                .count();
            Some((hand.saturating_mul(2).saturating_add(creatures), choice))
        })
        .max_by_key(|(score, _)| *score)
        .map(|(_, choice)| choice.clone())
}

pub(super) fn complete_combat_minimum(slot: &ChoiceSlot, choices: &mut Vec<ChoiceValue>) {
    for candidate in &slot.options {
        if choices.len() >= usize::from(slot.min) {
            break;
        }
        let is_aim = matches!(candidate, ChoiceValue::Target { .. })
            || matches!(
                candidate,
                ChoiceValue::Option { id }
                    if super::super::combat::parse_attack_aim_option_id(id).is_some()
            );
        if is_aim && !choices.contains(candidate) {
            choices.push(candidate.clone());
        }
    }
}

/// Upper bound on the incremental quoted price for an observed precombat
/// benefit. Forecasting the next declaration grants stays with the Game.
pub(super) fn kicked_entry_margin(view: &Observation, seat: SeatId, offer: &Offer) -> Option<u64> {
    if view.turn.active != seat || view.turn.step != Step::PrecombatMain {
        return None;
    }
    let defense = view
        .players
        .iter()
        .filter(|player| player.seat != seat && !player.eliminated)
        .map(|player| super::untapped_creature_count(&player.battlefield))
        .min()?;
    let mut attackers = std::collections::BTreeSet::new();
    let mut beneficial_power = 0u64;
    for boost in view
        .kicked_entry_modifiers(offer.id)
        .iter()
        .take(super::MAX_OPTIONS)
    {
        let Some(card) = super::battlefield_card(view, boost.reference) else {
            continue;
        };
        if card.controller == seat
            && !card.tapped
            && card.power.is_some_and(|power| power > 0)
            && card.card_types.contains(&CardType::Creature)
            && !card.keywords.contains(&Keyword::Defender)
            && (card.keywords.contains(&Keyword::Haste) || boost.keywords.contains(&Keyword::Haste))
            && boost.power > 0
            && attackers.insert(card.reference)
        {
            beneficial_power = beneficial_power.saturating_add(boost.power as u64);
        }
    }
    (attackers.len() > defense).then_some(beneficial_power.min(2))
}
