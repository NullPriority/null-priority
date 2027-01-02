//! Thin shim forwarding to `np_rules_host_events::facades::destruction_regeneration`.

use super::host_zones::RuntimeEventsZonesHost as H;
use super::{DepartureDemand, EventError, EventId, ZoneArrival, ZoneProposal};
use crate::game::artifacts::Catalog;
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, State};
use np_rules_host_events::facades::destruction_regeneration as f;
use std::collections::BTreeMap;

pub use np_rules_state_data::events::destruction_regeneration::{
    DeathExileMark, DestructionCause, DestructionChoice, DestructionContinuation,
    DestructionOption, DestructionProposal, DestructionReplacement, DestructionSelection,
};
pub use np_rules_events_departures::events::destruction_regeneration::{
    DestructionCauseExt, DestructionContinuationExt, DestructionDraft, DestructionOutcome,
    DestructionProgress, RegenerationStateExt, expire_death_exile_marks,
    expire_regeneration_shields, has_death_exile_mark, mark_death_exile, prune_death_exile_marks,
};
pub(crate) use np_rules_events_departures::events::destruction_regeneration::{
    prune_regeneration_shields, validate_regeneration_targets,
};
pub(super) use np_rules_events_departures::events::destruction_regeneration::validate_source_regeneration_receipts;

pub fn grant_regeneration_shield(state: &mut State, catalog: &Catalog, entry: &StackEntry, slot: usize) -> Result<EventId, EventError> { f::grant_regeneration_shield(&H, state, catalog, entry, slot) }
pub fn grant_source_regeneration_shield(state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, EventError> { f::grant_source_regeneration_shield(&H, state, catalog, entry) }
pub(super) fn grant_attached_regeneration_shield(state: &mut State, catalog: &Catalog, entry: &StackEntry, host: ObjectRef) -> Result<bool, EventError> { f::grant_attached_regeneration_shield(&H, state, catalog, entry, host) }
pub fn grant_controlled_regeneration_shields(state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, EventError> { f::grant_controlled_regeneration_shields(&H, state, catalog, entry) }
pub fn prepare_destructions(state: &State, catalog: &Catalog, proposals: Vec<DestructionProposal>, companions: Vec<ZoneProposal>) -> Result<DestructionDraft, EventError> { f::prepare_destructions(&H, state, catalog, proposals, companions) }
pub fn prepare_destruction_progress(state: &State, catalog: &Catalog, proposals: Vec<DestructionProposal>, companions: Vec<ZoneProposal>) -> Result<DestructionProgress, EventError> { f::prepare_destruction_progress(&H, state, catalog, proposals, companions) }
pub fn validate_destruction_continuation(state: &State, catalog: &Catalog, held: &DestructionContinuation) -> Result<(), EventError> { f::validate_destruction_continuation(&H, state, catalog, held) }
pub fn resume_destruction(state: &State, catalog: &Catalog, held: DestructionContinuation, selection: DestructionSelection) -> Result<DestructionProgress, EventError> { f::resume_destruction(&H, state, catalog, held, selection) }
pub fn commit_destructions(state: &mut State, catalog: &Catalog, draft: DestructionDraft) -> Result<DestructionOutcome, EventError> { f::commit_destructions(&H, state, catalog, draft) }
pub fn commit_destructions_with_demands(state: &mut State, catalog: &Catalog, draft: DestructionDraft, demands: BTreeMap<ObjectRef, DepartureDemand>) -> Result<DestructionOutcome, EventError> { f::commit_destructions_with_demands(&H, state, catalog, draft, demands) }

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use super::super::{EventKind, ZoneDeparture, ZoneDraft, ZoneOptions, ZoneProgress, ZoneProposal};
    use crate::game::artifacts::{AbilityKind, CardType, CounterKind, Keyword, Operation};
    use crate::game::artifacts::instruction::DeathExileScope;
    use crate::game::artifacts::recipient::RegenerationPolicy;
    use crate::game::combat;
    use crate::game::layers::{CharacteristicRead, current_characteristics};
    use crate::game::scheduler::{SchedulerEvent, StackDisclosureBasis, StackEntry, StackKind, apnap_order, stack};
    use crate::game::state::{ObjectRef, SeatId, State, Zone};
    use crate::game::wire::Target;
    use np_rules_events_departures::events::destruction_regeneration::{
        destruction_destination, filter_demands_for_zone, shield_counter_replaces_cause,
    };
    fn destruction_destination_for_object(state: &State, object: ObjectRef) -> Zone {
        np_rules_events_departures::events::destruction_regeneration::destruction_destination_for_object(
            &super::super::host_zones::RuntimeEventsZonesHost,
            state,
            object,
        )
    }

    #[test]
    fn finality_counter_redirects_destruction_to_exile() {
        assert_eq!(destruction_destination(false), Zone::Graveyard);
        assert_eq!(destruction_destination(true), Zone::Exile);
    }

    #[test]
    fn shield_counter_replaces_effect_destruction_only() {
        assert!(shield_counter_replaces_cause(DestructionCause::Effect {
            event: None
        }));
        assert!(shield_counter_replaces_cause(DestructionCause::Effect {
            event: Some(EventId(5))
        }));
        assert!(!shield_counter_replaces_cause(DestructionCause::LethalDamage));
        assert!(!shield_counter_replaces_cause(DestructionCause::Deathtouch));
    }

    #[test]
    fn destruction_replacement_serde_roundtrips_all_variants() {
        let variants = [
            DestructionReplacement::Regeneration {
                shield: EventId(42),
            },
            DestructionReplacement::UmbraArmor {
                aura: ObjectRef {
                    id: crate::game::state::ObjectId(7),
                    incarnation: 2,
                },
                stamp: 99,
            },
            DestructionReplacement::ShieldCounter,
        ];
        for variant in variants {
            let encoded = serde_json::to_vec(&variant).unwrap();
            let decoded: DestructionReplacement = serde_json::from_slice(&encoded).unwrap();
            assert_eq!(decoded, variant);
        }
    }

    #[test]
    fn filter_demands_for_zone_keeps_only_departing_objects() {
        let departing = ObjectRef {
            id: crate::game::state::ObjectId(1),
            incarnation: 1,
        };
        let protected = ObjectRef {
            id: crate::game::state::ObjectId(2),
            incarnation: 1,
        };
        let expected_demand = DepartureDemand {
            effective: true,
            counters: true,
            ..DepartureDemand::default()
        };
        let demands = BTreeMap::from([
            (departing, expected_demand.clone()),
            (protected, DepartureDemand::default()),
        ]);
        let proposals = [ZoneProposal {
            object: departing,
            origin: Zone::Battlefield,
            owner: SeatId(1),
            destination: Zone::Graveyard,
            controller: None,
            discard_actor: None,
        }];
        let filtered = filter_demands_for_zone(demands, &proposals);
        assert_eq!(filtered.len(), 1);
        assert_eq!(filtered.get(&departing), Some(&expected_demand));
        assert!(!filtered.contains_key(&protected));
        assert!(filter_demands_for_zone(BTreeMap::new(), &proposals).is_empty());
    }

    #[test]
    fn death_exile_mark_matches_exact_incarnation_and_turn() {
        let first = ObjectRef {
            id: crate::game::state::ObjectId(10),
            incarnation: 1,
        };
        let second_incarnation = ObjectRef {
            id: crate::game::state::ObjectId(10),
            incarnation: 2,
        };
        let mut marks = Vec::new();

        assert!(mark_death_exile(
            &mut marks,
            first,
            DeathExileScope::TargetIncarnation,
            3,
        ));
        assert!(!mark_death_exile(
            &mut marks,
            first,
            DeathExileScope::TargetIncarnation,
            3,
        ));
        assert!(has_death_exile_mark(&marks, first, 3));
        assert!(!has_death_exile_mark(&marks, first, 4));
        assert!(!has_death_exile_mark(&marks, second_incarnation, 3));

        expire_death_exile_marks(&mut marks, 2);
        assert_eq!(marks.len(), 1);
        expire_death_exile_marks(&mut marks, 3);
        assert!(marks.is_empty());
    }

    #[test]
    fn death_exile_mark_serde_roundtrips() {
        let mark = DeathExileMark {
            subject: ObjectRef {
                id: crate::game::state::ObjectId(21),
                incarnation: 4,
            },
            scope: DeathExileScope::DealtCreatureIncarnations,
            expires_in_turn: 7,
        };
        let encoded = serde_json::to_vec(&mark).unwrap();
        let decoded: DeathExileMark = serde_json::from_slice(&encoded).unwrap();
        assert_eq!(decoded, mark);
    }

    #[test]
    fn death_exile_mark_redirects_destruction_to_exile() {
        let mut state = State::empty(
            "death-exile-disposition-test".into(),
            1,
            SeatId(0),
            crate::game::state::GameConfig::default(),
            [("p0".into(), 40), ("p1".into(), 40)],
        )
        .expect("empty state");
        let subject = ObjectRef {
            id: crate::game::state::ObjectId(33),
            incarnation: 1,
        };
        let other_incarnation = ObjectRef {
            id: crate::game::state::ObjectId(33),
            incarnation: 2,
        };
        let turn = state.turn_sequence();

        assert_eq!(
            destruction_destination_for_object(&state, subject),
            Zone::Graveyard
        );

        assert!(mark_death_exile(
            &mut state.death_exile_marks,
            subject,
            DeathExileScope::TargetIncarnation,
            turn + 1,
        ));
        assert_eq!(
            destruction_destination_for_object(&state, subject),
            Zone::Graveyard
        );

        assert!(mark_death_exile(
            &mut state.death_exile_marks,
            subject,
            DeathExileScope::TargetIncarnation,
            turn,
        ));
        assert_eq!(
            destruction_destination_for_object(&state, subject),
            Zone::Exile
        );
        assert_eq!(
            destruction_destination_for_object(&state, other_incarnation),
            Zone::Graveyard
        );
    }

    #[test]
    fn destroyed_matching_proposals_excludes_protected_and_substituted_auras() {
        let destroyed_gy = ObjectRef {
            id: crate::game::state::ObjectId(1),
            incarnation: 1,
        };
        let destroyed_exile = ObjectRef {
            id: crate::game::state::ObjectId(2),
            incarnation: 1,
        };
        let umbra_aura = ObjectRef {
            id: crate::game::state::ObjectId(3),
            incarnation: 1,
        };
        let protected_regen = ObjectRef {
            id: crate::game::state::ObjectId(4),
            incarnation: 1,
        };
        let protected_shield = ObjectRef {
            id: crate::game::state::ObjectId(5),
            incarnation: 1,
        };
        let protected_umbra = ObjectRef {
            id: crate::game::state::ObjectId(6),
            incarnation: 1,
        };
        let proposals = [
            DestructionProposal {
                subject: destroyed_gy,
                cause: DestructionCause::Effect { event: None },
                regeneration: RegenerationPolicy::Allowed,
            },
            DestructionProposal {
                subject: destroyed_exile,
                cause: DestructionCause::Effect { event: None },
                regeneration: RegenerationPolicy::Allowed,
            },
            DestructionProposal {
                subject: protected_regen,
                cause: DestructionCause::Effect { event: None },
                regeneration: RegenerationPolicy::Allowed,
            },
            DestructionProposal {
                subject: protected_shield,
                cause: DestructionCause::Effect { event: None },
                regeneration: RegenerationPolicy::Allowed,
            },
            DestructionProposal {
                subject: protected_umbra,
                cause: DestructionCause::Effect { event: None },
                regeneration: RegenerationPolicy::Allowed,
            },
        ];
        let arrival = |previous: ObjectRef, destination: Zone, id: u64| ZoneArrival {
            previous,
            object: ObjectRef {
                id: previous.id,
                incarnation: previous.incarnation + 1,
            },
            destination,
            event: EventId(id),
            departure: crate::game::events::zone::ZoneDeparture {
                object: previous,
                origin: Zone::Battlefield,
                definition: "card:test".into(),
                owner: SeatId(0),
                controller: SeatId(0),
                physical: None,
                commander: None,
                discard_actor: None,
            },
        };
        let outcome = DestructionOutcome {
            arrivals: vec![
                arrival(destroyed_gy, Zone::Graveyard, 1),
                arrival(destroyed_gy, Zone::Graveyard, 2),
                arrival(destroyed_exile, Zone::Exile, 3),
                arrival(umbra_aura, Zone::Graveyard, 4),
                arrival(protected_regen, Zone::Graveyard, 5),
                arrival(protected_shield, Zone::Graveyard, 6),
                arrival(protected_umbra, Zone::Graveyard, 7),
            ],
            regenerated: vec![protected_regen],
            umbra_protected: vec![protected_umbra],
            shield_protected: vec![protected_shield],
        };
        let counted = outcome.destroyed_matching_proposals(&proposals);
        let ids: Vec<ObjectRef> = counted.iter().map(|entry| entry.previous).collect();
        assert_eq!(ids, vec![destroyed_gy, destroyed_exile]);
    }
}
