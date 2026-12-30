use super::{ControllerRelation, ManaColor, ObjectPredicate};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DamageRule {
    AddAmount {
        source: ObjectPredicate,
        recipient: DamageRecipientPredicate,
        amount: u32,
    },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DamageRecipientPredicate {
    OpponentOrOpponentPermanent,
}

impl DamageRule {
    /// The current static carrier reads only color and relative controller
    /// from a sealed damage source. Reject predicates that need broader facts.
    pub fn closed_addition(&self) -> Option<(ManaColor, u32)> {
        let Self::AddAmount {
            source,
            recipient: DamageRecipientPredicate::OpponentOrOpponentPermanent,
            amount,
        } = self;
        let [color] = source.colors_all.as_slice() else {
            return None;
        };
        let represented = ObjectPredicate {
            controller: ControllerRelation::ContextController,
            colors_all: vec![*color],
            ..ObjectPredicate::default()
        };
        (*amount > 0 && *color != ManaColor::Colorless && source == &represented)
            .then_some((*color, *amount))
    }
}
