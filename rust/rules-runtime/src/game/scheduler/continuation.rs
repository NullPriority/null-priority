//! Thin forwarding shim over `np_rules_scheduler_core::scheduler::continuation`.

use np_rules_scheduler_core::scheduler::continuation as co;
use super::CORE;
use crate::game::artifacts::{Catalog, ManaCost};
use crate::game::scheduler::StackEntry;
use crate::game::state::State;
use crate::game::wire::Error;

pub(crate) fn validate_restored(catalog: &Catalog, state: &State) -> Result<(), Error> {
    co::validate_restored(&CORE, catalog, state)
}
pub(crate) fn expected_source_cost(ability: &crate::game::artifacts::AbilityDefinition) -> Result<Option<(crate::game::state::Zone, crate::game::events::PaidDepartureKind)>, Error> {
    co::expected_source_cost(ability)
}

#[cfg(test)]
use np_rules_scheduler_core::scheduler::continuation::{
    has_exert_payment, has_source_counter_placement,
};

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::expected_source_cost;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationResult,
        ActivationSpec, ActivationTiming, ManaCost,
    };
    use crate::game::events::PaidDepartureKind;
    use crate::game::state::Zone;

    fn exile_source_ability(access: ActivationAccess) -> AbilityDefinition {
        AbilityDefinition {
            id: "test:exile_source".to_string(),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: false,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: true,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: Default::default(),
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    #[test]
    fn exile_source_origin_tracks_activation_access_and_fails_closed() {
        assert_eq!(
            expected_source_cost(&exile_source_ability(ActivationAccess::OwnGraveyard))
                .expect("own graveyard exile_source should be accepted"),
            Some((Zone::Graveyard, PaidDepartureKind::Exile)),
        );
        assert_eq!(
            expected_source_cost(&exile_source_ability(ActivationAccess::GraveyardOwner))
                .expect("graveyard owner exile_source should be accepted"),
            Some((Zone::Graveyard, PaidDepartureKind::Exile)),
        );
        assert_eq!(
            expected_source_cost(&exile_source_ability(
                ActivationAccess::BattlefieldController,
            ))
            .expect("battlefield controller exile_source should be accepted"),
            Some((Zone::Battlefield, PaidDepartureKind::Exile)),
        );
        assert!(expected_source_cost(&exile_source_ability(ActivationAccess::ExileOwner)).is_err());
        assert_eq!(
            expected_source_cost(&exile_source_ability(ActivationAccess::HandOwner))
                .expect("hand owner exile_source should be accepted"),
            Some((Zone::Hand, PaidDepartureKind::Exile)),
        );
    }

    #[test]
    fn source_counter_placement_receipt_rejects_stale_wrong_and_missing_payments() {
        use crate::game::events::{Event, EventId, EventKind};
        use crate::game::state::{ObjectId, ObjectRef, SeatId};

        let source = ObjectRef { id: ObjectId(34), incarnation: 2 };
        let row = Event {
            id: EventId(41), cause: None,
            kind: EventKind::CounterPlaced {
                subject: source, counter: "-1/-1".into(), amount: 1, actor: Some(SeatId(0)), was_creature: Some(true),
                recipient_controller: None,
            },
        };
        let accepts = |event: &Event, object, actor, id| {
            super::has_source_counter_placement(std::slice::from_ref(event), EventId(id), object, SeatId(actor))
        };
        assert!(accepts(&row, source, 0, 42));
        assert!(!accepts(&row, source, 0, 43));
        assert!(!accepts(&row, source, 1, 42));
        assert!(!accepts(&row, ObjectRef { incarnation: 3, ..source }, 0, 42));
        for (counter, amount, actor) in [
            ("+1/+1", 1, Some(SeatId(0))), ("-1/-1", 2, Some(SeatId(0))), ("-1/-1", 1, None),
        ] {
            let mut bad = row.clone();
            bad.kind = EventKind::CounterPlaced { subject: source, counter: counter.into(), amount, actor, was_creature: Some(true), recipient_controller: None, };
            assert!(!accepts(&bad, source, 0, 42));
        }
        assert!(!super::has_source_counter_placement(&[], EventId(42), source, SeatId(0)));
    }

    #[test]
    fn exert_receipt_binds_payer_incarnation_and_announcement() {
        use crate::game::events::{Event, EventId, EventKind};
        use crate::game::state::{ObjectId, ObjectRef, SeatId};

        let source = ObjectRef { id: ObjectId(34), incarnation: 2 };
        let event = Event {
            id: EventId(41),
            cause: None,
            kind: EventKind::PermanentExerted {
                permanent: source,
                controller: SeatId(0),
                linked_program: "card:activate:a".into(),
            },
        };
        let journal = [event];
        let valid = |id, object, seat, program| {
            super::has_exert_payment(&journal, EventId(id), object, SeatId(seat), program)
        };
        assert!(valid(42, source, 0, "card:activate:a"));
        assert!(!valid(41, source, 0, "card:activate:a"));
        assert!(!valid(43, source, 0, "card:activate:a"));
        assert!(!valid(42, source, 1, "card:activate:a"));
        assert!(!valid(42, source, 0, "card:activate:b"));
        let later = ObjectRef { incarnation: 3, ..source };
        assert!(!valid(42, later, 0, "card:activate:a"));
        assert!(!super::has_exert_payment(&[], EventId(42), source, SeatId(0), "card:activate:a"));
    }

    #[test]
    fn source_return_receipt_requires_battlefield_origin() {
        use crate::game::artifacts::activation_requirements::ActivationSourcePayment;
        let mut ab = exile_source_ability(ActivationAccess::BattlefieldController);
        if let AbilityKind::Activated { activation } = &mut ab.kind {
            activation.requirements.source_payment = Some(ActivationSourcePayment::ReturnToOwnerHand);
        }
        assert!(expected_source_cost(&ab).is_err());
        if let AbilityKind::Activated { activation } = &mut ab.kind {
            activation.cost.exile_source = false;
        }
        assert_eq!(expected_source_cost(&ab).unwrap(), Some((Zone::Battlefield, crate::game::events::PaidDepartureKind::ReturnToOwnerHand)));
        if let AbilityKind::Activated { activation } = &mut ab.kind {
            activation.access = ActivationAccess::OwnGraveyard;
        }
        assert!(expected_source_cost(&ab).is_err());
    }

    #[test]
    fn discard_source_origin_requires_hand_owner_and_no_conflict() {
        let mut hand_discard = exile_source_ability(ActivationAccess::HandOwner);
        if let AbilityKind::Activated { activation } = &mut hand_discard.kind {
            activation.cost.exile_source = false;
            activation.cost.discard_source = true;
        }
        assert_eq!(
            expected_source_cost(&hand_discard)
                .expect("hand owner discard_source should be accepted"),
            Some((Zone::Hand, PaidDepartureKind::Discard)),
        );

        for bad_access in [
            ActivationAccess::CyclingHand,
            ActivationAccess::BattlefieldController,
            ActivationAccess::GraveyardOwner,
            ActivationAccess::ExileOwner,
        ] {
            let mut bad = hand_discard.clone();
            if let AbilityKind::Activated { activation } = &mut bad.kind {
                activation.access = bad_access;
            }
            assert!(expected_source_cost(&bad).is_err());
        }

        let mut conflict = hand_discard;
        if let AbilityKind::Activated { activation } = &mut conflict.kind {
            activation.cost.exile_source = true;
        }
        assert!(expected_source_cost(&conflict).is_err());
    }
}
