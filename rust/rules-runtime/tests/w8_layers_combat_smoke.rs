#![cfg(feature = "native-game")]

use _np_rules_native::game::artifacts::instruction::OptionalPaymentCost;
use _np_rules_native::game::artifacts::quantity::AmountExpr;
use _np_rules_native::game::artifacts::recipient::DamageBatch;
use _np_rules_native::game::artifacts::{
    CardType, ContinuousModifier, ObjectPredicate, Operation, PowerBound, RecipientBinding,
    RecipientRef,
};
use _np_rules_native::game::layers::Modifier;
use _np_rules_native::game::state::Zone;

fn battlefield_creature_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    }
}

#[test]
fn power_predicate_on_battlefield_recipient_validates_and_requires_v6() {
    let predicate = ObjectPredicate {
        power: Some(PowerBound::AtLeast(4)),
        ..battlefield_creature_predicate()
    };
    assert!(predicate.needs_completed_facts());
    assert!(predicate.validate().is_ok());

    let cm = ContinuousModifier {
        recipients: RecipientBinding::Battlefield { predicate },
        modifier: Modifier {
            granted_abilities: Vec::new(),
            power: 2,
            toughness: 0,
            keywords: Vec::new(),
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
    };
    assert!(cm.validate().is_ok());
    assert!(cm.requires_v6());
}

#[test]
fn damage_batch_serde_roundtrip_and_closed_groups() {
    let closed_batch = DamageBatch {
        amount: AmountExpr::Fixed(3),
        recipients: vec![
            RecipientRef::Opponents,
            RecipientRef::Battlefield {
                predicate: battlefield_creature_predicate(),
            },
        ],
    };
    assert!(closed_batch.has_closed_groups());

    let op = Operation::DamageBatch {
        batch: closed_batch,
    };
    assert!(op.validate().is_ok());

    let json = serde_json::to_string(&op).unwrap();
    let roundtrip: Operation = serde_json::from_str(&json).unwrap();
    assert_eq!(roundtrip, op);

    let unclosed_batch = DamageBatch {
        amount: AmountExpr::Fixed(3),
        recipients: vec![RecipientRef::Opponents, RecipientRef::AllPlayers],
    };
    assert!(!unclosed_batch.has_closed_groups());
}

#[test]
fn discard_hands_serde_roundtrip_and_validation() {
    let op_all = Operation::DiscardHands {
        players: RecipientRef::Opponents,
        random_count: None,
    };
    assert!(op_all.validate().is_ok());
    let json = serde_json::to_string(&op_all).unwrap();
    let roundtrip: Operation = serde_json::from_str(&json).unwrap();
    assert_eq!(roundtrip, op_all);

    let op_random = Operation::DiscardHands {
        players: RecipientRef::AllPlayers,
        random_count: Some(2),
    };
    assert!(op_random.validate().is_ok());
    let random_json = serde_json::to_string(&op_random).unwrap();
    let random_roundtrip: Operation = serde_json::from_str(&random_json).unwrap();
    assert_eq!(random_roundtrip, op_random);

    let zero_random = Operation::DiscardHands {
        players: RecipientRef::Opponents,
        random_count: Some(0),
    };
    assert!(zero_random.validate().is_err());

    let non_player = Operation::DiscardHands {
        players: RecipientRef::Battlefield {
            predicate: battlefield_creature_predicate(),
        },
        random_count: None,
    };
    assert!(non_player.validate().is_err());
}

#[test]
fn offer_optional_payment_accepts_else_only_and_rejects_both_empty() {
    let else_only = Operation::OfferOptionalPayment {
        payer: RecipientRef::Controller,
        cost: OptionalPaymentCost::PayLife { amount: 2 },
        then_body: Vec::new(),
        else_body: vec![Operation::SacrificeSource],
        mandatory: false,
    };
    assert!(else_only.validate().is_ok());

    let both_empty = Operation::OfferOptionalPayment {
        payer: RecipientRef::Controller,
        cost: OptionalPaymentCost::PayLife { amount: 2 },
        then_body: Vec::new(),
        else_body: Vec::new(),
        mandatory: false,
    };
    let err = both_empty.validate().unwrap_err();
    assert_eq!(
        err.detail,
        "optional payment requires a non-empty then or else body"
    );
}
