//! Shape validation for a reply to the current authoritative offer.
//!
//! Transport verifies actor, revision and grant before calling this owner.
//! The existing issued slots provide the domain for both quote and submit.

use crate::game::artifacts::{Catalog, target_plan};
use crate::game::state::ObjectRef;
use crate::game::wire::{Action, ChoiceValue, Error, ErrorCode, ErrorContext, Offer, Selection, Target};
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum ReplyCompleteness {
    /// An authenticated read-only quote may leave required slots incomplete.
    Prefix,
    Complete,
}

pub(crate) fn validate_reply(
    catalog: &Catalog,
    offer: &Offer,
    selection: &Selection,
    completeness: ReplyCompleteness,
) -> Result<(), Error> {
    let repeatable_modes = matches!(&offer.action, Action::Cast { ability, .. }
        if catalog.ability(ability).is_some_and(|definition|
            target_plan::uses_occurrence_local_modes(definition, catalog.schema_version())));
    validate_reply_slots(offer, selection, completeness, repeatable_modes)
}

fn validate_reply_slots(
    offer: &Offer,
    selection: &Selection,
    completeness: ReplyCompleteness,
    repeatable_modes: bool,
) -> Result<(), Error> {
    for (index, slot) in offer.choices.iter().enumerate() {
        if slot.min > slot.max
            || offer.choices[..index]
                .iter()
                .any(|prior| prior.id == slot.id)
        {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Issued choice slots are inconsistent",
            ));
        }
    }
    let complete = completeness == ReplyCompleteness::Complete;
    let mut seen = BTreeSet::new();
    for input in &selection.choices {
        let slot = offer
            .choices
            .iter()
            .find(|slot| slot.id == input.slot)
            .ok_or_else(|| {
                Error::new(ErrorCode::InvalidSelection, "Choice slot was not offered")
            })?;
        if !seen.insert(input.slot.as_str()) {
            return Err(slot_error(&slot.id, "Repeated choice slot"));
        }
        if input.values.len() > usize::from(slot.max)
            || (complete && input.values.len() < usize::from(slot.min))
        {
            return Err(slot_error(&slot.id, "Invalid number of choices for slot"));
        }
        let allow_repetition = repeatable_modes && slot.id == "mode";
        for (index, selected) in input.values.iter().enumerate() {
            if (!allow_repetition && input.values[..index].contains(selected)) || !slot.accepts(selected) {
                return Err(slot_error(&slot.id, "Choice was duplicated or not offered"));
            }
        }
    }
    if complete
        && let Some(slot) = offer
            .choices
            .iter()
            .find(|slot| slot.min > 0 && !seen.contains(slot.id.as_str()))
    {
        return Err(slot_error(&slot.id, "Missing required choice slot"));
    }
    Ok(())
}

pub(crate) const SCRY_TOP: &str = "scry_top";
pub(crate) const SCRY_BOTTOM: &str = "scry_bottom";
pub(crate) const SEARCH_CARDS: &str = "search_cards";
pub(crate) const SELECTION_CARDS: &str = "selection_cards";
pub(crate) const ALTERNATIVE_DISCARD_QUALIFYING: &str = "alternative_discard_qualifying";
pub(crate) const APNAP_CARDS: &str = "apnap_cards";
pub(crate) const MADNESS_CAST: &str = "madness_cast";
pub(crate) const OPTIONAL_MANA_PAYMENT: &str = "optional_mana_payment";

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct OrderedLibraryPartition {
    /// Next card to draw first.
    pub top: Vec<ObjectRef>,
    /// Nearest the bottom first.
    pub bottom: Vec<ObjectRef>,
}

/// The same issued observed-prefix domain is used for both lanes. Retain
/// their independent meaningful order while enforcing one exact partition.
pub(crate) fn decode_scry_partition(
    selection: &Selection,
    observed_top: &[ObjectRef],
) -> Result<OrderedLibraryPartition, Error> {
    let allowed = exact_domain(observed_top)?;
    let mut seen = BTreeSet::new();
    let mut output = OrderedLibraryPartition {
        top: Vec::new(),
        bottom: Vec::new(),
    };
    let mut top_received = false;
    let mut bottom_received = false;
    for choice in &selection.choices {
        let output_lane = match choice.slot.as_str() {
            SCRY_TOP if !top_received => {
                top_received = true;
                &mut output.top
            }
            SCRY_BOTTOM if !bottom_received => {
                bottom_received = true;
                &mut output.bottom
            }
            SCRY_TOP => return Err(slot_error(SCRY_TOP, "Repeated scry lane")),
            SCRY_BOTTOM => return Err(slot_error(SCRY_BOTTOM, "Repeated scry lane")),
            _ => {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Unexpected scry slot",
                ));
            }
        };
        append_objects(
            output_lane,
            &mut seen,
            &allowed,
            &choice.values,
            &choice.slot,
        )?;
    }
    if seen.len() != allowed.len() {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Scry lanes must partition every observed card",
        ));
    }
    Ok(output)
}

/// Eligibility and fail-to-find bounds are determined by the rules owner
/// when minting the private offer. An empty answer is valid only if allowed.
pub(crate) fn decode_search_cards(
    selection: &Selection,
    offered: &[ObjectRef],
    min: usize,
    max: usize,
) -> Result<Vec<ObjectRef>, Error> {
    decode_card_selection(selection, SEARCH_CARDS, offered, min, max)
}

pub(crate) const LIBRARY_BOTTOM_ORDER: &str = "library_bottom_order";

pub(crate) const LIBRARY_GRAVEYARD_ORDER: &str = "library_graveyard_order";

pub(crate) fn is_library_remainder_order(slot: &str) -> bool {
    matches!(slot, LIBRARY_BOTTOM_ORDER | LIBRARY_GRAVEYARD_ORDER)
}

pub(crate) fn decode_library_remainder_order(
    selection: &Selection, slot: &str, remaining: &[ObjectRef],
) -> Result<Vec<ObjectRef>, Error> {
    decode_card_selection(selection, slot, remaining, remaining.len(), remaining.len())
}

pub(crate) fn decode_selection_cards(
    selection: &Selection,
    offered: &[ObjectRef],
    min: usize,
    max: usize,
) -> Result<Vec<ObjectRef>, Error> {
    decode_card_selection(selection, SELECTION_CARDS, offered, min, max)
}

/// Validates an `alternative_discard_count` hand discard reply against the
/// separate qualifying-card and fallback-subset domains.
pub(crate) fn decode_alternative_discard(
    selection: &Selection,
    qualifying: &[ObjectRef],
    eligible: &[ObjectRef],
    fallback_count: usize,
) -> Result<Vec<ObjectRef>, Error> {
    let qualifying_allowed = exact_domain(qualifying)?;
    let eligible_allowed = exact_domain(eligible)?;
    if fallback_count == 0 || fallback_count > eligible_allowed.len() {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Issued alternative discard bounds are inconsistent",
        ));
    }
    let mut qual_values: Option<&[ChoiceValue]> = None;
    let mut fallback_values: Option<&[ChoiceValue]> = None;
    for choice in &selection.choices {
        match choice.slot.as_str() {
            ALTERNATIVE_DISCARD_QUALIFYING if qual_values.is_none() => {
                qual_values = Some(choice.values.as_slice());
            }
            SELECTION_CARDS if fallback_values.is_none() => {
                fallback_values = Some(choice.values.as_slice());
            }
            ALTERNATIVE_DISCARD_QUALIFYING => {
                return Err(slot_error(
                    ALTERNATIVE_DISCARD_QUALIFYING,
                    "Repeated alternative discard slot",
                ));
            }
            SELECTION_CARDS => {
                return Err(slot_error(
                    SELECTION_CARDS,
                    "Repeated alternative discard slot",
                ));
            }
            _ => {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Invalid alternative discard reply slots",
                ));
            }
        }
    }
    let qual_slice = qual_values.unwrap_or(&[]);
    let fallback_slice = fallback_values.unwrap_or(&[]);
    match (qual_slice.is_empty(), fallback_slice.is_empty()) {
        (false, true) => {
            if qual_slice.len() != 1 {
                return Err(slot_error(
                    ALTERNATIVE_DISCARD_QUALIFYING,
                    "Alternative discard qualifying branch requires exactly one card",
                ));
            }
            let mut found = Vec::with_capacity(1);
            append_objects(
                &mut found,
                &mut BTreeSet::new(),
                &qualifying_allowed,
                qual_slice,
                ALTERNATIVE_DISCARD_QUALIFYING,
            )?;
            Ok(found)
        }
        (true, false) => {
            if fallback_slice.len() != fallback_count {
                return Err(slot_error(
                    SELECTION_CARDS,
                    "Invalid number of fallback discard selections",
                ));
            }
            let mut found = Vec::with_capacity(fallback_count);
            append_objects(
                &mut found,
                &mut BTreeSet::new(),
                &eligible_allowed,
                fallback_slice,
                SELECTION_CARDS,
            )?;
            Ok(found)
        }
        _ => Err(Error::new(
            ErrorCode::InvalidSelection,
            "Alternative discard must choose either the qualifying card or the fallback subset",
        )),
    }
}

/// Validates a per-player `choose_cards_apnap` selection against the exact
/// issued incarnation set and bounds.
pub(crate) fn decode_apnap_cards(
    selection: &Selection,
    offered: &[ObjectRef],
    min: usize,
    max: usize,
) -> Result<Vec<ObjectRef>, Error> {
    decode_card_selection(selection, APNAP_CARDS, offered, min, max)
}

/// Strict closed-domain decoder for binary option choices such as
/// `MadnessCastChoice` and `OfferOptionalManaPayment`. Rejects missing slots,
/// extra slots, duplicate values, and forged option IDs.
pub(crate) fn decode_binary_choice(
    selection: &Selection,
    slot: &str,
    accept_id: &str,
    decline_id: &str,
) -> Result<bool, Error> {
    let values = match selection.choices.as_slice() {
        [choice] if choice.slot == slot => choice.values.as_slice(),
        _ => return Err(slot_error(slot, "Expected exactly the offered choice slot")),
    };
    let [ChoiceValue::Option { id }] = values else {
        return Err(slot_error(slot, "Expected exactly one option choice"));
    };
    if id == accept_id {
        Ok(true)
    } else if id == decline_id {
        Ok(false)
    } else {
        Err(slot_error(slot, "Option was not offered"))
    }
}

fn decode_card_selection(
    selection: &Selection,
    slot: &str,
    offered: &[ObjectRef],
    min: usize,
    max: usize,
) -> Result<Vec<ObjectRef>, Error> {
    let allowed = exact_domain(offered)?;
    if min > max || min > allowed.len() {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Issued card choice domain and bounds are inconsistent",
        ));
    }
    let values = match selection.choices.as_slice() {
        [] => &[][..],
        [choice] if choice.slot == slot => choice.values.as_slice(),
        _ => return Err(slot_error(slot, "Invalid card reply slots")),
    };
    if !(min..=max).contains(&values.len()) {
        return Err(slot_error(slot, "Invalid number of card selections"));
    }
    let mut found = Vec::with_capacity(values.len());
    append_objects(&mut found, &mut BTreeSet::new(), &allowed, values, slot)?;
    Ok(found)
}

fn exact_domain(domain: &[ObjectRef]) -> Result<BTreeSet<ObjectRef>, Error> {
    let objects: BTreeSet<_> = domain.iter().copied().collect();
    if objects.len() != domain.len() {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Issued private choice contains duplicate incarnations",
        ));
    }
    Ok(objects)
}

fn append_objects(
    output: &mut Vec<ObjectRef>,
    seen: &mut BTreeSet<ObjectRef>,
    allowed: &BTreeSet<ObjectRef>,
    values: &[ChoiceValue],
    slot: &str,
) -> Result<(), Error> {
    for value in values {
        let ChoiceValue::Target {
            target: Target::Object { object },
        } = value
        else {
            return Err(slot_error(slot, "Expected an offered object"));
        };
        if !allowed.contains(object) || !seen.insert(*object) {
            return Err(slot_error(
                slot,
                "Object was duplicated or outside the current offer",
            ));
        }
        output.push(*object);
    }
    Ok(())
}

fn slot_error(slot: &str, detail: &str) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail).with_context(ErrorContext {
        slot: Some(slot.into()),
        ..ErrorContext::default()
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::ObjectId;
    use crate::game::wire::{Action, ChoiceInput, ChoiceSlot, OfferId};

    fn object(id: u64, incarnation: u32) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation,
        }
    }

    fn choices(slot: &str, objects: &[ObjectRef]) -> ChoiceInput {
        ChoiceInput {
            slot: slot.into(),
            values: objects
                .iter()
                .copied()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        }
    }

    #[test]
    fn funding_prefix_and_commit_share_the_same_issued_domain() {
        let target = object(3, 2);
        let offered = choices("target_0", &[target]).values;
        let offer = Offer {
            id: OfferId(11),
            action: Action::Choose,
            choices: vec![
                ChoiceSlot {
                    id: "target_0".into(),
                    min: 1,
                    max: 1,
                    options: offered.clone(),
                },
                ChoiceSlot {
                    id: "target_1".into(),
                    min: 1,
                    max: 1,
                    options: offered,
                },
                ChoiceSlot {
                    id: "reserve_u".into(),
                    min: 0,
                    max: 1,
                    options: vec![ChoiceValue::NumberRange {
                        minimum: 0,
                        maximum: 2,
                        suggested: Some(1),
                    }],
                },
            ],
        };
        let prefix = Selection::default();
        assert!(validate_reply_slots(&offer, &prefix, ReplyCompleteness::Prefix, false).is_ok());
        let error = validate_reply_slots(&offer, &prefix, ReplyCompleteness::Complete, false).unwrap_err();
        assert_eq!(error.code, ErrorCode::InvalidSelection);
        assert_eq!(error.context.unwrap().slot.as_deref(), Some("target_0"));
        let mut reply = Selection {
            choices: vec![
                choices("target_0", &[target]),
                choices("target_1", &[target]),
            ],
        };
        // Specific rule ownership, rather than the slot parser, decides
        // whether the same object can occupy two distinct target groups.
        assert!(validate_reply_slots(&offer, &reply, ReplyCompleteness::Complete, false).is_ok());
        reply.choices.push(ChoiceInput {
            slot: "reserve_u".into(),
            values: vec![ChoiceValue::Number { value: 3 }],
        });
        for kind in [ReplyCompleteness::Prefix, ReplyCompleteness::Complete] {
            let error = validate_reply_slots(&offer, &reply, kind, false).unwrap_err();
            assert_eq!(error.context.unwrap().slot.as_deref(), Some("reserve_u"));
        }
        let stale = Selection {
            choices: vec![choices("target_0", &[object(3, 1)])],
        };
        assert!(validate_reply_slots(&offer, &stale, ReplyCompleteness::Prefix, false).is_err());
    }

    #[test]
    fn scry_keeps_independent_lane_orders_and_rejects_stale_or_repeated_members() {
        let [a, b, c, d] = [object(1, 1), object(2, 1), object(3, 2), object(4, 1)];
        let issued = [a, b, c, d];
        let mut reply = Selection {
            choices: vec![choices(SCRY_BOTTOM, &[c, a]), choices(SCRY_TOP, &[d, b])],
        };
        assert_eq!(
            decode_scry_partition(&reply, &issued).unwrap(),
            OrderedLibraryPartition {
                top: vec![d, b],
                bottom: vec![c, a]
            },
        );
        reply.choices[1] = choices(SCRY_TOP, &[d, object(2, 0)]);
        assert!(decode_scry_partition(&reply, &issued).is_err());
        reply.choices[1] = choices(SCRY_TOP, &[d, c]);
        assert!(decode_scry_partition(&reply, &issued).is_err());
        reply.choices[1] = choices(SCRY_TOP, &[d]);
        assert!(decode_scry_partition(&reply, &issued).is_err());
        reply.choices[1] = choices("unissued", &[d, b]);
        assert!(decode_scry_partition(&reply, &issued).is_err());
    }

    #[test]
    fn search_allows_fail_to_find_only_with_the_issued_lower_bound() {
        let [first, second] = [object(1, 9), object(2, 3)];
        let offered = [first, second];
        let empty = Selection::default();
        assert_eq!(decode_search_cards(&empty, &offered, 0, 1).unwrap(), vec![]);
        assert!(decode_search_cards(&empty, &offered, 1, 1).is_err());
        let reverse = Selection {
            choices: vec![choices(SEARCH_CARDS, &[second, first])],
        };
        assert_eq!(
            decode_search_cards(&reverse, &offered, 0, 2).unwrap(),
            vec![second, first]
        );
        assert!(decode_search_cards(&reverse, &offered, 0, 1).is_err());
        let stale = Selection {
            choices: vec![choices(SEARCH_CARDS, &[object(1, 8)])],
        };
        assert!(decode_search_cards(&stale, &offered, 0, 1).is_err());
        assert_eq!(
            decode_search_cards(&empty, &[first, first], 0, 2)
                .unwrap_err()
                .code,
            ErrorCode::InvalidState
        );
    }

    #[test]
    fn apnap_and_binary_choice_decoders_reject_invalid_shapes() {
        let [first, second] = [object(10, 1), object(11, 2)];
        let reply = Selection {
            choices: vec![choices(APNAP_CARDS, &[second, first])],
        };
        assert_eq!(
            decode_apnap_cards(&reply, &[first, second], 2, 2).unwrap(),
            vec![second, first]
        );
        assert!(decode_apnap_cards(&reply, &[first, second], 1, 1).is_err());
        assert!(decode_apnap_cards(&Selection::default(), &[first, second], 1, 2).is_err());

        let accept = Selection {
            choices: vec![ChoiceInput {
                slot: MADNESS_CAST.into(),
                values: vec![ChoiceValue::Option { id: "cast".into() }],
            }],
        };
        let decline = Selection {
            choices: vec![ChoiceInput {
                slot: OPTIONAL_MANA_PAYMENT.into(),
                values: vec![ChoiceValue::Option {
                    id: "decline".into(),
                }],
            }],
        };
        assert_eq!(
            decode_binary_choice(&accept, MADNESS_CAST, "cast", "decline").unwrap(),
            true
        );
        assert_eq!(
            decode_binary_choice(&decline, OPTIONAL_MANA_PAYMENT, "pay", "decline").unwrap(),
            false
        );
        assert!(decode_binary_choice(&accept, OPTIONAL_MANA_PAYMENT, "pay", "decline").is_err());
        assert!(decode_binary_choice(&Selection::default(), MADNESS_CAST, "cast", "decline").is_err());
    }

    #[test]
    fn alternative_discard_decoder_enforces_exact_qualifying_or_fallback_branch() {
        let [art, land1, land2] = [object(1, 1), object(2, 1), object(3, 1)];
        let qualifying = [art];
        let eligible = [art, land1, land2];

        let qual_reply = Selection {
            choices: vec![choices(ALTERNATIVE_DISCARD_QUALIFYING, &[art])],
        };
        assert_eq!(
            decode_alternative_discard(&qual_reply, &qualifying, &eligible, 2).unwrap(),
            vec![art]
        );

        let fallback_reply = Selection {
            choices: vec![choices(SELECTION_CARDS, &[land1, land2])],
        };
        assert_eq!(
            decode_alternative_discard(&fallback_reply, &qualifying, &eligible, 2).unwrap(),
            vec![land1, land2]
        );

        let fallback_with_empty_qual = Selection {
            choices: vec![
                choices(ALTERNATIVE_DISCARD_QUALIFYING, &[]),
                choices(SELECTION_CARDS, &[art, land1]),
            ],
        };
        assert_eq!(
            decode_alternative_discard(&fallback_with_empty_qual, &qualifying, &eligible, 2)
                .unwrap(),
            vec![art, land1]
        );

        // Non-qualifying card in qualifying slot fails.
        let bad_qual = Selection {
            choices: vec![choices(ALTERNATIVE_DISCARD_QUALIFYING, &[land1])],
        };
        assert!(decode_alternative_discard(&bad_qual, &qualifying, &eligible, 2).is_err());

        // Single card in fallback slot fails.
        let short_fallback = Selection {
            choices: vec![choices(SELECTION_CARDS, &[land1])],
        };
        assert!(decode_alternative_discard(&short_fallback, &qualifying, &eligible, 2).is_err());

        // Both branches populated or both empty fail.
        let both = Selection {
            choices: vec![
                choices(ALTERNATIVE_DISCARD_QUALIFYING, &[art]),
                choices(SELECTION_CARDS, &[land1, land2]),
            ],
        };
        assert!(decode_alternative_discard(&both, &qualifying, &eligible, 2).is_err());
        assert!(decode_alternative_discard(&Selection::default(), &qualifying, &eligible, 2).is_err());

        // Duplicate fallback card or unknown slot fails.
        let dup = Selection {
            choices: vec![choices(SELECTION_CARDS, &[land1, land1])],
        };
        assert!(decode_alternative_discard(&dup, &qualifying, &eligible, 2).is_err());
        let unknown = Selection {
            choices: vec![choices("other", &[art])],
        };
        assert!(decode_alternative_discard(&unknown, &qualifying, &eligible, 2).is_err());
    }
}
