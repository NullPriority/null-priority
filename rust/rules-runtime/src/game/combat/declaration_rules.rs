//! Typed declaration restrictions and shared evasion matrix evaluated against current combat pairs.

use super::constraints::{Edge, Requirement};
use super::protection::{ProtectionSource, hexproof_from_blocks, protected_from};
use super::{AttackRecipient, AttackedPermanentKind};
use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardType, ControllerRelation, Keyword, ManaColor,
    ObjectPredicate, PowerBound,
};
use crate::game::layers::{
    CharacteristicFacts, CharacteristicRead, MatchContext, ReadStage, matches,
    predicates::matches_with_state, read_quantity_wide,
};
use crate::game::state::{ObjectRef, SeatId, Zone};
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

/// Minimum number of blockers required to legally block a creature with menace (CR 702.111b).
pub const MENACE_MIN_BLOCKERS: usize = 2;

/// Whether the assigned blocker count satisfies menace for this attacker.
pub fn menace_satisfied(attacker: &CharacteristicFacts, blocker_count: usize) -> bool {
    !attacker.has_keyword(Keyword::Menace) || blocker_count == 0 || blocker_count >= MENACE_MIN_BLOCKERS
}

/// Tightest positive blocker cap granted on `attacker` (e.g. "can't be blocked by more than one creature").
pub fn blocker_count_cap(attacker: &CharacteristicFacts) -> Option<u16> {
    attacker
        .declaration_rules
        .iter()
        .filter_map(|rule| match rule {
            DeclarationRestriction::BlockCap { maximum } => Some(*maximum),
            _ => None,
        })
        .min()
}

/// Minimum number of blockers required to legally block `attacker` when blocked (CR 509.1b / CR 702.111b).
pub fn minimum_blockers(attacker: &CharacteristicFacts) -> Option<u16> {
    let mut min: Option<u16> = attacker
        .has_keyword(Keyword::Menace)
        .then_some(MENACE_MIN_BLOCKERS as u16);
    for rule in &attacker.declaration_rules {
        if let DeclarationRestriction::MinimumBlockers { minimum } = rule {
            min = Some(min.map_or(*minimum, |current| current.max(*minimum)));
        }
    }
    min
}

/// Whether the assigned blocker count satisfies menace, any minimum-blocker rule, and any block cap for `attacker`.
pub fn blocker_count_satisfied(attacker: &CharacteristicFacts, blocker_count: usize) -> bool {
    let min_ok = blocker_count == 0
        || minimum_blockers(attacker)
            .is_none_or(|minimum| blocker_count >= usize::from(minimum));
    min_ok
        && blocker_count_cap(attacker)
            .is_none_or(|maximum| blocker_count <= usize::from(maximum))
}

/// Whether `attacker` must be blocked by all creatures able to block it (CR 509.1c).
pub fn must_be_blocked_by_all(attacker: &CharacteristicFacts) -> bool {
    attacker
        .declaration_rules
        .contains(&DeclarationRestriction::MustBeBlockedByAllIfAble)
}

/// Build one independent CR 509.1c requirement per eligible blocker edge targeting `attacker`.
pub fn must_be_blocked_by_all_requirements(
    attacker: ObjectRef,
    edges: impl IntoIterator<Item = Edge<ObjectRef>>,
) -> Vec<Requirement<ObjectRef>> {
    edges
        .into_iter()
        .filter(|edge| edge.opponent == attacker)
        .map(|edge| Requirement {
            acceptable: BTreeSet::from([edge]),
        })
        .collect()
}

/// Whether `attacker`'s `CantAttackSourceController` rule forbids attacking `recipient`
/// when the granting source is controlled by `source_controller` (CR 508.1d).
pub fn forbids_attacking_source_controller(
    attacker: &CharacteristicFacts,
    source_controller: SeatId,
    recipient: AttackRecipient,
) -> bool {
    if !attacker
        .declaration_rules
        .contains(&DeclarationRestriction::CantAttackSourceController)
        || recipient.defending_player() != source_controller
    {
        return false;
    }
    matches!(recipient, AttackRecipient::Player(_))
        || matches!(
            recipient,
            AttackRecipient::Object(object)
                if object.permanent.kind == AttackedPermanentKind::Planeswalker
        )
}

/// Whether `attacker`'s `CantAttackSourceControllerPlayerOnly` rule forbids
/// attacking `recipient` when the granting source is controlled by
/// `source_controller` (player only; planeswalkers are unaffected).
pub fn forbids_attacking_source_controller_player_only(
    attacker: &CharacteristicFacts,
    source_controller: SeatId,
    recipient: AttackRecipient,
) -> bool {
    attacker
        .declaration_rules
        .contains(&DeclarationRestriction::CantAttackSourceControllerPlayerOnly)
        && recipient == AttackRecipient::Player(source_controller)
}

/// Maximum number of attackers `blocker` may be declared blocking (`None` = unlimited).
pub fn blocker_capacity(blocker: &CharacteristicFacts) -> Option<u16> {
    let mut extra: u16 = 0;
    for rule in &blocker.declaration_rules {
        match rule {
            DeclarationRestriction::UnlimitedBlockCapacity => return None,
            DeclarationRestriction::AdditionalBlockCapacity { count } => {
                extra = extra.saturating_add(*count);
            }
            _ => {}
        }
    }
    Some(1u16.saturating_add(extra))
}

/// Specific reason a candidate blocker cannot legally block an attacker.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum BlockRejection {
    CantBlock,
    BlockOnly,
    CantBeBlocked,
    CantBeBlockedBy,
    CantBeBlockedExcept,
    CantBeBlockedByColor(ManaColor),
    CantBeBlockedExceptArtifactOrColor(ManaColor),
    CantBeBlockedByPowerAtMost(i32),
    CantBeBlockedByPowerLess,
    Flying,
    Shadow,
    Horsemanship,
    Fear,
    Intimidate,
    Skulk,
    Landwalk(String),
    Protection,
    SourceRestriction,
}

/// Input bundle for evaluating one attacker/blocker pair against the shared evasion matrix.
pub struct BlockPairInput<'a> {
    pub attacker: &'a CharacteristicFacts,
    pub blocker: &'a CharacteristicFacts,
    pub attacker_abilities: &'a [AbilityDefinition],
    pub defender_land_subtypes: &'a BTreeSet<String>,
}

/// Public defender facts checked at the moment blocker edges are built.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DefendingPlayerEvasion {
    HasCounter { counter: crate::game::state::PlayerCounterName },
    IsMonarch,
    ControlsMostCreatures,
    ControlsFewerSharingCreatureType { minimum: u32 },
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
    IgnoreBasicLandwalk { keyword: Keyword },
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
    CanAttackWithDefenderIfPower { minimum: i32, controlled: bool },
    CanAttackWithDefenderIfEnchantedOrEquipped,
    CanAttackAsThoughHaste,
    /// Only admitted as the operand of a targeted resolution grant.
    SourceBlockPair { required: bool },
    /// Resolved target-side rule bound to the source incarnation for this turn.
    BoundBlockPair { attacker: ObjectRef, required: bool },
    /// Resolving instruction captures its own controller as the required player.
    AttackResolvingControllerIfAble,
    /// One CR 508.1d requirement, bound to a player for this turn.
    BoundAttackPlayer { defender: SeatId },

    AttackOnlyAlone,
    RequiresTwoOtherAttackers,
    RequiresTwoOtherBlockers,
    CantAttackSamePlayerThisTurn,
    CantBlockSourceControllerCreatures,
    MaxTotalAttackers { maximum: u16 },
    MaxTotalBlockers { maximum: u16 },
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
    CantAttackOrBlockUnlessPowerAtLeast { minimum: i32 },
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
    AttackOnlyIfMorePermanents { card_type: CardType },
    BlockOnlyIfMorePermanents { card_type: CardType },
    CantBeBlockedForDefendingPlayer { condition: DefendingPlayerEvasion },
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
                    return Err(invalid_rule("expected a basic landwalk permission in schema 6"));
                }
                Ok(())
            }
            Self::AttackResolvingControllerIfAble | Self::BoundAttackPlayer { .. } =>
                Err(invalid_rule("directed attacking requires a resolving grant and a then-bound player")),
            Self::SourceBlockPair { .. } | Self::BoundBlockPair { .. } => Err(invalid_rule(
                "directed blocking is legal only as a targeted temporary resolution grant",
            )),
            Self::MaxTotalAttackers { maximum } | Self::MaxTotalBlockers { maximum } => {
                if schema_version != 6 || !matches!(*maximum, 1 | 2) {
                    return Err(invalid_rule("total declaration caps require schema 6 and a maximum of one or two"));
                }
                Ok(())
            }
            Self::CanAttackWithDefenderIfPower { minimum, .. } if *minimum < 0 => {
                Err(invalid_rule("defender permission requires nonnegative power"))
            }
            Self::CantBlock | Self::CantBeBlocked => Ok(()),
            Self::CantTransform if schema_version == 6 => Ok(()),
            Self::CantTransform => Err(invalid_rule("transform prohibition requires schema version 6")),
            Self::AttackOnlyIfMorePermanents { card_type } | Self::BlockOnlyIfMorePermanents { card_type } => {
                if schema_version != 6 || !matches!(card_type, CardType::Land | CardType::Creature) {
                    return Err(invalid_rule("participant count comparison requires schema 6 and land or creature"));
                }
                Ok(())
            }
            Self::CantBeBlockedByLessThanGrantSourcePower => {
                if schema_version != 6 {
                    return Err(invalid_rule("source-power block prohibition requires schema 6"));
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
                if schema_version < 6 || match condition {
                    DefendingPlayerEvasion::ControlsFewerSharingCreatureType { minimum } => *minimum == 0,
                    DefendingPlayerEvasion::HasCounter { counter } => {
                        !crate::game::state::PlayerCounterName::is_valid_canonical_name(counter.as_str())
                    }
                    _ => false,
                } {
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
                    && *allow == (ObjectPredicate {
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
                    return Err(invalid_rule("source power participation requires schema version 6"));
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

/// Test a creature's own participation before any edges enter a declaration.
/// Losing the qualifying board presence later does not remove a declared member.
pub(super) fn allows_own_declaration(
    read: &CharacteristicRead<'_>,
    creature: &CharacteristicFacts,
) -> Result<bool, Error> {
    for rule in &creature.declaration_rules {
        if let DeclarationRestriction::CantAttackOrBlockUnlessPowerAtLeast { minimum } = rule
            && !creature.power.is_some_and(|power| power >= *minimum)
        {
            return Ok(false);
        }
        if let DeclarationRestriction::CantAttackOrBlockUnless {
            other_creatures,
            minimum,
        } = rule
        {
            let seats = MatchContext {
                controller: creature.controller,
                source: Some(creature.reference),
            };
            let count = read_quantity_wide(
                read.state(),
                read.catalog(),
                other_creatures,
                seats,
                ReadStage::Complete,
            )?;
            if !count.is_some_and(|count| count >= i64::from(*minimum)) {
                return Ok(false);
            }
        }
        if matches!(
            rule,
            DeclarationRestriction::CantAttackUnlessOpponentDealtDamageThisTurn
        ) && !crate::game::events::opponent_dealt_damage_this_turn(
            read.state(),
            creature.controller,
        )? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn current_defender_permission(
    read: &CharacteristicRead<'_>,
    creature: &CharacteristicFacts,
) -> Result<bool, Error> {
    for rule in &creature.declaration_rules {
        match rule {
            DeclarationRestriction::CanAttackWithDefenderIfPower { minimum, controlled } => {
                if creature.power.is_some_and(|power| power >= *minimum) {
                    return Ok(true);
                }
                if *controlled {
                    for card in read.state().battlefield().filter(|card| {
                        !card.phased_out && card.controller == creature.controller
                            && card.reference() != creature.reference
                    }) {
                        if read.current(card.reference())?.is_some_and(|other| {
                            other.has_type(CardType::Creature)
                                && other.power.is_some_and(|power| power >= *minimum)
                        }) {
                            return Ok(true);
                        }
                    }
                }
            }
            DeclarationRestriction::CanAttackWithDefenderIfEnchantedOrEquipped => {
                let card = read.state().object(creature.reference)?;
                let (equipped, enchanted, _) = crate::game::layers::predicates::attachment_flags(
                    read.state(), read.catalog(), card,
                );
                if enchanted || equipped {
                    return Ok(true);
                }
            }
            _ => {}
        }
    }
    Ok(false)
}

fn attacker_self_blocked(creature: &CharacteristicFacts, conditional_permission: bool) -> bool {
    let defender_blocks = creature.has_keyword(Keyword::Defender)
        && !conditional_permission
        && !creature
            .declaration_rules
            .contains(&DeclarationRestriction::CanAttackWithDefender);
    defender_blocks
        || creature
            .declaration_rules
            .contains(&DeclarationRestriction::CantAttack)
        || creature
            .declaration_rules
            .contains(&DeclarationRestriction::CantAttackOrBlock)
}

/// Test whether a creature may be declared as an attacker under its own restrictions.
pub(super) fn attacker_allows_own_declaration(
    read: &CharacteristicRead<'_>,
    creature: &CharacteristicFacts,
) -> Result<bool, Error> {
    let permission = creature.has_keyword(Keyword::Defender)
        && current_defender_permission(read, creature)?;
    if attacker_self_blocked(creature, permission) {
        return Ok(false);
    }
    for rule in &creature.declaration_rules {
        let DeclarationRestriction::CantAttackUnlessControllerHasCreature {
            stat, exclude_source,
        } = rule else { continue };
        let mut eligible = false;
        for card in read.state().battlefield().filter(|card|
            !card.phased_out && !(*exclude_source && card.reference() == creature.reference))
        {
            let Some(facts) = read.current(card.reference())? else { continue };
            if facts.controller != creature.controller || !facts.has_type(CardType::Creature) {
                continue;
            }
            eligible = match *stat {
                ControllerCreatureStatRequirement::MinimumPower { minimum } =>
                    facts.power.is_some_and(|power| power >= minimum),
                ControllerCreatureStatRequirement::ExactPowerToughness { power, toughness } =>
                    facts.power == Some(power) && facts.toughness == Some(toughness),
            };
            if eligible {
                break;
            }
        }
        if !eligible {
            return Ok(false);
        }
    }
    allows_own_declaration(read, creature)
}

pub(super) fn controls_more_permanents(
    read: &CharacteristicRead<'_>, controller: SeatId, other: SeatId, card_type: CardType,
) -> Result<bool, Error> {
    let mut counts = [0usize; 2];
    for card in read.state().battlefield().filter(|card| {
        !card.phased_out && (card.controller == controller || card.controller == other)
    }) {
        if let Some(facts) = read.current(card.reference())? && facts.has_type(card_type) {
            counts[usize::from(facts.controller != controller)] += 1;
        }
    }
    Ok(counts[0] > counts[1])
}

/// Test whether `attacker`'s `CantAttackUnlessDefendingPlayerControls` rules permit
/// attacking a recipient defended by `defender` (CR 508.1d).
/// Each unphased battlefield permanent controlled by `defender` is counted at most once
/// per rule when it matches any predicate in `predicates_any`.
pub(super) fn allows_attacking_defender(
    read: &CharacteristicRead<'_>,
    attacker: &CharacteristicFacts,
    defender: SeatId,
) -> Result<bool, Error> {
    for rule in &attacker.declaration_rules {
        match rule {
            DeclarationRestriction::AttackOnlyIfMorePermanents { card_type } => {
                if !controls_more_permanents(read, attacker.controller, defender, *card_type)? {
                    return Ok(false);
                }
            }
            DeclarationRestriction::CantAttackUnlessDefendingPlayerPoisoned => {
                if read.state().player_poison(defender)? == 0 {
                    return Ok(false);
                }
            }
            DeclarationRestriction::CantAttackUnlessDefendingPlayerIsMonarch => {
                if read.state().monarch() != Some(defender) {
                    return Ok(false);
                }
            }
            _ => {}
        }
    }
    let rules: Vec<_> = attacker
        .declaration_rules
        .iter()
        .filter_map(|rule| match rule {
            DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                predicates_any,
                minimum,
                maximum,
            } => Some((predicates_any.as_slice(), *minimum, *maximum)),
            _ => None,
        })
        .collect();
    if rules.is_empty() {
        return Ok(true);
    }
    let state = read.state();
    let catalog = read.catalog();
    let context = MatchContext {
        controller: defender,
        source: Some(attacker.reference),
    };
    let mut counts = vec![0u32; rules.len()];
    for card in state
        .battlefield()
        .filter(|card| card.controller == defender && !card.phased_out)
    {
        let Some(facts) = read.current(card.reference())? else {
            continue;
        };
        for (idx, (predicates_any, _, _)) in rules.iter().enumerate() {
            if predicates_any.iter().any(|predicate| {
                matches_with_state(state, catalog, card, &facts, predicate, context)
            }) {
                counts[idx] = counts[idx].saturating_add(1);
            }
        }
    }
    for (idx, (_, minimum, maximum)) in rules.iter().enumerate() {
        let count = counts[idx];
        if count < *minimum || maximum.is_some_and(|max| count > max) {
            return Ok(false);
        }
    }
    Ok(true)
}

/// Test whether a creature may be declared as a blocker under its own restrictions.
pub(super) fn blocker_allows_own_declaration(
    read: &CharacteristicRead<'_>,
    creature: &CharacteristicFacts,
) -> Result<bool, Error> {
    if creature
        .declaration_rules
        .contains(&DeclarationRestriction::CantBlock)
        || creature
            .declaration_rules
            .contains(&DeclarationRestriction::CantAttackOrBlock)
    {
        return Ok(false);
    }
    allows_own_declaration(read, creature)
}

/// Whether this attacker requires another declared attacker alongside it.
pub(super) fn requires_another_attacker(creature: &CharacteristicFacts) -> bool {
    creature
        .declaration_rules
        .contains(&DeclarationRestriction::RequiresAnotherAttacker)
}

/// Whether this blocker requires another declared blocker alongside it (CR 509.1b).
pub(super) fn requires_another_blocker(creature: &CharacteristicFacts) -> bool {
    creature
        .declaration_rules
        .contains(&DeclarationRestriction::RequiresAnotherBlocker)
}

#[derive(Default)]
pub(super) struct DefenderLandQualities {
    artifact: bool,
    legendary: bool,
    nonbasic: bool,
    desert: bool,
    snow: bool,
    snow_forest: bool,
    snow_swamp: bool,
}

impl DefenderLandQualities {
    fn observe(&mut self, land: &CharacteristicFacts) {
        self.artifact |= land.has_type(CardType::Land) && land.has_type(CardType::Artifact);
        self.legendary |= land.legendary;
        self.nonbasic |= !land.basic;
        let subtype = |expected: &str| land.subtypes.iter().any(|ty| ty.eq_ignore_ascii_case(expected));
        self.desert |= subtype("desert");
        self.snow |= land.snow;
        self.snow_forest |= land.snow && subtype("forest");
        self.snow_swamp |= land.snow && subtype("swamp");
    }

    fn prevented_block(&self, attacker: &CharacteristicFacts) -> Option<BlockRejection> {
        [
            (Keyword::ArtifactLandwalk, self.artifact, "Artifact land"),
            (Keyword::LegendaryLandwalk, self.legendary, "Legendary land"),
            (Keyword::NonbasicLandwalk, self.nonbasic, "Nonbasic land"),
            (Keyword::Desertwalk, self.desert, "Desert"),
            (Keyword::SnowLandwalk, self.snow, "Snow land"),
            (Keyword::SnowForestwalk, self.snow_forest, "Snow Forest"),
            (Keyword::SnowSwampwalk, self.snow_swamp, "Snow Swamp"),
        ].into_iter().find_map(|(keyword, present, quality)| {
            (present && attacker.has_keyword(keyword)).then(|| BlockRejection::Landwalk(quality.into()))
        })
    }
}

/// Read current type, subtype and supertype facts from lands the defending player actually controls.
pub(super) fn defender_land_facts(
    read: &CharacteristicRead<'_>,
    defender: SeatId,
) -> Result<(BTreeSet<String>, DefenderLandQualities), Error> {
    let mut subtypes = BTreeSet::new();
    let mut qualities = DefenderLandQualities::default();
    for card in read
        .state()
        .battlefield()
        .filter(|card| card.controller == defender && !card.phased_out)
    {
        if let Some(facts) = read.current(card.reference())?
            && facts.has_type(CardType::Land)
        {
            qualities.observe(&facts);
            for subtype in facts.subtypes {
                subtypes.insert(subtype.to_ascii_lowercase());
            }
        }
    }
    Ok((subtypes, qualities))
}

/// Returns whether a creature currently has flying via either keyword or declaration grant.
pub fn has_flying(creature: &CharacteristicFacts) -> bool {
    creature.has_keyword(Keyword::Flying)
        || creature
            .declaration_rules
            .contains(&DeclarationRestriction::Flying)
}

/// Basic landwalk keyword mappings (CR 702.14).
const BASIC_LANDWALK_KEYWORDS: [(Keyword, &str, &str); 5] = [
    (Keyword::Plainswalk, "plains", "Plains"),
    (Keyword::Islandwalk, "island", "Island"),
    (Keyword::Swampwalk, "swamp", "Swamp"),
    (Keyword::Mountainwalk, "mountain", "Mountain"),
    (Keyword::Forestwalk, "forest", "Forest"),
];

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

/// Returns whether a creature currently has shadow (CR 702.28).
pub fn has_shadow(creature: &CharacteristicFacts) -> bool {
    creature.has_keyword(Keyword::Shadow)
        || creature
            .declaration_rules
            .contains(&DeclarationRestriction::Shadow)
}

/// Returns whether a creature currently has horsemanship (CR 702.31).
pub fn has_horsemanship(creature: &CharacteristicFacts) -> bool {
    creature.has_keyword(Keyword::Horsemanship)
        || creature
            .declaration_rules
            .contains(&DeclarationRestriction::Horsemanship)
}

/// Returns whether a creature currently has fear (CR 702.36).
pub fn has_fear(creature: &CharacteristicFacts) -> bool {
    creature.has_keyword(Keyword::Fear)
        || creature
            .declaration_rules
            .contains(&DeclarationRestriction::Fear)
}

/// Returns whether a creature currently has intimidate (CR 702.13).
pub fn has_intimidate(creature: &CharacteristicFacts) -> bool {
    creature.has_keyword(Keyword::Intimidate)
        || creature
            .declaration_rules
            .contains(&DeclarationRestriction::Intimidate)
}

/// Returns whether a creature currently has skulk (CR 702.118).
pub fn has_skulk(creature: &CharacteristicFacts) -> bool {
    creature.has_keyword(Keyword::Skulk)
        || creature
            .declaration_rules
            .contains(&DeclarationRestriction::Skulk)
}

/// Returns whether a creature currently has flanking (CR 702.25).
pub fn has_flanking(creature: &CharacteristicFacts) -> bool {
    creature.has_keyword(Keyword::Flanking)
}

/// Count how many instances of flanking on `attacker` trigger against `blocker`
/// (CR 702.25a-b). Returns `0` when `blocker` also has flanking.
pub fn flanking_trigger_count(
    attacker: &CharacteristicFacts,
    blocker: &CharacteristicFacts,
) -> usize {
    if has_flanking(blocker) {
        return 0;
    }
    attacker
        .keywords
        .iter()
        .filter(|&&keyword| keyword == Keyword::Flanking)
        .count()
}

/// Returns whether a creature currently shares a non-colorless color with `other`.
fn shares_color(first: &CharacteristicFacts, second: &CharacteristicFacts) -> bool {
    first.colors.iter().any(|color| {
        *color != ManaColor::Colorless && second.colors.contains(color)
    })
}

/// CR 702.11d: color-qualified hexproof gates targeting by opposing spells/abilities,
/// not blocking under DEBT. Exposed here so combat callers share one rules-accurate entry point.
#[allow(dead_code)]
pub fn hexproof_from_blocks_targeting(
    target: &CharacteristicFacts,
    source: &CharacteristicFacts,
) -> Result<bool, Error> {
    hexproof_from_blocks(
        &target.hexproof_from,
        target.controller,
        source.controller,
        Some(ProtectionSource::from_facts(source)),
    )
}

/// Evaluate the shared evasion and declaration-restriction matrix for one attacker/blocker pair.
/// Returns `None` when no evasion/declaration restriction prevents blocking.
pub fn block_evasion_rejection(
    attacker: &CharacteristicFacts,
    blocker: &CharacteristicFacts,
    defender_land_subtypes: &BTreeSet<String>,
) -> Option<BlockRejection> {
    if blocker
        .declaration_rules
        .contains(&DeclarationRestriction::CantBlock)
        || blocker
            .declaration_rules
            .contains(&DeclarationRestriction::CantAttackOrBlock)
    {
        return Some(BlockRejection::CantBlock);
    }
    for rule in &blocker.declaration_rules {
        match rule {
            DeclarationRestriction::BoundBlockPair { attacker: source, required: false }
                if *source == attacker.reference =>
            {
                return Some(BlockRejection::CantBlock);
            }
            DeclarationRestriction::CantBlockMatching { predicate }
                if matches(
                    attacker,
                    predicate,
                    MatchContext {
                        controller: blocker.controller,
                        source: Some(blocker.reference),
                    },
                ) =>
            {
                return Some(BlockRejection::CantBlock);
            }
            DeclarationRestriction::CantBlockPowerGreater => {
                if let (Some(attacker_power), Some(blocker_power)) = (attacker.power, blocker.power)
                    && attacker_power > blocker_power
                {
                    return Some(BlockRejection::CantBlock);
                }
            }
            _ => {}
        }
        if let DeclarationRestriction::BlockOnly { allow } = rule
            && !matches(
                attacker,
                allow,
                MatchContext {
                    controller: blocker.controller,
                    source: Some(blocker.reference),
                },
            )
        {
            return Some(BlockRejection::BlockOnly);
        }
    }
    let permissions = &blocker.declaration_rules;
    let dragon_reach = permissions.contains(&DeclarationRestriction::ReachAgainstDragons)
        && (attacker.all_creature_types
            || attacker.subtypes.iter().any(|s| s.eq_ignore_ascii_case("dragon")));
    if has_flying(attacker) && !(has_flying(blocker) || blocker.has_keyword(Keyword::Reach) || dragon_reach) {
        return Some(BlockRejection::Flying);
    }
    // The optional assumption only bridges a nonshadow blocker to a shadow attacker.
    if has_shadow(attacker) != has_shadow(blocker)
        && !(has_shadow(attacker) && permissions.contains(&DeclarationRestriction::CanBlockShadow))
    {
        return Some(BlockRejection::Shadow);
    }
    if has_horsemanship(attacker) && !has_horsemanship(blocker) {
        return Some(BlockRejection::Horsemanship);
    }
    if has_fear(attacker)
        && !blocker.has_type(CardType::Artifact)
        && !blocker.colors.contains(&ManaColor::Black)
    {
        return Some(BlockRejection::Fear);
    }
    if has_intimidate(attacker)
        && !blocker.has_type(CardType::Artifact)
        && !shares_color(attacker, blocker)
    {
        return Some(BlockRejection::Intimidate);
    }
    if has_skulk(attacker)
        && let (Some(attacker_power), Some(blocker_power)) = (attacker.power, blocker.power)
        && blocker_power > attacker_power
    {
        return Some(BlockRejection::Skulk);
    }
    let ignores_landwalk = |land_type: &str| {
        permissions.iter().any(|rule| match rule {
            DeclarationRestriction::IgnoreLandwalk => true,
            DeclarationRestriction::IgnoreBasicLandwalk { keyword } => basic_landwalk_type(*keyword)
                .is_some_and(|name| name.eq_ignore_ascii_case(land_type)),
            _ => false,
        })
    };
    for &(keyword, subtype, label) in &BASIC_LANDWALK_KEYWORDS {
        if attacker.has_keyword(keyword) && defender_land_subtypes.contains(subtype)
            && !ignores_landwalk(subtype)
        {
            return Some(BlockRejection::Landwalk(label.to_owned()));
        }
    }
    for rule in &attacker.declaration_rules {
        match rule {
            DeclarationRestriction::CantAttack
            | DeclarationRestriction::CantBlock
            | DeclarationRestriction::CantAttackOrBlock
            | DeclarationRestriction::CantTransform
            | DeclarationRestriction::BlockOnly { .. }
            | DeclarationRestriction::CantAttackUnlessControllerHasCreature { .. }
            | DeclarationRestriction::CantAttackOrBlockUnlessPowerAtLeast { .. }
            | DeclarationRestriction::CantAttackOrBlockUnless { .. }
            | DeclarationRestriction::CantAttackUnlessDefendingPlayerControls { .. }
            | DeclarationRestriction::AttackOnlyIfMorePermanents { .. }
            | DeclarationRestriction::BlockOnlyIfMorePermanents { .. }
            | DeclarationRestriction::CantBeBlockedByLessThanGrantSourcePower
            | DeclarationRestriction::CantBlockMatching { .. }
            | DeclarationRestriction::CantBlockPowerGreater
            | DeclarationRestriction::CantBeBlockedWhileAttackingAlone
            | DeclarationRestriction::CantBeBlockedForDefendingPlayer { .. }
            | DeclarationRestriction::CantBeBlockedWhileDefendingPlayerControls { .. }
            | DeclarationRestriction::CanBlockTapped
            | DeclarationRestriction::CanBlockShadow
            | DeclarationRestriction::ReachAgainstDragons
            | DeclarationRestriction::IgnoreLandwalk
            | DeclarationRestriction::IgnoreBasicLandwalk { .. }
            | DeclarationRestriction::Flying
            | DeclarationRestriction::Shadow
            | DeclarationRestriction::Horsemanship
            | DeclarationRestriction::BlockCap { .. }
            | DeclarationRestriction::MinimumBlockers { .. }
            | DeclarationRestriction::AdditionalBlockCapacity { .. }
            | DeclarationRestriction::UnlimitedBlockCapacity
            | DeclarationRestriction::AssignCombatDamageUsingToughness
            | DeclarationRestriction::CanAttackWithDefender
            | DeclarationRestriction::CanAttackWithDefenderIfPower { .. }
            | DeclarationRestriction::CanAttackWithDefenderIfEnchantedOrEquipped
            | DeclarationRestriction::CanAttackAsThoughHaste
            | DeclarationRestriction::SourceBlockPair { .. }
            | DeclarationRestriction::BoundBlockPair { .. }
            | DeclarationRestriction::AttackResolvingControllerIfAble
            | DeclarationRestriction::BoundAttackPlayer { .. }
            | DeclarationRestriction::AttackOnlyAlone
            | DeclarationRestriction::RequiresTwoOtherAttackers
            | DeclarationRestriction::RequiresTwoOtherBlockers
            | DeclarationRestriction::CantAttackSamePlayerThisTurn
            | DeclarationRestriction::CantBlockSourceControllerCreatures
            | DeclarationRestriction::MaxTotalAttackers { .. }
            | DeclarationRestriction::MaxTotalBlockers { .. }
            | DeclarationRestriction::RequiresAnotherAttacker
            | DeclarationRestriction::RequiresAnotherBlocker
            | DeclarationRestriction::AttackEachCombatIfAble
            | DeclarationRestriction::GoadedWithoutGoader
            | DeclarationRestriction::BlockEachCombatIfAble
            | DeclarationRestriction::MustBeBlockedIfAble
            | DeclarationRestriction::MustBeBlockedByAllIfAble
            | DeclarationRestriction::CantAttackSourceController
            | DeclarationRestriction::CantAttackSourceControllerPlayerOnly
            | DeclarationRestriction::MaxAttackersAgainstSourceController { .. }
            | DeclarationRestriction::CantAttackIfPowerGreaterThanSourceControllerHandSize
            | DeclarationRestriction::SourceOpponentsCantAttackIfCastSpellThisTurn
            | DeclarationRestriction::CantAttackUnlessOpponentDealtDamageThisTurn
            | DeclarationRestriction::CantAttackUnlessDefendingPlayerPoisoned
            | DeclarationRestriction::CantAttackUnlessDefendingPlayerIsMonarch
            | DeclarationRestriction::RequiresMatchingCompanionAttacker { .. } => {}
            DeclarationRestriction::CantBeBlocked => return Some(BlockRejection::CantBeBlocked),
            DeclarationRestriction::CantBeBlockedBy { predicate } => {
                if matches(
                    blocker,
                    predicate,
                    MatchContext {
                        controller: attacker.controller,
                        source: Some(attacker.reference),
                    },
                ) {
                    return Some(BlockRejection::CantBeBlockedBy);
                }
            }
            DeclarationRestriction::CantBeBlockedByColor { color } => {
                if blocker.colors.contains(color) {
                    return Some(BlockRejection::CantBeBlockedByColor(*color));
                }
            }
            DeclarationRestriction::CantBeBlockedExceptArtifactOrColor { color } => {
                if !blocker.has_type(CardType::Artifact) && !blocker.colors.contains(color) {
                    return Some(BlockRejection::CantBeBlockedExceptArtifactOrColor(*color));
                }
            }
            DeclarationRestriction::CantBeBlockedExcept { allow } => {
                if !matches(
                    blocker,
                    allow,
                    MatchContext {
                        controller: attacker.controller,
                        source: Some(attacker.reference),
                    },
                ) {
                    return Some(BlockRejection::CantBeBlockedExcept);
                }
            }
            DeclarationRestriction::CantBeBlockedByPowerAtMost { maximum } => {
                if blocker.power.is_some_and(|power| power <= *maximum) {
                    return Some(BlockRejection::CantBeBlockedByPowerAtMost(*maximum));
                }
            }
            DeclarationRestriction::Fear => {
                if !blocker.has_type(CardType::Artifact)
                    && !blocker.colors.contains(&ManaColor::Black)
                {
                    return Some(BlockRejection::Fear);
                }
            }
            DeclarationRestriction::Intimidate => {
                if !blocker.has_type(CardType::Artifact) && !shares_color(attacker, blocker) {
                    return Some(BlockRejection::Intimidate);
                }
            }
            DeclarationRestriction::Skulk | DeclarationRestriction::CantBeBlockedByPowerGreater => {
                if let (Some(attacker_power), Some(blocker_power)) = (attacker.power, blocker.power)
                    && blocker_power > attacker_power
                {
                    return Some(BlockRejection::Skulk);
                }
            }
            DeclarationRestriction::CantBeBlockedByPowerLess => {
                if let (Some(attacker_power), Some(blocker_power)) = (attacker.power, blocker.power)
                    && blocker_power < attacker_power
                {
                    return Some(BlockRejection::CantBeBlockedByPowerLess);
                }
            }
            DeclarationRestriction::Landwalk { land_type } => {
                if defender_land_subtypes.contains(&land_type.to_ascii_lowercase())
                    && !ignores_landwalk(land_type)
                {
                    return Some(BlockRejection::Landwalk(land_type.clone()));
                }
            }
        }
    }
    None
}

/// Full pair legality evaluation combining the shared evasion matrix,
/// protection (CR 702.16), and source-bound `AbilityKind::BlockerRestriction`.
/// Returns `Ok(None)` when legal, or `Ok(Some(reason))` when prevented.
pub fn evaluate_block_pair(input: &BlockPairInput<'_>) -> Result<Option<BlockRejection>, Error> {
    evaluate_block_pair_with_lands(input, &DefenderLandQualities::default())
}

pub(super) fn evaluate_block_pair_with_lands(
    input: &BlockPairInput<'_>, land_qualities: &DefenderLandQualities,
) -> Result<Option<BlockRejection>, Error> {
    if !input.blocker.declaration_rules.contains(&DeclarationRestriction::IgnoreLandwalk)
        && let Some(rejection) = land_qualities.prevented_block(input.attacker)
    {
        return Ok(Some(rejection));
    }
    if let Some(rejection) = block_evasion_rejection(
        input.attacker,
        input.blocker,
        input.defender_land_subtypes,
    ) {
        return Ok(Some(rejection));
    }
    let source = ProtectionSource::from_facts(input.blocker);
    if protected_from(&input.attacker.protection, Some(source))? {
        return Ok(Some(BlockRejection::Protection));
    }
    if input.attacker_abilities.iter().any(|ability| match &ability.kind {
        AbilityKind::BlockerRestriction { restriction } => matches(
            input.blocker,
            &restriction.predicate,
            MatchContext {
                controller: input.attacker.controller,
                source: Some(input.attacker.reference),
            },
        ),
        _ => false,
    }) {
        return Ok(Some(BlockRejection::SourceRestriction));
    }
    Ok(None)
}

/// Apply this to the already legal creature pair, prior to menace/group checking.
/// Source-bound original BlockerRestriction rows use the same facts and MatchContext.
pub fn allows_block_assignment(
    attacker: &CharacteristicFacts,
    blocker: &CharacteristicFacts,
) -> bool {
    let empty_lands = BTreeSet::new();
    block_evasion_rejection(attacker, blocker, &empty_lands).is_none()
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

    fn test_creature(
        id: u64,
        controller: u16,
        power: i32,
        colors: Vec<ManaColor>,
        types: Vec<CardType>,
        keywords: Vec<Keyword>,
        declaration_rules: Vec<DeclarationRestriction>,
    ) -> CharacteristicFacts {
        CharacteristicFacts {
            reference: crate::game::combat::test_obj(id, 1),
            zone: Zone::Battlefield,
            controller: SeatId(controller),
            name: format!("Creature {id}"),
            types,
            subtypes: Vec::new(),
            all_creature_types: false,
            basic: false,
            legendary: false,
            snow: false,
            world: false,
            colors,
            mana_value: None,
            power: Some(power),
            toughness: Some(2),
            keywords,
            protection: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            declaration_rules,
            band_qualities: Vec::new(),
        }
    }

    #[test]
    fn qualified_landwalk_requires_its_defender_land_and_keeps_the_general_override() {
        let blocker = test_creature(2, 1, 2, vec![], vec![CardType::Creature], vec![], vec![]);
        let mut snow_land = test_creature(3, 1, 0, vec![], vec![CardType::Land], vec![], vec![]);
        snow_land.basic = true;
        snow_land.snow = true;
        let mut forest = snow_land.clone();
        forest.snow = false;
        forest.subtypes = vec!["forest".into()];
        let mut swamp = forest.clone();
        swamp.subtypes = vec!["swamp".into()];
        let mut nonbasic = forest.clone();
        nonbasic.basic = false;
        let mut desert = nonbasic.clone();
        desert.subtypes = vec!["desert".into()];
        let mut snow_forest = forest.clone();
        snow_forest.snow = true;
        let mut snow_swamp = swamp.clone();
        snow_swamp.snow = true;
        for (keyword, qualifying, adjacent) in [
            (Keyword::SnowForestwalk, &snow_forest, &forest),
            (Keyword::SnowSwampwalk, &snow_swamp, &swamp),
            (Keyword::SnowLandwalk, &snow_land, &forest),
            (Keyword::NonbasicLandwalk, &nonbasic, &forest),
            (Keyword::Desertwalk, &desert, &nonbasic),
        ] {
            let attacker = test_creature(1, 0, 2, vec![], vec![CardType::Creature], vec![keyword], vec![]);
            let check = |blocker: &CharacteristicFacts, qualities| evaluate_block_pair_with_lands(
                &BlockPairInput { attacker: &attacker, blocker, attacker_abilities: &[],
                    defender_land_subtypes: &BTreeSet::new() },
                &qualities,
            ).unwrap();
            let mut qualities = DefenderLandQualities::default();
            qualities.observe(adjacent);
            if keyword != Keyword::SnowLandwalk {
                qualities.observe(&snow_land);
            }
            assert_eq!(check(&blocker, DefenderLandQualities { ..qualities }), None);
            qualities.observe(qualifying);
            assert!(matches!(check(&blocker, DefenderLandQualities { ..qualities }), Some(BlockRejection::Landwalk(_))));
            let mut ignores = blocker.clone();
            ignores.declaration_rules.push(DeclarationRestriction::IgnoreLandwalk);
            assert_eq!(check(&ignores, qualities), None);
        }
    }

    #[test]
    fn artifact_landwalk_checks_the_same_controlled_permanent_for_both_types() {
        let attacker = test_creature(1, 0, 2, vec![], vec![CardType::Creature],
            vec![Keyword::ArtifactLandwalk], vec![]);
        let mut blocker = test_creature(2, 1, 2, vec![], vec![CardType::Creature], vec![], vec![]);
        let land = test_creature(3, 1, 0, vec![], vec![CardType::Land], vec![], vec![]);
        let artifact = test_creature(4, 1, 0, vec![], vec![CardType::Artifact], vec![], vec![]);
        let mut artifact_land = land.clone();
        artifact_land.types.push(CardType::Artifact);
        let check = |blocker: &CharacteristicFacts, qualities| evaluate_block_pair_with_lands(
            &BlockPairInput { attacker: &attacker, blocker, attacker_abilities: &[],
                defender_land_subtypes: &BTreeSet::new() },
            &qualities,
        ).unwrap();

        let mut qualities = DefenderLandQualities::default();
        qualities.observe(&land);
        assert_eq!(check(&blocker, DefenderLandQualities { ..qualities }), None);
        qualities.observe(&artifact);
        assert_eq!(check(&blocker, DefenderLandQualities { ..qualities }), None);
        qualities.observe(&artifact_land);
        assert_eq!(check(&blocker, DefenderLandQualities { ..qualities }),
            Some(BlockRejection::Landwalk("Artifact land".into())));
        blocker.declaration_rules.push(DeclarationRestriction::IgnoreLandwalk);
        assert_eq!(check(&blocker, qualities), None);
    }


    #[test]
    fn legendary_landwalk_checks_supertype_and_only_general_evasion_override() {
        let attacker = test_creature(1, 0, 2, vec![], vec![CardType::Creature],
            vec![Keyword::LegendaryLandwalk], vec![]);
        let blocker = test_creature(2, 1, 2, vec![], vec![CardType::Creature], vec![],
            vec![DeclarationRestriction::IgnoreBasicLandwalk { keyword: Keyword::Islandwalk }]);
        let lands = BTreeSet::new();
        let check = |blocker: &CharacteristicFacts, legendary| evaluate_block_pair_with_lands(
            &BlockPairInput { attacker: &attacker, blocker, attacker_abilities: &[], defender_land_subtypes: &lands },
            &DefenderLandQualities { legendary, ..Default::default() },
        ).unwrap();
        assert_eq!(check(&blocker, false), None);
        assert!(matches!(check(&blocker, true), Some(BlockRejection::Landwalk(_))));
        let mut ignores = blocker;
        ignores.declaration_rules.push(DeclarationRestriction::IgnoreLandwalk);
        assert_eq!(check(&ignores, true), None);
    }

    #[test]
    fn as_though_block_permissions_preserve_other_evasion() {
        use DeclarationRestriction as Rule;
        let lands = BTreeSet::from(["island".to_string(), "swamp".to_string()]);
        let mut walker = test_creature(
            1, 0, 2, vec![], vec![CardType::Creature], vec![Keyword::Islandwalk], vec![],
        );
        let island = Rule::IgnoreBasicLandwalk { keyword: Keyword::Islandwalk };
        assert!(island.validate(5).is_err());
        assert!(Rule::IgnoreBasicLandwalk { keyword: Keyword::Flying }.validate(6).is_err());
        let mut blocker = test_creature(
            2, 1, 2, vec![], vec![CardType::Creature], vec![], vec![island],
        );
        assert_eq!(block_evasion_rejection(&walker, &blocker, &lands), None);
        walker.declaration_rules.push(Rule::Landwalk { land_type: "Swamp".into() });
        assert!(matches!(block_evasion_rejection(&walker, &blocker, &lands), Some(BlockRejection::Landwalk(_))));
        blocker.declaration_rules = vec![Rule::IgnoreLandwalk];
        assert_eq!(block_evasion_rejection(&walker, &blocker, &lands), None);
        walker.declaration_rules.push(Rule::Shadow);
        assert_eq!(block_evasion_rejection(&walker, &blocker, &lands), Some(BlockRejection::Shadow));
        blocker.declaration_rules.push(Rule::CanBlockShadow);
        assert_eq!(block_evasion_rejection(&walker, &blocker, &lands), None);
        walker.declaration_rules.push(Rule::Flying);
        blocker.declaration_rules.push(Rule::ReachAgainstDragons);
        assert_eq!(block_evasion_rejection(&walker, &blocker, &lands), Some(BlockRejection::Flying));
        walker.subtypes.push("Dragon".into());
        assert_eq!(block_evasion_rejection(&walker, &blocker, &lands), None);
        blocker.declaration_rules.push(Rule::CantBlock);
        assert_eq!(block_evasion_rejection(&walker, &blocker, &lands), Some(BlockRejection::CantBlock));
    }

    #[test]
    fn shared_evasion_matrix_covers_all_blocking_gates() {
        let flyer = test_creature(
            1, 0, 2, vec![ManaColor::White], vec![CardType::Creature], vec![Keyword::Flying], vec![],
        );
        let reach = test_creature(
            2, 1, 2, vec![ManaColor::Green], vec![CardType::Creature], vec![Keyword::Reach], vec![],
        );
        let ground = test_creature(
            3, 1, 2, vec![ManaColor::Green], vec![CardType::Creature], vec![], vec![],
        );
        let no_lands = BTreeSet::new();
        assert_eq!(block_evasion_rejection(&flyer, &ground, &no_lands), Some(BlockRejection::Flying));
        assert_eq!(block_evasion_rejection(&flyer, &reach, &no_lands), None);
        assert_eq!(block_evasion_rejection(&flyer, &flyer, &no_lands), None);

        let shadow_a = test_creature(
            4, 0, 2, vec![], vec![CardType::Creature], vec![], vec![DeclarationRestriction::Shadow],
        );
        let shadow_b = test_creature(
            5, 1, 2, vec![], vec![CardType::Creature], vec![], vec![DeclarationRestriction::Shadow],
        );
        assert_eq!(block_evasion_rejection(&shadow_a, &ground, &no_lands), Some(BlockRejection::Shadow));
        assert_eq!(block_evasion_rejection(&ground, &shadow_b, &no_lands), Some(BlockRejection::Shadow));
        assert_eq!(block_evasion_rejection(&shadow_a, &shadow_b, &no_lands), None);

        let horse_a = test_creature(
            6, 0, 2, vec![], vec![CardType::Creature], vec![], vec![DeclarationRestriction::Horsemanship],
        );
        let horse_b = test_creature(
            7, 1, 2, vec![], vec![CardType::Creature], vec![], vec![DeclarationRestriction::Horsemanship],
        );
        assert_eq!(block_evasion_rejection(&horse_a, &ground, &no_lands), Some(BlockRejection::Horsemanship));
        assert_eq!(block_evasion_rejection(&horse_a, &horse_b, &no_lands), None);
        assert_eq!(block_evasion_rejection(&ground, &horse_b, &no_lands), None);

        let fear = test_creature(
            8, 0, 2, vec![ManaColor::Black], vec![CardType::Creature], vec![], vec![DeclarationRestriction::Fear],
        );
        let black = test_creature(
            9, 1, 2, vec![ManaColor::Black], vec![CardType::Creature], vec![], vec![],
        );
        let artifact = test_creature(
            10, 1, 2, vec![], vec![CardType::Artifact, CardType::Creature], vec![], vec![],
        );
        assert_eq!(block_evasion_rejection(&fear, &ground, &no_lands), Some(BlockRejection::Fear));
        assert_eq!(block_evasion_rejection(&fear, &black, &no_lands), None);
        assert_eq!(block_evasion_rejection(&fear, &artifact, &no_lands), None);

        let intimidate = test_creature(
            11, 0, 2, vec![ManaColor::Red], vec![CardType::Creature], vec![], vec![DeclarationRestriction::Intimidate],
        );
        let red = test_creature(
            12, 1, 2, vec![ManaColor::Red], vec![CardType::Creature], vec![], vec![],
        );
        assert_eq!(block_evasion_rejection(&intimidate, &black, &no_lands), Some(BlockRejection::Intimidate));
        assert_eq!(block_evasion_rejection(&intimidate, &red, &no_lands), None);
        assert_eq!(block_evasion_rejection(&intimidate, &artifact, &no_lands), None);

        let skulk = test_creature(
            13, 0, 2, vec![], vec![CardType::Creature], vec![], vec![DeclarationRestriction::Skulk],
        );
        let big = test_creature(
            14, 1, 3, vec![], vec![CardType::Creature], vec![], vec![],
        );
        assert_eq!(block_evasion_rejection(&skulk, &big, &no_lands), Some(BlockRejection::Skulk));
        assert_eq!(block_evasion_rejection(&skulk, &ground, &no_lands), None);

        let swampwalk = test_creature(
            15, 0, 2, vec![], vec![CardType::Creature], vec![],
            vec![DeclarationRestriction::Landwalk { land_type: "Swamp".into() }],
        );
        let swamps = BTreeSet::from(["swamp".to_owned()]);
        assert_eq!(
            block_evasion_rejection(&swampwalk, &ground, &swamps),
            Some(BlockRejection::Landwalk("Swamp".into()))
        );
        assert_eq!(block_evasion_rejection(&swampwalk, &ground, &no_lands), None);

        let gingerbrute = test_creature(
            16, 0, 1, vec![], vec![CardType::Artifact, CardType::Creature], vec![Keyword::Haste],
            vec![DeclarationRestriction::CantBeBlockedExcept {
                allow: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    keywords_all: vec![Keyword::Haste],
                    ..ObjectPredicate::default()
                },
            }],
        );
        let hasty = test_creature(
            17, 1, 2, vec![], vec![CardType::Creature], vec![Keyword::Haste], vec![],
        );
        assert_eq!(block_evasion_rejection(&gingerbrute, &ground, &no_lands), Some(BlockRejection::CantBeBlockedExcept));
        assert_eq!(block_evasion_rejection(&gingerbrute, &hasty, &no_lands), None);

        let questing_beast = test_creature(
            18, 0, 4, vec![ManaColor::Green], vec![CardType::Creature], vec![],
            vec![DeclarationRestriction::CantBeBlockedByPowerAtMost { maximum: 2 }],
        );
        assert_eq!(
            block_evasion_rejection(&questing_beast, &ground, &no_lands),
            Some(BlockRejection::CantBeBlockedByPowerAtMost(2))
        );
        assert_eq!(block_evasion_rejection(&questing_beast, &big, &no_lands), None);

        let menace = test_creature(
            19, 0, 2, vec![], vec![CardType::Creature], vec![Keyword::Menace], vec![],
        );
        assert!(menace_satisfied(&menace, 0));
        assert!(!menace_satisfied(&menace, 1));
        assert!(menace_satisfied(&menace, 2));

        let cant_block = test_creature(
            20, 1, 2, vec![], vec![CardType::Creature], vec![], vec![DeclarationRestriction::CantBlock],
        );
        assert_eq!(block_evasion_rejection(&ground, &cant_block, &no_lands), Some(BlockRejection::CantBlock));

        let unblockable = test_creature(
            21, 0, 2, vec![], vec![CardType::Creature], vec![], vec![DeclarationRestriction::CantBeBlocked],
        );
        assert_eq!(block_evasion_rejection(&unblockable, &ground, &no_lands), Some(BlockRejection::CantBeBlocked));

        let no_green = test_creature(
            22, 0, 2, vec![ManaColor::Black], vec![CardType::Creature], vec![],
            vec![DeclarationRestriction::CantBeBlockedByColor { color: ManaColor::Green }],
        );
        assert_eq!(
            block_evasion_rejection(&no_green, &ground, &no_lands),
            Some(BlockRejection::CantBeBlockedByColor(ManaColor::Green))
        );
        assert_eq!(block_evasion_rejection(&no_green, &black, &no_lands), None);

        let only_artifact_or_red = test_creature(
            23, 0, 2, vec![ManaColor::Red], vec![CardType::Creature], vec![],
            vec![DeclarationRestriction::CantBeBlockedExceptArtifactOrColor { color: ManaColor::Red }],
        );
        assert_eq!(
            block_evasion_rejection(&only_artifact_or_red, &black, &no_lands),
            Some(BlockRejection::CantBeBlockedExceptArtifactOrColor(ManaColor::Red))
        );
        assert_eq!(block_evasion_rejection(&only_artifact_or_red, &red, &no_lands), None);
        assert_eq!(block_evasion_rejection(&only_artifact_or_red, &artifact, &no_lands), None);

        let block_flyers_only = test_creature(
            24, 1, 2, vec![ManaColor::Blue], vec![CardType::Creature], vec![Keyword::Reach],
            vec![DeclarationRestriction::BlockOnly {
                allow: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    keywords_all: vec![Keyword::Flying],
                    ..ObjectPredicate::default()
                },
            }],
        );
        assert_eq!(
            block_evasion_rejection(&ground, &block_flyers_only, &no_lands),
            Some(BlockRejection::BlockOnly)
        );
        assert_eq!(block_evasion_rejection(&flyer, &block_flyers_only, &no_lands), None);

        let power_greater = test_creature(
            25, 0, 2, vec![], vec![CardType::Creature], vec![],
            vec![DeclarationRestriction::CantBeBlockedByPowerGreater],
        );
        assert_eq!(block_evasion_rejection(&power_greater, &big, &no_lands), Some(BlockRejection::Skulk));
        assert_eq!(block_evasion_rejection(&power_greater, &ground, &no_lands), None);

        let capped_menace = test_creature(
            26, 0, 3, vec![], vec![CardType::Creature], vec![Keyword::Menace],
            vec![DeclarationRestriction::BlockCap { maximum: 1 }],
        );
        assert_eq!(blocker_count_cap(&capped_menace), Some(1));
        assert!(blocker_count_satisfied(&capped_menace, 0));
        assert!(!blocker_count_satisfied(&capped_menace, 1));
        assert!(!blocker_count_satisfied(&capped_menace, 2));

        let capped_only = test_creature(
            27, 0, 3, vec![], vec![CardType::Creature], vec![],
            vec![
                DeclarationRestriction::BlockCap { maximum: 2 },
                DeclarationRestriction::BlockCap { maximum: 1 },
            ],
        );
        assert_eq!(blocker_count_cap(&capped_only), Some(1));
        assert!(blocker_count_satisfied(&capped_only, 1));
        assert!(!blocker_count_satisfied(&capped_only, 2));
    }

    #[test]
    fn extended_declaration_restrictions_validate_schema_and_colorless() {
        let color_excl = DeclarationRestriction::CantBeBlockedByColor {
            color: ManaColor::Green,
        };
        assert!(color_excl.validate(6).is_ok());
        assert!(color_excl.validate(5).is_err());
        assert!(
            DeclarationRestriction::CantBeBlockedByColor {
                color: ManaColor::Colorless,
            }
            .validate(6)
            .is_err()
        );

        let art_or_color = DeclarationRestriction::CantBeBlockedExceptArtifactOrColor {
            color: ManaColor::Black,
        };
        assert!(art_or_color.validate(6).is_ok());
        assert!(art_or_color.validate(5).is_err());
        assert!(
            DeclarationRestriction::CantBeBlockedExceptArtifactOrColor {
                color: ManaColor::Colorless,
            }
            .validate(6)
            .is_err()
        );

        let block_only = DeclarationRestriction::BlockOnly {
            allow: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                keywords_all: vec![Keyword::Flying],
                ..ObjectPredicate::default()
            },
        };
        assert!(block_only.validate(6).is_ok());
        assert!(block_only.validate(5).is_err());
        assert!(
            DeclarationRestriction::BlockOnly {
                allow: ObjectPredicate {
                    zones: vec![Zone::Hand],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            }
            .validate(6)
            .is_err()
        );
        assert!(
            DeclarationRestriction::BlockOnly {
                allow: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
            }
            .validate(6)
            .is_err()
        );
    }

    #[test]
    fn keyword_evasion_landwalk_and_flanking_execute_live() {
        let no_lands = BTreeSet::new();
        let ground = test_creature(
            1, 1, 2, vec![ManaColor::Green], vec![CardType::Creature], vec![], vec![],
        );
        let black = test_creature(
            2, 1, 2, vec![ManaColor::Black], vec![CardType::Creature], vec![], vec![],
        );
        let red = test_creature(
            3, 1, 2, vec![ManaColor::Red], vec![CardType::Creature], vec![], vec![],
        );
        let big = test_creature(
            4, 1, 3, vec![ManaColor::Green], vec![CardType::Creature], vec![], vec![],
        );
        let artifact = test_creature(
            5, 1, 2, vec![], vec![CardType::Artifact, CardType::Creature], vec![], vec![],
        );

        let shadow_kw = test_creature(
            10, 0, 2, vec![], vec![CardType::Creature], vec![Keyword::Shadow], vec![],
        );
        let shadow_blocker = test_creature(
            11, 1, 2, vec![], vec![CardType::Creature], vec![Keyword::Shadow], vec![],
        );
        assert_eq!(block_evasion_rejection(&shadow_kw, &ground, &no_lands), Some(BlockRejection::Shadow));
        assert_eq!(block_evasion_rejection(&ground, &shadow_blocker, &no_lands), Some(BlockRejection::Shadow));
        assert_eq!(block_evasion_rejection(&shadow_kw, &shadow_blocker, &no_lands), None);

        let horse_kw = test_creature(
            12, 0, 2, vec![], vec![CardType::Creature], vec![Keyword::Horsemanship], vec![],
        );
        let horse_blocker = test_creature(
            13, 1, 2, vec![], vec![CardType::Creature], vec![Keyword::Horsemanship], vec![],
        );
        assert_eq!(block_evasion_rejection(&horse_kw, &ground, &no_lands), Some(BlockRejection::Horsemanship));
        assert_eq!(block_evasion_rejection(&horse_kw, &horse_blocker, &no_lands), None);
        assert_eq!(block_evasion_rejection(&ground, &horse_blocker, &no_lands), None);

        let fear_kw = test_creature(
            14, 0, 2, vec![ManaColor::Black], vec![CardType::Creature], vec![Keyword::Fear], vec![],
        );
        assert_eq!(block_evasion_rejection(&fear_kw, &ground, &no_lands), Some(BlockRejection::Fear));
        assert_eq!(block_evasion_rejection(&fear_kw, &black, &no_lands), None);
        assert_eq!(block_evasion_rejection(&fear_kw, &artifact, &no_lands), None);

        let intimidate_kw = test_creature(
            15, 0, 2, vec![ManaColor::Red], vec![CardType::Creature], vec![Keyword::Intimidate], vec![],
        );
        assert_eq!(block_evasion_rejection(&intimidate_kw, &black, &no_lands), Some(BlockRejection::Intimidate));
        assert_eq!(block_evasion_rejection(&intimidate_kw, &red, &no_lands), None);
        assert_eq!(block_evasion_rejection(&intimidate_kw, &artifact, &no_lands), None);

        let skulk_kw = test_creature(
            16, 0, 2, vec![ManaColor::Blue], vec![CardType::Creature], vec![Keyword::Skulk], vec![],
        );
        assert_eq!(block_evasion_rejection(&skulk_kw, &big, &no_lands), Some(BlockRejection::Skulk));
        assert_eq!(block_evasion_rejection(&skulk_kw, &ground, &no_lands), None);

        for (keyword, subtype, label) in BASIC_LANDWALK_KEYWORDS {
            let walker = test_creature(
                20, 0, 2, vec![], vec![CardType::Creature], vec![keyword], vec![],
            );
            let lands = BTreeSet::from([subtype.to_owned()]);
            assert_eq!(
                block_evasion_rejection(&walker, &ground, &lands),
                Some(BlockRejection::Landwalk(label.to_owned()))
            );
            assert_eq!(block_evasion_rejection(&walker, &ground, &no_lands), None);
        }

        let flanker = test_creature(
            30, 0, 2, vec![ManaColor::White], vec![CardType::Creature], vec![Keyword::Flanking], vec![],
        );
        let double_flanker = test_creature(
            31,
            0,
            2,
            vec![ManaColor::White],
            vec![CardType::Creature],
            vec![Keyword::Flanking, Keyword::Flanking],
            vec![],
        );
        let flank_blocker = test_creature(
            32, 1, 2, vec![ManaColor::White], vec![CardType::Creature], vec![Keyword::Flanking], vec![],
        );
        assert_eq!(flanking_trigger_count(&flanker, &ground), 1);
        assert_eq!(flanking_trigger_count(&double_flanker, &ground), 2);
        assert_eq!(flanking_trigger_count(&flanker, &flank_blocker), 0);
        assert_eq!(flanking_trigger_count(&double_flanker, &flank_blocker), 0);
        assert_eq!(block_evasion_rejection(&flanker, &ground, &no_lands), None);
    }

    #[test]
    fn cant_be_blocked_by_validates_and_filters_blockers() {
        let creature = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let artifact_filter = DeclarationRestriction::CantBeBlockedBy {
            predicate: ObjectPredicate {
                types_any: vec![CardType::Artifact],
                ..creature.clone()
            },
        };
        assert!(artifact_filter.requires_v6());
        assert!(artifact_filter.validate(6).is_ok());
        assert!(artifact_filter.validate(5).is_err());
        assert!(
            DeclarationRestriction::CantBeBlockedBy {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..creature.clone()
                },
            }
            .validate(6)
            .is_err()
        );
        assert!(
            DeclarationRestriction::CantBeBlockedBy {
                predicate: ObjectPredicate {
                    types_all: vec![CardType::Artifact],
                    ..creature.clone()
                },
            }
            .validate(6)
            .is_err()
        );

        let no_lands = BTreeSet::new();
        let ground = test_creature(
            1, 1, 2, vec![ManaColor::Green], vec![CardType::Creature], vec![], vec![],
        );
        let artifact = test_creature(
            2, 1, 2, vec![], vec![CardType::Artifact, CardType::Creature], vec![], vec![],
        );
        let flyer = test_creature(
            3, 1, 2, vec![ManaColor::Blue], vec![CardType::Creature], vec![Keyword::Flying], vec![],
        );
        let horse = test_creature(
            4, 1, 2, vec![ManaColor::White], vec![CardType::Creature], vec![Keyword::Horsemanship], vec![],
        );
        let black = test_creature(
            5, 1, 2, vec![ManaColor::Black], vec![CardType::Creature], vec![], vec![],
        );
        let red = test_creature(
            6, 1, 2, vec![ManaColor::Red], vec![CardType::Creature], vec![], vec![],
        );
        let mut wall = test_creature(
            7, 1, 0, vec![ManaColor::White], vec![CardType::Creature], vec![Keyword::Defender], vec![],
        );
        wall.subtypes = vec!["wall".into()];

        let no_artifacts = test_creature(
            10, 0, 2, vec![], vec![CardType::Creature], vec![], vec![artifact_filter],
        );
        assert_eq!(
            block_evasion_rejection(&no_artifacts, &artifact, &no_lands),
            Some(BlockRejection::CantBeBlockedBy)
        );
        assert_eq!(block_evasion_rejection(&no_artifacts, &ground, &no_lands), None);

        let no_flyers = test_creature(
            11,
            0,
            2,
            vec![],
            vec![CardType::Creature],
            vec![],
            vec![DeclarationRestriction::CantBeBlockedBy {
                predicate: ObjectPredicate {
                    keywords_all: vec![Keyword::Flying],
                    ..creature.clone()
                },
            }],
        );
        assert_eq!(
            block_evasion_rejection(&no_flyers, &flyer, &no_lands),
            Some(BlockRejection::CantBeBlockedBy)
        );
        assert_eq!(block_evasion_rejection(&no_flyers, &ground, &no_lands), None);

        let no_horsemanship = test_creature(
            12,
            0,
            2,
            vec![],
            vec![CardType::Creature],
            vec![],
            vec![DeclarationRestriction::CantBeBlockedBy {
                predicate: ObjectPredicate {
                    keywords_all: vec![Keyword::Horsemanship],
                    ..creature.clone()
                },
            }],
        );
        assert_eq!(
            block_evasion_rejection(&no_horsemanship, &horse, &no_lands),
            Some(BlockRejection::CantBeBlockedBy)
        );
        assert_eq!(block_evasion_rejection(&no_horsemanship, &ground, &no_lands), None);

        let no_black_or_red = test_creature(
            13,
            0,
            2,
            vec![],
            vec![CardType::Creature],
            vec![],
            vec![DeclarationRestriction::CantBeBlockedBy {
                predicate: ObjectPredicate {
                    colors_any: vec![ManaColor::Black, ManaColor::Red],
                    ..creature.clone()
                },
            }],
        );
        assert_eq!(
            block_evasion_rejection(&no_black_or_red, &black, &no_lands),
            Some(BlockRejection::CantBeBlockedBy)
        );
        assert_eq!(
            block_evasion_rejection(&no_black_or_red, &red, &no_lands),
            Some(BlockRejection::CantBeBlockedBy)
        );
        assert_eq!(block_evasion_rejection(&no_black_or_red, &ground, &no_lands), None);

        let walls_only = test_creature(
            14,
            0,
            2,
            vec![],
            vec![CardType::Creature],
            vec![],
            vec![DeclarationRestriction::CantBeBlockedBy {
                predicate: ObjectPredicate {
                    subtypes_none: vec!["wall".into()],
                    ..creature
                },
            }],
        );
        assert_eq!(
            block_evasion_rejection(&walls_only, &ground, &no_lands),
            Some(BlockRejection::CantBeBlockedBy)
        );
        assert_eq!(block_evasion_rejection(&walls_only, &wall, &no_lands), None);
    }

    #[test]
    fn paired_subtype_filters_apply_in_both_blocking_directions() {
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            subtypes_none: vec!["spirit".into()],
            ..Default::default()
        };
        let spirit = test_creature(11, 0, 1, vec![], vec![CardType::Creature], vec![], vec![
            DeclarationRestriction::CantBlockMatching { predicate: predicate.clone() },
            DeclarationRestriction::CantBeBlockedBy { predicate },
        ]);
        let mut other = test_creature(12, 1, 2, vec![], vec![CardType::Creature], vec![], vec![]);
        let lands = BTreeSet::new();
        assert_eq!(block_evasion_rejection(&spirit, &other, &lands), Some(BlockRejection::CantBeBlockedBy));
        assert_eq!(block_evasion_rejection(&other, &spirit, &lands), Some(BlockRejection::CantBlock));
        other.subtypes = vec!["Spirit".into()];
        assert_eq!(block_evasion_rejection(&spirit, &other, &lands), None);
        assert_eq!(block_evasion_rejection(&other, &spirit, &lands), None);
        other.subtypes.clear();
        other.all_creature_types = true;
        assert_eq!(block_evasion_rejection(&spirit, &other, &lands), None);
    }

    #[test]
    fn block_capacity_variants_validate_stack_and_ignore_evasion() {
        let extra_one = DeclarationRestriction::AdditionalBlockCapacity { count: 1 };
        let extra_zero = DeclarationRestriction::AdditionalBlockCapacity { count: 0 };
        let unlimited = DeclarationRestriction::UnlimitedBlockCapacity;

        assert!(extra_one.requires_v6());
        assert!(unlimited.requires_v6());
        assert!(extra_one.validate(6).is_ok());
        assert!(extra_one.validate(5).is_err());
        assert!(extra_zero.validate(6).is_err());
        assert!(unlimited.validate(6).is_ok());
        assert!(unlimited.validate(5).is_err());

        let normal = test_creature(1, 1, 2, vec![], vec![CardType::Creature], vec![], vec![]);
        let dual = test_creature(2, 1, 2, vec![], vec![CardType::Creature], vec![], vec![extra_one.clone()]);
        let stacked = test_creature(
            3,
            1,
            2,
            vec![],
            vec![CardType::Creature],
            vec![],
            vec![
                extra_one.clone(),
                DeclarationRestriction::AdditionalBlockCapacity { count: 2 },
            ],
        );
        let spider = test_creature(
            4,
            1,
            2,
            vec![],
            vec![CardType::Creature],
            vec![],
            vec![DeclarationRestriction::AdditionalBlockCapacity { count: 7 }],
        );
        let guard = test_creature(
            5,
            1,
            2,
            vec![],
            vec![CardType::Creature],
            vec![],
            vec![extra_one, unlimited],
        );

        assert_eq!(blocker_capacity(&normal), Some(1));
        assert_eq!(blocker_capacity(&dual), Some(2));
        assert_eq!(blocker_capacity(&stacked), Some(4));
        assert_eq!(blocker_capacity(&spider), Some(8));
        assert_eq!(blocker_capacity(&guard), None);

        let no_lands = BTreeSet::new();
        assert_eq!(block_evasion_rejection(&dual, &normal, &no_lands), None);
        assert_eq!(block_evasion_rejection(&guard, &normal, &no_lands), None);
    }

    #[test]
    fn can_attack_with_defender_overrides_defender_but_not_cant_attack() {
        let perm = DeclarationRestriction::CanAttackWithDefender;
        assert!(perm.requires_v6());
        assert!(perm.validate(6).is_ok());
        assert!(perm.validate(5).is_err());

        let wall = test_creature(1, 0, 2, vec![], vec![CardType::Creature], vec![Keyword::Defender], vec![]);
        let freed_wall = test_creature(
            2,
            0,
            2,
            vec![],
            vec![CardType::Creature],
            vec![Keyword::Defender],
            vec![perm.clone()],
        );
        let forbidden_wall = test_creature(
            3,
            0,
            2,
            vec![],
            vec![CardType::Creature],
            vec![Keyword::Defender],
            vec![perm.clone(), DeclarationRestriction::CantAttack],
        );
        let locked_wall = test_creature(
            5,
            0,
            2,
            vec![],
            vec![CardType::Creature],
            vec![Keyword::Defender],
            vec![perm, DeclarationRestriction::CantAttackOrBlock],
        );
        let normal = test_creature(4, 1, 2, vec![], vec![CardType::Creature], vec![], vec![]);

        assert!(attacker_self_blocked(&wall, false));
        assert!(!attacker_self_blocked(&freed_wall, false));
        assert!(attacker_self_blocked(&forbidden_wall, false));
        assert!(attacker_self_blocked(&locked_wall, false));
        assert!(!attacker_self_blocked(&normal, false));
        assert!(!attacker_self_blocked(&wall, true));
        assert!(attacker_self_blocked(&forbidden_wall, true));
        assert!(attacker_self_blocked(&locked_wall, true));
        for rule in [
            DeclarationRestriction::CanAttackWithDefenderIfPower { minimum: 4, controlled: true },
            DeclarationRestriction::CanAttackWithDefenderIfEnchantedOrEquipped,
            DeclarationRestriction::CanAttackAsThoughHaste,
        ] {
            assert!(rule.requires_v6());
            assert!(rule.validate(5).is_err());
            assert!(rule.validate(6).is_ok());
        }

        let no_lands = BTreeSet::new();
        assert_eq!(block_evasion_rejection(&freed_wall, &normal, &no_lands), None);
    }

    #[test]
    fn combat_requirement_variants_serde_and_v6_validation() {
        let cases = [
            (
                DeclarationRestriction::AttackEachCombatIfAble,
                "{\"kind\":\"attack_each_combat_if_able\"}",
            ),
            (
                DeclarationRestriction::BlockEachCombatIfAble,
                "{\"kind\":\"block_each_combat_if_able\"}",
            ),
            (
                DeclarationRestriction::MustBeBlockedIfAble,
                "{\"kind\":\"must_be_blocked_if_able\"}",
            ),
        ];
        let attacker = test_creature(1, 0, 2, vec![], vec![CardType::Creature], vec![], vec![]);
        let blocker = test_creature(2, 1, 2, vec![], vec![CardType::Creature], vec![], vec![]);
        let no_lands = BTreeSet::new();

        for (rule, expected_json) in cases {
            assert_eq!(serde_json::to_string(&rule).unwrap(), expected_json);
            let roundtrip: DeclarationRestriction = serde_json::from_str(expected_json).unwrap();
            assert_eq!(roundtrip, rule);
            assert!(rule.requires_v6());
            assert!(rule.validate(5).is_err());
            assert!(rule.validate(6).is_ok());

            let mut with_rule = attacker.clone();
            with_rule.declaration_rules.push(rule);
            assert_eq!(block_evasion_rejection(&with_rule, &blocker, &no_lands), None);
        }
    }

    #[test]
    fn wave7ab_power_less_evasion_and_validation() {
        let rule = DeclarationRestriction::CantBeBlockedByPowerLess;
        assert_eq!(
            serde_json::to_string(&rule).unwrap(),
            "{\"kind\":\"cant_be_blocked_by_power_less\"}"
        );
        let roundtrip: DeclarationRestriction =
            serde_json::from_str("{\"kind\":\"cant_be_blocked_by_power_less\"}").unwrap();
        assert_eq!(roundtrip, rule);
        assert!(rule.requires_v6());
        assert!(rule.validate(5).is_err());
        assert!(rule.validate(6).is_ok());

        let attacker = test_creature(1, 0, 3, vec![], vec![CardType::Creature], vec![], vec![rule]);
        let smaller = test_creature(2, 1, 2, vec![], vec![CardType::Creature], vec![], vec![]);
        let equal = test_creature(3, 1, 3, vec![], vec![CardType::Creature], vec![], vec![]);
        let larger = test_creature(4, 1, 4, vec![], vec![CardType::Creature], vec![], vec![]);
        let no_lands = BTreeSet::new();

        assert_eq!(
            block_evasion_rejection(&attacker, &smaller, &no_lands),
            Some(BlockRejection::CantBeBlockedByPowerLess)
        );
        assert_eq!(block_evasion_rejection(&attacker, &equal, &no_lands), None);
        assert_eq!(block_evasion_rejection(&attacker, &larger, &no_lands), None);
    }

    #[test]
    fn wave7ab_minimum_blockers_enforced_and_validated() {
        let min3 = DeclarationRestriction::MinimumBlockers { minimum: 3 };
        let min6 = DeclarationRestriction::MinimumBlockers { minimum: 6 };
        assert_eq!(
            serde_json::to_string(&min3).unwrap(),
            "{\"kind\":\"minimum_blockers\",\"minimum\":3}"
        );
        assert!(min3.requires_v6());
        assert!(min3.validate(5).is_err());
        assert!(DeclarationRestriction::MinimumBlockers { minimum: 0 }.validate(6).is_err());
        assert!(DeclarationRestriction::MinimumBlockers { minimum: 1 }.validate(6).is_err());
        assert!(DeclarationRestriction::MinimumBlockers { minimum: 2 }.validate(6).is_ok());
        assert!(min3.validate(6).is_ok());
        assert!(min6.validate(6).is_ok());

        let no_lands = BTreeSet::new();
        let blocker = test_creature(2, 1, 2, vec![], vec![CardType::Creature], vec![], vec![]);
        let plain = test_creature(10, 0, 4, vec![], vec![CardType::Creature], vec![], vec![]);
        assert_eq!(minimum_blockers(&plain), None);

        let three = test_creature(
            11,
            0,
            6,
            vec![],
            vec![CardType::Creature],
            vec![Keyword::Menace],
            vec![min3],
        );
        assert_eq!(block_evasion_rejection(&three, &blocker, &no_lands), None);
        assert_eq!(minimum_blockers(&three), Some(3));
        assert!(blocker_count_satisfied(&three, 0));
        assert!(!blocker_count_satisfied(&three, 1));
        assert!(!blocker_count_satisfied(&three, 2));
        assert!(blocker_count_satisfied(&three, 3));

        let capped_conflict = test_creature(
            12,
            0,
            6,
            vec![],
            vec![CardType::Creature],
            vec![],
            vec![min6, DeclarationRestriction::BlockCap { maximum: 1 }],
        );
        assert_eq!(minimum_blockers(&capped_conflict), Some(6));
        assert!(blocker_count_satisfied(&capped_conflict, 0));
        assert!(!blocker_count_satisfied(&capped_conflict, 1));
        assert!(!blocker_count_satisfied(&capped_conflict, 6));
    }

    #[test]
    fn wave7ab_must_be_blocked_by_all_and_cant_attack_source_controller() {
        use crate::game::combat::{AttackedObject, AttackedPermanent, test_obj};

        let all_able = DeclarationRestriction::MustBeBlockedByAllIfAble;
        let vow = DeclarationRestriction::CantAttackSourceController;
        assert_eq!(
            serde_json::to_string(&all_able).unwrap(),
            "{\"kind\":\"must_be_blocked_by_all_if_able\"}"
        );
        assert_eq!(
            serde_json::to_string(&vow).unwrap(),
            "{\"kind\":\"cant_attack_source_controller\"}"
        );
        for rule in [all_able.clone(), vow.clone()] {
            assert!(rule.requires_v6());
            assert!(rule.validate(5).is_err());
            assert!(rule.validate(6).is_ok());
        }

        let attacker = test_creature(
            1,
            1,
            3,
            vec![],
            vec![CardType::Creature],
            vec![],
            vec![all_able, vow],
        );
        let blocker = test_creature(2, 0, 2, vec![], vec![CardType::Creature], vec![], vec![]);
        let no_lands = BTreeSet::new();
        assert_eq!(block_evasion_rejection(&attacker, &blocker, &no_lands), None);
        assert!(must_be_blocked_by_all(&attacker));
        assert!(!must_be_blocked_by_all(&blocker));

        let other_attacker = test_obj(9, 1);
        let e1 = Edge {
            source: test_obj(2, 1),
            opponent: attacker.reference,
        };
        let e2 = Edge {
            source: test_obj(3, 1),
            opponent: attacker.reference,
        };
        let e_other = Edge {
            source: test_obj(4, 1),
            opponent: other_attacker,
        };
        let reqs = must_be_blocked_by_all_requirements(attacker.reference, [e1, e2, e_other]);
        assert_eq!(reqs.len(), 2);
        assert_eq!(reqs[0].acceptable, BTreeSet::from([e1]));
        assert_eq!(reqs[1].acceptable, BTreeSet::from([e2]));

        let pw_src = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: test_obj(20, 1),
                kind: AttackedPermanentKind::Planeswalker,
            },
            defending_player: SeatId(0),
        });
        let battle_src = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: test_obj(21, 1),
                kind: AttackedPermanentKind::Battle,
            },
            defending_player: SeatId(0),
        });
        let pw_other = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: test_obj(22, 1),
                kind: AttackedPermanentKind::Planeswalker,
            },
            defending_player: SeatId(2),
        });
        assert!(forbids_attacking_source_controller(
            &attacker,
            SeatId(0),
            AttackRecipient::Player(SeatId(0))
        ));
        assert!(forbids_attacking_source_controller(&attacker, SeatId(0), pw_src));
        assert!(!forbids_attacking_source_controller(
            &attacker,
            SeatId(0),
            battle_src
        ));
        assert!(!forbids_attacking_source_controller(
            &attacker,
            SeatId(0),
            AttackRecipient::Player(SeatId(2))
        ));
        assert!(!forbids_attacking_source_controller(&attacker, SeatId(0), pw_other));
        assert!(!forbids_attacking_source_controller(
            &blocker,
            SeatId(0),
            AttackRecipient::Player(SeatId(0))
        ));
    }

    #[test]
    fn cant_attack_unless_defending_player_controls_validates_and_serde_roundtrips() {
        // Red Cliffs Armada: Island check.
        let red_cliffs = DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
            predicates_any: vec![ObjectPredicate {
                zones: vec![Zone::Battlefield],
                subtypes_any: vec!["island".into()],
                ..ObjectPredicate::default()
            }],
            minimum: 1,
            maximum: None,
        };
        assert!(red_cliffs.requires_v6());
        assert!(red_cliffs.validate(5).is_err());
        assert!(red_cliffs.validate(6).is_ok());
        let json = serde_json::to_string(&red_cliffs).unwrap();
        assert!(!json.contains("\"maximum\""));
        let roundtrip: DeclarationRestriction = serde_json::from_str(&json).unwrap();
        assert_eq!(roundtrip, red_cliffs);
        let with_null: DeclarationRestriction = serde_json::from_str(&format!(
            "{{\"kind\":\"cant_attack_unless_defending_player_controls\",\"predicates_any\":[{}],\"minimum\":1,\"maximum\":null}}",
            serde_json::to_string(&ObjectPredicate {
                zones: vec![Zone::Battlefield],
                subtypes_any: vec!["island".into()],
                ..ObjectPredicate::default()
            })
            .unwrap()
        ))
        .unwrap();
        assert_eq!(with_null, red_cliffs);

        // Godhunter Octopus: 2-predicate OR (enchantment OR creature with power >= 4).
        let godhunter = DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
            predicates_any: vec![
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Enchantment],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Creature],
                    power: Some(PowerBound::AtLeast(4)),
                    ..ObjectPredicate::default()
                },
            ],
            minimum: 1,
            maximum: None,
        };
        assert!(godhunter.requires_v6());
        assert!(godhunter.validate(5).is_err());
        assert!(godhunter.validate(6).is_ok());
        let godhunter_json = serde_json::to_string(&godhunter).unwrap();
        let godhunter_rt: DeclarationRestriction = serde_json::from_str(&godhunter_json).unwrap();
        assert_eq!(godhunter_rt, godhunter);

        // Maximum-only bound (e.g. minimum 0, maximum 0) is valid.
        assert!(
            DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                predicates_any: vec![ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                }],
                minimum: 0,
                maximum: Some(0),
            }
            .validate(6)
            .is_ok()
        );

        // Invalid shapes fail closed.
        assert!(
            DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                predicates_any: Vec::new(),
                minimum: 1,
                maximum: None,
            }
            .validate(6)
            .is_err()
        );
        assert!(
            DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                predicates_any: vec![ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_any: vec!["island".into()],
                    ..ObjectPredicate::default()
                }],
                minimum: 0,
                maximum: None,
            }
            .validate(6)
            .is_err()
        );
        assert!(
            DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                predicates_any: vec![ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_any: vec!["island".into()],
                    ..ObjectPredicate::default()
                }],
                minimum: 2,
                maximum: Some(1),
            }
            .validate(6)
            .is_err()
        );
        assert!(
            DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                predicates_any: vec![ObjectPredicate {
                    zones: vec![Zone::Hand],
                    subtypes_any: vec!["island".into()],
                    ..ObjectPredicate::default()
                }],
                minimum: 1,
                maximum: None,
            }
            .validate(6)
            .is_err()
        );
        assert!(
            DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                predicates_any: vec![ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::Opponent,
                    subtypes_any: vec!["island".into()],
                    ..ObjectPredicate::default()
                }],
                minimum: 1,
                maximum: None,
            }
            .validate(6)
            .is_err()
        );

        // Attack-unless rule never blocks blocking.
        let attacker = test_creature(
            1,
            0,
            5,
            vec![ManaColor::Blue],
            vec![CardType::Creature],
            vec![],
            vec![red_cliffs, godhunter],
        );
        let blocker = test_creature(2, 1, 2, vec![], vec![CardType::Creature], vec![], vec![]);
        assert_eq!(
            block_evasion_rejection(&attacker, &blocker, &BTreeSet::new()),
            None
        );
    }

    #[test]
    fn wave6c_declaration_restrictions_validate_and_forbid_player_only() {
        let player_only = DeclarationRestriction::CantAttackSourceControllerPlayerOnly;
        assert!(player_only.requires_v6());
        assert!(player_only.validate(6).is_ok());
        assert!(player_only.validate(5).is_err());

        let attacker = test_creature(
            1,
            1,
            2,
            vec![],
            vec![CardType::Creature],
            vec![],
            vec![player_only.clone()],
        );
        let pw_src = AttackRecipient::Object(super::super::AttackedObject {
            permanent: super::super::AttackedPermanent {
                object: crate::game::combat::test_obj(9, 1),
                kind: AttackedPermanentKind::Planeswalker,
            },
            defending_player: SeatId(0),
        });
        assert!(forbids_attacking_source_controller_player_only(
            &attacker,
            SeatId(0),
            AttackRecipient::Player(SeatId(0)),
        ));
        assert!(!forbids_attacking_source_controller_player_only(
            &attacker,
            SeatId(0),
            pw_src,
        ));
        assert!(
            DeclarationRestriction::MaxAttackersAgainstSourceController { maximum: 0 }
                .validate(6)
                .is_err()
        );
        assert!(
            DeclarationRestriction::MaxAttackersAgainstSourceController { maximum: 2 }
                .validate(6)
                .is_ok()
        );
        assert!(
            DeclarationRestriction::RequiresMatchingCompanionAttacker {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    colors_any: vec![ManaColor::Black, ManaColor::Green],
                    ..ObjectPredicate::default()
                },
                minimum: 1,
            }
            .validate(6)
            .is_ok()
        );
    }
}

pub mod bands {
//! Draft typed declaration bands and current damage assignment control.

use crate::game::combat::{AttackRecipient, BlockAssignment};
use crate::game::artifacts::{Keyword, ManaColor};
use crate::game::layers::CharacteristicFacts;
use crate::game::state::{ObjectRef, SeatId};
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

/// Project live characteristic facts into the banding descriptor used by both
/// declaration validation and combat damage assignment control.
pub fn band_facts_from_characteristics(facts: &CharacteristicFacts) -> BandingFacts {
    BandingFacts {
        ordinary: facts.has_keyword(Keyword::Banding),
        legendary: facts.legendary,
        colors: facts.colors.clone(),
        creature_subtypes: facts.subtypes.clone(),
        keywords: facts.keywords.clone(),
        bands_with: facts.band_qualities.clone(),
    }
}

/// Whether this creature can initiate or advertise a band choice slot.
pub fn is_band_leader(facts: &CharacteristicFacts) -> bool {
    facts.has_keyword(Keyword::Banding) || !facts.band_qualities.is_empty()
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

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct BandingFacts {
    pub ordinary: bool,
    pub legendary: bool,
    pub colors: Vec<ManaColor>,
    pub creature_subtypes: Vec<String>,
    pub keywords: Vec<Keyword>,
    pub bands_with: Vec<BandQuality>,
}

impl BandingFacts {
    fn matches(&self, quality: &BandQuality) -> bool {
        match quality {
            BandQuality::Legendary => self.legendary,
            BandQuality::Nonlegendary => !self.legendary,
            BandQuality::Color(color) => self.colors.contains(color),
            BandQuality::CreatureSubtype(kind) => self.creature_subtypes.contains(kind),
            BandQuality::Keyword(keyword) => self.keywords.contains(keyword),
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttackBand {
    /// The original exact members, even if some subsequently leave combat.
    pub members: Vec<ObjectRef>,
}

pub fn validate_bands(
    bands: &[AttackBand],
    declared: &BTreeMap<ObjectRef, AttackRecipient>,
    facts: &BTreeMap<ObjectRef, BandingFacts>,
) -> Result<(), Error> {
    let mut assigned = BTreeSet::new();
    for band in bands {
        let Some(first) = band.members.first() else {
            return Err(invalid_band("A band needs an actual declared member"));
        };
        let aim = declared
            .get(first)
            .ok_or_else(|| invalid_band("A band must use declared attackers"))?;
        let participants: Vec<_> = band
            .members
            .iter()
            .map(|object| {
                if !assigned.insert(*object) || declared.get(object) != Some(aim) {
                    return Err(invalid_band(
                        "Each band member must be unique and have the same exact aim",
                    ));
                }
                facts
                    .get(object)
                    .ok_or_else(|| invalid_band("Band member lacks current qualifications"))
            })
            .collect::<Result<_, _>>()?;
        let ordinary = participants.iter().any(|member| member.ordinary)
            && participants
                .iter()
                .filter(|member| !member.ordinary)
                .count()
                <= 1;
        let shared_quality = participants.iter().any(|leader| {
            leader
                .bands_with
                .iter()
                .any(|quality| participants.iter().all(|member| member.matches(quality)))
        });
        if !ordinary && !shared_quality {
            return Err(invalid_band(
                "Current members do not qualify for one declared band",
            ));
        }
    }
    Ok(())
}

pub fn expand_block_edges(
    announced: &[BlockAssignment],
    bands: &[AttackBand],
    still_attacking: &BTreeSet<ObjectRef>,
) -> Vec<BlockAssignment> {
    let mut edges = BTreeSet::new();
    for block in announced {
        edges.insert((block.blocker, block.attacker));
        if let Some(band) = bands
            .iter()
            .find(|band| band.members.contains(&block.attacker))
        {
            edges.extend(
                band.members
                    .iter()
                    .copied()
                    .filter(|member| still_attacking.contains(member))
                    .map(|attacker| (block.blocker, attacker)),
            );
        }
    }
    edges
        .into_iter()
        .map(|(blocker, attacker)| BlockAssignment { blocker, attacker })
        .collect()
}

/// Assignment control is derived from the current opposite combatants,
/// not from whether they were originally declared in a band.
pub fn has_assignment_choice(
    opponents: impl IntoIterator<Item = ObjectRef>,
    facts: &BTreeMap<ObjectRef, BandingFacts>,
) -> bool {
    let counterparts: Vec<_> = opponents
        .into_iter()
        .filter_map(|object| facts.get(&object).map(|facts| (object, facts)))
        .collect();
    counterparts.iter().any(|(id, source)| {
        source.ordinary
            || source
                .bands_with
                .iter()
                .filter(|quality| source.matches(quality))
                .any(|quality| {
                    counterparts
                        .iter()
                        .any(|(other_id, other)| other_id != id && other.matches(quality))
                })
    })
}

pub fn damage_assignment_actor(
    original_controller: SeatId,
    opposite_controller: SeatId,
    opponents: impl IntoIterator<Item = ObjectRef>,
    facts: &BTreeMap<ObjectRef, BandingFacts>,
) -> SeatId {
    if has_assignment_choice(opponents, facts) {
        opposite_controller
    } else {
        original_controller
    }
}

fn invalid_band(detail: &str) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn object(id: u64) -> ObjectRef {
        crate::game::combat::test_obj(id, 1)
    }
    fn ordinary(ordinary: bool) -> BandingFacts {
        BandingFacts {
            ordinary,
            legendary: false,
            colors: Vec::new(),
            creature_subtypes: Vec::new(),
            keywords: Vec::new(),
            bands_with: Vec::new(),
        }
    }

    #[test]
    fn band_requires_common_aim_and_expands_one_announced_block() {
        let (one, two, blocker) = (object(1), object(2), object(3));
        let aims = BTreeMap::from([
            (one, AttackRecipient::Player(SeatId(1))),
            (two, AttackRecipient::Player(SeatId(1))),
        ]);
        let bands = vec![AttackBand {
            members: vec![one, two],
        }];
        let facts = BTreeMap::from([(one, ordinary(true)), (two, ordinary(false))]);
        assert!(validate_bands(&bands, &aims, &facts).is_ok());
        let expanded = expand_block_edges(
            &[BlockAssignment {
                blocker,
                attacker: two,
            }],
            &bands,
            &BTreeSet::from([one, two]),
        );
        assert_eq!(
            expanded,
            [
                BlockAssignment {
                    blocker,
                    attacker: one
                },
                BlockAssignment {
                    blocker,
                    attacker: two
                },
            ]
        );
        assert!(
            validate_bands(
                &bands,
                &BTreeMap::from([(one, aims[&one]), (two, AttackRecipient::Player(SeatId(2))),]),
                &facts
            )
            .is_err()
        );
    }

    #[test]
    fn bands_with_other_needs_a_second_matching_counterpart_for_damage_control() {
        let (one, two) = (object(1), object(2));
        let special = BandingFacts {
            legendary: true,
            bands_with: vec![BandQuality::Legendary],
            ..ordinary(false)
        };
        let another = BandingFacts {
            legendary: true,
            ..ordinary(false)
        };
        let both = BTreeMap::from([(one, special), (two, another)]);
        assert_eq!(
            damage_assignment_actor(SeatId(0), SeatId(1), [one], &both),
            SeatId(0)
        );
        assert_eq!(
            damage_assignment_actor(SeatId(0), SeatId(1), [one, two], &both),
            SeatId(1)
        );
    }
}

}
