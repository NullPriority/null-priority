//! Thin forwarding shim over `np_rules_scheduler_core::scheduler::replies`.

pub use np_rules_scheduler_core::scheduler::replies::{
    LIBRARY_GRAVEYARD_ORDER, MADNESS_CAST, ReplyCompleteness, SELECTION_CARDS,
    decode_binary_choice, decode_selection_cards, is_library_remainder_order, validate_reply,
};

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::state::{ObjectId, ObjectRef};
    use crate::game::wire::{
        Action, ChoiceInput, ChoiceSlot, ChoiceValue, ErrorCode, Offer, OfferId, Selection, Target,
    };
    use np_rules_scheduler_core::scheduler::replies::{
        ALTERNATIVE_DISCARD_QUALIFYING, APNAP_CARDS, OPTIONAL_MANA_PAYMENT,
        OrderedLibraryPartition, SCRY_BOTTOM, SCRY_TOP, SEARCH_CARDS, decode_alternative_discard,
        decode_apnap_cards, decode_scry_partition, decode_search_cards, validate_reply_slots,
    };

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
