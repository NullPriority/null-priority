//! Typed declaration restrictions evaluated against the current blocking pair.

use crate::game::artifacts::{CardType, ObjectPredicate};
use crate::game::layers::{CharacteristicFacts, MatchContext, matches};
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DeclarationRestriction {
    CantBlock,
    CantBeBlocked,
    CantBeBlockedExcept { allow: ObjectPredicate },
}

impl DeclarationRestriction {
    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        if schema_version != 5 {
            return Err(invalid_rule(
                "declaration grants require their reviewed source profile",
            ));
        }
        if let Self::CantBeBlockedExcept { allow } = self {
            allow.validate()?;
            if allow.subtypes_any.len() != 1
                || *allow
                    != (ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        subtypes_any: allow.subtypes_any.clone(),
                        ..ObjectPredicate::default()
                    })
            {
                return Err(invalid_rule(
                    "the admitted exception is a current creature subtype",
                ));
            }
        }
        Ok(())
    }
}

/// Apply this to the already legal creature pair, prior to menace/group checking.
/// Source-bound original BlockerRestriction rows use the same facts and MatchContext.
pub fn allows_block_assignment(
    attacker: &CharacteristicFacts,
    blocker: &CharacteristicFacts,
) -> bool {
    !blocker
        .declaration_rules
        .contains(&DeclarationRestriction::CantBlock)
        && attacker.declaration_rules.iter().all(|rule| match rule {
            DeclarationRestriction::CantBlock => true,
            DeclarationRestriction::CantBeBlocked => false,
            DeclarationRestriction::CantBeBlockedExcept { allow } => matches(
                blocker,
                allow,
                MatchContext {
                    controller: attacker.controller,
                    source: Some(attacker.reference),
                },
            ),
        })
}

fn invalid_rule(message: &str) -> Error {
    Error::new(ErrorCode::InvalidArtifact, message)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn allowed_blocker_requires_the_exact_live_subtype_domain() {
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            subtypes_any: vec!["wall".into()],
            ..ObjectPredicate::default()
        };
        assert!(
            DeclarationRestriction::CantBeBlockedExcept {
                allow: predicate.clone(),
            }
            .validate(5)
            .is_ok()
        );
        assert!(
            DeclarationRestriction::CantBeBlockedExcept {
                allow: ObjectPredicate {
                    subtypes_any: vec![],
                    ..predicate.clone()
                },
            }
            .validate(5)
            .is_err()
        );
        assert!(
            DeclarationRestriction::CantBeBlockedExcept {
                allow: ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..predicate
                },
            }
            .validate(5)
            .is_err()
        );
        assert!(DeclarationRestriction::CantBlock.validate(4).is_err());
    }
}
