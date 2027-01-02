//! Committed payment declarations and receipts, with authored cost compatibility paths.

pub use np_rules_sba_artifacts::artifacts::cost::*;

#[cfg(test)]
use super::activation_requirements::PaidActivationPrice;
#[cfg(test)]
use super::cast_permissions::CastMethod;
#[cfg(test)]
use super::selected_cost::SelectedCost;
#[cfg(test)]
use super::{CardType, ControllerRelation, CounterKind, ManaCost, ObjectPredicate};
#[cfg(test)]
use crate::game::events::EventId;
#[cfg(test)]
use crate::game::state::{ObjectRef, PlayPermissionId, SeatId, Zone};
#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;


    use super::*;
    use crate::game::state::ObjectId;

    fn obj(id: u64) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        }
    }

    fn escape_decl(objects: Vec<ObjectCostChoice>) -> CostDeclaration {
        CostDeclaration {
            cast_method: CastMethod::Escape,
            objects,
            ..CostDeclaration::default()
        }
    }

    #[test]
    fn escape_declaration_admits_graveyard_exile_objects() {
        let valid = escape_decl(vec![
            ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 0,
                object: obj(10),
            },
            ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 1,
                object: obj(11),
            },
        ]);
        assert!(valid.validate_for(None).is_ok());

        let receipt = PaidCostReceipt {
            payer: SeatId(0),
            announced_source: obj(5),
            ability: "card:spell".into(),
            declaration: valid.clone(),
            mana_spent: [1, 0, 0, 0, 0, 0],
            spent_sources: Vec::new(),
            default_destination: Some(Zone::Battlefield),
            intrinsic_counter_prohibition: false,
            objects: vec![
                PaidObjectCost {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: obj(10),
                    departure_event: EventId(1),
                    tap_paid: false,
                },
                PaidObjectCost {
                    slot: CostSlotId(0),
                    occurrence: 1,
                    object: obj(11),
                    departure_event: EventId(2),
                    tap_paid: false,
                },
            ],
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        };
        assert!(receipt.validate_for(None).is_ok());

        // Rejects self-exile on Escape receipt.
        let mut self_exile = receipt.clone();
        self_exile.declaration.objects[0].object = obj(5);
        self_exile.objects[0].object = obj(5);
        assert!(self_exile.validate_for(None).is_err());

        // Rejects tap_paid on Escape exile choice.
        let mut tapped = receipt;
        tapped.objects[0].tap_paid = true;
        assert!(tapped.validate_for(None).is_err());

        // Rejects non-Escape unexpected objects.
        let printed = CostDeclaration {
            cast_method: CastMethod::Printed,
            ..valid
        };
        assert!(printed.validate_for(None).is_err());

        // Rejects wrong slot, non-consecutive occurrences, duplicate physical objects, play_permission.
        assert!(
            escape_decl(vec![ObjectCostChoice {
                slot: CostSlotId(1),
                occurrence: 0,
                object: obj(10),
            }])
            .validate_for(None)
            .is_err()
        );
        assert!(
            escape_decl(vec![ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 1,
                object: obj(10),
            }])
            .validate_for(None)
            .is_err()
        );
        assert!(
            escape_decl(vec![
                ObjectCostChoice {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: obj(10),
                },
                ObjectCostChoice {
                    slot: CostSlotId(0),
                    occurrence: 1,
                    object: obj(10),
                },
            ])
            .validate_for(None)
            .is_err()
        );
        let with_perm = CostDeclaration {
            play_permission: Some(serde_json::from_str::<PlayPermissionId>("1").unwrap()),
            ..escape_decl(vec![])
        };
        assert!(with_perm.validate_for(None).is_err());
    }

    #[test]
    fn resolving_cast_requires_one_authority_and_excludes_paid_alternatives() {
        use crate::game::state::StackId;
        let mut declaration = CostDeclaration {
            cast_method: CastMethod::WithoutManaCost,
            ..Default::default()
        };
        assert!(declaration.validate_for(None).is_err());
        declaration.resolution_parent = Some(StackId(0));
        assert!(declaration.validate_for(None).is_err());
        declaration.resolution_parent = Some(StackId(3));
        declaration.validate_for(None).unwrap();
        declaration.play_permission = Some(serde_json::from_str::<PlayPermissionId>("1").unwrap());
        assert!(declaration.validate_for(None).is_err());
        declaration.play_permission = None;
        declaration.cast_method = CastMethod::Printed;
        declaration.validate_for(None).unwrap();
        declaration.cast_method = CastMethod::Escape;
        assert!(declaration.validate_for(None).is_err());
    }

    #[test]
    fn station_tap_other_receipt_forbids_source() {
        let station_spec = CostSpec {
            objects: vec![ObjectCost::Selected {
                term: SelectedCost::tap_other(Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                })),
            }],
            ..CostSpec::default()
        };
        assert!(station_spec.validate_for_activation().is_ok());

        let make_receipt = |tapped_obj: ObjectRef| {
            let decl = CostDeclaration {
                objects: vec![ObjectCostChoice {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: tapped_obj,
                }],
                ..CostDeclaration::default()
            };
            PaidCostReceipt {
                payer: SeatId(0),
                announced_source: obj(5),
                ability: "rammer:station".into(),
                declaration: decl,
                mana_spent: [0; 6],
                spent_sources: Vec::new(),
                default_destination: None,
                intrinsic_counter_prohibition: false,
                objects: vec![PaidObjectCost {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: tapped_obj,
                    departure_event: EventId(1),
                    tap_paid: true,
                }],
                source_damage: None,
                source_payment: None,
                counter: None,
                activation_price: None,
                granted_play: None,
            }
        };

        assert!(make_receipt(obj(10)).validate_for(Some(&station_spec)).is_ok());
        assert!(make_receipt(obj(5)).validate_for(Some(&station_spec)).is_err());
    }

    #[test]
    fn announced_x_life_validates_round_trips_and_requires_receipt_event() {
        use super::super::activation_requirements::PriceOptionId;

        let spec = CostSpec {
            objects: vec![ObjectCost::AnnouncedXLife],
            ..CostSpec::default()
        };
        assert!(spec.validate().is_ok());
        assert!(spec.requires_v6());
        assert!(spec.has_life_payment());
        assert!(spec.has_announced_x_life());
        assert_eq!(spec.checked_life_payment_total().unwrap(), 0);
        assert_eq!(spec.total_object_count().unwrap(), 0);
        assert!(!ObjectCost::AnnouncedXLife.requires_object_departure());
        assert!(ObjectCost::AnnouncedXLife.to_selected_cost().is_none());

        let encoded = serde_json::to_string(&spec).expect("serialize AnnouncedXLife CostSpec");
        assert!(encoded.contains(r#""kind":"announced_x_life""#));
        let decoded: CostSpec =
            serde_json::from_str(&encoded).expect("deserialize AnnouncedXLife CostSpec");
        assert_eq!(decoded, spec);

        assert!(CostDeclaration::default().validate_for(Some(&spec)).is_err());
        let zero_x = CostDeclaration {
            announced_x: Some(0),
            ..CostDeclaration::default()
        };
        assert!(zero_x.validate_for(Some(&spec)).is_ok());
        let decl = CostDeclaration {
            announced_x: Some(3),
            ..CostDeclaration::default()
        };
        assert!(decl.validate_for(Some(&spec)).is_ok());

        let base_receipt = PaidCostReceipt {
            payer: SeatId(0),
            announced_source: obj(5),
            ability: "card:toxic_deluge".into(),
            declaration: decl,
            mana_spent: [0, 0, 1, 0, 0, 0],
            spent_sources: Vec::new(),
            default_destination: Some(Zone::Graveyard),
            intrinsic_counter_prohibition: false,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        };
        assert!(base_receipt.validate_life_payment_receipt(Some(&spec)).is_err());

        let zero_receipt = PaidCostReceipt {
            declaration: zero_x,
            ..base_receipt.clone()
        };
        assert_eq!(
            zero_receipt
                .validate_life_payment_receipt(Some(&spec))
                .unwrap(),
            0
        );

        let paid_receipt = PaidCostReceipt {
            activation_price: Some(PaidActivationPrice {
                option: PriceOptionId(0),
                life_payment: Some(EventId(7)),
            }),
            ..base_receipt
        };
        assert_eq!(
            paid_receipt
                .validate_life_payment_receipt(Some(&spec))
                .unwrap(),
            3
        );
    }


    #[test]
    fn w6m_spell_price_costs_validate_round_trip_and_require_v6() {
        let generic = |n: u16| ManaCost {
            generic: n,
            colored: [0; 6],
        };
        let repeatable = CostSpec {
            repeatable_modes: Some(RepeatableModeSpec {
                count: 3,
                mode_ids: vec![ModeId(0), ModeId(1), ModeId(2)],
            }),
            ..CostSpec::default()
        };
        assert!(repeatable.validate().is_ok());
        assert!(repeatable.validate_for_activation().is_err());
        assert!(repeatable.requires_v6());
        assert!(repeatable.has_repeatable_modes());

        let rep_decl = CostDeclaration {
            declared_modes: vec![ModeId(0), ModeId(0), ModeId(2)],
            ..CostDeclaration::default()
        };
        assert!(rep_decl.validate_for(Some(&repeatable)).is_ok());
        let bad_rep_decl = CostDeclaration {
            declared_modes: vec![ModeId(0), ModeId(3)],
            ..CostDeclaration::default()
        };
        assert!(bad_rep_decl.validate_for(Some(&repeatable)).is_err());
        let over_rep_decl = CostDeclaration {
            declared_modes: vec![ModeId(0), ModeId(1), ModeId(2), ModeId(0)],
            ..CostDeclaration::default()
        };
        assert!(over_rep_decl.validate_for(Some(&repeatable)).is_err());

        for kind in [
            GiftKind::Card,
            GiftKind::ExtraTurn,
            GiftKind::Fish,
            GiftKind::Food,
            GiftKind::Treasure,
            GiftKind::Octopus,
        ] {
            let gift_spec = CostSpec {
                gift: Some(GiftCostSpec { kind }),
                ..CostSpec::default()
            };
            assert!(gift_spec.validate().is_ok());
            assert!(gift_spec.validate_for_activation().is_err());
            assert!(gift_spec.requires_v6());
            assert!(gift_spec.has_gift());
            let encoded = serde_json::to_string(&gift_spec).expect("serialize gift CostSpec");
            let decoded: CostSpec =
                serde_json::from_str(&encoded).expect("deserialize gift CostSpec");
            assert_eq!(decoded, gift_spec);
        }

        let gift_spec = CostSpec {
            gift: Some(GiftCostSpec {
                kind: GiftKind::Treasure,
            }),
            ..CostSpec::default()
        };
        let promised = CostDeclaration {
            gift_recipient: Some(SeatId(1)),
            ..CostDeclaration::default()
        };
        assert!(promised.validate_for(Some(&gift_spec)).is_ok());
        assert!(CostDeclaration::default().validate_for(Some(&gift_spec)).is_ok());
        assert!(promised.validate_for(Some(&repeatable)).is_err());
        assert!(promised.validate_for(None).is_err());
        assert!(!GiftKind::Card.is_token_gift());
        assert!(!GiftKind::ExtraTurn.is_token_gift());
        assert!(GiftKind::Fish.is_token_gift());
        assert!(GiftKind::Food.is_token_gift());
        assert!(GiftKind::Treasure.is_token_gift());
        assert!(GiftKind::Octopus.is_token_gift());

        let spree = CostSpec {
            mode_mana_prices: Some(ModeManaPriceSpec {
                mode_costs: vec![generic(0), generic(2), generic(5)],
                max_modes: 3,
            }),
            ..CostSpec::default()
        };
        assert!(spree.validate().is_ok());
        assert!(spree.validate_for_activation().is_err());
        assert!(spree.requires_v6());
        assert!(spree.has_mode_mana_prices());
        let spree_decl = CostDeclaration {
            declared_modes: vec![ModeId(0), ModeId(2)],
            ..CostDeclaration::default()
        };
        assert!(spree_decl.validate_for(Some(&spree)).is_ok());
        let bad_spree_decl = CostDeclaration {
            declared_modes: vec![ModeId(3)],
            ..CostDeclaration::default()
        };
        assert!(bad_spree_decl.validate_for(Some(&spree)).is_err());

        for kind in [
            EscalateKind::Mana(generic(2)),
            EscalateKind::TapCreature,
            EscalateKind::Discard,
        ] {
            let esc = CostSpec {
                escalate: Some(EscalateCostSpec {
                    kind,
                    mode_count: 3,
                }),
                ..CostSpec::default()
            };
            assert!(esc.validate().is_ok());
            assert!(esc.validate_for_activation().is_err());
            assert!(esc.requires_v6());
            assert!(esc.has_escalate());
            let encoded = serde_json::to_string(&esc).expect("serialize escalate CostSpec");
            let decoded: CostSpec =
                serde_json::from_str(&encoded).expect("deserialize escalate CostSpec");
            assert_eq!(decoded, esc);
        }

        // Composing gift with a modal pricing spec is admitted; combining two modal pricing specs is not.
        let combo = CostSpec {
            repeatable_modes: repeatable.repeatable_modes.clone(),
            gift: gift_spec.gift,
            ..CostSpec::default()
        };
        assert!(combo.validate().is_ok());
        let conflict = CostSpec {
            repeatable_modes: repeatable.repeatable_modes.clone(),
            mode_mana_prices: spree.mode_mana_prices.clone(),
            ..CostSpec::default()
        };
        assert!(conflict.validate().is_err());

        // Invalid individual specs fail validation.
        assert!(
            RepeatableModeSpec {
                count: 0,
                mode_ids: vec![ModeId(0)],
            }
            .validate()
            .is_err()
        );
        assert!(
            RepeatableModeSpec {
                count: 2,
                mode_ids: Vec::new(),
            }
            .validate()
            .is_err()
        );
        assert!(
            RepeatableModeSpec {
                count: 2,
                mode_ids: vec![ModeId(0), ModeId(0)],
            }
            .validate()
            .is_err()
        );
        assert!(
            ModeManaPriceSpec {
                mode_costs: Vec::new(),
                max_modes: 1,
            }
            .validate()
            .is_err()
        );
        assert!(
            ModeManaPriceSpec {
                mode_costs: vec![generic(1)],
                max_modes: 0,
            }
            .validate()
            .is_err()
        );
        assert!(
            ModeManaPriceSpec {
                mode_costs: vec![generic(1)],
                max_modes: 2,
            }
            .validate()
            .is_err()
        );
        assert!(
            EscalateCostSpec {
                kind: EscalateKind::Mana(generic(0)),
                mode_count: 3,
            }
            .validate()
            .is_err()
        );
        assert!(
            EscalateCostSpec {
                kind: EscalateKind::Discard,
                mode_count: 1,
            }
            .validate()
            .is_err()
        );

        // Legacy JSON missing new optional fields deserializes cleanly.
        let legacy: CostSpec = serde_json::from_str(r#"{"objects":[{"kind":"discard"}]}"#)
            .expect("legacy CostSpec deserialize");
        assert!(legacy.repeatable_modes.is_none());
        assert!(legacy.gift.is_none());
        assert!(legacy.mode_mana_prices.is_none());
        assert!(legacy.escalate.is_none());
        assert!(legacy.entwine.is_none());
        let legacy_decl: CostDeclaration = serde_json::from_str(r#"{"objects":[]}"#)
            .expect("legacy CostDeclaration deserialize");
        assert!(legacy_decl.gift_recipient.is_none());
        assert!(legacy_decl.alternative_option.is_none());
    }

    #[test]
    fn entwine_cost_spec_validates_round_trips_and_requires_v6() {
        let generic = |n: u16| ManaCost {
            generic: n,
            colored: [0; 6],
        };
        let entwine = CostSpec {
            entwine: Some(EntwineCostSpec {
                mode_ids: vec![ModeId(0), ModeId(1)],
                mana: generic(2),
            }),
            ..CostSpec::default()
        };
        assert!(entwine.validate().is_ok());
        assert!(entwine.validate_for_activation().is_err());
        assert!(entwine.requires_v6());
        assert!(entwine.has_entwine());
        let encoded = serde_json::to_string(&entwine).expect("serialize entwine CostSpec");
        let decoded: CostSpec =
            serde_json::from_str(&encoded).expect("deserialize entwine CostSpec");
        assert_eq!(decoded, entwine);

        // Combining entwine with another modal pricing spec fails closed.
        let conflict = CostSpec {
            entwine: entwine.entwine.clone(),
            repeatable_modes: Some(RepeatableModeSpec {
                count: 2,
                mode_ids: vec![ModeId(0), ModeId(1)],
            }),
            ..CostSpec::default()
        };
        assert!(conflict.validate().is_err());

        // Reject fewer than 2 modes, duplicate mode_ids, and zero mana cost.
        assert!(
            EntwineCostSpec {
                mode_ids: vec![ModeId(0)],
                mana: generic(2),
            }
            .validate()
            .is_err()
        );
        assert!(
            EntwineCostSpec {
                mode_ids: vec![ModeId(0), ModeId(0)],
                mana: generic(2),
            }
            .validate()
            .is_err()
        );
        assert!(
            EntwineCostSpec {
                mode_ids: vec![ModeId(0), ModeId(1)],
                mana: generic(0),
            }
            .validate()
            .is_err()
        );

        // CostDeclaration enforces entwine_paid mode selection and round-trips cleanly.
        let paid_ok = CostDeclaration {
            entwine_paid: true,
            declared_modes: vec![ModeId(0), ModeId(1)],
            ..CostDeclaration::default()
        };
        assert!(paid_ok.validate_for(Some(&entwine)).is_ok());
        let encoded_decl =
            serde_json::to_string(&paid_ok).expect("serialize entwine CostDeclaration");
        let decoded_decl: CostDeclaration =
            serde_json::from_str(&encoded_decl).expect("deserialize entwine CostDeclaration");
        assert_eq!(decoded_decl, paid_ok);

        // Reject missing cost spec, empty modes, partial modes, and reversed mode order when paid.
        assert!(paid_ok.validate_for(None).is_err());
        assert!(
            CostDeclaration {
                entwine_paid: true,
                ..CostDeclaration::default()
            }
            .validate_for(Some(&entwine))
            .is_err()
        );
        assert!(
            CostDeclaration {
                entwine_paid: true,
                mode: Some(ModeId(0)),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&entwine))
            .is_err()
        );
        assert!(
            CostDeclaration {
                entwine_paid: true,
                declared_modes: vec![ModeId(1), ModeId(0)],
                ..CostDeclaration::default()
            }
            .validate_for(Some(&entwine))
            .is_err()
        );

        // Unpaid declaration accepts a single in-range mode and rejects an out-of-range mode.
        assert!(
            CostDeclaration {
                entwine_paid: false,
                mode: Some(ModeId(0)),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&entwine))
            .is_ok()
        );
        assert!(
            CostDeclaration {
                entwine_paid: false,
                mode: Some(ModeId(2)),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&entwine))
            .is_err()
        );
    }

    #[test]
    fn alternative_cost_validates_round_trips_and_binds_option() {
        let dragon_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            subtypes_any: vec!["dragon".into()],
            ..ObjectPredicate::default()
        };
        let mana_alt = ObjectCost::Alternative {
            options: Box::new([
                AlternativeCostOption::RevealFromHand {
                    subtype: "dragon".into(),
                },
                AlternativeCostOption::Mana(ManaCost {
                    generic: 2,
                    colored: [0; 6],
                }),
            ]),
        };
        let spec = CostSpec {
            objects: vec![mana_alt.clone()],
            ..CostSpec::default()
        };
        assert!(spec.validate().is_ok());
        assert!(spec.requires_v6());
        assert!(spec.has_alternative());
        assert!(mana_alt.has_choice());
        assert!(!mana_alt.requires_object_departure());
        assert!(mana_alt.to_selected_cost().is_none());
        assert!(mana_alt.alternative_options().is_some());

        let encoded = serde_json::to_string(&spec).expect("serialize Alternative CostSpec");
        let decoded: CostSpec =
            serde_json::from_str(&encoded).expect("deserialize Alternative CostSpec");
        assert_eq!(decoded, spec);

        // Missing or out-of-range alternative_option rejected.
        assert!(CostDeclaration::default().validate_for(Some(&spec)).is_err());
        assert!(
            CostDeclaration {
                alternative_option: Some(2),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&spec))
            .is_err()
        );
        assert!(
            CostDeclaration {
                alternative_option: Some(0),
                ..CostDeclaration::default()
            }
            .validate_for(None)
            .is_err()
        );
        // Option 0 (RevealFromHand) binds 1 object choice; option 1 (Mana) binds 0.
        assert!(
            CostDeclaration {
                alternative_option: Some(0),
                objects: vec![ObjectCostChoice {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: obj(42),
                }],
                ..CostDeclaration::default()
            }
            .validate_for(Some(&spec))
            .is_ok()
        );
        assert!(
            CostDeclaration {
                alternative_option: Some(0),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&spec))
            .is_err()
        );
        assert!(
            CostDeclaration {
                alternative_option: Some(1),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&spec))
            .is_ok()
        );

        // Cover Object, Behold, and CounterPlacement variants.
        let obj_behold = CostSpec {
            objects: vec![ObjectCost::Alternative {
                options: Box::new([
                    AlternativeCostOption::Object(ObjectCost::Discard),
                    AlternativeCostOption::Behold {
                        subtype: "dragon".into(),
                    },
                ]),
            }],
            ..CostSpec::default()
        };
        assert!(obj_behold.validate().is_ok());
        let counter_alt = CostSpec {
            objects: vec![ObjectCost::Alternative {
                options: Box::new([
                    AlternativeCostOption::CounterPlacement {
                        amount: 1,
                        counter: CounterKind::PlusOnePlusOne,
                        predicate: dragon_pred.clone(),
                    },
                    AlternativeCostOption::Mana(ManaCost {
                        generic: 1,
                        colored: [0; 6],
                    }),
                ]),
            }],
            ..CostSpec::default()
        };
        assert!(counter_alt.validate().is_ok());

        // Reject nested Alternative, empty/non-normalized subtype, zero counter amount, and multiple Alternative slots.
        let nested = ObjectCost::Alternative {
            options: Box::new([
                AlternativeCostOption::Object(mana_alt.clone()),
                AlternativeCostOption::Mana(ManaCost {
                    generic: 1,
                    colored: [0; 6],
                }),
            ]),
        };
        assert!(nested.validate(false).is_err());
        assert!(
            AlternativeCostOption::RevealFromHand {
                subtype: "Dragon".into(),
            }
            .validate(false)
            .is_err()
        );
        assert!(
            AlternativeCostOption::Behold {
                subtype: String::new(),
            }
            .validate(false)
            .is_err()
        );
        assert!(
            AlternativeCostOption::CounterPlacement {
                amount: 0,
                counter: CounterKind::PlusOnePlusOne,
                predicate: dragon_pred,
            }
            .validate(false)
            .is_err()
        );
        let double_alt = CostSpec {
            objects: vec![mana_alt.clone(), mana_alt],
            ..CostSpec::default()
        };
        assert!(double_alt.validate().is_err());
    }

    #[test]
    fn conspire_and_bargain_specs_validate_roundtrip_and_enforce_disjointness() {
        use crate::game::state::ObjectId;

        let obj = |id: u64| ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        };

        // Conspire spec validation, requires_v6, and serde round-trip.
        let conspire_spec = CostSpec {
            conspire: vec![
                ConspireCostSpec {
                    instance_id: "front:conspire:1".into(),
                },
                ConspireCostSpec {
                    instance_id: "front:conspire:2".into(),
                },
            ],
            ..CostSpec::default()
        };
        assert!(conspire_spec.requires_v6());
        assert!(conspire_spec.has_conspire());
        assert!(conspire_spec.validate().is_ok());
        assert!(conspire_spec.validate_for_activation().is_err());

        let roundtrip: CostSpec =
            serde_json::from_str(&serde_json::to_string(&conspire_spec).unwrap()).unwrap();
        assert_eq!(roundtrip, conspire_spec);

        let empty_conspire = CostSpec {
            conspire: vec![ConspireCostSpec {
                instance_id: "   ".into(),
            }],
            ..CostSpec::default()
        };
        assert!(empty_conspire.validate().is_err());

        let dup_conspire = CostSpec {
            conspire: vec![
                ConspireCostSpec {
                    instance_id: "front:conspire:1".into(),
                },
                ConspireCostSpec {
                    instance_id: "front:conspire:1".into(),
                },
            ],
            ..CostSpec::default()
        };
        assert!(dup_conspire.validate().is_err());

        // Conspire declaration: unpaid, single paid, two disjoint paid, and illegal reuse.
        assert!(CostDeclaration::default().validate_for(Some(&conspire_spec)).is_ok());
        let paid_one = CostDeclaration {
            conspire_paid: vec![ConspirePayment {
                instance_id: "front:conspire:1".into(),
                creatures: [obj(10), obj(11)],
            }],
            ..CostDeclaration::default()
        };
        assert!(paid_one.validate_for(Some(&conspire_spec)).is_ok());
        assert!(paid_one.conspire_payment("front:conspire:1").is_some());
        assert!(paid_one.conspire_payment("front:conspire:2").is_none());
        let paid_one_rt: CostDeclaration =
            serde_json::from_str(&serde_json::to_string(&paid_one).unwrap()).unwrap();
        assert_eq!(paid_one_rt, paid_one);

        let paid_two_disjoint = CostDeclaration {
            conspire_paid: vec![
                ConspirePayment {
                    instance_id: "front:conspire:1".into(),
                    creatures: [obj(10), obj(11)],
                },
                ConspirePayment {
                    instance_id: "front:conspire:2".into(),
                    creatures: [obj(12), obj(13)],
                },
            ],
            ..CostDeclaration::default()
        };
        assert!(paid_two_disjoint.validate_for(Some(&conspire_spec)).is_ok());

        let same_creature = CostDeclaration {
            conspire_paid: vec![ConspirePayment {
                instance_id: "front:conspire:1".into(),
                creatures: [obj(10), obj(10)],
            }],
            ..CostDeclaration::default()
        };
        assert!(same_creature.validate_for(Some(&conspire_spec)).is_err());

        let reused_across_instances = CostDeclaration {
            conspire_paid: vec![
                ConspirePayment {
                    instance_id: "front:conspire:1".into(),
                    creatures: [obj(10), obj(11)],
                },
                ConspirePayment {
                    instance_id: "front:conspire:2".into(),
                    creatures: [obj(11), obj(12)],
                },
            ],
            ..CostDeclaration::default()
        };
        assert!(reused_across_instances.validate_for(Some(&conspire_spec)).is_err());

        let unknown_instance = CostDeclaration {
            conspire_paid: vec![ConspirePayment {
                instance_id: "front:conspire:99".into(),
                creatures: [obj(10), obj(11)],
            }],
            ..CostDeclaration::default()
        };
        assert!(unknown_instance.validate_for(Some(&conspire_spec)).is_err());

        // Bargain spec validation, requires_v6, optional None, and source disjointness.
        let bargain_spec = CostSpec {
            bargain: Some(BargainCostSpec {
                instance_id: "front:bargain:1".into(),
                generic_reduction: 0,
            }),
            ..CostSpec::default()
        };
        assert!(bargain_spec.requires_v6());
        assert!(bargain_spec.has_bargain());
        assert!(bargain_spec.validate().is_ok());
        assert!(bargain_spec.validate_for_activation().is_err());

        let bargain_rt: CostSpec =
            serde_json::from_str(&serde_json::to_string(&bargain_spec).unwrap()).unwrap();
        assert_eq!(bargain_rt, bargain_spec);

        let empty_bargain = CostSpec {
            bargain: Some(BargainCostSpec {
                instance_id: String::new(),
                generic_reduction: 0,
            }),
            ..CostSpec::default()
        };
        assert!(empty_bargain.validate().is_err());

        let unpaid_bargain = CostDeclaration::default();
        assert!(unpaid_bargain.validate_for(Some(&bargain_spec)).is_ok());
        assert!(!unpaid_bargain.is_bargained(None, Some(&bargain_spec)));
        assert!(!unpaid_bargain.is_bargained(Some("front:bargain:1"), Some(&bargain_spec)));

        let paid_bargain = CostDeclaration {
            bargain_sacrifice: Some(obj(20)),
            ..CostDeclaration::default()
        };
        assert!(paid_bargain.validate_for(Some(&bargain_spec)).is_ok());
        assert!(paid_bargain.validate_for(None).is_err());
        assert!(paid_bargain.is_bargained(None, Some(&bargain_spec)));
        assert!(paid_bargain.is_bargained(Some("front:bargain:1"), Some(&bargain_spec)));
        assert!(!paid_bargain.is_bargained(Some("front:bargain:2"), Some(&bargain_spec)));

        let combined = CostSpec {
            objects: vec![ObjectCost::Discard],
            conspire: vec![ConspireCostSpec {
                instance_id: "front:conspire:1".into(),
            }],
            bargain: Some(BargainCostSpec {
                instance_id: "front:bargain:1".into(),
                generic_reduction: 0,
            }),
            ..CostSpec::default()
        };
        let overlap_bargain_conspire = CostDeclaration {
            objects: vec![ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 0,
                object: obj(30),
            }],
            bargain_sacrifice: Some(obj(20)),
            conspire_paid: vec![ConspirePayment {
                instance_id: "front:conspire:1".into(),
                creatures: [obj(20), obj(21)],
            }],
            ..CostDeclaration::default()
        };
        assert!(overlap_bargain_conspire.validate_for(Some(&combined)).is_err());

        let overlap_bargain_object = CostDeclaration {
            objects: vec![ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 0,
                object: obj(20),
            }],
            bargain_sacrifice: Some(obj(20)),
            ..CostDeclaration::default()
        };
        assert!(overlap_bargain_object.validate_for(Some(&combined)).is_err());
    }


    #[test]
    fn cast_mode_limit_cost_spec_validates_roundtrips_and_enforces_decl_bounds() {
        for condition in [
            CastModeLimitCondition::ControlsCommander,
            CastModeLimitCondition::ControlsWizard,
        ] {
            let spec = CostSpec {
                cast_mode_limit: Some(CastModeLimitSpec { condition }),
                ..CostSpec::default()
            };
            assert!(spec.requires_v6());
            assert!(spec.has_cast_mode_limit());
            assert!(spec.validate().is_ok());
            assert!(spec.validate_for_activation().is_err());
            let encoded = serde_json::to_string(&spec).expect("serialize cast_mode_limit");
            let decoded: CostSpec =
                serde_json::from_str(&encoded).expect("deserialize cast_mode_limit");
            assert_eq!(decoded, spec);

            let one = CostDeclaration {
                declared_modes: vec![ModeId(0)],
                ..CostDeclaration::default()
            };
            let two = CostDeclaration {
                declared_modes: vec![ModeId(0), ModeId(1)],
                ..CostDeclaration::default()
            };
            let three = CostDeclaration {
                declared_modes: vec![ModeId(0), ModeId(1), ModeId(2)],
                ..CostDeclaration::default()
            };
            let dup = CostDeclaration {
                declared_modes: vec![ModeId(1), ModeId(1)],
                ..CostDeclaration::default()
            };
            assert!(one.validate_for(Some(&spec)).is_ok());
            assert!(two.validate_for(Some(&spec)).is_ok());
            assert!(three.validate_for(Some(&spec)).is_err());
            assert!(dup.validate_for(Some(&spec)).is_err());
        }

        let conflict = CostSpec {
            cast_mode_limit: Some(CastModeLimitSpec {
                condition: CastModeLimitCondition::ControlsCommander,
            }),
            entwine: Some(EntwineCostSpec {
                mode_ids: vec![ModeId(0), ModeId(1)],
                mana: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
            }),
            ..CostSpec::default()
        };
        assert!(conflict.validate().is_err());
    }


    #[test]
    fn discard_squad_needs_ordered_distinct_payments_for_every_repetition() {
        let slot = CostSlotId(0);
        let mut spec = CostSpec {
            addons: vec![RepeatableAddon { slot, mana: ManaCost { generic:1, colored:[0;6] } }],
            paid_entry_copy: Some(PaidEntryCopyCostSpec {
                instance_id:"squad-test".into(), keyword:PaidEntryCopyKeyword::SquadWithDiscard, slot,
            }),
            ..Default::default()
        };
        spec.validate().unwrap();
        let mut decl = CostDeclaration {
            addons: vec![DeclaredAddon { slot, repetitions:0 }], ..Default::default()
        };
        decl.validate_for(Some(&spec)).unwrap();
        decl.addons[0].repetitions = 2;
        assert!(decl.validate_for(Some(&spec)).is_err());
        decl.objects = vec![ObjectCostChoice { slot, occurrence:0, object:obj(2) },
            ObjectCostChoice { slot, occurrence:1, object:obj(3) }];
        decl.validate_for(Some(&spec)).unwrap();
        decl.objects[1].object = obj(2);
        assert!(decl.validate_for(Some(&spec)).is_err());
        decl.objects[1].object = obj(3);
        decl.objects[1].occurrence = 0;
        assert!(decl.validate_for(Some(&spec)).is_err());
        spec.addons[0].mana.generic = 2;
        assert!(spec.validate().is_err());
    }

    #[test]
    fn paid_entry_copy_spec_validates_offspring_and_squad_caps() {
        let make_spec = |keyword: PaidEntryCopyKeyword| CostSpec {
            addons: vec![RepeatableAddon {
                slot: CostSlotId(0),
                mana: ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 1, 0, 0],
                },
            }],
            paid_entry_copy: Some(PaidEntryCopyCostSpec {
                instance_id: "front:n1".into(),
                keyword,
                slot: CostSlotId(0),
            }),
            ..CostSpec::default()
        };
        let offspring = make_spec(PaidEntryCopyKeyword::Offspring);
        assert!(offspring.has_paid_entry_copy());
        assert!(offspring.requires_v6());
        assert!(offspring.validate().is_ok());
        assert!(offspring.validate_for_activation().is_err());
        let rt: CostSpec =
            serde_json::from_str(&serde_json::to_string(&offspring).unwrap()).unwrap();
        assert_eq!(rt, offspring);

        let decl = |repetitions: u32| CostDeclaration {
            addons: vec![DeclaredAddon {
                slot: CostSlotId(0),
                repetitions,
            }],
            ..CostDeclaration::default()
        };
        assert!(decl(0).validate_for(Some(&offspring)).is_ok());
        assert!(decl(1).validate_for(Some(&offspring)).is_ok());
        assert!(decl(2).validate_for(Some(&offspring)).is_err());

        let squad = make_spec(PaidEntryCopyKeyword::Squad);
        assert!(squad.validate().is_ok());
        assert!(decl(0).validate_for(Some(&squad)).is_ok());
        assert!(decl(1).validate_for(Some(&squad)).is_ok());
        assert!(decl(3).validate_for(Some(&squad)).is_ok());

        let orphan = CostSpec {
            paid_entry_copy: Some(PaidEntryCopyCostSpec {
                instance_id: "front:n1".into(),
                keyword: PaidEntryCopyKeyword::Squad,
                slot: CostSlotId(0),
            }),
            ..CostSpec::default()
        };
        assert!(orphan.validate().is_err());

        let blank_id = CostSpec {
            addons: vec![RepeatableAddon {
                slot: CostSlotId(0),
                mana: ManaCost {
                    generic: 2,
                    colored: [0; 6],
                },
            }],
            paid_entry_copy: Some(PaidEntryCopyCostSpec {
                instance_id: "   ".into(),
                keyword: PaidEntryCopyKeyword::Offspring,
                slot: CostSlotId(0),
            }),
            ..CostSpec::default()
        };
        assert!(blank_id.validate().is_err());

        let legacy: CostSpec = serde_json::from_str(r#"{"x_units":1}"#).unwrap();
        assert!(legacy.paid_entry_copy.is_none());
    }

    #[test]
    fn casualty_cost_spec_and_declaration_validate_roundtrip_and_disjointness() {
        let obj = |id: u64| ObjectRef {
            id: crate::game::state::ObjectId(id),
            incarnation: 1,
        };
        let casualty_spec = CostSpec {
            x_units: 1,
            casualty: vec![
                CasualtyCostSpec {
                    instance_id: "front:casualty:line:1".into(),
                    minimum_power: 3,
                },
                CasualtyCostSpec {
                    instance_id: "front:casualty:line:2".into(),
                    minimum_power: 1,
                },
            ],
            ..CostSpec::default()
        };
        assert!(casualty_spec.requires_v6());
        assert!(casualty_spec.has_casualty());
        assert!(casualty_spec.validate().is_ok());
        assert!(casualty_spec.validate_for_activation().is_err());

        let rt: CostSpec =
            serde_json::from_str(&serde_json::to_string(&casualty_spec).unwrap()).unwrap();
        assert_eq!(rt, casualty_spec);

        let zero_power = CostSpec {
            casualty: vec![CasualtyCostSpec {
                instance_id: "front:casualty:line:1".into(),
                minimum_power: 0,
            }],
            ..CostSpec::default()
        };
        assert!(zero_power.validate().is_err());

        let empty_id = CostSpec {
            casualty: vec![CasualtyCostSpec {
                instance_id: String::new(),
                minimum_power: 1,
            }],
            ..CostSpec::default()
        };
        assert!(empty_id.validate().is_err());

        let dup_id = CostSpec {
            casualty: vec![
                CasualtyCostSpec {
                    instance_id: "front:casualty:line:1".into(),
                    minimum_power: 1,
                },
                CasualtyCostSpec {
                    instance_id: "front:casualty:line:1".into(),
                    minimum_power: 2,
                },
            ],
            ..CostSpec::default()
        };
        assert!(dup_id.validate().is_err());

        let unpaid = CostDeclaration {
            announced_x: Some(2),
            ..CostDeclaration::default()
        };
        assert!(unpaid.validate_for(Some(&casualty_spec)).is_ok());
        assert!(unpaid.casualty_payment("front:casualty:line:1").is_none());

        let paid_one = CostDeclaration {
            announced_x: Some(2),
            casualty_paid: vec![CasualtyPayment {
                instance_id: "front:casualty:line:1".into(),
                creature: obj(41),
            }],
            ..CostDeclaration::default()
        };
        assert!(paid_one.validate_for(Some(&casualty_spec)).is_ok());
        assert!(paid_one.validate_for(None).is_err());
        assert!(paid_one.casualty_payment("front:casualty:line:1").is_some());
        let paid_rt: CostDeclaration =
            serde_json::from_str(&serde_json::to_string(&paid_one).unwrap()).unwrap();
        assert_eq!(paid_rt, paid_one);

        let unknown_instance = CostDeclaration {
            announced_x: Some(0),
            casualty_paid: vec![CasualtyPayment {
                instance_id: "front:casualty:line:99".into(),
                creature: obj(41),
            }],
            ..CostDeclaration::default()
        };
        assert!(unknown_instance.validate_for(Some(&casualty_spec)).is_err());

        let reused_creature = CostDeclaration {
            announced_x: Some(0),
            casualty_paid: vec![
                CasualtyPayment {
                    instance_id: "front:casualty:line:1".into(),
                    creature: obj(41),
                },
                CasualtyPayment {
                    instance_id: "front:casualty:line:2".into(),
                    creature: obj(41),
                },
            ],
            ..CostDeclaration::default()
        };
        assert!(reused_creature.validate_for(Some(&casualty_spec)).is_err());
    }


    #[test]
    fn announced_x_bounds_are_scoped_to_their_price_kind() {
        let activation = CostSpec {
            x_units: 1,
            x_min: 1,
            ..CostSpec::default()
        };
        assert!(activation.validate_for_activation().is_ok());
        assert!(activation.validate().is_err());
        assert!(activation.requires_v6());
        for x in [0, 1, 2] {
            let declaration = CostDeclaration {
                announced_x: Some(x),
                ..CostDeclaration::default()
            };
            assert_eq!(declaration.validate_for(Some(&activation)).is_ok(), x >= 1);
        }
        let spell = CostSpec {
            x_units: 1,
            x_limit: Some(AnnouncedXLimit::PlayersInGame),
            ..CostSpec::default()
        };
        assert!(spell.validate().is_ok());
        assert!(spell.validate_for_activation().is_err());
        assert!(spell.requires_v6());
    }

}
