//! Closed attachment operands normalized from trusted CardProgram V2.

use super::registration::is_trimmed_no_control;
use super::{AbilityId, CardType, ControllerRelation, ObjectPredicate, TargetRequirement};
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

const ADMITTED_PERMANENT_TYPES: [CardType; 6] = [
    CardType::Creature,
    CardType::Land,
    CardType::Planeswalker,
    CardType::Battle,
    CardType::Artifact,
    CardType::Enchantment,
];

const BASIC_LAND_SUBTYPES: [&str; 5] = ["plains", "island", "swamp", "mountain", "forest"];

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
                is_canonical_object_enchant(predicate)
            }
            (None, Some(PlayerEnchant::Any)) => true,
            _ => false,
        };
        if !source_node || !canonical {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Aura requires one source-bound Enchant permanent, subtype, or player operand",
            ));
        }
        Ok(())
    }

    /// Called after verification of the declared pack format and digest.
    pub fn validate_for_pack(&self, card_id: &str, version: u16) -> Result<(), Error> {
        self.validate(card_id)?;
        if version < 3
            || (version < 4
                && self
                    .predicate
                    .as_ref()
                    .is_some_and(|rule| rule.types_all == [CardType::Land]))
            || (version < 6
                && (self.player.is_some()
                    || self.predicate.as_ref().is_some_and(requires_v6_enchant)))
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

fn is_admitted_controller(controller: ControllerRelation, base_type: Option<CardType>) -> bool {
    match controller {
        ControllerRelation::Any | ControllerRelation::ContextController => true,
        ControllerRelation::Opponent => base_type == Some(CardType::Creature),
    }
}

fn is_normalized_subtype(subtype: &str) -> bool {
    is_trimmed_no_control(subtype) && subtype.to_lowercase() == subtype
}

fn is_canonical_object_enchant(predicate: &ObjectPredicate) -> bool {
    let base_type = match predicate.types_all.as_slice() {
        [] => None,
        [kind] if ADMITTED_PERMANENT_TYPES.contains(kind) => Some(*kind),
        _ => return false,
    };
    if !is_admitted_controller(predicate.controller, base_type) {
        return false;
    }
    match predicate.subtypes_any.as_slice() {
        [] => base_type
            .is_some_and(|kind| *predicate == enchant_predicate(kind, predicate.controller, true)),
        [subtype] => {
            if !is_normalized_subtype(subtype) {
                return false;
            }
            if BASIC_LAND_SUBTYPES.contains(&subtype.as_str())
                && base_type != Some(CardType::Land)
            {
                return false;
            }
            *predicate == enchant_subtype_predicate(base_type, subtype, predicate.controller, true)
        }
        _ => false,
    }
}

fn requires_v6_enchant(predicate: &ObjectPredicate) -> bool {
    if predicate.controller == ControllerRelation::Opponent || predicate.types_all.is_empty() {
        return true;
    }
    if predicate
        .types_all
        .iter()
        .any(|kind| !matches!(kind, CardType::Creature | CardType::Land))
    {
        return true;
    }
    !predicate.subtypes_any.is_empty()
        && !(predicate.types_all == [CardType::Land] && predicate.subtypes_any == ["forest"])
}

pub fn creature_predicate(controller: ControllerRelation, exclude_source: bool) -> ObjectPredicate {
    enchant_predicate(CardType::Creature, controller, exclude_source)
}

pub fn controlled_creature_predicate(exclude_source: bool) -> ObjectPredicate {
    creature_predicate(ControllerRelation::ContextController, exclude_source)
}

pub fn opponent_creature_predicate(exclude_source: bool) -> ObjectPredicate {
    creature_predicate(ControllerRelation::Opponent, exclude_source)
}

pub fn enchant_subtype_predicate(
    kind: Option<CardType>,
    subtype: impl Into<String>,
    controller: ControllerRelation,
    exclude_source: bool,
) -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: kind.into_iter().collect(),
        subtypes_any: vec![subtype.into()],
        controller,
        exclude_source,
        ..ObjectPredicate::default()
    }
}

pub fn enchant_predicate(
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

fn enchant_forest_predicate(
    controller: ControllerRelation,
    exclude_source: bool,
) -> ObjectPredicate {
    enchant_subtype_predicate(Some(CardType::Land), "forest", controller, exclude_source)
}

#[cfg(test)]
mod tests {
    use super::*;

    const CARD_ID: &str = "70000000-0000-4000-8000-000000000001";

    fn aura(predicate: Option<ObjectPredicate>, player: Option<PlayerEnchant>) -> AuraEnchant {
        AuraEnchant {
            ability: format!("{CARD_ID}:static:front:n1"),
            predicate,
            player,
        }
    }

    #[test]
    fn enchant_forest_admits_exact_land_forest_predicate_only() {
        let forest = aura(
            Some(enchant_forest_predicate(ControllerRelation::Any, true)),
            None,
        );
        assert!(forest.validate(CARD_ID).is_ok());
        assert!(forest.validate_for_pack(CARD_ID, 6).is_ok());
        assert!(forest.validate_for_pack(CARD_ID, 4).is_ok());
        assert!(forest.validate_for_pack(CARD_ID, 3).is_err());

        let wrong_type = aura(
            Some(ObjectPredicate {
                subtypes_any: vec!["forest".into()],
                ..enchant_predicate(CardType::Creature, ControllerRelation::Any, true)
            }),
            None,
        );
        assert!(wrong_type.validate(CARD_ID).is_err());

        let extra_subtype = aura(
            Some(ObjectPredicate {
                subtypes_any: vec!["forest".into(), "island".into()],
                ..enchant_predicate(CardType::Land, ControllerRelation::Any, true)
            }),
            None,
        );
        assert!(extra_subtype.validate(CARD_ID).is_err());

        let wrong_case = aura(
            Some(ObjectPredicate {
                subtypes_any: vec!["Forest".into()],
                ..enchant_predicate(CardType::Land, ControllerRelation::Any, true)
            }),
            None,
        );
        assert!(wrong_case.validate(CARD_ID).is_err());

        let extra_filter = aura(
            Some(ObjectPredicate {
                types_none: vec![CardType::Creature],
                ..enchant_forest_predicate(ControllerRelation::Any, true)
            }),
            None,
        );
        assert!(extra_filter.validate(CARD_ID).is_err());

        assert!(
            aura(
                Some(enchant_predicate(CardType::Land, ControllerRelation::Any, true)),
                None,
            )
            .validate(CARD_ID)
            .is_ok()
        );
        assert!(
            aura(
                Some(creature_predicate(ControllerRelation::ContextController, true)),
                None,
            )
            .validate(CARD_ID)
            .is_ok()
        );
        assert!(aura(None, Some(PlayerEnchant::Any)).validate(CARD_ID).is_ok());
    }

    #[test]
    fn widened_permanent_types_and_controllers_gate_on_v6() {
        for kind in [
            CardType::Planeswalker,
            CardType::Battle,
            CardType::Artifact,
            CardType::Enchantment,
        ] {
            let predicate = enchant_predicate(kind, ControllerRelation::Any, true);
            let spec = aura(Some(predicate.clone()), None);
            assert!(spec.validate(CARD_ID).is_ok());
            assert!(spec.validate_for_pack(CARD_ID, 5).is_err());
            assert!(spec.validate_for_pack(CARD_ID, 6).is_ok());
            assert_eq!(
                spec.target_requirement(),
                TargetRequirement::Object { predicate }
            );
        }

        // Creature you control stays valid in v3+.
        let own_creature = aura(Some(controlled_creature_predicate(true)), None);
        assert!(own_creature.validate_for_pack(CARD_ID, 3).is_ok());
        assert!(own_creature.validate_for_pack(CARD_ID, 2).is_err());

        // Opponent creature requires v6.
        let opp_creature = aura(Some(opponent_creature_predicate(true)), None);
        assert!(opp_creature.validate(CARD_ID).is_ok());
        assert!(opp_creature.validate_for_pack(CARD_ID, 5).is_err());
        assert!(opp_creature.validate_for_pack(CARD_ID, 6).is_ok());

        // Opponent non-creature remains rejected.
        let opp_artifact = aura(
            Some(enchant_predicate(
                CardType::Artifact,
                ControllerRelation::Opponent,
                true,
            )),
            None,
        );
        assert!(opp_artifact.validate(CARD_ID).is_err());

        // Non-permanent spell types remain rejected.
        assert!(
            aura(
                Some(enchant_predicate(CardType::Instant, ControllerRelation::Any, true)),
                None,
            )
            .validate(CARD_ID)
            .is_err()
        );
    }

    #[test]
    fn subtype_enchants_validate_and_require_v6() {
        let equipment = aura(
            Some(enchant_subtype_predicate(
                Some(CardType::Artifact),
                "equipment",
                ControllerRelation::ContextController,
                true,
            )),
            None,
        );
        assert!(equipment.validate(CARD_ID).is_ok());
        assert!(equipment.validate_for_pack(CARD_ID, 5).is_err());
        assert!(equipment.validate_for_pack(CARD_ID, 6).is_ok());

        let bare_subtype = aura(
            Some(enchant_subtype_predicate(
                None,
                "vehicle",
                ControllerRelation::Any,
                true,
            )),
            None,
        );
        assert!(bare_subtype.validate(CARD_ID).is_ok());
        assert!(bare_subtype.validate_for_pack(CARD_ID, 5).is_err());
        assert!(bare_subtype.validate_for_pack(CARD_ID, 6).is_ok());

        let opp_elf = aura(
            Some(enchant_subtype_predicate(
                Some(CardType::Creature),
                "elf",
                ControllerRelation::Opponent,
                true,
            )),
            None,
        );
        assert!(opp_elf.validate_for_pack(CARD_ID, 6).is_ok());

        // Bare basic land subtype without CardType::Land is rejected.
        let bare_island = aura(
            Some(enchant_subtype_predicate(
                None,
                "island",
                ControllerRelation::Any,
                true,
            )),
            None,
        );
        assert!(bare_island.validate(CARD_ID).is_err());
    }

    #[test]
    fn player_enchant_keeps_target_and_serde_roundtrip() {
        let player = aura(None, Some(PlayerEnchant::Any));
        assert_eq!(player.target_requirement(), TargetRequirement::Player);
        assert!(player.validate_for_pack(CARD_ID, 5).is_err());
        assert!(player.validate_for_pack(CARD_ID, 6).is_ok());

        let json = serde_json::to_string(&player).unwrap();
        let back: AuraEnchant = serde_json::from_str(&json).unwrap();
        assert_eq!(back, player);
    }
}
