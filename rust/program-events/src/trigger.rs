use super::{CounterKind, ObjectPredicate};
use serde::{Deserialize, Serialize};

/// Typed timing and subject qualification from one closed CardProgram trigger.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum TriggerEvent {
    Subscription(crate::event_spec::Subscription),
    Subscriptions(Vec<crate::event_spec::Subscription>),
    FirstDrawRevealed {
        basic_land: bool,
    },
    /// An intrinsic command-zone ability of the supplemental dungeon.
    DungeonRoom {
        room: crate::dungeon::DungeonRoomRef,
    },
    /// Catalog-owned source-less rules for the initiative designation.
    Initiative {
        take: bool,
    },
    /// A card in exile observes the death of the creature it haunts.
    HauntedPermanentDied,
    SelfEnteredBattlefield,
    EnteredBattlefield {
        predicate: ObjectPredicate,
    },
    SpellCast {
        predicate: ObjectPredicate,
    },
    SelfSpellCast,
    /// This exact spell was cast after another spell by the same caster this turn.
    SelfSpellCastAfterPriorCast,
    SelfKickedSpellCast,
    ControllerCastTargetingPermanent,
    SelfAttacked,
    Attacked {
        predicate: ObjectPredicate,
    },
    DamageDealt {
        recipient: PlayerRelation,
        combat: Option<bool>,
    },
    /// Closed v6 filtered `damage.dealt` trigger descriptor (D1–D4, plus Wave 7 bounds/limits/intervening).
    DamageDealtFiltered {
        filter: super::DamageDealtFilter,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        batch: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        limit: Option<crate::event_spec::UsageLimit>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        intervening: Option<crate::event_spec::InterveningCondition>,
    },
    /// Closed v6 filtered `creature.dies` observer trigger descriptor (K1/K3/K4/K5 + Wave 9).
    DiesObserverFiltered {
        #[serde(default = "default_battlefield_roster")]
        source: crate::event_spec::SourceRoster,
        filter: crate::event_spec::death_observers::DiesObserverFilter,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        intervening: Option<crate::event_spec::InterveningCondition>,
    },
    /// Closed v6 filtered `spell.cast` observer trigger descriptor (Heroic and
    /// `caster_spell_number` shapes).
    SpellCastObserved {
        #[serde(default)]
        caster: PlayerRelation,
        #[serde(default)]
        targets_source: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        spell_number: Option<u32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        spell_number_min: Option<u32>,
        #[serde(default)]
        off_turn: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        caster_not_active_player: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        caster_is_active_player: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        own_turn: bool,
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
    /// A public incarnation discarded by an opponent-controlled effect, never a price.
    SelfDiscardedByOpponentEffect,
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
    /// CR 702.140: Whenever this creature mutates.
    SelfMutated,
    EncodedCombatDamage,
    /// CR 716.2a: When this Class becomes level `level` (2 or 3).
    SelfClassLevelChanged {
        level: u8,
    },
    SelfRoomUnlocked {
        /// A printed door, or both doors when fully unlocked.
        door: Option<np_game_types::object::RoomDoor>,
    },
}

fn default_battlefield_roster() -> crate::event_spec::SourceRoster {
    crate::event_spec::SourceRoster::Battlefield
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
        controller: np_game_types::identity::SeatId,
        seat: np_game_types::identity::SeatId,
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

    pub fn subscriptions(&self) -> &[crate::event_spec::Subscription] {
        match self {
            Self::Subscription(subscription) => std::slice::from_ref(subscription),
            Self::Subscriptions(subscriptions) => subscriptions,
            _ => &[],
        }
    }

    /// A sealed other-creature death eligible for its non-targeted owner-hand return.
    pub fn is_observed_death_owner_hand(&self) -> bool {
        use super::{CardType, ControllerRelation};
        use crate::event_spec::{
            Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
        };
        use np_game_types::object::Zone;
        let Self::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
            timing:
                Timing::Zone {
                    transition: ZoneTiming::PutIntoGraveyard,
                    subject: SubjectRelation::Other,
                    predicate,
                    token,
                    mana_value_at_most: None,
                    equipped: None,
                },
        }) = self
        else {
            return false;
        };
        let controlled = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..Default::default()
        };
        (*token == Some(false) && *predicate == controlled)
            || (token.is_none()
                && *predicate
                    == ObjectPredicate {
                        minimum_color_count: Some(2),
                        ..controlled
                    })
    }

    pub fn is_small_owned_death(&self) -> bool {
        use super::CardType;
        use super::object_predicate::{PowerBound, SeatRelation};
        use crate::event_spec::{
            Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
        };
        use np_game_types::object::Zone;

        let Self::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing:
                Timing::Zone {
                    transition: ZoneTiming::PutIntoGraveyard,
                    subject: SubjectRelation::Any,
                    predicate,
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        }) = self
        else {
            return false;
        };
        let qualified_death = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            power: Some(PowerBound::AtMost(1)),
            owner: Some(SeatRelation::ContextController),
            ..Default::default()
        };
        // The normal subscription lowerer canonicalizes this singleton union.
        *predicate
            == (ObjectPredicate {
                types_all: vec![CardType::Creature],
                ..qualified_death.clone()
            })
            || *predicate
                == (ObjectPredicate {
                    types_any: vec![CardType::Creature],
                    ..qualified_death
                })
    }

    pub fn requires_v5(&self) -> bool {
        matches!(self, Self::Subscriptions(_))
            || self
                .subscriptions()
                .iter()
                .any(crate::event_spec::Subscription::requires_v5)
    }

    pub fn requires_v6(&self) -> bool {
        match self {
            Self::Subscription(subscription) => subscription.requires_v6(),
            Self::Subscriptions(subscriptions) => subscriptions
                .iter()
                .any(crate::event_spec::Subscription::requires_v6),
            Self::EnteredBattlefield { predicate }
            | Self::SpellCast { predicate }
            | Self::Attacked { predicate } => predicate.requires_v6(),
            // These variants are v6-only regardless of whether their optional predicate requires v6.
            Self::SelfSpellCast
            | Self::SelfSpellCastAfterPriorCast
            | Self::SelfKickedSpellCast
            | Self::ControllerCastTargetingPermanent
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
            | Self::DiesObserverFiltered { .. }
            | Self::SpellCastObserved { .. }
            | Self::SelfDiscardedByOpponentEffect
            | Self::SelfCardDiscarded
            | Self::SagaChapter { .. }
            | Self::DungeonRoom { .. }
            | Self::FirstDrawRevealed { .. }
            | Self::Initiative { .. }
            | Self::HauntedPermanentDied
            | Self::DelayedBoundary
            | Self::CounterRemoved { .. }
            | Self::SelfMutated
            | Self::EncodedCombatDamage
            | Self::SelfClassLevelChanged { .. }
            | Self::SelfRoomUnlocked { .. } => true,
            Self::SelfEnteredBattlefield
            | Self::SelfAttacked
            | Self::DamageDealt { .. }
            | Self::LifeChanged { .. } => false,
        }
    }

    pub fn requires_equipment(&self) -> bool {
        use crate::event_spec::{AttackSubject, Timing};
        self.subscriptions().iter().any(|subscription| {
            matches!(
                subscription.timing,
                Timing::Attack {
                    subject: AttackSubject::EquippedCreature
                } | Timing::EquippedCombatDamageToPlayer
                    | Timing::EquippedBlockedByCreature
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
        use np_game_types::object::Zone;
        let is_battlefield_predicate = |predicate: &ObjectPredicate| {
            predicate.zones == [Zone::Battlefield] && predicate.validate().is_ok()
        };
        match self {
            Self::DungeonRoom { room } => room.validate().is_ok(),
            Self::Initiative { .. } | Self::FirstDrawRevealed { .. } => true,
            Self::Subscription(subscription) => subscription.validate().is_ok(),
            Self::Subscriptions(subscriptions) => {
                use crate::event_spec::{Cardinality, SubjectRelation, Timing, ZoneTiming};
                let mut seen = std::collections::BTreeSet::new();
                subscriptions.len() >= 2 && subscriptions.iter().all(|subscription| {
                    let stage = match &subscription.timing {
                        Timing::Zone {
                            transition: ZoneTiming::Enter,
                            subject,
                            ..
                        }
                        | Timing::ZoneFiltered {
                            transition: ZoneTiming::Enter,
                            subject,
                            ..
                        } => {
                            let rel = match subject {
                                SubjectRelation::Source => 0u8,
                                SubjectRelation::Other => 1u8,
                                _ => 2u8,
                            };
                            (0u8, rel)
                        }
                        Timing::Zone {
                            transition:
                                ZoneTiming::Leave | ZoneTiming::Dies | ZoneTiming::PutIntoGraveyard,
                            ..
                        }
                        | Timing::ZoneFiltered {
                            transition:
                                ZoneTiming::Leave | ZoneTiming::Dies | ZoneTiming::PutIntoGraveyard,
                            ..
                        } => (1, 0),
                        Timing::Zone {
                            transition: ZoneTiming::EnterGraveyard,
                            ..
                        }
                        | Timing::ZoneFiltered {
                            transition: ZoneTiming::EnterGraveyard,
                            ..
                        } => (1, 1),
                        Timing::Attack { .. } => (2, 0),
                        Timing::Block { .. } => (3, 0),
                        Timing::BecomesBlocked { .. } => (3, 1),
                        Timing::BecomesBlockedBy { .. } => (3, 2),
                        Timing::FaceDownEntry { .. } | Timing::ChosenTypeEntry { .. } => (0, 2),
                        Timing::TurnedFaceUp { .. } => (4, 0),
                        Timing::SelfCombatDamage { .. } => (5, 0),
                        Timing::ControlledCombatDamageToPlayer { .. } => (5, 1),
                        Timing::Sacrificed { .. } => (6, 0),
                        Timing::RoomFullyUnlocked { .. } => (7, 0),
                        Timing::BecameTarget { .. } => (8, 0),
                        Timing::CommittedCrime { .. } => (8, 1),
                        // Increment needs a single unambiguous cast receipt at resolution.
                        Timing::SpellCast {
                            increment_paid_mana_exceeds_source_size: true,
                            ..
                        } => return false,
                        Timing::SpellCast { .. }
                        | Timing::CastOutsideOwnHand
                        | Timing::CastFromExile => (9, 0),
                        Timing::LandEnteredOutsideOwnHand => (0, 3),
                        Timing::Life { .. } => (10, 0),
                        Timing::Step { step, .. } => (11, step.phase_index()),
                        Timing::Draw { .. } => (12, 0),
                        Timing::LeaveGraveyard { .. } => (13, 0),
                        Timing::CardCycled { .. } => (14, 0),
                        Timing::LandPlayed { .. } => (15, 0),
                        Timing::Transformed { .. } | Timing::SourceTransformedInto { .. } => {
                            (16, 0)
                        }
                        Timing::TokensCreated { .. } => (18, 0),
                        Timing::Expend { .. } => (19, 0),
                        Timing::OpponentDrawExceptFirstDrawStep => (12, 0),
                        _ => return false,
                    };
                    let cardinality_ok = if matches!(
                        subscription.timing,
                        Timing::ControlledCombatDamageToPlayer { .. }
                    ) {
                        subscription.cardinality == Cardinality::OneOrMore
                    } else {
                        subscription.cardinality == Cardinality::EachMember
                    };
                    cardinality_ok && subscription.validate().is_ok() && seen.insert(stage)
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
            Self::SelfMutated | Self::EncodedCombatDamage => true,
            Self::SelfClassLevelChanged { level } => matches!(level, 2 | 3),
            Self::SelfRoomUnlocked { .. } => true,
            Self::DamageDealtFiltered {
                filter,
                limit,
                intervening,
                ..
            } => {
                filter.validate().is_ok()
                    && (*limit).is_none_or(|l| {
                        l == crate::event_spec::UsageLimit::OncePerTurnLiveIncarnation
                    })
                    && intervening.as_ref().is_none_or(|c| c.validate().is_ok())
            }
            Self::DiesObserverFiltered {
                source,
                filter,
                intervening,
            } => {
                use crate::event_spec::death_observers::DiesSubjectFilter;
                use crate::event_spec::{InterveningCondition, SourceRoster};
                let intervening_ok = intervening.as_ref().is_none_or(|cond| {
                    cond.validate().is_ok()
                        && match cond {
                            InterveningCondition::SourceInZone { zone }
                            | InterveningCondition::SourceHasTypes { zone, .. } => {
                                *zone == source.zone()
                            }
                            _ => false,
                        }
                });
                matches!(source, SourceRoster::Battlefield | SourceRoster::Graveyard)
                    && (!matches!(
                        filter.subject,
                        DiesSubjectFilter::AttachedToSource | DiesSubjectFilter::SelfIncarnation
                    ) || *source == SourceRoster::Battlefield)
                    && filter.validate().is_ok()
                    && intervening_ok
            }
            Self::SpellCastObserved {
                caster,
                targets_source,
                spell_number,
                spell_number_min,
                off_turn,
                caster_not_active_player,
                caster_is_active_player,
                own_turn,
            } => {
                spell_number.is_none_or(|n| n >= 1)
                    && spell_number_min.is_none_or(|n| n >= 1)
                    && !(*off_turn && *own_turn)
                    && !(*caster_not_active_player && *caster_is_active_player)
                    && (*targets_source
                        || spell_number.is_some()
                        || spell_number_min.is_some()
                        || *off_turn
                        || *caster_not_active_player
                        || *caster_is_active_player
                        || *own_turn
                        || *caster != PlayerRelation::Any)
            }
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
    use np_game_types::object::Zone;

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
                ..DamageDealtFilter::default()
            },
            batch: false,
            limit: None,
            intervening: None,
        };
        assert!(valid.requires_v6());
        assert!(valid.is_closed());
        let json = serde_json::to_string(&valid).unwrap();
        let roundtrip: TriggerEvent = serde_json::from_str(&json).unwrap();
        assert_eq!(roundtrip, valid);

        let valid_batch = TriggerEvent::DamageDealtFiltered {
            filter: DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::ControlledBySourceController,
                source_predicate: None,
                recipient: DamageRecipientFilter::Player,
                ..DamageDealtFilter::default()
            },
            batch: true,
            limit: None,
            intervening: None,
        };
        assert!(valid_batch.requires_v6());
        assert!(valid_batch.is_closed());
        let batch_json = serde_json::to_string(&valid_batch).unwrap();
        let batch_roundtrip: TriggerEvent = serde_json::from_str(&batch_json).unwrap();
        assert_eq!(batch_roundtrip, valid_batch);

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
            batch: false,
            limit: None,
            intervening: None,
        };
        assert!(invalid.requires_v6());
        assert!(!invalid.is_closed());
    }

    #[test]
    fn dies_observer_filtered_requires_v6_validates_and_roundtrips() {
        use crate::event_spec::SourceRoster;
        use crate::event_spec::death_observers::{
            DiesObserverFilter, DiesOwnerRelation, DiesSubjectFilter,
        };

        let valid = TriggerEvent::DiesObserverFiltered {
            source: SourceRoster::Battlefield,
            filter: DiesObserverFilter {
                subject: DiesSubjectFilter::AttachedToSource,
                ..DiesObserverFilter::default()
            },
            intervening: None,
        };
        assert!(valid.requires_v6());
        assert!(valid.is_closed());
        let json = serde_json::to_string(&valid).unwrap();
        let roundtrip: TriggerEvent = serde_json::from_str(&json).unwrap();
        assert_eq!(roundtrip, valid);

        // Omitted `source` defaults to `Battlefield`.
        let defaulted: TriggerEvent = serde_json::from_str(
            r#"{"dies_observer_filtered":{"filter":{"owner":"source_owner"}}}"#,
        )
        .unwrap();
        assert_eq!(
            defaulted,
            TriggerEvent::DiesObserverFiltered {
                source: SourceRoster::Battlefield,
                filter: DiesObserverFilter {
                    owner: DiesOwnerRelation::SourceOwner,
                    ..DiesObserverFilter::default()
                },
                intervening: None,
            }
        );

        // Graveyard roster allowed for owner-based filter, rejected for AttachedToSource/SelfIncarnation.
        let gy_owner = TriggerEvent::DiesObserverFiltered {
            source: SourceRoster::Graveyard,
            filter: DiesObserverFilter {
                owner: DiesOwnerRelation::SourceOwner,
                ..DiesObserverFilter::default()
            },
            intervening: None,
        };
        assert!(gy_owner.is_closed());

        for subject in [
            DiesSubjectFilter::AttachedToSource,
            DiesSubjectFilter::SelfIncarnation,
        ] {
            let gy_invalid = TriggerEvent::DiesObserverFiltered {
                source: SourceRoster::Graveyard,
                filter: DiesObserverFilter {
                    subject,
                    ..DiesObserverFilter::default()
                },
                intervening: None,
            };
            assert!(gy_invalid.requires_v6());
            assert!(!gy_invalid.is_closed());
        }

        // Command roster is not yet scanned by dies_observers() and must stay rejected.
        let command_owner = TriggerEvent::DiesObserverFiltered {
            source: SourceRoster::Command,
            filter: DiesObserverFilter {
                owner: DiesOwnerRelation::SourceOwner,
                ..DiesObserverFilter::default()
            },
            intervening: None,
        };
        assert!(command_owner.requires_v6());
        assert!(!command_owner.is_closed());

        // Empty/unfiltered default filter fails validation.
        let empty = TriggerEvent::DiesObserverFiltered {
            source: SourceRoster::Battlefield,
            filter: DiesObserverFilter::default(),
            intervening: None,
        };
        assert!(empty.requires_v6());
        assert!(!empty.is_closed());
    }

    #[test]
    fn attack_subscription_equipment_and_attached_gates() {
        use crate::event_spec::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};

        let equipped = TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::EquippedCreature,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        });
        assert!(equipped.is_closed());
        assert!(equipped.requires_equipment());
        assert!(!equipped.requires_v6());

        let attached = TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::AttachedCreature,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        });
        assert!(attached.is_closed());
        assert!(!attached.requires_equipment());
        assert!(attached.requires_v6());
    }

    #[test]
    fn spell_cast_observed_requires_v6_validates_and_roundtrips() {
        // Heroic shape: controller casts a spell targeting $source.ref.
        let heroic = TriggerEvent::SpellCastObserved {
            caster: PlayerRelation::Controller,
            targets_source: true,
            spell_number: None,
            spell_number_min: None,
            off_turn: false,
            caster_not_active_player: false,
            caster_is_active_player: false,
            own_turn: false,
        };
        assert!(heroic.requires_v6());
        assert!(heroic.is_closed());
        let json = serde_json::to_string(&heroic).unwrap();
        assert_eq!(serde_json::from_str::<TriggerEvent>(&json).unwrap(), heroic);

        // caster_spell_number shapes (e.g. Alela: opponent's 1st spell on an off-turn).
        let alela = TriggerEvent::SpellCastObserved {
            caster: PlayerRelation::Opponent,
            targets_source: false,
            spell_number: Some(1),
            spell_number_min: None,
            off_turn: true,
            caster_not_active_player: false,
            caster_is_active_player: false,
            own_turn: false,
        };
        assert!(alela.requires_v6());
        assert!(alela.is_closed());
        let json = serde_json::to_string(&alela).unwrap();
        assert_eq!(serde_json::from_str::<TriggerEvent>(&json).unwrap(), alela);

        // Omitted optional/defaulted fields deserialize cleanly.
        let defaulted: TriggerEvent =
            serde_json::from_str(r#"{"spell_cast_observed":{"spell_number":2}}"#).unwrap();
        assert_eq!(
            defaulted,
            TriggerEvent::SpellCastObserved {
                caster: PlayerRelation::Any,
                targets_source: false,
                spell_number: Some(2),
                spell_number_min: None,
                off_turn: false,
                caster_not_active_player: false,
                caster_is_active_player: false,
                own_turn: false,
            }
        );
        assert!(defaulted.requires_v6());
        assert!(defaulted.is_closed());

        // New fields roundtrip and skip defaults when false / None.
        let glademuse = TriggerEvent::SpellCastObserved {
            caster: PlayerRelation::Any,
            targets_source: false,
            spell_number: None,
            spell_number_min: Some(2),
            off_turn: false,
            caster_not_active_player: true,
            caster_is_active_player: false,
            own_turn: true,
        };
        assert!(glademuse.requires_v6());
        assert!(glademuse.is_closed());
        let json = serde_json::to_string(&glademuse).unwrap();
        assert_eq!(
            serde_json::from_str::<TriggerEvent>(&json).unwrap(),
            glademuse
        );

        // Zero spell_number or spell_number_min is invalid.
        let zero = TriggerEvent::SpellCastObserved {
            caster: PlayerRelation::Any,
            targets_source: false,
            spell_number: Some(0),
            spell_number_min: None,
            off_turn: false,
            caster_not_active_player: false,
            caster_is_active_player: false,
            own_turn: false,
        };
        assert!(zero.requires_v6());
        assert!(!zero.is_closed());

        let zero_min = TriggerEvent::SpellCastObserved {
            caster: PlayerRelation::Any,
            targets_source: false,
            spell_number: None,
            spell_number_min: Some(0),
            off_turn: false,
            caster_not_active_player: false,
            caster_is_active_player: false,
            own_turn: false,
        };
        assert!(zero_min.requires_v6());
        assert!(!zero_min.is_closed());

        // Contradictory off_turn && own_turn fails validation.
        let contradictory = TriggerEvent::SpellCastObserved {
            caster: PlayerRelation::Any,
            targets_source: false,
            spell_number: None,
            spell_number_min: None,
            off_turn: true,
            caster_not_active_player: false,
            caster_is_active_player: false,
            own_turn: true,
        };
        assert!(contradictory.requires_v6());
        assert!(!contradictory.is_closed());

        // Empty/unfiltered default descriptor fails validation.
        let empty = TriggerEvent::SpellCastObserved {
            caster: PlayerRelation::Any,
            targets_source: false,
            spell_number: None,
            spell_number_min: None,
            off_turn: false,
            caster_not_active_player: false,
            caster_is_active_player: false,
            own_turn: false,
        };
        assert!(empty.requires_v6());
        assert!(!empty.is_closed());
    }

    #[test]
    fn subscriptions_is_closed_matches_runtime_dispatch() {
        use crate::event_spec::{
            Cardinality, SourceRoster, StepPlayer, SubjectRelation, Subscription, Timing,
            UsageLimit, ZoneTiming,
        };
        use np_game_types::turn::Step;

        let enter_self = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
            intervening: None,
        };
        let life = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Life {
                recipient: PlayerRelation::Controller,
                direction: LifeDirection::Gain,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(TriggerEvent::Subscriptions(vec![enter_self.clone(), life]).is_closed());

        let step = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Step {
                step: Step::Upkeep,
                player: StepPlayer::Controller(PlayerRelation::Controller),
                only_first_postcombat_main: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(TriggerEvent::Subscriptions(vec![enter_self.clone(), step]).is_closed());

        let draw = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Draw {
                player: PlayerRelation::Controller,
                ordinal: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(TriggerEvent::Subscriptions(vec![enter_self, draw]).is_closed());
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

        assert!(
            !TriggerEvent::SpellCast {
                predicate: base_stack.clone(),
            }
            .requires_v6()
        );
        assert!(
            !TriggerEvent::EnteredBattlefield {
                predicate: base_battlefield.clone(),
            }
            .requires_v6()
        );
        assert!(
            !TriggerEvent::Attacked {
                predicate: base_battlefield.clone(),
            }
            .requires_v6()
        );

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
