//! Thin shim forwarding to np_rules_events_zones::events::entry_precommit::external_tap_state.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;
#[allow(unused_imports)]
use super::{
    CommittedTapCause, DamageContinuation, DamageModifier, DamageProposal,
    DamageSource, DamageTarget, DepartureCause, DepartureDemand, DepartureReceipt, DrawFacts,
    DrawMode, Event, EventError, EventId, EventKind, LibraryActionKind, ModifierId,
    NewDamageModifier, PaidDepartureKind, Subscription, Timing, Trigger, TriggerContext,
    TriggerId, TriggerReceiptId, TriggerSpec, ZoneArrival, ZoneContinuation, ZoneDraft,
    ZoneOptions, ZoneProgress, ZoneProposal,
};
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


pub(super) fn apply(
    state: &State,
    catalog: &Catalog,
    entering: ObjectRef,
    plan: &mut np_rules_state_data::events::entry_precommit::EntryPlan,
) -> Result<(), EventError>  {
    np_rules_events_zones::events::entry_precommit::external_tap_state::apply(&super::super::host_zones::RuntimeEventsZonesHost, state, catalog, entering, plan)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardType, EntryRule, ManaColor, ManaCost, fixture_ability,
        fixture_card_provenance, fixture_catalog_v6,
    };
    use crate::game::events::{self, ZoneProposal};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Zone};

    #[test]
    fn external_tap_state_uses_the_live_source_and_excludes_its_own_arrival() {
        let provider = "7cfa8b12-d37b-43df-8ca2-d6f678aae258";
        let entrant = "697477dd-b249-4f0a-b393-5cceb6b6e2e5";
        let definition = |id: &str, source| {
            let mut abilities = vec![fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )];
            if source {
                for source_tapped in [false, true] {
                    abilities.push(fixture_ability(
                        format!("{id}:entry:{source_tapped}"),
                        AbilityKind::Entry {
                            rule: EntryRule::OtherPermanentsEnterWithSourceTapState {
                                source_tapped,
                            },
                        },
                        vec![],
                        vec![],
                    ));
                }
            }
            CardDefinition {
                id: id.into(),
                name: if source {
                    "Tap-state observer".into()
                } else {
                    "Entering creature".into()
                },
                card_types: vec![CardType::Creature],
                legendary: false,
                basic: false,
                snow: false,
                world: false,
                token: false,
                subtypes: vec![],
                power: Some(2),
                toughness: Some(2),
                keywords: vec![],
                colors: vec![ManaColor::Green],
                color_identity: vec![ManaColor::Green],
                mana_cost: Some(ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 0, 1, 0],
                }),
                aura_enchant: None,
                abilities,
                source: fixture_card_provenance(),
                saga_final_chapter: None,
                layout: Default::default(),
                secondary_face: None,
            }
        };
        let catalog =
            fixture_catalog_v6(vec![definition(provider, true), definition(entrant, false)])
                .unwrap();
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let card = |id: &str, owner, zone, tapped| FixtureCard {
            definition: id.into(),
            owner,
            controller: owner,
            zone,
            tapped,
            commander: false,
        };
        for initial_tap in [false, true] {
            let mut state = State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "external-tap-state".into(),
                    seed: 57,
                    first_player: controller,
                    config: GameConfig::default(),
                    players: ["A", "B"]
                        .into_iter()
                        .map(|label| FixturePlayer {
                            label: label.into(),
                            life: 40,
                        })
                        .collect(),
                    cards: vec![
                        card(provider, controller, Zone::Battlefield, initial_tap),
                        card(entrant, opponent, Zone::Hand, false),
                    ],
                },
            )
            .unwrap();
            let hand = state
                .card(state.objects_in(opponent, Zone::Hand)[0])
                .unwrap()
                .reference();
            let proposal =
                ZoneProposal::for_object(&state, hand, Zone::Battlefield, Some(opponent)).unwrap();
            let arrival = events::move_zone(&mut state, &catalog, proposal).unwrap();
            assert_eq!(state.object(arrival.object).unwrap().tapped, initial_tap);
        }
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "external-tap-self".into(),
                seed: 57,
                first_player: controller,
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![card(provider, controller, Zone::Hand, false)],
            },
        )
        .unwrap();
        let source = state
            .card(state.objects_in(controller, Zone::Hand)[0])
            .unwrap()
            .reference();
        let proposal =
            ZoneProposal::for_object(&state, source, Zone::Battlefield, Some(controller)).unwrap();
        let options = events::ZoneOptions {
            enters_tapped: vec![source],
            ..Default::default()
        };
        let events::ZoneProgress::Complete(draft) =
            events::prepare_zone_with_options(&state, &catalog, vec![proposal], options).unwrap()
        else {
            panic!("expected the source to enter under its original tapped clause")
        };
        let arrivals = events::commit_zone_change_with_demands(
            &mut state,
            &catalog,
            draft,
            Default::default(),
        )
        .unwrap();
        assert!(state.object(arrivals[0].object).unwrap().tapped);
    }
}
