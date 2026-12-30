use super::{CardType, ControllerRelation, ManaColor, ObjectPredicate};
use crate::game::state::{SeatId, Zone};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DamageRule {
    AddAmount {
        source: ObjectPredicate,
        recipient: DamageRecipientPredicate,
        amount: u32,
    },
    ProhibitPrevention(PreventionProhibition),
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DamageRecipientPredicate {
    OpponentOrOpponentPermanent,
}

impl DamageRule {
    pub const fn requires_v6(&self) -> bool {
        matches!(self, Self::ProhibitPrevention(_))
    }

    /// The current static carrier reads only color and relative controller
    /// from a sealed damage source. Reject predicates that need broader facts.
    pub fn closed_addition(&self) -> Option<(ManaColor, u32)> {
        let Self::AddAmount {
            source,
            recipient: DamageRecipientPredicate::OpponentOrOpponentPermanent,
            amount,
        } = self
        else {
            return None;
        };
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

    pub fn prevention_prohibition(&self) -> Option<&PreventionProhibition> {
        match self {
            Self::ProhibitPrevention(rule) => Some(rule),
            Self::AddAmount { .. } => None,
        }
    }
}

/// Static rule prohibiting damage prevention for matching sources (CR 615.12).
/// Wired into `DamageRule::ProhibitPrevention`; Wave R11 (`events/modifiers.rs`)
/// and Wave R10 (`artifacts/validation.rs`) consume it.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionProhibition {
    pub source: ObjectPredicate,
    pub combat_only: bool,
}

impl PreventionProhibition {
    /// True when `source` is strictly the closed battlefield predicate for
    /// creatures controlled by the rule's controller.
    pub fn closed_controller_creatures(&self) -> bool {
        let represented = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        self.source == represented
    }

    pub fn is_valid(&self) -> bool {
        self.source.validate().is_ok() && self.closed_controller_creatures()
    }

    pub fn prohibits(
        &self,
        rule_controller: SeatId,
        source_controller: SeatId,
        source_is_creature: bool,
        combat: bool,
    ) -> bool {
        (!self.combat_only || combat)
            && self.closed_controller_creatures()
            && source_controller == rule_controller
            && source_is_creature
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn controller_creatures() -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }
    }

    #[test]
    fn prevention_prohibition_scopes_combat_controller_and_creature() {
        let combat_rule = PreventionProhibition {
            source: controller_creatures(),
            combat_only: true,
        };
        assert!(combat_rule.is_valid());
        assert!(combat_rule.prohibits(SeatId(0), SeatId(0), true, true));
        assert!(!combat_rule.prohibits(SeatId(0), SeatId(0), true, false));
        assert!(!combat_rule.prohibits(SeatId(0), SeatId(1), true, true));
        assert!(!combat_rule.prohibits(SeatId(0), SeatId(0), false, true));

        let any_rule = PreventionProhibition {
            source: controller_creatures(),
            combat_only: false,
        };
        assert!(any_rule.prohibits(SeatId(0), SeatId(0), true, false));

        let unrepresented = PreventionProhibition {
            source: ObjectPredicate {
                colors_all: vec![ManaColor::Green],
                ..controller_creatures()
            },
            combat_only: true,
        };
        assert!(!unrepresented.is_valid());
        assert!(!unrepresented.prohibits(SeatId(0), SeatId(0), true, true));
    }

    #[test]
    fn damage_rule_prohibit_prevention_variant_round_trips() {
        let prohibition = PreventionProhibition {
            source: controller_creatures(),
            combat_only: true,
        };
        let rule = DamageRule::ProhibitPrevention(prohibition.clone());
        assert!(rule.requires_v6());
        assert_eq!(rule.closed_addition(), None);
        assert_eq!(rule.prevention_prohibition(), Some(&prohibition));
        let json = serde_json::to_value(&rule).unwrap();
        assert_eq!(json["kind"], "prohibit_prevention");
        assert_eq!(serde_json::from_value::<DamageRule>(json).unwrap(), rule);
    }
}
