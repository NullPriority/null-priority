//! Closed attachment operands normalized from trusted CardProgram V2.

use super::derivative_address::DerivativeFace;
use super::object_predicate::MAX_ANY_OF_BRANCHES;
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
    Opponent,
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
    fn parse_source_face(&self, card_id: &str) -> Option<&str> {
        let right = self
            .ability
            .strip_prefix(card_id)?
            .strip_prefix(":static:")?;
        let (face_id, line) = right.split_once(":n")?;
        let valid_line = line
            .parse::<u32>()
            .is_ok_and(|number| number > 0 && number.to_string() == line);
        if !valid_line || !is_trimmed_no_control(face_id) || face_id.contains(':') {
            return None;
        }
        Some(face_id)
    }

    pub fn validate(&self, card_id: &str) -> Result<(), Error> {
        let source_face = self.parse_source_face(card_id);
        let canonical = match (&self.predicate, self.player) {
            (Some(predicate), None) => {
                predicate.validate()?;
                is_canonical_object_enchant(predicate)
            }
            (None, Some(PlayerEnchant::Any | PlayerEnchant::Opponent)) => true,
            _ => false,
        };
        if source_face.is_none() || !canonical {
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
        let face_requires_v6 = self
            .parse_source_face(card_id)
            .is_some_and(|face_id| {
                DerivativeFace::parse(face_id).map_or(true, DerivativeFace::requires_v6)
            });
        if version < 3
            || (version < 4
                && self
                    .predicate
                    .as_ref()
                    .is_some_and(|rule| rule.types_all == [CardType::Land]))
            || (version < 6
                && (face_requires_v6
                    || self.player.is_some()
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

fn is_admitted_controller(predicate: &ObjectPredicate) -> bool {
    matches!(
        predicate.controller,
        ControllerRelation::Any
            | ControllerRelation::ContextController
            | ControllerRelation::Opponent
    )
}

fn is_normalized_subtype(subtype: &str) -> bool {
    is_trimmed_no_control(subtype) && subtype.to_lowercase() == subtype
}

fn has_only_aura_enchant_state_predicate_fields(predicate: &ObjectPredicate) -> bool {
    predicate
        .state_predicate
        .as_ref()
        .is_none_or(|state_pred| state_pred.monstrous.is_none())
}

fn has_only_aura_enchant_fields(predicate: &ObjectPredicate) -> bool {
    predicate.owner.is_none()
        && predicate.excluded_controllers.is_empty()
        && predicate.known_to_actor.is_none()
        && !predicate.include_phased_out
        && !predicate.controlled_by_nonowner
        && predicate.token.is_none()
        && predicate.counter_absence.is_none()
        && has_only_aura_enchant_state_predicate_fields(predicate)
        && predicate.keywords_all.is_empty()
        && predicate.legendary.is_none()
        && predicate.kindred.is_empty()
        && predicate.subtypes_all.is_empty()
        && predicate.colors_all.is_empty()
        && predicate.colorless.is_none()
        && predicate.minimum_color_count.is_none()
}

fn all_admitted_types(types: &[CardType]) -> bool {
    types.iter().all(|kind| ADMITTED_PERMANENT_TYPES.contains(kind))
}

fn has_valid_subtypes_and_supertypes(predicate: &ObjectPredicate) -> bool {
    if !predicate.subtypes_any.iter().all(|s| is_normalized_subtype(s))
        || !predicate.subtypes_none.iter().all(|s| is_normalized_subtype(s))
        || !predicate.supertypes_all.iter().all(|s| is_normalized_subtype(s))
    {
        return false;
    }
    if predicate.subtypes_any.iter().any(|s| BASIC_LAND_SUBTYPES.contains(&s.as_str()))
        && predicate.types_all.as_slice() != [CardType::Land]
    {
        return false;
    }
    true
}

fn is_canonical_any_of_branch(branch: &ObjectPredicate) -> bool {
    branch.zones.as_slice() == [Zone::Battlefield]
        && branch.controller == ControllerRelation::Any
        && !branch.exclude_source
        && has_only_aura_enchant_fields(branch)
        && branch.types_any.is_empty()
        && branch.types_none.is_empty()
        && branch.colors_any.is_empty()
        && branch.colors_none.is_empty()
        && branch.tapped.is_none()
        && branch.commander.is_none()
        && branch.power.is_none()
        && branch.mana_value.is_none()
        && branch.state_predicate.is_none()
        && branch.any_of.is_empty()
        && all_admitted_types(&branch.types_all)
        && branch.subtypes_any.len() <= 1
        && has_valid_subtypes_and_supertypes(branch)
        && branch.supertypes_none.is_empty()
        && (!branch.types_all.is_empty()
            || !branch.subtypes_any.is_empty()
            || !branch.subtypes_none.is_empty()
            || !branch.supertypes_all.is_empty())
}

fn is_canonical_object_enchant(predicate: &ObjectPredicate) -> bool {
    if predicate.state_predicate.as_ref().is_some_and(|state| state.other_aura) {
        use super::object_predicate::ObjectStatePredicate;
        return *predicate == ObjectPredicate {
            zones: vec![Zone::Battlefield],
            exclude_source: true,
            types_all: vec![CardType::Creature],
            state_predicate: Some(ObjectStatePredicate { other_aura: true, ..Default::default() }),
            ..Default::default()
        };
    }
    if predicate.zones.as_slice() != [Zone::Battlefield]
        || !predicate.exclude_source
        || !has_only_aura_enchant_fields(predicate)
        || !is_admitted_controller(predicate)
        || !all_admitted_types(&predicate.types_all)
        || !all_admitted_types(&predicate.types_any)
        || !all_admitted_types(&predicate.types_none)
        || !has_valid_subtypes_and_supertypes(predicate)
    {
        return false;
    }
    if !predicate.supertypes_none.is_empty()
        && predicate.supertypes_none.as_slice() != ["basic"]
    {
        return false;
    }
    if predicate.types_all.len() > 2 || predicate.subtypes_any.len() > 2 {
        return false;
    }
    if !predicate.types_none.is_empty()
        && (!predicate.types_all.is_empty()
            || !predicate.types_any.is_empty()
            || !predicate.subtypes_any.is_empty())
    {
        return false;
    }
    if !predicate.any_of.is_empty() {
        return (2..=MAX_ANY_OF_BRANCHES).contains(&predicate.any_of.len())
            && predicate.types_all.is_empty()
            && predicate.types_any.is_empty()
            && predicate.types_none.is_empty()
            && predicate.subtypes_any.is_empty()
            && predicate.subtypes_none.is_empty()
            && predicate.supertypes_all.is_empty()
            && predicate.supertypes_none.is_empty()
            && predicate.colors_any.is_empty()
            && predicate.colors_none.is_empty()
            && predicate.tapped.is_none()
            && predicate.commander.is_none()
            && predicate.any_of.iter().all(is_canonical_any_of_branch);
    }
    true
}

fn requires_v6_enchant(predicate: &ObjectPredicate) -> bool {
    if predicate.controller == ControllerRelation::Opponent
        || predicate.types_all.len() != 1
        || !predicate.types_any.is_empty()
        || !predicate.types_none.is_empty()
        || !predicate.subtypes_none.is_empty()
        || !predicate.supertypes_all.is_empty()
        || !predicate.supertypes_none.is_empty()
        || !predicate.colors_any.is_empty()
        || !predicate.colors_none.is_empty()
        || !predicate.keywords_none.is_empty()
        || predicate.tapped.is_some()
        || predicate.commander.is_some()
        || predicate.power.is_some()
        || predicate.mana_value.is_some()
        || predicate.state_predicate.is_some()
        || !predicate.any_of.is_empty()
    {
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

/// The Enchant creature ability created by the admitted fixed-mana Bestow route.
pub(crate) fn bestow_enchant(card: &super::CardDefinition) -> Option<AuraEnchant> {
    use super::{AbilityKind, CastPermission};

    // This native route supports the single-face permanent spell. Its only
    // additional target binding is the Enchant creature granted by Bestow.
    let spell = card.spell_ability()?;
    if card.secondary_face.is_some()
        || card.layout != super::CardLayout::Single
        || card.card_types.len() != 2
        || !card.has_type(CardType::Creature)
        || !card.has_type(CardType::Enchantment)
        || card.aura_enchant.is_some()
        || card.token
        || !spell.targets.is_empty()
        || !spell.target_groups.is_empty()
        || !spell.modes.is_empty()
        || !spell.instructions.is_empty()
        || spell.costs.is_some()
    {
        return None;
    }
    let mut bestow = card.abilities.iter().filter(|ability| matches!(
        ability.kind,
        AbilityKind::CastPermission { permission: CastPermission::Bestow { .. } }
    ));
    let permission = bestow.next()?;
    bestow.next().is_none().then(|| AuraEnchant {
        ability: permission.id.clone(),
        predicate: Some(creature_predicate(ControllerRelation::Any, false)),
        player: None,
    })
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

        let two_subtypes = aura(
            Some(ObjectPredicate {
                subtypes_any: vec!["forest".into(), "plains".into()],
                ..enchant_predicate(CardType::Land, ControllerRelation::Any, true)
            }),
            None,
        );
        assert!(two_subtypes.validate(CARD_ID).is_ok());
        assert!(two_subtypes.validate_for_pack(CARD_ID, 5).is_err());
        assert!(two_subtypes.validate_for_pack(CARD_ID, 6).is_ok());

        let extra_subtype = aura(
            Some(ObjectPredicate {
                subtypes_any: vec!["forest".into(), "island".into(), "plains".into()],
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

        // Opponent non-creature requires v6 (Relic Bind, Seatower Imprisonment).
        let opp_artifact = aura(
            Some(enchant_predicate(
                CardType::Artifact,
                ControllerRelation::Opponent,
                true,
            )),
            None,
        );
        assert!(opp_artifact.validate(CARD_ID).is_ok());
        assert!(opp_artifact.validate_for_pack(CARD_ID, 5).is_err());
        assert!(opp_artifact.validate_for_pack(CARD_ID, 6).is_ok());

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
        for variant in [PlayerEnchant::Any, PlayerEnchant::Opponent] {
            let player = aura(None, Some(variant));
            assert_eq!(player.target_requirement(), TargetRequirement::Player);
            assert!(player.validate_for_pack(CARD_ID, 5).is_err());
            assert!(player.validate_for_pack(CARD_ID, 6).is_ok());

            let json = serde_json::to_string(&player).unwrap();
            let back: AuraEnchant = serde_json::from_str(&json).unwrap();
            assert_eq!(back, player);
        }
    }

    #[test]
    fn cluster_1_and_5_v6_predicates_gate_strictly_on_v6() {
        use crate::game::artifacts::ManaColor;

        let base = || ObjectPredicate {
            zones: vec![Zone::Battlefield],
            exclude_source: true,
            ..ObjectPredicate::default()
        };

        let admitted = [
            base(), // permanent
            ObjectPredicate { types_none: vec![CardType::Land], ..base() }, // nonland permanent
            ObjectPredicate { types_any: vec![CardType::Artifact, CardType::Creature], ..base() },
            ObjectPredicate {
                types_all: vec![CardType::Creature],
                colors_any: vec![ManaColor::Red, ManaColor::Green],
                ..base()
            },
            ObjectPredicate {
                types_all: vec![CardType::Creature],
                tapped: Some(true),
                ..base()
            },
            ObjectPredicate {
                types_all: vec![CardType::Creature],
                colors_none: vec![ManaColor::Black],
                ..base()
            },
            ObjectPredicate {
                types_all: vec![CardType::Land],
                supertypes_all: vec!["basic".into()],
                controller: ControllerRelation::ContextController,
                ..base()
            },
            ObjectPredicate {
                types_all: vec![CardType::Creature],
                subtypes_none: vec!["wall".into()],
                ..base()
            },
            ObjectPredicate {
                types_all: vec![CardType::Creature],
                commander: Some(false),
                ..base()
            },
            ObjectPredicate {
                types_all: vec![CardType::Artifact, CardType::Creature],
                ..base()
            },
            ObjectPredicate {
                types_all: vec![CardType::Creature],
                keywords_none: vec![crate::game::artifacts::Keyword::Flying],
                ..base()
            },
            ObjectPredicate {
                types_all: vec![CardType::Creature, CardType::Land],
                ..base()
            },
            ObjectPredicate {
                types_all: vec![CardType::Land],
                subtypes_any: vec!["forest".into(), "plains".into()],
                ..base()
            },
            ObjectPredicate {
                types_all: vec![CardType::Artifact],
                controller: ControllerRelation::Opponent,
                ..base()
            },
            ObjectPredicate {
                any_of: vec![
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        subtypes_any: vec!["vehicle".into()],
                        ..ObjectPredicate::default()
                    },
                ],
                ..base()
            },
        ];

        for predicate in admitted {
            let spec = aura(Some(predicate), None);
            assert!(spec.validate(CARD_ID).is_ok());
            assert!(spec.validate_for_pack(CARD_ID, 5).is_err());
            assert!(spec.validate_for_pack(CARD_ID, 6).is_ok());
        }

        // Single-branch any_of and Opponent on non-creature/types_any remain rejected.
        let one_branch = aura(
            Some(ObjectPredicate {
                any_of: vec![ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }],
                ..base()
            }),
            None,
        );
        assert!(one_branch.validate(CARD_ID).is_err());

        // Opponent with types_any (Seatower Imprisonment) and any_of gate strictly on v6.
        let opp_types_any = aura(
            Some(ObjectPredicate {
                types_any: vec![CardType::Creature, CardType::Planeswalker],
                controller: ControllerRelation::Opponent,
                ..base()
            }),
            None,
        );
        assert!(opp_types_any.validate(CARD_ID).is_ok());
        assert!(opp_types_any.validate_for_pack(CARD_ID, 5).is_err());
        assert!(opp_types_any.validate_for_pack(CARD_ID, 6).is_ok());

        let opp_any_of = aura(
            Some(ObjectPredicate {
                controller: ControllerRelation::Opponent,
                any_of: vec![
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        subtypes_any: vec!["vehicle".into()],
                        ..ObjectPredicate::default()
                    },
                ],
                ..base()
            }),
            None,
        );
        assert!(opp_any_of.validate(CARD_ID).is_ok());
        assert!(opp_any_of.validate_for_pack(CARD_ID, 5).is_err());
        assert!(opp_any_of.validate_for_pack(CARD_ID, 6).is_ok());

        let bad_any_of_type = aura(
            Some(ObjectPredicate {
                any_of: vec![
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Instant],
                        ..ObjectPredicate::default()
                    },
                ],
                ..base()
            }),
            None,
        );
        assert!(bad_any_of_type.validate(CARD_ID).is_err());
    }

    #[test]
    fn mana_value_power_and_projected_state_predicate_gate_strictly_on_v6() {
        use crate::game::artifacts::PowerBound;
        use crate::game::artifacts::object_predicate::{
            CounterMinimumFilter, ManaValueFilter, ObjectStatePredicate,
        };

        let base = || ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            exclude_source: true,
            ..ObjectPredicate::default()
        };

        // Threads of Disloyalty: creature with mana value 2 or less.
        let threads = aura(
            Some(ObjectPredicate {
                mana_value: Some(ManaValueFilter::AtMost(2)),
                ..base()
            }),
            None,
        );
        assert!(threads.validate(CARD_ID).is_ok());
        assert!(threads.validate_for_pack(CARD_ID, 5).is_err());
        assert!(threads.validate_for_pack(CARD_ID, 6).is_ok());

        // Runner's Bane: creature with power 3 or less.
        let runners_bane = aura(
            Some(ObjectPredicate {
                power: Some(PowerBound::AtMost(3)),
                ..base()
            }),
            None,
        );
        assert!(runners_bane.validate(CARD_ID).is_ok());
        assert!(runners_bane.validate_for_pack(CARD_ID, 5).is_err());
        assert!(runners_bane.validate_for_pack(CARD_ID, 6).is_ok());

        // any_of branches keep mana_value and power disallowed.
        let branch_with_power = aura(
            Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                exclude_source: true,
                any_of: vec![
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        power: Some(PowerBound::AtMost(3)),
                        ..ObjectPredicate::default()
                    },
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Planeswalker],
                        ..ObjectPredicate::default()
                    },
                ],
                ..ObjectPredicate::default()
            }),
            None,
        );
        assert!(branch_with_power.validate(CARD_ID).is_err());

        let branch_with_mv = aura(
            Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                exclude_source: true,
                any_of: vec![
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        mana_value: Some(ManaValueFilter::AtMost(2)),
                        ..ObjectPredicate::default()
                    },
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Planeswalker],
                        ..ObjectPredicate::default()
                    },
                ],
                ..ObjectPredicate::default()
            }),
            None,
        );
        assert!(branch_with_mv.validate(CARD_ID).is_err());

        // Live-projected state_predicate fields (Daybreak Coronet, Lion Umbra, etc.)
        // are admitted strictly on v6; unprojected fields remain rejected.
        let projected_states = [
            ObjectStatePredicate {
                enchanted: Some(true),
                ..ObjectStatePredicate::default()
            },
            ObjectStatePredicate {
                equipped: Some(true),
                ..ObjectStatePredicate::default()
            },
            ObjectStatePredicate {
                goaded: Some(true),
                ..ObjectStatePredicate::default()
            },
            ObjectStatePredicate {
                entered_this_turn: Some(true),
                ..ObjectStatePredicate::default()
            },
            ObjectStatePredicate {
                face_down: Some(true),
                ..ObjectStatePredicate::default()
            },
            ObjectStatePredicate {
                has_any_counter: Some(true),
                ..ObjectStatePredicate::default()
            },
            ObjectStatePredicate {
                counter_absence: Some("stun".into()),
                ..ObjectStatePredicate::default()
            },
            ObjectStatePredicate {
                counter_minimum: Some(CounterMinimumFilter {
                    counter_name: "+1/+1".into(),
                    minimum: 1,
                }),
                ..ObjectStatePredicate::default()
            },
            ObjectStatePredicate {
                modified: Some(true),
                ..ObjectStatePredicate::default()
            },
            ObjectStatePredicate {
                modified: Some(false),
                ..ObjectStatePredicate::default()
            },
        ];
        for state_pred in projected_states {
            let spec = aura(
                Some(ObjectPredicate {
                    state_predicate: Some(state_pred),
                    ..base()
                }),
                None,
            );
            assert!(spec.validate(CARD_ID).is_ok());
            assert!(spec.validate_for_pack(CARD_ID, 5).is_err());
            assert!(spec.validate_for_pack(CARD_ID, 6).is_ok());
        }

        // Unprojected state_predicate fields stay strictly rejected.
        let monstrous = aura(
            Some(ObjectPredicate {
                state_predicate: Some(ObjectStatePredicate {
                    monstrous: Some(true),
                    ..ObjectStatePredicate::default()
                }),
                ..base()
            }),
            None,
        );
        assert!(monstrous.validate(CARD_ID).is_err());

        let branch_with_state_pred = aura(
            Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                exclude_source: true,
                any_of: vec![
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        state_predicate: Some(ObjectStatePredicate {
                            enchanted: Some(true),
                            ..ObjectStatePredicate::default()
                        }),
                        ..ObjectPredicate::default()
                    },
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Planeswalker],
                        ..ObjectPredicate::default()
                    },
                ],
                ..ObjectPredicate::default()
            }),
            None,
        );
        assert!(branch_with_state_pred.validate(CARD_ID).is_err());
    }

    #[test]
    fn nonbasic_supertypes_none_and_multiface_aura_ids_gate_on_v6() {
        // Uncontrolled Infestation: Enchant nonbasic land.
        let nonbasic_land = aura(
            Some(ObjectPredicate {
                supertypes_none: vec!["basic".into()],
                ..enchant_predicate(CardType::Land, ControllerRelation::Any, true)
            }),
            None,
        );
        assert!(nonbasic_land.validate(CARD_ID).is_ok());
        assert!(nonbasic_land.validate_for_pack(CARD_ID, 5).is_err());
        assert!(nonbasic_land.validate_for_pack(CARD_ID, 6).is_ok());

        // Adjacent rejects: other supertype exclusions, extra entry, wrong case, and any_of usage.
        for bad_supertypes in [
            vec!["legendary".into()],
            vec!["basic".into(), "snow".into()],
            vec!["Basic".into()],
        ] {
            let bad = aura(
                Some(ObjectPredicate {
                    supertypes_none: bad_supertypes,
                    ..enchant_predicate(CardType::Land, ControllerRelation::Any, true)
                }),
                None,
            );
            assert!(bad.validate(CARD_ID).is_err());
        }

        let any_of_with_nonbasic = aura(
            Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                exclude_source: true,
                supertypes_none: vec!["basic".into()],
                any_of: vec![
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Land],
                        ..ObjectPredicate::default()
                    },
                    ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Artifact],
                        ..ObjectPredicate::default()
                    },
                ],
                ..ObjectPredicate::default()
            }),
            None,
        );
        assert!(any_of_with_nonbasic.validate(CARD_ID).is_err());

        // Skin Invasion // Skin Shedder and printed-face multi-face Auras:
        // non-front face IDs are admitted on v6 only.
        for face in [
            "back",
            "transform",
            "melded",
            "adventure",
            "Strength of the Harvest",
            "Glasswing Grace",
            "Dorothea's Retribution",
            "Katilda's Rising Dawn",
            "Journey to Eternity",
            "Ghastly Mimicry",
            "Skin Invasion",
        ] {
            let spec = AuraEnchant {
                ability: format!("{CARD_ID}:static:{face}:n1"),
                predicate: Some(enchant_predicate(
                    CardType::Creature,
                    ControllerRelation::Any,
                    true,
                )),
                player: None,
            };
            assert!(spec.validate(CARD_ID).is_ok());
            assert!(spec.validate_for_pack(CARD_ID, 5).is_err());
            assert!(spec.validate_for_pack(CARD_ID, 6).is_ok());
        }

        for bad_ability in [
            format!("{CARD_ID}:static::n1"),
            format!("{CARD_ID}:static: Skin Invasion:n1"),
            format!("{CARD_ID}:static:Skin Invasion :n1"),
            format!("{CARD_ID}:static:Skin\nInvasion:n1"),
            format!("{CARD_ID}:static:back:n0"),
            format!("{CARD_ID}:static:back:n01"),
            format!("{CARD_ID}:static:front:extra:n1"),
            format!("{CARD_ID}:static:back:n1:extra"),
        ] {
            let bad = AuraEnchant {
                ability: bad_ability,
                predicate: Some(enchant_predicate(
                    CardType::Creature,
                    ControllerRelation::Any,
                    true,
                )),
                player: None,
            };
            assert!(bad.validate(CARD_ID).is_err());
        }
    }
}
