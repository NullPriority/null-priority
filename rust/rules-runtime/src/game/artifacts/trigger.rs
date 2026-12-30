use super::{CounterKind, ObjectPredicate};
use serde::{Deserialize, Serialize};

/// Typed timing and subject qualification from one closed CardProgram trigger.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum TriggerEvent {
    Subscription(crate::game::events::Subscription),
    Subscriptions(Vec<crate::game::events::Subscription>),
    SelfEnteredBattlefield,
    EnteredBattlefield {
        predicate: ObjectPredicate,
    },
    SpellCast {
        predicate: ObjectPredicate,
    },
    SelfSpellCast,
    SelfAttacked,
    Attacked {
        predicate: ObjectPredicate,
    },
    DamageDealt {
        recipient: PlayerRelation,
        combat: Option<bool>,
    },
    /// Closed v6 filtered `damage.dealt` trigger descriptor (D1–D4).
    DamageDealtFiltered {
        filter: super::DamageDealtFilter,
    },
    DamageDealtToSelf {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        combat: Option<bool>,
    },
    LifeChanged {
        recipient: PlayerRelation,
        direction: LifeDirection,
    },
    LifeGained {
        #[serde(default)]
        recipient: PlayerRelation,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        minimum: Option<u32>,
    },
    LifeLost {
        #[serde(default)]
        recipient: PlayerRelation,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        minimum: Option<u32>,
    },
    CardDiscarded {
        #[serde(default)]
        player: PlayerRelation,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
    },
    CounterPlaced {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        kind: Option<CounterKind>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
    },
    AttachmentChanged {
        #[serde(default)]
        change: AttachmentChangeKind,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
    },
    /// CR 207.2c: Whenever this creature and at least two other creatures attack.
    Battalion,
    /// CR 702.108: Whenever you cast a noncreature spell.
    Prowess,
    /// CR 207.2c: Whenever an enchantment enters the battlefield under your control.
    Constellation,
    /// CR 702.35: When this card is discarded.
    SelfCardDiscarded,
    /// CR 714.2: When the given chapter number is reached on this Saga.
    SagaChapter {
        chapter: u8,
    },
    /// CR 603.7: Companion ability invoked strictly via `EventKind::DelayedTriggerFired`,
    /// never by ordinary event subscriptions.
    DelayedBoundary,
    /// CR 702.63a: When a counter is removed from a permanent (e.g. last time counter for Vanishing).
    CounterRemoved {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        kind: Option<CounterKind>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
        #[serde(default)]
        last_only: bool,
    },
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttachmentChangeKind {
    #[default]
    Any,
    Attached,
    Unattached,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PlayerRelation {
    #[default]
    Any,
    Controller,
    Opponent,
}

impl PlayerRelation {
    pub fn matches(
        self,
        controller: crate::game::state::SeatId,
        seat: crate::game::state::SeatId,
    ) -> bool {
        match self {
            Self::Any => true,
            Self::Controller => controller == seat,
            Self::Opponent => controller != seat,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LifeDirection {
    Gain,
    Loss,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SoulbondRole {
    OwnEntry,
    OtherEntry,
}

impl TriggerEvent {
    pub fn soulbond_role(&self) -> Option<SoulbondRole> {
        let Self::Subscription(subscription) = self else {
            return None;
        };
        subscription
            .intervening
            .as_ref()?
            .soulbond_other_entry()
            .map(|other| {
                if other {
                    SoulbondRole::OtherEntry
                } else {
                    SoulbondRole::OwnEntry
                }
            })
    }

    pub fn subscriptions(&self) -> &[crate::game::events::Subscription] {
        match self {
            Self::Subscription(subscription) => std::slice::from_ref(subscription),
            Self::Subscriptions(subscriptions) => subscriptions,
            _ => &[],
        }
    }

    pub fn requires_v5(&self) -> bool {
        matches!(self, Self::Subscriptions(_))
            || self
                .subscriptions()
                .iter()
                .any(crate::game::events::Subscription::requires_v5)
    }

    pub fn requires_v6(&self) -> bool {
        match self {
            Self::Subscription(subscription) => subscription.requires_v6(),
            Self::Subscriptions(subscriptions) => subscriptions
                .iter()
                .any(crate::game::events::Subscription::requires_v6),
            Self::EnteredBattlefield { predicate }
            | Self::SpellCast { predicate }
            | Self::Attacked { predicate } => predicate.requires_v6(),
            // These variants are v6-only regardless of whether their optional predicate requires v6.
            Self::SelfSpellCast
            | Self::CardDiscarded { .. }
            | Self::LifeGained { .. }
            | Self::LifeLost { .. }
            | Self::CounterPlaced { .. }
            | Self::AttachmentChanged { .. }
            | Self::Battalion
            | Self::Prowess
            | Self::Constellation
            | Self::DamageDealtToSelf { .. }
            | Self::DamageDealtFiltered { .. }
            | Self::SelfCardDiscarded
            | Self::SagaChapter { .. }
            | Self::DelayedBoundary
            | Self::CounterRemoved { .. } => true,
            Self::SelfEnteredBattlefield
            | Self::SelfAttacked
            | Self::DamageDealt { .. }
            | Self::LifeChanged { .. } => false,
        }
    }

    pub fn requires_equipment(&self) -> bool {
        use crate::game::events::{AttackSubject, Timing};
        self.subscriptions().iter().any(|subscription| {
            matches!(
                subscription.timing,
                Timing::Attack {
                    subject: AttackSubject::EquippedCreature
                } | Timing::EquippedCombatDamageToPlayer | Timing::EquippedBlockedByCreature
            )
        })
    }

    pub fn requires_v4(&self) -> bool {
        match self {
            Self::Subscription(subscription) => subscription.requires_v4(),
            Self::EnteredBattlefield { predicate }
            | Self::SpellCast { predicate }
            | Self::Attacked { predicate } => predicate.requires_v4(),
            Self::CardDiscarded { predicate, .. }
            | Self::CounterPlaced { predicate, .. }
            | Self::CounterRemoved { predicate, .. }
            | Self::AttachmentChanged { predicate, .. } => {
                predicate.as_ref().is_some_and(ObjectPredicate::requires_v4)
            }
            _ => false,
        }
    }

    pub fn is_closed(&self) -> bool {
        use crate::game::state::Zone;
        let is_battlefield_predicate =
            |predicate: &ObjectPredicate| predicate.zones == [Zone::Battlefield] && predicate.validate().is_ok();
        match self {
            Self::Subscription(subscription) => subscription.validate().is_ok(),
            Self::Subscriptions(subscriptions) => {
                use crate::game::events::{Cardinality, Timing, ZoneTiming};
                let mut seen = std::collections::BTreeSet::new();
                subscriptions.len() >= 2
                    && subscriptions.iter().all(|subscription| {
                        let stage = match subscription.timing {
                            Timing::Zone {
                                transition: ZoneTiming::Enter,
                                ..
                            } => 0,
                            Timing::Zone {
                                transition:
                                    ZoneTiming::Leave
                                    | ZoneTiming::Dies
                                    | ZoneTiming::PutIntoGraveyard,
                                ..
                            } => 1,
                            Timing::Attack { .. } => 2,
                            Timing::Block { .. } => 3,
                            _ => return false,
                        };
                        subscription.cardinality == Cardinality::EachMember
                            && subscription.limit.is_none()
                            && subscription.validate().is_ok()
                            && !subscription.requires_v6()
                            && seen.insert(stage)
                    })
            }
            Self::SpellCast { predicate } => {
                predicate.zones == [Zone::Stack] && predicate.validate().is_ok()
            }
            Self::EnteredBattlefield { predicate } | Self::Attacked { predicate } => {
                is_battlefield_predicate(predicate)
            }
            Self::CardDiscarded { predicate, .. } => predicate.as_ref().is_none_or(|predicate| {
                predicate
                    .zones
                    .iter()
                    .all(|zone| matches!(zone, Zone::Hand | Zone::Graveyard))
                    && predicate.validate().is_ok()
            }),
            Self::CounterPlaced { predicate, .. }
            | Self::CounterRemoved { predicate, .. }
            | Self::AttachmentChanged { predicate, .. } => {
                predicate.as_ref().is_none_or(is_battlefield_predicate)
            }
            Self::LifeGained { minimum, .. } | Self::LifeLost { minimum, .. } => {
                minimum.is_none_or(|amount| amount > 0)
            }
            Self::SagaChapter { chapter } => *chapter > 0,
            Self::DamageDealtFiltered { filter } => filter.validate().is_ok(),
            _ => true,
        }
    }
}

/// Validate optional Saga `final_chapter` metadata (CR 714.2c / CR 704.5s).
///
/// Kept as a standalone helper so `validation.rs`, `registration.rs`, and
/// `sba/pass.rs` share identical rules once `CardDefinition` carries
/// `final_chapter: Option<u32>`.
pub fn validate_saga_final_chapter(
    is_saga: bool,
    final_chapter: Option<u32>,
    schema_version: u16,
) -> Result<(), &'static str> {
    if is_saga {
        if schema_version < 6 {
            return Err("Saga metadata requires schema-v6");
        }
        if final_chapter.is_some_and(|chapter| chapter == 0) {
            return Err("Saga final_chapter must be at least 1");
        }
        Ok(())
    } else if final_chapter.is_some() {
        Err("non-Saga card cannot declare final_chapter")
    } else {
        Ok(())
    }
}

/// Evaluate CR 704.5s: sacrifice a Saga once its lore counters reach or exceed
/// its final chapter number and no chapter ability from it is waiting/on the stack.
pub fn saga_should_sacrifice(
    lore_counters: u32,
    final_chapter: Option<u32>,
    has_pending_chapter_trigger: bool,
) -> bool {
    !has_pending_chapter_trigger
        && final_chapter.is_some_and(|chapter| chapter >= 1 && lore_counters >= chapter)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::Zone;

    #[test]
    fn widened_trigger_events_require_v6_and_serde_default() {
        let events = [
            TriggerEvent::SelfSpellCast,
            TriggerEvent::CardDiscarded {
                player: PlayerRelation::Opponent,
                predicate: None,
            },
            TriggerEvent::LifeGained {
                recipient: PlayerRelation::Controller,
                minimum: Some(3),
            },
            TriggerEvent::LifeLost {
                recipient: PlayerRelation::Opponent,
                minimum: None,
            },
            TriggerEvent::CounterPlaced {
                kind: Some(CounterKind::PlusOnePlusOne),
                predicate: None,
            },
            TriggerEvent::AttachmentChanged {
                change: AttachmentChangeKind::Attached,
                predicate: None,
            },
            TriggerEvent::Battalion,
            TriggerEvent::Prowess,
            TriggerEvent::Constellation,
            TriggerEvent::DamageDealtToSelf { combat: Some(true) },
            TriggerEvent::SelfCardDiscarded,
            TriggerEvent::SagaChapter { chapter: 1 },
            TriggerEvent::DelayedBoundary,
            TriggerEvent::CounterRemoved {
                kind: Some(CounterKind::Time),
                predicate: None,
                last_only: true,
            },
        ];
        for event in &events {
            assert!(event.requires_v6(), "{event:?} must require v6");
            assert!(event.is_closed(), "{event:?} must be closed");
            let json = serde_json::to_string(event).unwrap();
            let roundtrip: TriggerEvent = serde_json::from_str(&json).unwrap();
            assert_eq!(&roundtrip, event);
        }

        // Omitted optional/defaulted fields deserialize cleanly.
        assert_eq!(
            serde_json::from_str::<TriggerEvent>(r#"{"card_discarded":{}}"#).unwrap(),
            TriggerEvent::CardDiscarded {
                player: PlayerRelation::Any,
                predicate: None,
            }
        );
        assert_eq!(
            serde_json::from_str::<TriggerEvent>(r#"{"life_gained":{}}"#).unwrap(),
            TriggerEvent::LifeGained {
                recipient: PlayerRelation::Any,
                minimum: None,
            }
        );
        assert_eq!(
            serde_json::from_str::<TriggerEvent>(r#"{"attachment_changed":{}}"#).unwrap(),
            TriggerEvent::AttachmentChanged {
                change: AttachmentChangeKind::Any,
                predicate: None,
            }
        );
        assert_eq!(
            serde_json::from_str::<TriggerEvent>(r#"{"damage_dealt_to_self":{}}"#).unwrap(),
            TriggerEvent::DamageDealtToSelf { combat: None }
        );
        assert_eq!(
            serde_json::from_str::<TriggerEvent>(r#"{"counter_removed":{}}"#).unwrap(),
            TriggerEvent::CounterRemoved {
                kind: None,
                predicate: None,
                last_only: false,
            }
        );
    }

    #[test]
    fn widened_trigger_events_validate_predicates_and_minimums() {
        assert!(
            !TriggerEvent::LifeGained {
                recipient: PlayerRelation::Controller,
                minimum: Some(0),
            }
            .is_closed()
        );
        assert!(
            !TriggerEvent::LifeLost {
                recipient: PlayerRelation::Opponent,
                minimum: Some(0),
            }
            .is_closed()
        );
        assert!(!TriggerEvent::SagaChapter { chapter: 0 }.is_closed());
        assert!(TriggerEvent::SagaChapter { chapter: 1 }.is_closed());

        let battlefield = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        };
        let stack = ObjectPredicate {
            zones: vec![Zone::Stack],
            ..ObjectPredicate::default()
        };
        let hand = ObjectPredicate {
            zones: vec![Zone::Hand],
            ..ObjectPredicate::default()
        };

        assert!(
            TriggerEvent::CounterPlaced {
                kind: None,
                predicate: Some(battlefield.clone()),
            }
            .is_closed()
        );
        assert!(
            !TriggerEvent::CounterPlaced {
                kind: None,
                predicate: Some(stack.clone()),
            }
            .is_closed()
        );
        assert!(
            TriggerEvent::CounterRemoved {
                kind: Some(CounterKind::Time),
                predicate: Some(battlefield.clone()),
                last_only: true,
            }
            .is_closed()
        );
        assert!(
            !TriggerEvent::CounterRemoved {
                kind: Some(CounterKind::Time),
                predicate: Some(stack.clone()),
                last_only: true,
            }
            .is_closed()
        );
        assert!(
            TriggerEvent::AttachmentChanged {
                change: AttachmentChangeKind::Unattached,
                predicate: Some(battlefield),
            }
            .is_closed()
        );
        assert!(
            !TriggerEvent::AttachmentChanged {
                change: AttachmentChangeKind::Unattached,
                predicate: Some(stack),
            }
            .is_closed()
        );
        assert!(
            TriggerEvent::CardDiscarded {
                player: PlayerRelation::Any,
                predicate: Some(hand),
            }
            .is_closed()
        );
    }

    #[test]
    fn damage_dealt_filtered_requires_v6_validates_and_roundtrips() {
        use super::super::{DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation};

        let valid = TriggerEvent::DamageDealtFiltered {
            filter: DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::ControlledBySourceController,
                source_predicate: None,
                recipient: DamageRecipientFilter::Player,
            },
        };
        assert!(valid.requires_v6());
        assert!(valid.is_closed());
        let json = serde_json::to_string(&valid).unwrap();
        let roundtrip: TriggerEvent = serde_json::from_str(&json).unwrap();
        assert_eq!(roundtrip, valid);

        let invalid = TriggerEvent::DamageDealtFiltered {
            filter: DamageDealtFilter {
                recipient: DamageRecipientFilter::Permanent {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        ..ObjectPredicate::default()
                    },
                },
                ..DamageDealtFilter::default()
            },
        };
        assert!(invalid.requires_v6());
        assert!(!invalid.is_closed());
    }

    #[test]
    fn saga_final_chapter_validates_and_evaluates_sba() {
        assert!(validate_saga_final_chapter(true, Some(3), 6).is_ok());
        assert!(validate_saga_final_chapter(true, None, 6).is_ok());
        assert!(validate_saga_final_chapter(true, Some(0), 6).is_err());
        assert!(validate_saga_final_chapter(true, Some(3), 5).is_err());
        assert!(validate_saga_final_chapter(false, None, 6).is_ok());
        assert!(validate_saga_final_chapter(false, Some(3), 6).is_err());

        assert!(saga_should_sacrifice(3, Some(3), false));
        assert!(saga_should_sacrifice(4, Some(3), false));
        assert!(!saga_should_sacrifice(2, Some(3), false));
        assert!(!saga_should_sacrifice(3, Some(3), true));
        assert!(!saga_should_sacrifice(3, None, false));
        assert!(!saga_should_sacrifice(0, Some(0), false));
    }

    #[test]
    fn predicate_trigger_events_delegate_requires_v6() {
        let base_stack = ObjectPredicate {
            zones: vec![Zone::Stack],
            ..ObjectPredicate::default()
        };
        let base_battlefield = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        };
        let base_hand = ObjectPredicate {
            zones: vec![Zone::Hand],
            ..ObjectPredicate::default()
        };

        assert!(!TriggerEvent::SpellCast {
            predicate: base_stack.clone(),
        }
        .requires_v6());
        assert!(!TriggerEvent::EnteredBattlefield {
            predicate: base_battlefield.clone(),
        }
        .requires_v6());
        assert!(!TriggerEvent::Attacked {
            predicate: base_battlefield.clone(),
        }
        .requires_v6());

        let v6_predicates = [
            ObjectPredicate {
                colorless: Some(true),
                ..base_battlefield.clone()
            },
            ObjectPredicate {
                minimum_color_count: Some(2),
                ..base_battlefield.clone()
            },
            ObjectPredicate {
                subtypes_all: vec!["human".into()],
                ..base_battlefield.clone()
            },
            ObjectPredicate {
                supertypes_all: vec!["legendary".into()],
                ..base_battlefield.clone()
            },
            ObjectPredicate {
                any_of: vec![base_battlefield.clone()],
                ..base_battlefield.clone()
            },
        ];

        for predicate in v6_predicates {
            assert!(predicate.requires_v6(), "{predicate:?} must require v6");
            assert!(
                TriggerEvent::SpellCast {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack],
                        ..predicate.clone()
                    },
                }
                .requires_v6()
            );
            assert!(
                TriggerEvent::EnteredBattlefield {
                    predicate: predicate.clone(),
                }
                .requires_v6()
            );
            assert!(
                TriggerEvent::Attacked {
                    predicate: predicate.clone(),
                }
                .requires_v6()
            );
            assert!(
                TriggerEvent::CardDiscarded {
                    player: PlayerRelation::Any,
                    predicate: Some(ObjectPredicate {
                        zones: vec![Zone::Hand],
                        ..predicate.clone()
                    }),
                }
                .requires_v6()
            );
            assert!(
                TriggerEvent::CounterPlaced {
                    kind: None,
                    predicate: Some(predicate.clone()),
                }
                .requires_v6()
            );
            assert!(
                TriggerEvent::CounterRemoved {
                    kind: None,
                    predicate: Some(predicate.clone()),
                    last_only: false,
                }
                .requires_v6()
            );
            assert!(
                TriggerEvent::AttachmentChanged {
                    change: AttachmentChangeKind::Any,
                    predicate: Some(predicate),
                }
                .requires_v6()
            );
        }

        // Optional-predicate v6-only variants still require v6 with baseline predicates.
        assert!(
            TriggerEvent::CardDiscarded {
                player: PlayerRelation::Any,
                predicate: Some(base_hand),
            }
            .requires_v6()
        );
        assert!(
            TriggerEvent::CounterPlaced {
                kind: None,
                predicate: Some(base_battlefield.clone()),
            }
            .requires_v6()
        );
        assert!(
            TriggerEvent::CounterRemoved {
                kind: None,
                predicate: Some(base_battlefield.clone()),
                last_only: false,
            }
            .requires_v6()
        );
        assert!(
            TriggerEvent::AttachmentChanged {
                change: AttachmentChangeKind::Any,
                predicate: Some(base_battlefield),
            }
            .requires_v6()
        );
    }
}
