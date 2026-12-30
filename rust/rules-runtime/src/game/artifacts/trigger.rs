use super::ObjectPredicate;
use serde::{Deserialize, Serialize};

/// Typed timing and subject qualification from one closed CardProgram trigger.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum TriggerEvent {
    Subscription(crate::game::events::Subscription),
    SelfEnteredBattlefield,
    EnteredBattlefield {
        predicate: ObjectPredicate,
    },
    SpellCast {
        predicate: ObjectPredicate,
    },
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

impl TriggerEvent {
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
