use super::ObjectPredicate;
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
    LifeChanged {
        recipient: PlayerRelation,
        direction: LifeDirection,
    },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PlayerRelation {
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
        let Self::Subscription(subscription) = self else { return None };
        subscription.intervening.as_ref()?.soulbond_other_entry()
            .map(|other| if other { SoulbondRole::OtherEntry } else { SoulbondRole::OwnEntry })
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
        matches!(self, Self::SelfSpellCast)
            || self.subscriptions().iter().any(crate::game::events::Subscription::requires_v6)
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
            _ => false,
        }
    }

    pub fn is_closed(&self) -> bool {
        use crate::game::state::Zone;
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
                                transition: ZoneTiming::Leave | ZoneTiming::Dies,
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
                predicate.zones == [Zone::Battlefield] && predicate.validate().is_ok()
            }
            _ => true,
        }
    }
}
