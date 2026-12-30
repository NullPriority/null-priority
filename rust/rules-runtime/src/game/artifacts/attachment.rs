//! Closed attachment operands normalized from trusted CardProgram V2.

use super::{AbilityId, CardType, ControllerRelation, ObjectPredicate, TargetRequirement};
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

/// A bounded Enchant fragment binds exactly one battlefield creature or land.
/// The same predicate supplies the spell's one target and ongoing restriction.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AuraEnchant {
    pub ability: AbilityId,
    pub predicate: ObjectPredicate,
}

impl AuraEnchant {
    pub fn validate(&self, card_id: &str) -> Result<(), Error> {
        self.predicate.validate()?;
        let source_node = self
            .ability
            .strip_prefix(card_id)
            .and_then(|right| right.strip_prefix(":static:front:n"))
            .is_some_and(|line| {
                line.parse::<u32>()
                    .is_ok_and(|number| number > 0 && number.to_string() == line)
            });
        let canonical = [CardType::Creature, CardType::Land]
            .into_iter()
            .any(|kind| self.predicate == enchant_predicate(kind, self.predicate.controller, true));
        if !source_node
            || !matches!(
                self.predicate.controller,
                ControllerRelation::Any | ControllerRelation::ContextController
            )
            || !canonical
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Aura requires a source-bound Enchant creature or land predicate",
            ));
        }
        Ok(())
    }

    /// Called after verification of the declared pack format and digest.
    pub fn validate_for_pack(&self, card_id: &str, version: u16) -> Result<(), Error> {
        self.validate(card_id)?;
        if version < 3 || version < 4 && self.predicate.types_all == [CardType::Land] {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Enchant land requires a V4 attachment profile",
            ));
        }
        Ok(())
    }

    pub fn target_requirement(&self) -> TargetRequirement {
        TargetRequirement::Object {
            predicate: self.predicate.clone(),
        }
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
