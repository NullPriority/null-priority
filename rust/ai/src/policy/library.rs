//! Rank only scoped, issued library values for a pending actor's choice.

use std::collections::BTreeSet;

use _np_rules_native::game::artifacts::CardType;
use _np_rules_native::game::artifacts::library::LibraryInstruction;
use _np_rules_native::game::artifacts::private_selection::{
    HandSelection, LandPlacement, LibrarySearchDestination, LibrarySelection,
};
use _np_rules_native::game::effects::PrivateOperand;
use _np_rules_native::game::state::{ObjectRef, SeatId};
use _np_rules_native::game::view::{LibraryCandidateView, Observation, PlayerView};
use _np_rules_native::game::wire::{Action, ChoiceInput, ChoiceSlot, Offer, Selection};
#[cfg(test)]
use _np_rules_native::game::wire::ChoiceValue;

/// Outer None is an ordinary offer. An authenticated library prompt that we cannot
/// fill is a policy stop instead of an unchecked generic optional choice.
pub(super) fn selection(
    view: &Observation,
    seat: SeatId,
    offer: &Offer,
) -> Option<Option<Selection>> {
    if !matches!(offer.action, Action::Choose) {
        return None;
    }
    let Some(advice) = view
        .library_advice()
        .filter(|advice| advice.offer == offer.id)
    else {
        return offer
            .choices
            .iter()
            .any(|slot| {
                matches!(
                    slot.id.as_str(),
                    "scry_top"
                        | "scry_bottom"
                        | "surveil_top"
                        | "surveil_graveyard"
                        | "explore_top"
                        | "explore_graveyard"
                        | "search_cards"
                        | "reveal_until_bottom"
                        | "reveal_until_graveyard"
                )
            })
            .then_some(None);
    };
    Some((|| {
        let player = view.player(seat)?;
        let hand_lands = super::land_count(&player.hand);
        let lands = super::land_count(&player.battlefield);
        let candidate = |reference| {
            advice
                .options
                .iter()
                .find(|entry| super::choice_object(&entry.issued) == Some(reference))
        };
        let score_candidate = |reference| {
            let entry = candidate(reference)?;
            Some(draw_card_value(entry, hand_lands, lands, true))
        };
        let choices = match &advice.kind {
            LibraryInstruction::RevealCreatureOtherwiseMayBottom => {
                let [top, bottom] = offer.choices.as_slice() else { return None; };
                if top.options.len() != 1 || advice.options.len() != 1 { return None; }
                scry(top, bottom, score_candidate)?.to_vec()
            }
            LibraryInstruction::Scry { count } => {
                let [top, bottom] = offer.choices.as_slice() else {
                    return None;
                };
                let observed = usize::try_from(*count).ok()?.min(player.library_count);
                if top.options.len() != observed || advice.options.len() != observed {
                    return None;
                }
                scry(top, bottom, score_candidate)?.to_vec()
            }
            LibraryInstruction::Surveil { count } => {
                let [top, graveyard] = offer.choices.as_slice() else {
                    return None;
                };
                let observed = usize::try_from(*count).ok()?.min(player.library_count);
                if top.options.len() != observed || advice.options.len() != observed {
                    return None;
                }
                partition_library_choice(
                    top,
                    graveyard,
                    "surveil_top",
                    "surveil_graveyard",
                    false,
                    score_candidate,
                )?
                .to_vec()
            }
            LibraryInstruction::Explore { .. } => {
                let [top, graveyard] = offer.choices.as_slice() else {
                    return None;
                };
                if top.options.len() != advice.options.len() {
                    return None;
                }
                partition_library_choice(
                    top,
                    graveyard,
                    "explore_top",
                    "explore_graveyard",
                    false,
                    score_candidate,
                )?
                .to_vec()
            }
            LibraryInstruction::SearchBasicLand { .. } => {
                let [slot] = offer.choices.as_slice() else {
                    return None;
                };
                let value = |reference| {
                    let entry = candidate(reference)?;
                    let matching = player
                        .battlefield
                        .iter()
                        .filter(|card| card.definition.as_ref() == Some(&entry.definition))
                        .count();
                    // Rare among known matching basics, with sober value for an
                    // extra land. This is neither a price solver nor hidden lookahead.
                    Some(8 - i32::try_from(matching.min(6)).ok()?)
                };
                vec![basic_search(slot, value)?]
            }
            LibraryInstruction::MillAndFollowup { .. }
            | LibraryInstruction::MillAmountAndFollowup { .. } => {
                let [slot] = offer.choices.as_slice() else { return None };
                if slot.options.len() != advice.options.len() { return None; }
                vec![mill_followup(slot, score_candidate)?]
            }
            LibraryInstruction::RevealThroughLand { .. } | LibraryInstruction::RevealUntil { .. } => {
                let [slot] = offer.choices.as_slice() else {
                    return None;
                };
                if !matches!(slot.id.as_str(), "reveal_until_bottom" | "reveal_until_graveyard")
                    || slot.min != slot.max
                    || usize::from(slot.min) != slot.options.len()
                {
                    return None;
                }
                vec![ChoiceInput {
                    slot: slot.id.clone(),
                    values: slot.options.clone(),
                }]
            }
            _ => return None,
        };
        Some(Selection { choices })
    })())
}

/// Select the exact ordered batch that the current native private prompt grants.
/// The same occurrence identifier is used only for equality and validation.
pub(super) fn private_selection(
    player: &PlayerView,
    operand: PrivateOperand,
    slot: &ChoiceSlot,
    observed: &[LibraryCandidateView],
) -> Option<Selection> {
    if slot.id != "selection_cards"
        || slot.min > slot.max
        || observed.len() != slot.options.len()
        || !observed
            .iter()
            .zip(&slot.options)
            .all(|(row, option)| &row.issued == option)
    {
        return None;
    }
    let mut distinct = BTreeSet::new();
    if !observed
        .iter()
        .all(|row| super::choice_object(&row.issued).is_some_and(|reference| distinct.insert(reference)))
    {
        return None;
    }

    if let PrivateOperand::Hand(hand) = &operand
        && hand.is_collection()
    {
        let mut values = Vec::new();
        let mut types = Vec::new();
        for row in observed {
            if values.len() == usize::from(slot.max) {
                break;
            }
            types.push((row.card_types.contains(&CardType::Creature), row.card_types.contains(&CardType::Land)));
            if hand.accepts_collection(&types) {
                values.push(row.issued.clone());
            } else {
                types.pop();
            }
        }
        if values.len() < usize::from(slot.min) {
            return None;
        }
        return Some(Selection {
            choices: vec![ChoiceInput { slot: slot.id.clone(), values }],
        });
    }
    let hand_lands = super::land_count(&player.hand);
    let board_lands = super::land_count(&player.battlefield);
    let board_lands_named = |row: &LibraryCandidateView| {
        player
            .battlefield
            .iter()
            .filter(|card| card.definition.as_ref() == Some(&row.definition))
            .count()
    };
    let mut ranked: Vec<_> = observed
        .iter()
        .map(|row| {
            let land = row.card_types.contains(&CardType::Land);
            let value = match &operand {
                PrivateOperand::SearchPartition(_) | PrivateOperand::SearchDepartedName => return None,
                PrivateOperand::Hand(HandSelection::PutCreatures { .. }
                    | HandSelection::PutFilteredCards { .. } | HandSelection::PutUpToTwoLandsTapped
                    | HandSelection::PutCreatureAndLand | HandSelection::PutCreatureOrSpacecraftWithLandCounters | HandSelection::PutAttacking { .. }) => return None,
                PrivateOperand::Hand(HandSelection::RecruitDiscard { .. })
                | PrivateOperand::Hand(HandSelection::Discard { .. }) => {
                    -draw_card_value(row, hand_lands, board_lands, false)
                }
                PrivateOperand::Hand(
                    HandSelection::PutLand
                    | HandSelection::PutLandTapped
                    | HandSelection::PutLandWithSubtypeLife { .. }
                    | HandSelection::PutLandCountBoundedPermanentTapped
                    | HandSelection::PutCard { .. },
                )
                | PrivateOperand::Library(LibrarySelection::SearchLand { .. }) => {
                    if land {
                        12 - board_lands_named(row).min(10) as i32
                    } else {
                        return None;
                    }
                }
                PrivateOperand::Library(LibrarySelection::SearchLibrary {
                    filter,
                    destination:
                        LibrarySearchDestination::Battlefield
                        | LibrarySearchDestination::BattlefieldTapped,
                    ..
                }) if filter.types_all == [CardType::Land] && land => {
                    12 - board_lands_named(row).min(10) as i32
                }
                PrivateOperand::Library(
                    LibrarySelection::OrderTop { .. } | LibrarySelection::OrderTopByPaidX
                        | LibrarySelection::TopToHand { .. }
                        | LibrarySelection::TopToHandAndRest { .. }
                        | LibrarySelection::TopFilteredToHandAndRest { .. }
                        | LibrarySelection::TopAllMatchingToHandAndRest { .. }
                        | LibrarySelection::TopOptionalSlotsToHandAndRest { .. }
                        | LibrarySelection::TopToHandAndTop { .. }
                        | LibrarySelection::TopLandTapped | LibrarySelection::TopLand
                        | LibrarySelection::TopLandTappedOtherwiseHand | LibrarySelection::TopLandTappedOrBottom
                        | LibrarySelection::TopOptionalGraveyard { .. }
                        | LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard
                        | LibrarySelection::SearchLibrary { .. }
                        | LibrarySelection::SearchTargetedLibrary { .. },
                ) => draw_card_value(row, hand_lands, board_lands, false),
                PrivateOperand::Hand(
                    HandSelection::PutCardBack { .. } | HandSelection::BottomThenDraw { .. } | HandSelection::ShuffleSelectedThenDraw
                        | HandSelection::DiscardAll | HandSelection::PutCardToLibraryTop { .. },
                ) => -draw_card_value(row, hand_lands, board_lands, false),
                PrivateOperand::VariableSelection { .. } => {
                    draw_card_value(row, hand_lands, board_lands, false)
                }
            };
            Some((value, &row.issued))
        })
        .collect::<Option<Vec<_>>>()?;

    // A stable tie keeps the engine's present choice order.
    ranked.sort_by_key(|(value, _)| std::cmp::Reverse(*value));
    let desired = match &operand {
        PrivateOperand::SearchPartition(_) | PrivateOperand::SearchDepartedName => return None,
        PrivateOperand::Library(
            LibrarySelection::OrderTop { .. } | LibrarySelection::OrderTopByPaidX
            | LibrarySelection::TopToHand { look: 3 },
        ) => {
            if usize::from(slot.min) != ranked.len() || slot.min != slot.max {
                return None;
            }
            ranked.len()
        }
        PrivateOperand::Library(LibrarySelection::TopToHand { .. })
        | PrivateOperand::Library(LibrarySelection::TopToHandAndRest { .. })
        | PrivateOperand::Library(LibrarySelection::TopFilteredToHandAndRest { .. })
        | PrivateOperand::Library(LibrarySelection::TopAllMatchingToHandAndRest { .. })
        | PrivateOperand::Library(LibrarySelection::TopOptionalSlotsToHandAndRest { .. })
        | PrivateOperand::Library(LibrarySelection::TopToHandAndTop { .. })
        | PrivateOperand::Library(LibrarySelection::TopOptionalGraveyard { .. }
            | LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard) => {
            usize::from(slot.min)
        }
        PrivateOperand::Hand(HandSelection::PutCreatures { .. }
            | HandSelection::PutFilteredCards { .. }
            | HandSelection::PutUpToTwoLandsTapped | HandSelection::PutCreatureAndLand
            | HandSelection::PutCreatureOrSpacecraftWithLandCounters | HandSelection::PutAttacking { .. }) => return None,
        PrivateOperand::Hand(HandSelection::Discard { .. })
        | PrivateOperand::Hand(HandSelection::RecruitDiscard { .. })
        | PrivateOperand::Hand(HandSelection::DiscardAll)
        | PrivateOperand::Hand(HandSelection::PutCardBack { .. } | HandSelection::BottomThenDraw { .. } | HandSelection::ShuffleSelectedThenDraw)
        | PrivateOperand::Hand(HandSelection::PutCardToLibraryTop { .. }) => usize::from(slot.min),
        PrivateOperand::Hand(
            HandSelection::PutLand
            | HandSelection::PutLandTapped
            | HandSelection::PutLandWithSubtypeLife { .. }
            | HandSelection::PutLandCountBoundedPermanentTapped
            | HandSelection::PutCard { .. },
        ) => {
            ranked.len().min(1)
        }
        PrivateOperand::Library(LibrarySelection::SearchLand { search }) => {
            let useful =
                if search.placement == LandPlacement::FirstTappedSecondToHand && hand_lands < 5 {
                    2
                } else {
                    1
                };
            useful.min(ranked.len())
        }
        PrivateOperand::Library(
            LibrarySelection::SearchLibrary { max_count, .. }
            | LibrarySelection::SearchTargetedLibrary { max_count, .. },
        ) => {
            usize::from(*max_count)
                .min(usize::from(slot.max))
                .min(ranked.len())
                .max(usize::from(slot.min))
        }
        PrivateOperand::Library(LibrarySelection::TopLandTapped | LibrarySelection::TopLand
            | LibrarySelection::TopLandTappedOtherwiseHand) => usize::from(slot.max),
        PrivateOperand::Library(LibrarySelection::TopLandTappedOrBottom) => return None,
        PrivateOperand::VariableSelection { .. } => usize::from(slot.min),
    };
    if !(usize::from(slot.min)..=usize::from(slot.max)).contains(&desired) || desired > ranked.len()
    {
        return None;
    }
    let chosen = ranked
        .into_iter()
        .take(desired)
        .map(|(_, value)| value.clone())
        .collect();
    Some(Selection {
        choices: vec![ChoiceInput {
            slot: slot.id.clone(),
            values: chosen,
        }],
    })
}

fn draw_card_value(
    candidate: &LibraryCandidateView,
    hand_lands: usize,
    board_lands: usize,
    signed_keep: bool,
) -> i32 {
    if candidate.card_types.contains(&CardType::Land) {
        return if board_lands < 4 && hand_lands < 2 {
            if signed_keep { 8 } else { 11 }
        } else if signed_keep {
            -5
        } else {
            0
        };
    }
    let demand = candidate.mana_cost.map_or(0, super::mana_cost_units) as usize;
    if demand > board_lands.saturating_add(2) {
        if signed_keep { -3 } else { 2 }
    } else if candidate.card_types.contains(&CardType::Creature) {
        if signed_keep { 4 } else { 7 }
    } else if signed_keep {
        1
    } else {
        6
    }
}

/// Keeps the better currently shown cards above the others. Controller supplies
/// values exclusively from the current authorized look, never library state.
pub(super) fn scry(
    top: &ChoiceSlot,
    bottom: &ChoiceSlot,
    value: impl Fn(ObjectRef) -> Option<i32>,
) -> Option<[ChoiceInput; 2]> {
    // Scry wire order for `scry_bottom` is from the absolute bottom upward.
    partition_library_choice(top, bottom, "scry_top", "scry_bottom", true, value)
}

fn partition_library_choice(
    top: &ChoiceSlot,
    other: &ChoiceSlot,
    top_id: &str,
    other_id: &str,
    reverse_other: bool,
    value: impl Fn(ObjectRef) -> Option<i32>,
) -> Option<[ChoiceInput; 2]> {
    if top.id != top_id || other.id != other_id {
        return None;
    }
    let mut rows = top
        .options
        .iter()
        .map(|choice| Some((value(super::choice_object(choice)?)?, choice)))
        .collect::<Option<Vec<_>>>()?;
    let top_domain = top
        .options
        .iter()
        .map(super::choice_object)
        .collect::<Option<BTreeSet<_>>>()?;
    let other_domain = other
        .options
        .iter()
        .map(super::choice_object)
        .collect::<Option<BTreeSet<_>>>()?;
    if top_domain != other_domain
        || top_domain.len() != top.options.len()
        || other_domain.len() != other.options.len()
    {
        return None;
    }
    let count = rows.len();
    let least = usize::from(top.min).max(count.saturating_sub(usize::from(other.max)));
    let most = usize::from(top.max).min(count.checked_sub(usize::from(other.min))?);
    if least > most {
        return None;
    }
    let keep = rows
        .iter()
        .filter(|(value, _)| *value >= 0)
        .count()
        .clamp(least, most);
    // Stable ties inherit only the issued presentation order, not the object's ID.
    rows.sort_by_key(|(value, _)| std::cmp::Reverse(*value));
    let kept = rows[..keep]
        .iter()
        .map(|(_, choice)| (*choice).clone())
        .collect();
    let rest_iter = rows[keep..].iter().map(|(_, choice)| (*choice).clone());
    let displaced = if reverse_other {
        rest_iter.rev().collect()
    } else {
        rest_iter.collect()
    };
    Some([
        ChoiceInput {
            slot: top.id.clone(),
            values: kept,
        },
        ChoiceInput {
            slot: other.id.clone(),
            values: displaced,
        },
    ])
}

fn mill_followup(
    slot: &ChoiceSlot,
    value: impl Fn(ObjectRef) -> Option<i32>,
) -> Option<ChoiceInput> {
    if slot.id != "mill_followup_cards" || slot.min > slot.max
        || usize::from(slot.max) > slot.options.len()
    {
        return None;
    }
    let mut seen = BTreeSet::new();
    let mut ranked = Vec::new();
    for choice in &slot.options {
        let object = super::choice_object(choice)?;
        if !seen.insert(object) { return None; }
        ranked.push((value(object)?, choice));
    }
    ranked.sort_by_key(|(score, _)| std::cmp::Reverse(*score));
    let values = ranked.into_iter().take(usize::from(slot.max)).enumerate()
        .filter(|(i, (score, _))| *i < usize::from(slot.min) || *score > 0)
        .map(|(_, (_, choice))| choice.clone()).collect();
    Some(ChoiceInput { slot: slot.id.clone(), values })
}

/// A find is optional only when the current issued target domain permits none.
pub(super) fn basic_search(
    slot: &ChoiceSlot,
    value: impl Fn(ObjectRef) -> Option<i32>,
) -> Option<ChoiceInput> {
    if slot.id != "search_cards" || slot.min != 0 || slot.max != 1 {
        return None;
    }
    let mut preferred = None;
    for choice in &slot.options {
        let reference = super::choice_object(choice)?;
        if let Some(score) = value(reference)
            && score > 0
            && preferred
                .as_ref()
                .is_none_or(|(previous, _)| score > *previous)
        {
            preferred = Some((score, choice));
        }
    }
    Some(ChoiceInput {
        slot: slot.id.clone(),
        values: preferred
            .into_iter()
            .map(|(_, choice)| choice.clone())
            .collect(),
    })
}

#[cfg(test)]
mod tests {
    use _np_rules_native::game::state::ObjectId;
    use _np_rules_native::game::wire::Target;
    use super::*;

    fn choice(id: u64) -> ChoiceValue {
        ChoiceValue::Target {
            target: Target::Object {
                object: ObjectRef {
                    id: ObjectId(id),
                    incarnation: 1,
                },
            },
        }
    }

    fn slot(id: &str, options: Vec<ChoiceValue>) -> ChoiceSlot {
        ChoiceSlot {
            id: id.into(),
            min: 0,
            max: options.len() as u16,
            options,
        }
    }

    #[test]
    fn scry_partitions_exact_current_scope_and_orders_from_bottom_up() {
        let options = vec![choice(17), choice(2), choice(87), choice(4)];
        let top = slot("scry_top", options.clone());
        let bottom = slot("scry_bottom", options);
        let evaluate = |reference: ObjectRef| match reference.id.0 {
            17 => Some(4),
            2 => Some(-3),
            87 => Some(1),
            4 => Some(-7),
            _ => None,
        };
        let selected = scry(&top, &bottom, evaluate).unwrap();
        assert_eq!(selected[0].values, [choice(17), choice(87)]);
        assert_eq!(selected[1].values, [choice(4), choice(2)]);
        let invalid = slot(
            "scry_bottom",
            vec![choice(17), choice(2), choice(87), choice(6)],
        );
        assert!(scry(&top, &invalid, evaluate).is_none());
    }

    #[test]
    fn mill_followup_policy_honors_mandatory_and_scoped_graveyard_values() {
        let mut offered = slot("mill_followup_cards", vec![choice(1), choice(2)]);
        offered.min = 1;
        offered.max = 1;
        assert_eq!(mill_followup(&offered, |_| Some(-1)).unwrap().values, vec![choice(1)]);
        offered.min = 0;
        assert!(mill_followup(&offered, |_| Some(-1)).unwrap().values.is_empty());
        assert!(mill_followup(&offered, |_| None).is_none());
        offered.options[1] = choice(1);
        assert!(mill_followup(&offered, |_| Some(1)).is_none());
    }

    #[test]
    fn search_can_choose_only_a_preferred_issued_basic_or_fail_to_find() {
        let domain = slot("search_cards", vec![choice(3)]);
        assert!(basic_search(&domain, |_| None).unwrap().values.is_empty());
        assert_eq!(
            basic_search(&domain, |_| Some(5)).unwrap().values,
            [choice(3)]
        );
    }
}
