//! Authored declaration restrictions and versioned shape checks.

use crate::quantity::{QueryDomain, QueryQuantity, QueryReduction};
use crate::{CardType, ControllerRelation, Keyword, ManaColor, ObjectPredicate, PowerBound};
use np_game_types::error::{Error, ErrorCode};
use np_game_types::identity::{ObjectRef, SeatId};
use np_game_types::object::Zone;
use serde::{Deserialize, Serialize};

/// Public defender facts checked at the moment blocker edges are built.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DefendingPlayerEvasion {
    HasCounter {
        counter: np_game_types::counter::PlayerCounterName,
    },
    IsMonarch,
    ControlsMostCreatures,
    ControlsFewerSharingCreatureType {
        minimum: u32,
    },
}

/// A controlled creature's completed statistics as read during declaration.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ControllerCreatureStatRequirement {
    MinimumPower { minimum: i32 },
    ExactPowerToughness { power: i32, toughness: i32 },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DeclarationRestriction {
    CanBlockTapped,
    CanBlockShadow,
    ReachAgainstDragons,
    IgnoreLandwalk,
    IgnoreBasicLandwalk {
        keyword: Keyword,
    },
    CantAttack,
    CantBlock,
    CantAttackOrBlock,
    CantTransform,
    BlockOnly {
        allow: ObjectPredicate,
    },
    CantBeBlockedWhileAttackingAlone,
    CantBeBlocked,
    CantBeBlockedBy {
        predicate: ObjectPredicate,
    },
    CantBeBlockedExcept {
        allow: ObjectPredicate,
    },
    CantBeBlockedByColor {
        color: ManaColor,
    },
    CantBeBlockedExceptArtifactOrColor {
        color: ManaColor,
    },
    CantBeBlockedByPowerAtMost {
        maximum: i32,
    },
    CantBeBlockedByPowerGreater,
    CantBeBlockedByPowerLess,
    CantBeBlockedByLessThanGrantSourcePower,
    Flying,
    Shadow,
    Horsemanship,
    Fear,
    Intimidate,
    Skulk,
    Landwalk {
        land_type: String,
    },
    BlockCap {
        maximum: u16,
    },
    MinimumBlockers {
        minimum: u16,
    },
    AdditionalBlockCapacity {
        count: u16,
    },
    UnlimitedBlockCapacity,
    AssignCombatDamageUsingToughness,
    CanAttackWithDefender,
    CanAttackWithDefenderIfPower {
        minimum: i32,
        controlled: bool,
    },
    CanAttackWithDefenderIfEnchantedOrEquipped,
    CanAttackAsThoughHaste,
    /// Only admitted as the operand of a targeted resolution grant.
    SourceBlockPair {
        required: bool,
    },
    /// Resolved target-side rule bound to the source incarnation for this turn.
    BoundBlockPair {
        attacker: ObjectRef,
        required: bool,
    },
    /// Resolving instruction captures its own controller as the required player.
    AttackResolvingControllerIfAble,
    /// One CR 508.1d requirement, bound to a player for this turn.
    BoundAttackPlayer {
        defender: SeatId,
    },

    AttackOnlyAlone,
    RequiresTwoOtherAttackers,
    RequiresTwoOtherBlockers,
    CantAttackSamePlayerThisTurn,
    CantBlockSourceControllerCreatures,
    MaxTotalAttackers {
        maximum: u16,
    },
    MaxTotalBlockers {
        maximum: u16,
    },
    RequiresAnotherAttacker,
    RequiresAnotherBlocker,
    AttackEachCombatIfAble,
    /// A static effect goads this creature without any player goading it.
    GoadedWithoutGoader,
    BlockEachCombatIfAble,
    MustBeBlockedIfAble,
    MustBeBlockedByAllIfAble,
    CantAttackSourceController,
    CantAttackUnlessControllerHasCreature {
        stat: ControllerCreatureStatRequirement,
        exclude_source: bool,
    },
    CantAttackOrBlockUnlessPowerAtLeast {
        minimum: i32,
    },
    CantAttackOrBlockUnless {
        other_creatures: QueryQuantity,
        minimum: u32,
    },
    CantAttackUnlessDefendingPlayerControls {
        predicates_any: Vec<ObjectPredicate>,
        minimum: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        maximum: Option<u32>,
    },
    CantBlockMatching {
        predicate: ObjectPredicate,
    },
    CantBlockPowerGreater,
    AttackOnlyIfMorePermanents {
        card_type: CardType,
    },
    BlockOnlyIfMorePermanents {
        card_type: CardType,
    },
    CantBeBlockedForDefendingPlayer {
        condition: DefendingPlayerEvasion,
    },
    CantBeBlockedWhileDefendingPlayerControls {
        predicates_any: Vec<ObjectPredicate>,
        minimum: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        blocker_filter: Option<ObjectPredicate>,
    },
    CantAttackSourceControllerPlayerOnly,
    MaxAttackersAgainstSourceController {
        maximum: u16,
    },
    CantAttackIfPowerGreaterThanSourceControllerHandSize,
    SourceOpponentsCantAttackIfCastSpellThisTurn,
    CantAttackUnlessOpponentDealtDamageThisTurn,
    CantAttackUnlessDefendingPlayerPoisoned,
    CantAttackUnlessDefendingPlayerIsMonarch,
    RequiresMatchingCompanionAttacker {
        predicate: ObjectPredicate,
        minimum: u16,
    },
}

impl DeclarationRestriction {
    pub fn requires_v6(&self) -> bool {
        match self {
            Self::CantBlock | Self::CantBeBlocked => false,
            Self::CantBeBlockedExcept { allow } => {
                let creature = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                };
                !(allow.subtypes_any.len() == 1
                    && *allow
                        == (ObjectPredicate {
                            subtypes_any: allow.subtypes_any.clone(),
                            ..creature
                        }))
            }
            Self::CantAttack
            | Self::CantAttackOrBlock
            | Self::CantTransform
            | Self::BlockOnly { .. }
            | Self::CantBeBlockedBy { .. }
            | Self::CantBeBlockedByColor { .. }
            | Self::CantBeBlockedExceptArtifactOrColor { .. }
            | Self::CantBeBlockedByPowerAtMost { .. }
            | Self::CantBeBlockedByPowerGreater
            | Self::CantBeBlockedWhileAttackingAlone
            | Self::CantBeBlockedByPowerLess
            | Self::Flying
            | Self::Shadow
            | Self::Horsemanship
            | Self::Fear
            | Self::Intimidate
            | Self::Skulk
            | Self::CanBlockTapped
            | Self::CanBlockShadow
            | Self::ReachAgainstDragons
            | Self::IgnoreLandwalk
            | Self::IgnoreBasicLandwalk { .. }
            | Self::Landwalk { .. }
            | Self::BlockCap { .. }
            | Self::MinimumBlockers { .. }
            | Self::AdditionalBlockCapacity { .. }
            | Self::UnlimitedBlockCapacity
            | Self::AssignCombatDamageUsingToughness
            | Self::CanAttackWithDefender
            | Self::CanAttackWithDefenderIfPower { .. }
            | Self::CanAttackWithDefenderIfEnchantedOrEquipped
            | Self::CanAttackAsThoughHaste
            | Self::SourceBlockPair { .. }
            | Self::BoundBlockPair { .. }
            | Self::AttackResolvingControllerIfAble
            | Self::BoundAttackPlayer { .. }
            | Self::AttackOnlyAlone
            | Self::RequiresTwoOtherAttackers
            | Self::RequiresTwoOtherBlockers
            | Self::CantAttackSamePlayerThisTurn
            | Self::CantBlockSourceControllerCreatures
            | Self::MaxTotalAttackers { .. }
            | Self::MaxTotalBlockers { .. }
            | Self::RequiresAnotherAttacker
            | Self::RequiresAnotherBlocker
            | Self::AttackEachCombatIfAble
            | Self::GoadedWithoutGoader
            | Self::BlockEachCombatIfAble
            | Self::MustBeBlockedIfAble
            | Self::MustBeBlockedByAllIfAble
            | Self::CantAttackSourceController
            | Self::CantAttackUnlessControllerHasCreature { .. }
            | Self::CantAttackOrBlockUnlessPowerAtLeast { .. }
            | Self::CantAttackOrBlockUnless { .. }
            | Self::CantAttackUnlessDefendingPlayerControls { .. }
            | Self::CantBlockMatching { .. }
            | Self::CantBlockPowerGreater
            | Self::AttackOnlyIfMorePermanents { .. }
            | Self::BlockOnlyIfMorePermanents { .. }
            | Self::CantBeBlockedByLessThanGrantSourcePower
            | Self::CantBeBlockedForDefendingPlayer { .. }
            | Self::CantBeBlockedWhileDefendingPlayerControls { .. }
            | Self::CantAttackSourceControllerPlayerOnly
            | Self::MaxAttackersAgainstSourceController { .. }
            | Self::CantAttackIfPowerGreaterThanSourceControllerHandSize
            | Self::SourceOpponentsCantAttackIfCastSpellThisTurn
            | Self::CantAttackUnlessOpponentDealtDamageThisTurn
            | Self::CantAttackUnlessDefendingPlayerPoisoned
            | Self::CantAttackUnlessDefendingPlayerIsMonarch
            | Self::RequiresMatchingCompanionAttacker { .. } => true,
        }
    }

    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        if !matches!(schema_version, 5 | 6) {
            return Err(invalid_rule(
                "declaration grants require their reviewed source profile",
            ));
        }
        match self {
            Self::IgnoreBasicLandwalk { keyword } => {
                if schema_version != 6 || basic_landwalk_type(*keyword).is_none() {
                    return Err(invalid_rule(
                        "expected a basic landwalk permission in schema 6",
                    ));
                }
                Ok(())
            }
            Self::AttackResolvingControllerIfAble | Self::BoundAttackPlayer { .. } => {
                Err(invalid_rule(
                    "directed attacking requires a resolving grant and a then-bound player",
                ))
            }
            Self::SourceBlockPair { .. } | Self::BoundBlockPair { .. } => Err(invalid_rule(
                "directed blocking is legal only as a targeted temporary resolution grant",
            )),
            Self::MaxTotalAttackers { maximum } | Self::MaxTotalBlockers { maximum } => {
                if schema_version != 6 || !matches!(*maximum, 1 | 2) {
                    return Err(invalid_rule(
                        "total declaration caps require schema 6 and a maximum of one or two",
                    ));
                }
                Ok(())
            }
            Self::CanAttackWithDefenderIfPower { minimum, .. } if *minimum < 0 => Err(
                invalid_rule("defender permission requires nonnegative power"),
            ),
            Self::CantBlock | Self::CantBeBlocked => Ok(()),
            Self::CantTransform if schema_version == 6 => Ok(()),
            Self::CantTransform => Err(invalid_rule(
                "transform prohibition requires schema version 6",
            )),
            Self::AttackOnlyIfMorePermanents { card_type }
            | Self::BlockOnlyIfMorePermanents { card_type } => {
                if schema_version != 6 || !matches!(card_type, CardType::Land | CardType::Creature)
                {
                    return Err(invalid_rule(
                        "participant count comparison requires schema 6 and land or creature",
                    ));
                }
                Ok(())
            }
            Self::CantBeBlockedByLessThanGrantSourcePower => {
                if schema_version != 6 {
                    return Err(invalid_rule(
                        "source-power block prohibition requires schema 6",
                    ));
                }
                Ok(())
            }
            Self::CanBlockTapped
            | Self::CanBlockShadow
            | Self::ReachAgainstDragons
            | Self::IgnoreLandwalk
            | Self::CantAttack
            | Self::CantAttackOrBlock
            | Self::CantBeBlockedByPowerGreater
            | Self::CantBeBlockedWhileAttackingAlone
            | Self::CantBeBlockedByPowerLess
            | Self::Flying
            | Self::Shadow
            | Self::Horsemanship
            | Self::Fear
            | Self::Intimidate
            | Self::Skulk
            | Self::UnlimitedBlockCapacity
            | Self::AssignCombatDamageUsingToughness
            | Self::CanAttackWithDefender
            | Self::CanAttackWithDefenderIfPower { .. }
            | Self::CanAttackWithDefenderIfEnchantedOrEquipped
            | Self::CanAttackAsThoughHaste
            | Self::RequiresAnotherAttacker
            | Self::RequiresAnotherBlocker
            | Self::AttackEachCombatIfAble
            | Self::GoadedWithoutGoader
            | Self::BlockEachCombatIfAble
            | Self::MustBeBlockedIfAble
            | Self::MustBeBlockedByAllIfAble
            | Self::CantAttackSourceController
            | Self::CantAttackSourceControllerPlayerOnly
            | Self::CantAttackIfPowerGreaterThanSourceControllerHandSize
            | Self::SourceOpponentsCantAttackIfCastSpellThisTurn
            | Self::CantAttackUnlessOpponentDealtDamageThisTurn
            | Self::CantAttackUnlessDefendingPlayerPoisoned
            | Self::AttackOnlyAlone
            | Self::RequiresTwoOtherAttackers
            | Self::RequiresTwoOtherBlockers
            | Self::CantAttackSamePlayerThisTurn
            | Self::CantBlockSourceControllerCreatures
            | Self::CantAttackUnlessDefendingPlayerIsMonarch => {
                if schema_version < 6 {
                    return Err(invalid_rule(
                        "Extended declaration evasion/restriction rules require schema version 6",
                    ));
                }
                Ok(())
            }
            Self::CantBeBlockedByPowerAtMost { .. } => {
                if schema_version < 6 {
                    return Err(invalid_rule(
                        "Power-bound block evasion requires schema version 6",
                    ));
                }
                Ok(())
            }
            Self::CantBeBlockedByColor { color }
            | Self::CantBeBlockedExceptArtifactOrColor { color } => {
                if schema_version < 6 || *color == ManaColor::Colorless {
                    return Err(invalid_rule(
                        "Color-qualified block evasion requires schema version 6 and a non-colorless color",
                    ));
                }
                Ok(())
            }
            Self::BlockOnly { allow } => {
                allow.validate()?;
                if schema_version < 6
                    || allow.zones != [Zone::Battlefield]
                    || !allow.types_all.contains(&CardType::Creature)
                {
                    return Err(invalid_rule(
                        "Block-only restriction requires schema version 6 and a battlefield creature predicate",
                    ));
                }
                Ok(())
            }
            Self::Landwalk { land_type } => {
                if schema_version < 6 || land_type.trim().is_empty() {
                    return Err(invalid_rule(
                        "Landwalk requires schema version 6 and a non-empty land type",
                    ));
                }
                Ok(())
            }
            Self::BlockCap { maximum } => {
                if schema_version < 6 || *maximum == 0 {
                    return Err(invalid_rule(
                        "Block cap requires schema version 6 and a positive limit",
                    ));
                }
                Ok(())
            }
            Self::MinimumBlockers { minimum } => {
                if schema_version < 6 || *minimum < 2 {
                    return Err(invalid_rule(
                        "Minimum blockers requires schema version 6 and a threshold of at least 2",
                    ));
                }
                Ok(())
            }
            Self::AdditionalBlockCapacity { count } => {
                if schema_version < 6 || *count == 0 {
                    return Err(invalid_rule(
                        "Additional block capacity requires schema version 6 and a positive count",
                    ));
                }
                Ok(())
            }
            Self::CantBlockPowerGreater => {
                if schema_version < 6 {
                    return Err(invalid_rule(
                        "Source-relative block prohibition requires schema version 6",
                    ));
                }
                Ok(())
            }
            Self::CantBlockMatching { predicate } => {
                predicate.validate()?;
                if schema_version < 6
                    || predicate.zones != [Zone::Battlefield]
                    || !predicate.types_all.contains(&CardType::Creature)
                {
                    return Err(invalid_rule(
                        "Filtered block prohibition requires schema version 6 and a battlefield creature predicate",
                    ));
                }
                Ok(())
            }
            Self::CantBeBlockedForDefendingPlayer { condition } => {
                if schema_version < 6
                    || match condition {
                        DefendingPlayerEvasion::ControlsFewerSharingCreatureType { minimum } => {
                            *minimum == 0
                        }
                        DefendingPlayerEvasion::HasCounter { counter } => {
                            !np_game_types::counter::PlayerCounterName::is_valid_canonical_name(
                                counter.as_str(),
                            )
                        }
                        _ => false,
                    }
                {
                    return Err(invalid_rule("invalid defending-player evasion condition"));
                }
                Ok(())
            }
            Self::CantBeBlockedWhileDefendingPlayerControls {
                predicates_any,
                minimum,
                blocker_filter,
            } => {
                if schema_version < 6 || predicates_any.is_empty() || *minimum == 0 {
                    return Err(invalid_rule(
                        "Defending-player conditional block evasion requires schema version 6, a non-empty predicate list, and positive minimum",
                    ));
                }
                for predicate in predicates_any {
                    predicate.validate()?;
                    if predicate.zones != [Zone::Battlefield] {
                        return Err(invalid_rule(
                            "Defending-player conditional block evasion predicates must target battlefield",
                        ));
                    }
                }
                if let Some(filter) = blocker_filter {
                    filter.validate()?;
                    if filter.zones != [Zone::Battlefield]
                        || !filter.types_all.contains(&CardType::Creature)
                    {
                        return Err(invalid_rule(
                            "Defending-player conditional blocker filter must target battlefield creatures",
                        ));
                    }
                }
                Ok(())
            }
            Self::CantBeBlockedBy { predicate } => {
                predicate.validate()?;
                if schema_version < 6
                    || predicate.zones != [Zone::Battlefield]
                    || !predicate.types_all.contains(&CardType::Creature)
                {
                    return Err(invalid_rule(
                        "Blocker filter evasion requires schema version 6 and a battlefield creature predicate",
                    ));
                }
                Ok(())
            }
            Self::CantBeBlockedExcept { allow } => {
                allow.validate()?;
                let creature = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                };
                let subtype = allow.subtypes_any.len() == 1
                    && *allow
                        == (ObjectPredicate {
                            subtypes_any: allow.subtypes_any.clone(),
                            ..creature.clone()
                        });
                let haste = schema_version >= 6
                    && *allow
                        == (ObjectPredicate {
                            keywords_all: vec![Keyword::Haste],
                            ..creature.clone()
                        });
                let defender = schema_version >= 6
                    && *allow
                        == (ObjectPredicate {
                            keywords_all: vec![Keyword::Defender],
                            ..creature.clone()
                        });
                let power_at_most = schema_version >= 6
                    && matches!(allow.power, Some(PowerBound::AtMost(_)))
                    && *allow
                        == (ObjectPredicate {
                            power: allow.power,
                            ..creature
                        });
                if !(subtype || haste || defender || power_at_most) {
                    return Err(invalid_rule(
                        "The admitted exception is one current creature subtype, haste, defender, or a power upper bound",
                    ));
                }
                Ok(())
            }
            Self::CantAttackUnlessControllerHasCreature { .. }
            | Self::CantAttackOrBlockUnlessPowerAtLeast { .. } => {
                if schema_version < 6 {
                    return Err(invalid_rule(
                        "source power participation requires schema version 6",
                    ));
                }
                Ok(())
            }
            Self::CantAttackOrBlockUnless {
                other_creatures,
                minimum,
            } => {
                let predicate = &other_creatures.predicate;
                other_creatures.validate()?;
                if schema_version < 6
                    || *minimum != 1
                    || other_creatures.domain != QueryDomain::Battlefield
                    || other_creatures.reduction != QueryReduction::Count
                    || !matches!(predicate.power, Some(PowerBound::AtLeast(_)))
                    || *predicate
                        != (ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_any: vec![CardType::Creature],
                            power: predicate.power,
                            exclude_source: true,
                            ..ObjectPredicate::default()
                        })
                {
                    return Err(invalid_rule(
                        "Declaration condition requires one exact other controlled creature power bound",
                    ));
                }
                Ok(())
            }
            Self::CantAttackUnlessDefendingPlayerControls {
                predicates_any,
                minimum,
                maximum,
            } => {
                if schema_version < 6 {
                    return Err(invalid_rule(
                        "Defending-player attack-unless restriction requires schema version 6",
                    ));
                }
                if predicates_any.is_empty() {
                    return Err(invalid_rule(
                        "Defending-player attack-unless restriction requires at least one predicate",
                    ));
                }
                if *minimum == 0 && maximum.is_none() {
                    return Err(invalid_rule(
                        "Defending-player attack-unless restriction requires a positive minimum or a maximum bound",
                    ));
                }
                if let Some(max) = maximum
                    && *max < *minimum
                {
                    return Err(invalid_rule(
                        "Defending-player attack-unless maximum cannot be less than minimum",
                    ));
                }
                for predicate in predicates_any {
                    predicate.validate()?;
                    if predicate.zones != [Zone::Battlefield] {
                        return Err(invalid_rule(
                            "Defending-player attack-unless predicates must target the battlefield",
                        ));
                    }
                    if predicate.controller == ControllerRelation::Opponent {
                        return Err(invalid_rule(
                            "Defending-player attack-unless predicates cannot require Opponent controller relation",
                        ));
                    }
                }
                Ok(())
            }
            Self::MaxAttackersAgainstSourceController { maximum } => {
                if schema_version < 6 || *maximum == 0 {
                    return Err(invalid_rule(
                        "Maximum attackers against source controller requires schema version 6 and a positive limit",
                    ));
                }
                Ok(())
            }
            Self::RequiresMatchingCompanionAttacker { predicate, minimum } => {
                if schema_version < 6 || *minimum == 0 {
                    return Err(invalid_rule(
                        "Matching companion attacker requirement requires schema version 6 and a positive minimum",
                    ));
                }
                predicate.validate()?;
                if predicate.zones != [Zone::Battlefield]
                    || !predicate.types_all.contains(&CardType::Creature)
                {
                    return Err(invalid_rule(
                        "Matching companion attacker predicate must target battlefield creatures",
                    ));
                }
                Ok(())
            }
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BandQuality {
    Legendary,
    Nonlegendary,
    Color(ManaColor),
    CreatureSubtype(String),
    Keyword(Keyword),
}

/// Return the canonical basic land subtype name for a basic landwalk keyword.
pub const fn basic_landwalk_type(keyword: Keyword) -> Option<&'static str> {
    match keyword {
        Keyword::Plainswalk => Some("Plains"),
        Keyword::Islandwalk => Some("Island"),
        Keyword::Swampwalk => Some("Swamp"),
        Keyword::Mountainwalk => Some("Mountain"),
        Keyword::Forestwalk => Some("Forest"),
        _ => None,
    }
}

fn invalid_rule(message: &str) -> Error {
    Error::new(ErrorCode::InvalidArtifact, message)
}
