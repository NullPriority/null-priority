//! Thin shim forwarding to np_rules_events_departures::events::departures.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;
#[allow(unused_imports)]
use np_rules_state_data::events::zone::ZoneDeparture;
#[allow(unused_imports)]
use super::{CommittedTapCause, DamageContinuation, DamageModifier, DamageProposal, DamageSource, DamageTarget, DrawFacts, DrawMode, Event, EventError, EventId, EventKind, LibraryActionKind, ModifierId, NewDamageModifier, Subscription, Timing, Trigger, TriggerContext, TriggerId, TriggerReceiptId, TriggerSpec, ZoneArrival, ZoneContinuation, ZoneDraft, ZoneOptions, ZoneProgress, ZoneProposal};
#[allow(unused_imports)]
use crate::game::artifacts::{
    AbilityDefinition, AbilityId, CardDefinition, CardId, CardType, Catalog, CounterKind,
    ManaBundle, ManaColor, ManaCost, ManaRetention, ManaSpendRestriction, ObjectPredicate,
};
#[allow(unused_imports)]
use crate::game::combat::{AttackDeclaration, AttackRecipient, DeclaredBlockPair};
#[allow(unused_imports)]
use crate::game::layers::CharacteristicFacts;
#[allow(unused_imports)]
use crate::game::scheduler::{StackEntry, Step};
#[allow(unused_imports)]
use crate::game::state::{Card, ManaPool, ManaSourceLot, ObjectRef, RoomDoor, SeatId, StackId, State, Zone};
#[allow(unused_imports)]
use std::collections::{BTreeMap, BTreeSet};

pub use np_rules_state_data::events::departures::{AttachmentFacts, AttackFacts, DepartureCause, DepartureFacts, DepartureHistory, DepartureReceipt, PaidDepartureKind, PrivateZoneLink, QuantityDemand, QuantitySeal};
pub use np_rules_events_departures::events::departures::{DepartureDemand, PrivateZoneLinkExt, ZoneDepartureDeparturesExt, DepartureReceiptExt, CapturedDeparture, DepartureRowExt, DepartureHistoryExt, DepartureRequests, EliminationDeparturePlan};
pub use np_rules_events_departures::events::departures::is_permanent_card_definition;
pub(crate) use np_rules_events_departures::events::departures::is_library_departure_for;
pub(crate) use np_rules_events_departures::events::departures::is_current_turn_discard_arrival;
pub use np_rules_events_departures::events::departures::departure;
pub use np_rules_events_departures::events::departures::paid_departure;
pub(crate) use np_rules_events_departures::events::departures::validate_random_spell_discard;
pub use np_rules_events_departures::events::departures::paid_selected_departure;
pub(crate) use np_rules_events_departures::events::departures::capture_attachment_demand;
pub(super) use np_rules_events_departures::events::departures::record_captured;

pub(super) fn capture_batch(
    state: &State,
    catalog: &Catalog,
    prior: &[ZoneDeparture],
    mut requests: DepartureRequests,
) -> Result<BTreeMap<ObjectRef, CapturedDeparture>, EventError>  {
    np_rules_events_departures::events::departures::capture_batch(&super::host_zones::RuntimeEventsZonesHost, state, catalog, prior, requests)
}
pub(crate) fn capture_elimination_departures(
    state: &State,
    catalog: &Catalog,
    seats: &[SeatId],
) -> Result<EliminationDeparturePlan, EventError>  {
    np_rules_events_departures::events::departures::capture_elimination_departures(&super::host_zones::RuntimeEventsZonesHost, state, catalog, seats)
}
pub(crate) fn publish_elimination_departures(
    state: &mut State,
    mut plan: EliminationDeparturePlan,
    actual: &[(ObjectRef, ObjectRef)],
    eliminated: &[(SeatId, EventId)],
) -> Result<(), EventError>  {
    np_rules_events_departures::events::departures::publish_elimination_departures(&super::host_zones::RuntimeEventsZonesHost, state, plan, actual, eliminated)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::cost::CostSlotId;
    use crate::game::artifacts::quantity::{AmountExpr, EffectiveStat, ObjectRead};
    use crate::game::artifacts::Operation;
    use crate::game::state::{ObjectId, PhysicalCardId};
    use np_rules_events_departures::events::departures::{
        capture_station_creature, ensure_demand, source_amount_departure_demand,
    };

    #[test]
    fn adjusted_source_power_retains_only_an_authorized_departure_read() {
        use crate::game::artifacts::quantity::AmountArithmetic;

        let modifier = |read| Operation::ModifyTargetDynamic {
            target: 0, power: AmountExpr::Fixed(0),
            toughness: AmountExpr::Adjusted {
                expr: Box::new(AmountExpr::SourceStat { characteristic: EffectiveStat::Power, read }),
                arithmetic: AmountArithmetic { multiplier: -1, ..Default::default() },
            },
            keywords: Vec::new(), up_to: None, condition: None,
        };
        let reads = |operation: &Operation| operation.amount_operands()
            .filter_map(source_amount_departure_demand).collect::<Vec<_>>();
        assert_eq!(reads(&modifier(ObjectRead::CurrentOrDeparture)),
            vec![QuantityDemand::SourceStat(EffectiveStat::Power)]);
        assert!(reads(&modifier(ObjectRead::Current)).is_empty());
    }

    #[test]
    fn hidden_draw_retains_private_exact_binding_without_publishing_either_end() {
        let owner = SeatId(0);
        let prior = ObjectRef {
            id: ObjectId(8),
            incarnation: 2,
        };
        let arrival = ObjectRef {
            incarnation: 3,
            ..prior
        };
        let event = Event {
            id: EventId(9),
            cause: None,
            kind: EventKind::ZoneChanged {
                from: None,
                origin: Zone::Library,
                to: None,
                destination: Zone::Hand,
                entry: None,
                details: None,
            },
        };
        let receipt = DepartureReceipt {
            before: ZoneDeparture {
                object: prior,
                origin: Zone::Library,
                definition: "private-card".into(),
                owner,
                controller: owner,
                physical: None,
                commander: None,
                discard_actor: None,
            },
            cause: DepartureCause::Move,
            facts: DepartureFacts::default(),
            event: event.id,
            destination: Zone::Hand,
            arrival,
        };
        let link = PrivateZoneLink {
            owner,
            prior,
            arrival,
            origin: Zone::Library,
            destination: Zone::Hand,
        };
        assert!(receipt.validate_link(&event, None).is_err());
        assert!(receipt.validate_link(&event, Some(&link)).is_ok());
        for wrong in [
            PrivateZoneLink {
                owner: SeatId(1),
                ..link
            },
            PrivateZoneLink {
                arrival: ObjectRef {
                    id: ObjectId(9),
                    ..arrival
                },
                ..link
            },
        ] {
            assert!(receipt.validate_link(&event, Some(&wrong)).is_err());
        }
        assert_eq!(
            serde_json::to_value(&event.kind).unwrap()["data"]["from"],
            serde_json::Value::Null
        );
        assert_eq!(
            serde_json::to_value(&event.kind).unwrap()["data"]["to"],
            serde_json::Value::Null
        );
    }

    #[test]
    fn station_retains_only_the_exact_departing_tap_payment() {
        use crate::game::artifacts::cost::PaidObjectCost;
        let creature = ObjectRef { id: ObjectId(12), incarnation: 2 };
        let newer = ObjectRef { incarnation: 3, ..creature };
        let mut paid = PaidObjectCost {
            slot: CostSlotId(0), occurrence: 0, object: creature,
            departure_event: EventId(1), tap_paid: true,
        };
        let mut requests = DepartureRequests::new();
        let refs = std::collections::BTreeSet::from([creature]);
        capture_station_creature(&mut requests, &std::collections::BTreeSet::from([newer]),
            std::slice::from_ref(&paid));
        assert!(requests.is_empty());
        capture_station_creature(&mut requests, &refs, &[paid, paid]);
        assert!(requests.is_empty());
        paid.tap_paid = false;
        capture_station_creature(&mut requests, &refs, std::slice::from_ref(&paid));
        assert!(requests.is_empty());
        paid.tap_paid = true;
        ensure_demand(&mut requests, creature).counters = true;
        capture_station_creature(&mut requests, &refs, &[paid]);
        let demand = &requests[&creature].1;
        assert!(demand.effective && demand.counters);
        assert_eq!(requests.len(), 1);
    }

    #[test]
    fn paid_and_later_departures_of_same_physical_card_remain_distinct() {
        let owner = SeatId(1);
        let controller = SeatId(0);
        let reference = |incarnation| ObjectRef {
            id: ObjectId(12),
            incarnation,
        };
        let before = |incarnation| ZoneDeparture {
            object: reference(incarnation),
            origin: Zone::Battlefield,
            definition: "test-definition".into(),
            owner,
            controller,
            physical: Some(PhysicalCardId(45)),
            commander: None,
            discard_actor: None,
        };
        let committed = |event, incarnation, destination, to| Event {
            id: EventId(event),
            cause: None,
            kind: EventKind::ZoneChanged {
                from: Some(reference(incarnation)),
                origin: Zone::Battlefield,
                to,
                destination,
                entry: None,
                details: None,
            },
        };
        let first_event = committed(19, 0, Zone::Graveyard, Some(reference(1)));
        let later_event = committed(20, 2, Zone::Hand, None);
        let paid = DepartureReceipt {
            before: before(0),
            event: first_event.id,
            destination: Zone::Graveyard,
            arrival: reference(1),
            cause: DepartureCause::PaidCost {
                payer: controller,
                ability: "test-ability".into(),
                cost_slot: CostSlotId(0),
                operation: PaidDepartureKind::Sacrifice,
            },
            facts: DepartureFacts {
                quantities: vec![QuantitySeal {
                    demand: QuantityDemand::SourceStat(EffectiveStat::Power),
                    value: Some(6),
                }],
                ..Default::default()
            },
        };
        let later = DepartureReceipt {
            before: before(2),
            event: later_event.id,
            destination: Zone::Hand,
            arrival: reference(3),
            cause: DepartureCause::Move,
            facts: DepartureFacts {
                quantities: vec![QuantitySeal {
                    demand: QuantityDemand::SourceStat(EffectiveStat::Power),
                    value: Some(2),
                }],
                ..Default::default()
            },
        };
        let mut history = DepartureHistory::default();
        history.record(paid.clone(), &first_event).unwrap();
        history.record(later, &later_event).unwrap();
        history
            .validate(&[first_event.clone(), later_event], &BTreeMap::new())
            .unwrap();
        assert!(history.record(paid, &first_event).is_err());

        let first = history
            .paid(
                reference(0),
                EventId(19),
                controller,
                "test-ability",
                CostSlotId(0),
                PaidDepartureKind::Sacrifice,
            )
            .unwrap();
        let power = QuantityDemand::SourceStat(EffectiveStat::Power);
        assert_eq!(first.quantity(&power).unwrap().value, Some(6));
        assert_eq!(
            history
                .get(reference(2))
                .unwrap()
                .quantity(&power)
                .unwrap()
                .value,
            Some(2)
        );
        assert!(history.at_event(reference(2), EventId(19)).is_none());
        assert!(history.get(reference(1)).is_none());
        assert!(
            history
                .paid(
                    reference(0),
                    EventId(19),
                    owner,
                    "test-ability",
                    CostSlotId(0),
                    PaidDepartureKind::Sacrifice,
                )
                .is_err()
        );
        history.retain_referenced(|subject| subject == reference(2));
        assert!(history.get(reference(0)).is_none());
        assert!(history.get(reference(2)).is_some());
    }

    #[test]
    fn prior_zone_permanent_card_rejects_tokens_and_checks_origin() {
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardProvenance, ManaCost, fixture_catalog_v6,
        };

        const BEAR_ID: &str = "50000000-0000-0000-0000-000000000001";
        const BOLT_ID: &str = "50000000-0000-0000-0000-000000000002";
        let provenance = || CardProvenance {
            oracle_source_hash: "a".repeat(64),
            rulings_source_hash: "b".repeat(64),
            card_program_fingerprint: "c".repeat(64),
            commander_legal: true,
        };
        let creature = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: BEAR_ID.into(),
            name: "bear".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{BEAR_ID}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: provenance(),
            saga_final_chapter: None,
        };
        let instant = CardDefinition {
            id: BOLT_ID.into(),
            name: "bolt".into(),
            card_types: vec![CardType::Instant],
            power: None,
            toughness: None,
            abilities: vec![AbilityDefinition {
                id: format!("{BOLT_ID}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: provenance(),
            ..creature.clone()
        };
        let catalog = fixture_catalog_v6(vec![creature, instant]).unwrap();
        let object = ObjectRef {
            id: ObjectId(40),
            incarnation: 1,
        };
        let token_receipt = DepartureReceipt {
            before: ZoneDeparture {
                object,
                origin: Zone::Battlefield,
                definition: BEAR_ID.into(),
                owner: SeatId(0),
                controller: SeatId(0),
                physical: None,
                commander: None,
                discard_actor: None,
            },
            event: EventId(5),
            destination: Zone::Graveyard,
            arrival: ObjectRef {
                incarnation: 2,
                ..object
            },
            cause: DepartureCause::Move,
            facts: DepartureFacts::default(),
        };
        assert!(!token_receipt
            .is_prior_zone_permanent_card(&catalog, Zone::Battlefield)
            .unwrap());
        assert!(!token_receipt
            .is_prior_zone_permanent_card(&catalog, Zone::Hand)
            .unwrap());

        let permanent_receipt = DepartureReceipt {
            before: ZoneDeparture {
                physical: Some(PhysicalCardId(9)),
                ..token_receipt.before.clone()
            },
            ..token_receipt.clone()
        };
        assert!(permanent_receipt
            .is_prior_zone_permanent_card(&catalog, Zone::Battlefield)
            .unwrap());
        assert!(!permanent_receipt
            .is_prior_zone_permanent_card(&catalog, Zone::Graveyard)
            .unwrap());

        let instant_receipt = DepartureReceipt {
            before: ZoneDeparture {
                definition: BOLT_ID.into(),
                physical: Some(PhysicalCardId(10)),
                ..token_receipt.before
            },
            ..token_receipt
        };
        assert!(!instant_receipt
            .is_prior_zone_permanent_card(&catalog, Zone::Battlefield)
            .unwrap());
    }
}
