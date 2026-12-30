//! Closed attachment operands normalized from trusted CardProgram V2.

use super::{AbilityId, CardType, ControllerRelation, ObjectPredicate, TargetRequirement};
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

/// The same admitted Enchant operand supplies the spell target and ongoing restriction.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PlayerEnchant {
    Any,
}
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AuraEnchant {
    pub ability: AbilityId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub predicate: Option<ObjectPredicate>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub player: Option<PlayerEnchant>,
}

impl AuraEnchant {
    pub fn validate(&self, card_id: &str) -> Result<(), Error> {
        let source_node = self
            .ability
            .strip_prefix(card_id)
            .and_then(|right| right.strip_prefix(":static:front:n"))
            .is_some_and(|line| {
                line.parse::<u32>()
                    .is_ok_and(|number| number > 0 && number.to_string() == line)
            });
        let canonical = match (&self.predicate, self.player) {
            (Some(predicate), None) => {
                predicate.validate()?;
                matches!(
                    predicate.controller,
                    ControllerRelation::Any | ControllerRelation::ContextController
                ) && [CardType::Creature, CardType::Land]
                    .into_iter()
                    .any(|kind| *predicate == enchant_predicate(kind, predicate.controller, true))
            }
            (None, Some(PlayerEnchant::Any)) => true,
            _ => false,
        };
        if !source_node || !canonical {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Aura requires one source-bound Enchant creature, land, or player operand",
            ));
        }
        Ok(())
    }

    /// Called after verification of the declared pack format and digest.
    pub fn validate_for_pack(&self, card_id: &str, version: u16) -> Result<(), Error> {
        self.validate(card_id)?;
        if version < 3
            || version < 4
                && self
                    .predicate
                    .as_ref()
                    .is_some_and(|rule| rule.types_all == [CardType::Land])
            || version < 6 && self.player.is_some()
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Enchant restriction requires its admitted attachment profile",
            ));
        }
        Ok(())
    }

    pub fn target_requirement(&self) -> TargetRequirement {
        self.predicate
            .as_ref()
            .map_or(TargetRequirement::Player, |predicate| {
                TargetRequirement::Object {
                    predicate: predicate.clone(),
                }
            })
    }
}

pub fn creature_predicate(controller: ControllerRelation, exclude_source: bool) -> ObjectPredicate {
    enchant_predicate(CardType::Creature, controller, exclude_source)
}

fn enchant_predicate(
    kind: CardType,
    controller: ControllerRelation,
    exclude_source: bool,
) -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![kind],
        controller,
        exclude_source,
        ..ObjectPredicate::default()
    }
}
