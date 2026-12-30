//! Closed attachment operands normalized from trusted CardProgram V2.

use super::{AbilityId, CardType, ControllerRelation, ObjectPredicate, TargetRequirement};
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

/// The first admitted Enchant fragment binds one battlefield creature.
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
        if !source_node
            || !matches!(
                self.predicate.controller,
                ControllerRelation::Any | ControllerRelation::ContextController
            )
            || self.predicate != creature_predicate(self.predicate.controller, true)
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Aura requires a source-bound V2 Enchant creature predicate",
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
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        controller,
        exclude_source,
        ..ObjectPredicate::default()
    }
}
