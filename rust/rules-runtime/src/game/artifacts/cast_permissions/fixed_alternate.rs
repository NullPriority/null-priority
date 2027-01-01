//! Fixed life and hand-object prices replacing the printed mana cost.

use super::{AlternativeCastCondition, CastMethod, CastPermission};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardType, CostSpec, ManaColor, ObjectPredicate,
    cost::ObjectCost,
    selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation},
};
use crate::game::state::Zone;
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum FixedAlternatePayment {
    Life { amount: u32 },
    LifeAndHandExile { amount: u32, color: ManaColor },
    DiscardIslandAndAnother,
}

impl FixedAlternatePayment {
    pub(super) fn validate(
        &self,
        condition: &AlternativeCastCondition,
    ) -> Result<(), &'static str> {
        condition.validate()?;
        match (self, condition) {
            (Self::Life { amount }, AlternativeCastCondition::ControlsBasicLandType { .. })
            | (Self::LifeAndHandExile { amount, .. }, AlternativeCastCondition::Always)
                if *amount > 0
                    && i32::try_from(*amount).is_ok()
                    && !matches!(
                        self,
                        Self::LifeAndHandExile {
                            color: ManaColor::Colorless,
                            ..
                        }
                    ) =>
            {
                Ok(())
            }
            (Self::DiscardIslandAndAnother, AlternativeCastCondition::Always) => Ok(()),
            _ => Err("fixed alternate payment disagrees with its eligibility or price"),
        }
    }

    pub(crate) fn cost_spec(&self) -> CostSpec {
        fn hand(operation: SelectedOperation, predicate: ObjectPredicate) -> ObjectCost {
            ObjectCost::Selected {
                term: SelectedCost {
                    operation,
                    access: PayerAccess::OwnHand,
                    source_relation: SourceRelation::Another,
                    count: 1,
                    predicate: Some(predicate),
                },
            }
        }
        let objects = match self {
            Self::Life { amount } => vec![ObjectCost::LifePayment { amount: *amount }],
            Self::LifeAndHandExile { amount, color } => vec![
                ObjectCost::LifePayment { amount: *amount },
                hand(
                    SelectedOperation::Exile,
                    ObjectPredicate {
                        zones: vec![Zone::Hand],
                        colors_all: vec![*color],
                        ..Default::default()
                    },
                ),
            ],
            Self::DiscardIslandAndAnother => vec![
                hand(
                    SelectedOperation::Discard,
                    ObjectPredicate {
                        zones: vec![Zone::Hand],
                        types_all: vec![CardType::Land],
                        subtypes_all: vec!["island".into()],
                        ..Default::default()
                    },
                ),
                ObjectCost::Discard,
            ],
        };
        CostSpec {
            objects,
            ..Default::default()
        }
    }
}

pub(crate) fn bound_fixed_alternate<'a>(
    definition: &'a CardDefinition,
    spell: &AbilityDefinition,
) -> Option<(&'a AlternativeCastCondition, &'a FixedAlternatePayment)> {
    if definition.token
        || definition.secondary_face.is_some()
        || definition.layout != crate::game::artifacts::CardLayout::Single
        || ![CardType::Instant, CardType::Sorcery]
            .iter()
            .any(|&ty| definition.has_type(ty))
        || !matches!(spell.kind, AbilityKind::Spell)
        || spell.costs.is_some()
        || !definition
            .spell_ability()
            .is_some_and(|printed| printed.id == spell.id)
    {
        return None;
    }
    let mut permissions = definition
        .abilities
        .iter()
        .filter_map(|ability| match &ability.kind {
            AbilityKind::CastPermission { permission }
                if permission.cast_method() == Some(CastMethod::AlternativeFixedMana) =>
            {
                Some(permission)
            }
            _ => None,
        });
    let CastPermission::AlternativeFixedPayment { condition, payment } = permissions.next()? else {
        return None;
    };
    (permissions.next().is_none() && payment.validate(condition).is_ok())
        .then_some((condition, payment))
}
