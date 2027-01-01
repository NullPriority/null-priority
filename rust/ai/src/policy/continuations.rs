//! Bounded strategic replies over current, explicitly issued V5 domains.

use _np_rules_native::game::artifacts::instruction::{PublicZoneSelection, RecipientRef};
use _np_rules_native::game::artifacts::library::LibraryInstruction;
use _np_rules_native::game::artifacts::private_selection::{
    HandSelection, LandPlacement, LandSearch, LibrarySelection,
};
use _np_rules_native::game::artifacts::{CardType, Keyword, ManaColor, Operation};
use _np_rules_native::game::effects::PrivateOperand;
use _np_rules_native::game::events::ZoneChoiceKind;
use _np_rules_native::game::scheduler::Step;
use _np_rules_native::game::state::SeatId;
use _np_rules_native::game::view::Observation;
use _np_rules_native::game::wire::{Action, ChoiceInput, ChoiceSlot, ChoiceValue, Offer, Selection};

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
        if let [cards, bottom] = offer.choices.as_slice()
            && cards.id == "selection_cards"
            && _np_rules_native::game::scheduler::is_library_remainder_order(&bottom.id)
        {
            let chosen: Vec<_> = cards.options.iter().take(usize::from(cards.max)).cloned().collect();
            let order: Vec<_> = bottom.options.iter().filter(|value| !chosen.contains(value)).cloned().collect();
            return Some(Some(Selection { choices: vec![
                ChoiceInput { slot: cards.id.clone(), values: chosen },
                ChoiceInput { slot: bottom.id.clone(), values: order },
            ] }));
        }
        let [slot] = offer.choices.as_slice() else {
            return Some(None);
        };
        if !factorized
            && matches!(
                &advice.operand,
                PrivateOperand::Library(LibrarySelection::TopToHand { look: 3 })
                    | PrivateOperand::Hand(
                        HandSelection::PutLandTapped | HandSelection::PutCard { .. },
                    )
            )
        {
            return Some(None);
        }
        let ordered = match &advice.operand {
            PrivateOperand::Library(
                LibrarySelection::OrderTop { .. } | LibrarySelection::OrderTopByPaidX
                    | LibrarySelection::TopToHand { look: 3 }
                    | LibrarySelection::SearchLibrary { ordered: true, .. }
                    | LibrarySelection::SearchLand {
                        search:
                            LandSearch {
                                placement: LandPlacement::FirstTappedSecondToHand,
                                ..
                            },
                    },
            ) => true,
            PrivateOperand::Hand(HandSelection::PutCardBack { count, .. })
            | PrivateOperand::Hand(HandSelection::PutCardToLibraryTop { count }) => {
                advice.options.len().min(usize::from(*count)) > 1
            }
            _ => false,
        };
        if advice.ordered != ordered {
            return Some(None);
        }
        return Some(view.player(seat).and_then(|player| {
            super::library::private_selection(player, advice.operand.clone(), slot, &advice.options)
        }));
    }
    if let Some(advice) = view
        .entry_advice()
        .filter(|advice| advice.offer == offer.id)
    {
        let [slot] = offer.choices.as_slice() else {
            return Some(None);
        };
        let selected = match &advice.kind {
            ZoneChoiceKind::EntryColor { .. } if slot.id == "entry_color" => {
                entry_color(view, seat, slot)
            }
            ZoneChoiceKind::EntryPayLife { .. } if slot.id == "entry_life" => {
                // Paying requires a supported immediate benefit. A normal tapped
                // entry preserves life when the current scope cannot establish one.
                super::option(slot, "enter_tapped").or_else(|| super::forced_value(slot))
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
    // Unannotated `entry_color`, `entry_life`, and `selection_cards` (such as
    // controlled attachment sets or revealed Aura entries) fall through to
    // `Policy::selection` rather than stalling on a missing advice record.
    None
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
            Operation::DrawFor {
                amount,
                recipient: RecipientRef::Controller,
            },
        ] => *amount > 0 && (*amount as usize) < player.library_count,
        [Operation::DrawEachPlayer { amount }] => {
            *amount > 0 && player.hand_count <= 3 && (*amount as usize) < player.library_count
        }
        [Operation::AdditionalLandPlay | Operation::AdditionalLandPlays { .. }] => {
            view.turn.active == seat && super::land_count(&player.hand) > 0
        }
        [Operation::AddOneMana]
        | [Operation::UntapSource]
        | [Operation::ReanimateSourceTapped]
        | [Operation::ReanimateSourceUntapped]
        | [Operation::UnearthSource]
        | [Operation::CreateTokenAttackThisCombat { .. }]
        | [Operation::CreateTokenThenAttachSource { .. }]
        | [Operation::CreateTokenFightOpponents { .. }] => true,
        [
            Operation::CreateToken {
                count,
                recipient: None | Some(RecipientRef::Controller),
                ..
            },
        ] => *count > 0,
        [Operation::MovePublicZoneSet { selection }] => match selection {
            PublicZoneSelection::AnnouncedPlayerGraveyardsToExile => view.stack.last()
                .filter(|frame| frame.controller == seat)
                .is_some_and(|frame| frame.targets.iter().any(|target| {
                    matches!(target, _np_rules_native::game::wire::Target::Player { seat: other }
                        if *other != seat && view.player(*other).is_some_and(|player|
                            !player.eliminated && !player.graveyard.is_empty()))
                })),
            PublicZoneSelection::OpponentsGraveyardsToExile => view
                .players
                .iter()
                .any(|other| other.seat != seat && !other.eliminated && !other.graveyard.is_empty()),
            PublicZoneSelection::BattlefieldCreaturesToHand => {
                let creature_total = |cards: &[_np_rules_native::game::view::CardView]| -> i32 {
                    cards
                        .iter()
                        .filter(|card| card.card_types.contains(&CardType::Creature))
                        .map(super::priority::card_value)
                        .sum()
                };
                let own = creature_total(&player.battlefield);
                let enemies: i32 = view
                    .players
                    .iter()
                    .filter(|other| other.seat != seat && !other.eliminated)
                    .map(|other| creature_total(&other.battlefield))
                    .sum();
                enemies > own
            }
            PublicZoneSelection::CurrentTurnGraveyard { .. }
            | PublicZoneSelection::ExileAllHandsAndGraveyards { .. }
            | PublicZoneSelection::OpponentCreaturesByIslandCountToHand
            | PublicZoneSelection::BattlefieldCreaturePowerAgainstHandSize { .. }
            | PublicZoneSelection::OwnGraveyardCreaturesAndPlaneswalkersByAnnouncedX
            | PublicZoneSelection::Filtered { .. } | PublicZoneSelection::SameName { .. } => false,
        },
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

pub(super) fn entry_color(view: &Observation, seat: SeatId, slot: &ChoiceSlot) -> Option<ChoiceValue> {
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
                    if _np_rules_native::game::combat::parse_attack_aim_option_id(id).is_some()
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
