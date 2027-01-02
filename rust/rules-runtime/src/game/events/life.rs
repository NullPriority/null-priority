//! Thin shim forwarding to np_rules_events_domains::life.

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

pub use np_rules_events_domains::life::{LifeGainPlan, LifeBatch};
pub use np_rules_events_domains::life::can_pay_life;
pub use np_rules_events_domains::life::pay_life;

pub fn apply_life_gain(state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<DamageSource>) -> Result<(), EventError> {
    np_rules_events_domains::life::apply_life_gain(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, seat, amount, source)
}
pub fn apply_simultaneous_life_gains(state: &mut State, catalog: &Catalog, seats: &[SeatId], amount: u32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<(), EventError> {
    np_rules_events_domains::life::apply_simultaneous_life_gains(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, seats, amount, source, cause)
}
pub fn publish_gain(state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<(), EventError> {
    np_rules_events_domains::life::publish_gain(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, seat, amount, source, cause)
}
pub fn publish_loss(state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: DamageSource, cause: EventId) -> Result<(), EventError> {
    np_rules_events_domains::life::publish_loss(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, seat, amount, source, cause)
}
pub fn can_pay_life_with_catalog(state: &State, catalog: &Catalog, seat: SeatId, amount: u32) -> Result<bool, EventError> {
    np_rules_events_domains::life::can_pay_life_with_catalog(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, seat, amount)
}
pub fn lose_life(state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<Option<EventId>, EventError> {
    np_rules_events_domains::life::lose_life(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, seat, amount, source, cause)
}
pub fn lose_life_batch(state: &mut State, catalog: &Catalog, losses: &[(SeatId, u32)], source: Option<DamageSource>, cause: Option<EventId>) -> Result<Vec<EventId>, EventError> {
    np_rules_events_domains::life::lose_life_batch(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, losses, source, cause)
}
pub fn pay_life_with_event(state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<Option<EventId>, EventError> {
    np_rules_events_domains::life::pay_life_with_event(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, seat, amount, source, cause)
}
pub fn apply_life_batch(state: &mut State, catalog: &Catalog, batch: LifeBatch) -> Result<(), EventError> {
    np_rules_events_domains::life::apply_life_batch(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, batch)
}
pub fn exchange_life_totals(state: &mut State, catalog: &Catalog, first: SeatId, second: SeatId, source: Option<DamageSource>, cause: Option<EventId>) -> Result<bool, EventError> {
    np_rules_events_domains::life::exchange_life_totals(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, first, second, source, cause)
}
pub fn exchange_life_with_value(state: &mut State, catalog: &Catalog, seat: SeatId, characteristic_value: i32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<Option<i32>, EventError> {
    np_rules_events_domains::life::exchange_life_with_value(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, seat, characteristic_value, source, cause)
}
pub fn apply_entry_life_payment(state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, cause: Option<EventId>) -> Result<EventId, EventError> {
    np_rules_events_domains::life::apply_entry_life_payment(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, seat, amount, cause)
}
pub fn pay_activation_life(state: &mut State, catalog: &Catalog, payer: SeatId, source: crate::game::state::ObjectRef, ability: &str, amount: u32) -> Result<EventId, EventError> {
    np_rules_events_domains::life::pay_activation_life(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, payer, source, ability, amount)
}

#[cfg(test)]
mod exchange_life_tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::AbilityKind;
    use crate::game::events::life_replacement::{LifeReplacementPlayerScope, LifeReplacementRule};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    fn exchange_fixture(
        lives: [i32; 2],
        rules: &[(SeatId, LifeReplacementRule)],
    ) -> (Catalog, State) {
        let mut defs = Vec::new();
        let mut cards = Vec::new();
        let dummy = crate::game::artifacts::CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: "00000000-0000-0000-0000-000000000001".into(),
            name: "Dummy".into(),
            card_types: vec![crate::game::artifacts::CardType::Artifact],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 0,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![crate::game::artifacts::fixture_ability(
                "00000000-0000-0000-0000-000000000001:spell",
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        };
        defs.push(dummy);
        for (idx, &(controller, rule)) in rules.iter().enumerate() {
            let id = format!("00000000-0000-0000-0000-0000000001{:02x}", idx + 1);
            defs.push(crate::game::artifacts::CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                id: id.clone().into(),
                name: format!("Rule{idx}"),
                card_types: vec![crate::game::artifacts::CardType::Enchantment],
                legendary: false,
                basic: false,
                snow: false,
                world: false,
                token: false,
                subtypes: Vec::new(),
                power: None,
                toughness: None,
                keywords: Vec::new(),
                colors: Vec::new(),
                color_identity: Vec::new(),
                mana_cost: Some(crate::game::artifacts::ManaCost {
                    generic: 1,
                    colored: [0; 6],
                }),
                aura_enchant: None,
                abilities: vec![
                    crate::game::artifacts::fixture_ability(
                        format!("{id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    ),
                    crate::game::artifacts::fixture_ability(
                        format!("{id}:static"),
                        AbilityKind::LifeReplacement { rule },
                        Vec::new(),
                        Vec::new(),
                    ),
                ],
                source: crate::game::artifacts::fixture_card_provenance(),
                saga_final_chapter: None,
            });
            cards.push(FixtureCard {
                definition: id.into(),
                owner: controller,
                controller,
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            });
        }
        let catalog = crate::game::artifacts::fixture_catalog_v6(defs).unwrap();
        let players = lives
            .into_iter()
            .enumerate()
            .map(|(idx, life)| FixturePlayer {
                label: format!("P{idx}"),
                life,
            })
            .collect();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "exchange-life-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players,
                cards,
            },
        )
        .unwrap();
        (catalog, state)
    }

    #[test]
    fn exchange_life_totals_emits_exact_gain_and_loss_deltas() {
        let (catalog, mut state) = exchange_fixture([10, 25], &[]);
        let cursor = super::super::tail(&state);
        assert!(exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 25);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 10);
        let events: Vec<(SeatId, i32)> = super::super::events_after(&state, cursor)
            .iter()
            .filter_map(|ev| match ev.kind {
                EventKind::LifeGained { seat, amount, .. } => Some((seat, amount as i32)),
                EventKind::LifeChanged { seat, delta } => Some((seat, delta)),
                _ => None,
            })
            .collect();
        assert_eq!(events, vec![(SeatId(0), 15), (SeatId(1), -15)]);
    }

    #[test]
    fn exchange_life_totals_equal_life_emits_no_events() {
        let (catalog, mut state) = exchange_fixture([20, 20], &[]);
        let cursor = super::super::tail(&state);
        assert!(exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap());
        assert!(super::super::events_after(&state, cursor).is_empty());
    }

    #[test]
    fn exchange_life_totals_respects_cant_gain_life_atomically() {
        // Sulfuric Vortex blocks exchange when the gaining player (SeatId(0), 10 -> 25) can't gain.
        let (catalog, mut state) = exchange_fixture(
            [10, 25],
            &[(
                SeatId(1),
                LifeReplacementRule::GainMultiply {
                    scope: LifeReplacementPlayerScope::Any,
                    multiplier: 0,
                },
            )],
        );
        let cursor = super::super::tail(&state);
        assert!(!exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 10);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 25);
        assert!(super::super::events_after(&state, cursor).is_empty());

        // SeatId(1) would gain (10 -> 25), so still blocked.
        let (catalog, mut state) = exchange_fixture(
            [25, 10],
            &[(
                SeatId(1),
                LifeReplacementRule::GainMultiply {
                    scope: LifeReplacementPlayerScope::Controller,
                    multiplier: 0,
                },
            )],
        );
        assert!(!exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 25);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 10);

        // Now only SeatId(0) (losing 25 -> 10) can't gain life: exchange completes!
        let (catalog, mut state) = exchange_fixture(
            [25, 10],
            &[(
                SeatId(0),
                LifeReplacementRule::GainMultiply {
                    scope: LifeReplacementPlayerScope::Controller,
                    multiplier: 0,
                },
            )],
        );
        assert!(exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 10);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 25);
    }

    #[test]
    fn exchange_life_totals_applies_gain_and_loss_replacements() {
        // Rhox Faithmender doubles SeatId(0)'s +10 gain -> +20 (10 -> 30).
        // Bloodletter doubles SeatId(1)'s -10 loss -> -20 (20 -> 0).
        let (catalog, mut state) = exchange_fixture(
            [10, 20],
            &[
                (
                    SeatId(0),
                    LifeReplacementRule::GainMultiply {
                        scope: LifeReplacementPlayerScope::Controller,
                        multiplier: 2,
                    },
                ),
                (
                    SeatId(0),
                    LifeReplacementRule::LossMultiply {
                        scope: LifeReplacementPlayerScope::Opponent,
                        multiplier: 2,
                        during_controller_turn_only: false,
                    },
                ),
            ],
        );
        assert!(exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 30);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 0);

        // Tainted Remedy converts SeatId(0)'s +10 gain into -10 loss (10 -> 0).
        let (catalog, mut state) = exchange_fixture(
            [10, 20],
            &[(
                SeatId(1),
                LifeReplacementRule::GainToLoss {
                    scope: LifeReplacementPlayerScope::Opponent,
                },
            )],
        );
        assert!(exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 0);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 10);
    }

    #[test]
    fn exchange_life_fizzles_on_departed_or_duplicate_seat() {
        let (catalog, mut state) = exchange_fixture([10, 25], &[]);
        assert!(!exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(0), None, None).unwrap());
        state.player_mut(SeatId(1)).unwrap().in_game = false;
        assert!(!exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 10);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 25);
        assert!(exchange_life_with_value(&mut state, &catalog, SeatId(1), 13, None, None).unwrap().is_none());
    }

    #[test]
    fn exchange_life_with_value_returns_pre_exchange_life_and_honors_replacements() {
        // Tree of Perdition (0/13) vs opponent at 20 -> opponent loses 7, returns Some(20).
        let (catalog, mut state) = exchange_fixture([20, 20], &[]);
        let old = exchange_life_with_value(&mut state, &catalog, SeatId(1), 13, None, None).unwrap();
        assert_eq!(old, Some(20));
        assert_eq!(state.player(SeatId(1)).unwrap().life, 13);

        // Tree of Redemption (0/13) with controller at 5 and cant-gain rule -> None, unchanged.
        let (catalog, mut state) = exchange_fixture(
            [5, 20],
            &[(
                SeatId(0),
                LifeReplacementRule::GainMultiply {
                    scope: LifeReplacementPlayerScope::Controller,
                    multiplier: 0,
                },
            )],
        );
        let old = exchange_life_with_value(&mut state, &catalog, SeatId(0), 13, None, None).unwrap();
        assert_eq!(old, None);
        assert_eq!(state.player(SeatId(0)).unwrap().life, 5);

        // Evra (4/4) with controller at 10 and Rhox Faithmender -> gains replaced, returns pre-exchange life.
        let (catalog, mut state) = exchange_fixture(
            [10, 20],
            &[(
                SeatId(0),
                LifeReplacementRule::GainMultiply {
                    scope: LifeReplacementPlayerScope::Controller,
                    multiplier: 2,
                },
            )],
        );
        let old = exchange_life_with_value(&mut state, &catalog, SeatId(0), 14, None, None).unwrap();
        assert_eq!(old, Some(10));
        assert_eq!(state.player(SeatId(0)).unwrap().life, 18);
    }

    #[test]
    fn gain_prohibited_blocks_opponent_gain_tainted_remedy_and_lifelink() {
        // SeatId(0) controls Tibalt ("Your opponents can't gain life").
        // SeatId(0) also controls Tainted Remedy ("If an opponent would gain life, lose instead").
        let (catalog, mut state) = exchange_fixture(
            [20, 20],
            &[
                (
                    SeatId(0),
                    LifeReplacementRule::GainProhibited {
                        scope: LifeReplacementPlayerScope::Opponent,
                    },
                ),
                (
                    SeatId(0),
                    LifeReplacementRule::GainToLoss {
                        scope: LifeReplacementPlayerScope::Opponent,
                    },
                ),
            ],
        );
        let cursor = super::super::tail(&state);
        // Opponent's life gain is prohibited completely (Tainted Remedy does NOT turn it to loss).
        apply_life_gain(&mut state, &catalog, SeatId(1), 5, None).unwrap();
        assert_eq!(state.player(SeatId(1)).unwrap().life, 20);
        // Controller's life gain still works.
        apply_life_gain(&mut state, &catalog, SeatId(0), 5, None).unwrap();
        assert_eq!(state.player(SeatId(0)).unwrap().life, 25);
        // Batch life gain for opponent is suppressed.
        apply_life_batch(
            &mut state,
            &catalog,
            LifeBatch {
                losses: Vec::new(),
                gain: LifeGainPlan::Fixed {
                    seat: SeatId(1),
                    amount: 4,
                },
                source: None,
                cause: None,
            },
        )
        .unwrap();
        assert_eq!(state.player(SeatId(1)).unwrap().life, 20);
        // Exchange raising opponent (20 -> 25) is blocked atomically.
        assert!(
            !exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap()
        );
        assert_eq!(state.player(SeatId(0)).unwrap().life, 25);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 20);

        // Damage with lifelink controlled by opponent does not heal opponent, still damages SeatId(0).
        let proposal = super::super::damage::DamageProposal {
            source: DamageSource {
                object: None,
                controller: SeatId(1),
                keywords: super::super::DamageKeywords {
                    lifelink: true,
                    ..Default::default()
                },
                colors: super::super::SourceColors::default(),
                protection_creature: None,
            },
            target: super::super::damage::DamageTarget::Player(SeatId(0)),
            amount: 4,
            combat: false,
        };
        let super::super::damage::DamageProgress::Complete(draft) =
            super::super::damage::prepare_damage_with_catalog(&state, &catalog, vec![proposal])
                .unwrap()
        else {
            panic!("unmodified lifelink damage resolves without choices");
        };
        super::super::damage::commit_damage_with_catalog(&mut state, &catalog, draft).unwrap();
        assert_eq!(state.player(SeatId(0)).unwrap().life, 21);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 20);
        assert!(
            !super::super::events_after(&state, cursor)
                .iter()
                .any(|ev| matches!(
                    ev.kind,
                    EventKind::LifeGained {
                        seat: SeatId(1),
                        ..
                    }
                ))
        );
    }

    #[test]
    fn platinum_emperion_locks_gain_loss_payment_exchange_and_damage() {
        let (catalog, mut state) = exchange_fixture(
            [20, 15],
            &[(
                SeatId(0),
                LifeReplacementRule::LifeTotalCantChange {
                    scope: LifeReplacementPlayerScope::Controller,
                },
            )],
        );
        // Gain and loss do nothing for SeatId(0).
        apply_life_gain(&mut state, &catalog, SeatId(0), 6, None).unwrap();
        assert!(lose_life(&mut state, &catalog, SeatId(0), 6, None, None).unwrap().is_none());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 20);

        // Batch loss skips SeatId(0), hits SeatId(1), and ActualLossSum counts only SeatId(1).
        let emitted = lose_life_batch(
            &mut state,
            &catalog,
            &[(SeatId(0), 5), (SeatId(1), 3)],
            None,
            None,
        )
        .unwrap();
        assert_eq!(emitted.len(), 1);
        assert_eq!(state.player(SeatId(0)).unwrap().life, 20);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 12);

        apply_life_batch(
            &mut state,
            &catalog,
            LifeBatch {
                losses: vec![(SeatId(0), 5), (SeatId(1), 2)],
                gain: LifeGainPlan::ActualLossSum { seat: SeatId(1) },
                source: None,
                cause: None,
            },
        )
        .unwrap();
        // SeatId(0) lost 0, SeatId(1) lost 2 and gained 2 (actual loss sum).
        assert_eq!(state.player(SeatId(0)).unwrap().life, 20);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 12);

        // CR 119.4b / CR 119.9: paying 0 life allowed; positive life payment forbidden.
        assert!(can_pay_life_with_catalog(&state, &catalog, SeatId(0), 0).unwrap());
        assert!(!can_pay_life_with_catalog(&state, &catalog, SeatId(0), 1).unwrap());
        assert!(can_pay_life_with_catalog(&state, &catalog, SeatId(1), 5).unwrap());
        assert!(pay_life_with_event(&mut state, &catalog, SeatId(0), 2, None, None).is_err());

        // Exchange fails even when SeatId(0) would LOSE life (20 -> 12).
        assert!(
            !exchange_life_totals(&mut state, &catalog, SeatId(0), SeatId(1), None, None).unwrap()
        );
        assert!(
            exchange_life_with_value(&mut state, &catalog, SeatId(0), 13, None, None)
                .unwrap()
                .is_none()
        );
        assert_eq!(state.player(SeatId(0)).unwrap().life, 20);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 12);

        // Damage to SeatId(0) from SeatId(1)'s lifelink source: SeatId(0) loses 0 life,
        // SeatId(1) still gains 4 life from lifelink!
        let cursor = super::super::tail(&state);
        let proposal = super::super::damage::DamageProposal {
            source: DamageSource {
                object: None,
                controller: SeatId(1),
                keywords: super::super::DamageKeywords {
                    lifelink: true,
                    ..Default::default()
                },
                colors: super::super::SourceColors::default(),
                protection_creature: None,
            },
            target: super::super::damage::DamageTarget::Player(SeatId(0)),
            amount: 4,
            combat: false,
        };
        let super::super::damage::DamageProgress::Complete(draft) =
            super::super::damage::prepare_damage_with_catalog(&state, &catalog, vec![proposal])
                .unwrap()
        else {
            panic!("unmodified lifelink damage resolves without choices");
        };
        super::super::damage::commit_damage_with_catalog(&mut state, &catalog, draft).unwrap();
        assert_eq!(state.player(SeatId(0)).unwrap().life, 20);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 16);
        let events = super::super::events_after(&state, cursor);
        assert!(!events.iter().any(|ev| matches!(
            ev.kind,
            EventKind::LifeLost {
                seat: SeatId(0),
                ..
            }
        )));
        assert!(events.iter().any(|ev| matches!(
            ev.kind,
            EventKind::LifeGained {
                seat: SeatId(1),
                amount: 4,
                ..
            }
        )));
    }
}
