//! Closed card-program target and spell price data.

use crate::game::artifacts::CardType;
use serde::{Deserialize, Serialize};

use super::{ManaColor, ObjectPredicate};
use super::object_predicate::{StackItemFilter, TargetPredicateFilter};
use super::cost::CostSlotId;
use super::quantity::{
    PublicCondition, QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope,
};
use crate::game::state::{SeatId, Zone};

pub(super) fn is_false(value: &bool) -> bool {
    !*value
}

pub(super) fn default_one_u16() -> u16 {
    1
}

pub(super) fn default_one_u32() -> u32 {
    1
}

pub(super) fn validate_positive_u16(value: u16, message: &'static str) -> Result<(), &'static str> {
    if value == 0 { Err(message) } else { Ok(()) }
}

pub(super) fn validate_positive_u32(value: u32, message: &'static str) -> Result<(), &'static str> {
    if value == 0 { Err(message) } else { Ok(()) }
}

/// Shared predicate validation helper reused by `action_targets` and `recipient`.
pub(super) fn validate_predicate_in_zone(
    predicate: &ObjectPredicate,
    expected_zone: Option<Zone>,
) -> Result<(), &'static str> {
    predicate
        .validate()
        .map_err(|_| "invalid zones, type, subtype, color or counter absence in object predicate")?;
    if let Some(zone) = expected_zone {
        if predicate.zones.as_slice() != [zone] {
            return Err("object predicate does not match its required zone");
        }
    }
    Ok(())
}

pub(super) fn validate_battlefield_predicate(
    predicate: &ObjectPredicate,
) -> Result<(), &'static str> {
    validate_predicate_in_zone(predicate, Some(Zone::Battlefield))
}

pub(super) fn validate_stack_predicate(
    predicate: Option<&ObjectPredicate>,
) -> Result<(), &'static str> {
    if let Some(predicate) = predicate {
        validate_predicate_in_zone(predicate, Some(Zone::Stack))?;
    }
    Ok(())
}

pub(super) fn validate_unique_group_ids(ids: &[TargetGroupId]) -> Result<(), &'static str> {
    for (index, id) in ids.iter().enumerate() {
        if ids[..index].contains(id) {
            return Err("distinct target group references must be unique");
        }
    }
    Ok(())
}

/// Filter selecting which non-spell stack abilities a `TargetRequirement::StackAbility` matches.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StackAbilityKind {
    #[default]
    Any,
    Activated,
    Triggered,
}

impl StackAbilityKind {
    pub fn is_any(&self) -> bool {
        *self == Self::Any
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum TargetRequirement {
    PermanentOrSuspended { battlefield: SuspendedBattlefieldBranch },
    PlayerLostLifeThisTurn,
    PlayerDamagedBySourceThisTurn,
    PlayerOtherThanCastActor,
    ActiveOpponent,
    AnyTarget,
    DamageableOrPlayer { predicate: ObjectPredicate },
    PermanentOrPlayer,
    Player,
    PlayerOrPlaneswalker,
    OpponentPlayer,
    OpponentPlayerOrPlaneswalker,
    TargetController,
    Creature,
    Planeswalker,
    Battle,
    CreatureOrPlaneswalker,
    MentorAttackingCreature,
    Object {
        predicate: ObjectPredicate,
    },
    ObjectAlternatives {
        predicates: Vec<ObjectPredicate>,
    },
    OwnGraveyard {
        predicate: ObjectPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        maximum_mana_value: Option<u32>,
    },
    AnyGraveyard {
        predicate: ObjectPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        maximum_mana_value: Option<u32>,
    },
    Exile {
        predicate: ObjectPredicate,
    },
    SingleTargetSpell,
    StackSpell {
        exclude_self: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
    },
    StackSpellOrAbility {
        #[serde(default)]
        exclude_self: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
    },
    StackAbility {
        #[serde(default, skip_serializing_if = "StackAbilityKind::is_any")]
        kind: StackAbilityKind,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        source_predicate: Option<ObjectPredicate>,
    },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SuspendedBattlefieldBranch {
    AnyPermanent,
    PermanentWithTimeCounter,
    NonlandPermanent,
    ControlledPermanentOrOwnedSuspended,
}

impl TargetRequirement {
    pub fn is_own_graveyard_permanent_card(&self) -> bool {
        let Self::OwnGraveyard { predicate, maximum_mana_value: None } = self else { return false; };
        let permanent = [CardType::Artifact, CardType::Battle, CardType::Creature,
            CardType::Enchantment, CardType::Land, CardType::Planeswalker];
        predicate.types_any.len() == permanent.len()
            && permanent.iter().all(|kind| predicate.types_any.contains(kind))
            && *predicate == (ObjectPredicate { zones: vec![Zone::Graveyard],
                types_any: predicate.types_any.clone(), ..Default::default() })
    }

    pub fn opponent_stack_spell() -> Self {
        use super::object_predicate::ControllerRelation;
        Self::StackSpell { exclude_self: true, predicate: Some(ObjectPredicate {
            zones: vec![Zone::Stack], controller: ControllerRelation::Opponent,
            ..ObjectPredicate::default()
        }) }
    }

    pub fn is_opponent_stack_spell(&self) -> bool {
        *self == Self::opponent_stack_spell()
    }

    pub fn creature_token_player_or_planeswalker() -> Self {
        Self::DamageableOrPlayer { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            any_of: vec![
                ObjectPredicate { zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature], token: Some(true), ..ObjectPredicate::default() },
                ObjectPredicate { zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Planeswalker], ..ObjectPredicate::default() },
            ],
            ..ObjectPredicate::default()
        }}
    }

    pub fn shared_creature_return() -> Self {
        Self::OwnGraveyard {
            maximum_mana_value: None,
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![super::CardType::Creature],
                target_predicate: Some(super::object_predicate::TargetPredicateFilter::SharedCreatureType),
                ..Default::default()
            },
        }
    }

    pub(crate) fn requires_creature_partner(&self) -> bool {
        matches!(self, Self::OwnGraveyard { predicate, .. }
            if predicate.target_predicate == Some(super::object_predicate::TargetPredicateFilter::SharedCreatureType))
    }

    pub(crate) fn uses_announced_x_bound(&self) -> bool {
        use super::object_predicate::TargetPredicateFilter::{
            ManaValueAtMostAnnouncedX, ManaValueEqualsAnnouncedX, PowerAtMostAnnouncedX,
        };
        matches!(self,
            Self::Object { predicate }
            | Self::StackSpell { predicate: Some(predicate), .. }
            | Self::OwnGraveyard { predicate, .. }
            | Self::AnyGraveyard { predicate, .. }
                if matches!(predicate.target_predicate,
                    Some(ManaValueEqualsAnnouncedX | ManaValueAtMostAnnouncedX | PowerAtMostAnnouncedX)))
    }

    pub fn is_opponent_only(&self) -> bool {
        matches!(
            self,
            Self::OpponentPlayer | Self::OpponentPlayerOrPlaneswalker | Self::ActiveOpponent
        )
    }

    pub fn is_player(&self) -> bool {
        matches!(
            self,
            Self::AnyTarget
                | Self::DamageableOrPlayer { .. }
                | Self::PermanentOrPlayer
                | Self::Player
                | Self::PlayerOrPlaneswalker
                | Self::PlayerLostLifeThisTurn
                | Self::PlayerDamagedBySourceThisTurn
                | Self::PlayerOtherThanCastActor
                | Self::ActiveOpponent
                | Self::OpponentPlayer
                | Self::OpponentPlayerOrPlaneswalker
                | Self::TargetController
        )
    }

    /// Closed union encoded by the mixed spell/creature target production.
    /// A stack spell must be selected by stack identity, never as a card object.
    pub fn is_spell_or_battlefield_creature(&self) -> bool {
        let Self::Object { predicate } = self else { return false };
        predicate.zones == [Zone::Stack, Zone::Battlefield] && predicate == &ObjectPredicate {
            zones: vec![Zone::Stack, Zone::Battlefield],
            exclude_source: true,
            any_of: vec![
                ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() },
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![crate::game::artifacts::CardType::Creature],
                    ..Default::default()
                },
            ],
            ..Default::default()
        }
    }

    /// The unqualified permanent branch uses an object incarnation, while the
    /// spell branch is chosen by an actual stack item.
    pub fn is_spell_or_battlefield_permanent(&self) -> bool {
        matches!(self, Self::Object { predicate } if predicate == &ObjectPredicate {
            zones: vec![Zone::Stack, Zone::Battlefield],
            ..Default::default()
        })
    }

    pub fn spell_or_nonland_permanent() -> Self {
        use super::CardType;
        Self::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Stack, Zone::Battlefield],
            exclude_source: true,
            any_of: vec![
                ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() },
                ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_none: vec![CardType::Land],
                    ..Default::default()
                },
            ],
            ..Default::default()
        }}
    }

    pub fn is_spell_or_nonland_permanent(&self) -> bool {
        *self == Self::spell_or_nonland_permanent()
    }

    pub fn opponent_spell_or_nonland_permanent() -> Self {
        use super::{CardType, ControllerRelation};
        Self::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Stack, Zone::Battlefield],
            exclude_source: true,
            controller: ControllerRelation::Opponent,
            any_of: vec![
                ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() },
                ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_none: vec![CardType::Land],
                    ..Default::default()
                },
            ],
            ..Default::default()
        }}
    }

    pub fn is_opponent_spell_or_nonland_permanent(&self) -> bool {
        *self == Self::opponent_spell_or_nonland_permanent()
    }

    pub fn is_stack(&self) -> bool {
        matches!(
            self,
            Self::SingleTargetSpell | Self::StackSpell { .. } | Self::StackSpellOrAbility { .. } | Self::StackAbility { .. }
        )
    }

    pub fn is_artifact_or_enchantment_ability(&self) -> bool {
        matches!(self, Self::StackAbility {
            kind: StackAbilityKind::Any, source_predicate: Some(predicate),
        } if predicate == &ObjectPredicate {
            zones: vec![Zone::Stack],
            types_any: vec![crate::game::artifacts::CardType::Artifact, crate::game::artifacts::CardType::Enchantment],
            exclude_source: true,
            ..ObjectPredicate::default()
        })
    }

    /// Public exile cards are face up in the ordinary object target domain.
    pub fn face_up_exiled_card() -> Self {
        Self::Exile {
            predicate: ObjectPredicate {
                zones: vec![Zone::Exile],
                ..ObjectPredicate::default()
            },
        }
    }

    pub fn source_chosen_type_graveyard_creature() -> Self {
        Self::OwnGraveyard {
            predicate: ObjectPredicate::source_chosen_type_graveyard_creature(),
            maximum_mana_value: None,
        }
    }

    pub fn below_death_mana_graveyard_creature() -> Self {
        Self::OwnGraveyard {
            predicate: ObjectPredicate::below_death_mana_creature(),
            maximum_mana_value: None,
        }
    }

    pub fn self_entry_spent_graveyard_card() -> Self {
        Self::OwnGraveyard {
            predicate: ObjectPredicate::self_entry_spent_graveyard_card(),
            maximum_mana_value: None,
        }
    }

    pub fn owned_exiled_flashback_card() -> Self {
        Self::Exile {
            predicate: ObjectPredicate::owned_exiled_flashback_card(),
        }
    }

    pub fn single_target_instant_or_sorcery() -> Self {
        Self::StackSpell { exclude_self: true, predicate: Some(ObjectPredicate {
            zones: vec![Zone::Stack],
            target_predicate: Some(super::object_predicate::TargetPredicateFilter::StackItem(
                super::object_predicate::StackItemFilter::SingleTargetInstantOrSorcery,
            )),
            ..Default::default()
        }) }
    }

    pub fn is_single_stack_item(&self) -> bool {
        use super::object_predicate::{StackItemFilter, TargetPredicateFilter};
        matches!(self, Self::StackSpellOrAbility { exclude_self: false, predicate: Some(predicate) }
            if *predicate == ObjectPredicate {
                zones: vec![Zone::Stack],
                target_predicate: Some(TargetPredicateFilter::StackItem(StackItemFilter::SingleTarget)),
                ..ObjectPredicate::default()
            })
    }

    pub fn is_battlefield_object(&self) -> bool {
        match self {
            Self::Creature
            | Self::Planeswalker
            | Self::Battle
            | Self::CreatureOrPlaneswalker
            | Self::MentorAttackingCreature => true,
            Self::Object { predicate } => predicate.zones.as_slice() == [Zone::Battlefield],
            Self::ObjectAlternatives { predicates } => {
                !predicates.is_empty()
                    && predicates
                        .iter()
                        .all(|predicate| predicate.zones.as_slice() == [Zone::Battlefield])
            }
            _ => false,
        }
    }

    pub fn is_graveyard_creature_card(&self) -> bool {
        use super::CardType;
        match self {
            Self::Object { predicate }
            | Self::OwnGraveyard { predicate, .. }
            | Self::AnyGraveyard { predicate, .. } => predicate.zones == [Zone::Graveyard]
                && (predicate.types_any == [CardType::Creature]
                    || predicate.types_all.contains(&CardType::Creature)),
            _ => false,
        }
    }

    pub fn is_graveyard_object(&self) -> bool {
        match self {
            Self::OwnGraveyard { .. } | Self::AnyGraveyard { .. } => true,
            Self::Object { predicate } => predicate.zones.as_slice() == [Zone::Graveyard],
            Self::ObjectAlternatives { predicates } => {
                !predicates.is_empty()
                    && predicates
                        .iter()
                        .all(|predicate| predicate.zones.as_slice() == [Zone::Graveyard])
            }
            _ => false,
        }
    }

    pub fn requires_v4(&self) -> bool {
        match self {
            Self::Planeswalker | Self::CreatureOrPlaneswalker => true,
            Self::OwnGraveyard {
                predicate,
                maximum_mana_value,
            }
            | Self::AnyGraveyard {
                predicate,
                maximum_mana_value,
            } => maximum_mana_value.is_some() || predicate.requires_v4(),
            Self::Object { predicate } | Self::Exile { predicate } => predicate.requires_v4(),
            Self::ObjectAlternatives { predicates } => {
                predicates.iter().any(ObjectPredicate::requires_v4)
            }
            Self::StackSpell { predicate, .. } | Self::StackSpellOrAbility { predicate, .. } => {
                predicate.as_ref().is_some_and(ObjectPredicate::requires_v4)
            }
            Self::StackAbility {
                source_predicate, ..
            } => source_predicate
                .as_ref()
                .is_some_and(ObjectPredicate::requires_v4),
            _ => false,
        }
    }

    pub fn requires_v6(&self) -> bool {
        if let Self::StackSpell { predicate: Some(predicate), .. } = self
            && matches!(predicate.target_predicate, Some(TargetPredicateFilter::StackItem(_)))
        {
            return true;
        }
        matches!(
            self,
            Self::PermanentOrPlayer
                | Self::PermanentOrSuspended { .. }
                | Self::DamageableOrPlayer { .. }
                | Self::PlayerOrPlaneswalker
                | Self::PlayerLostLifeThisTurn
                | Self::PlayerDamagedBySourceThisTurn
                | Self::PlayerOtherThanCastActor
                | Self::ActiveOpponent
                | Self::OpponentPlayer
                | Self::OpponentPlayerOrPlaneswalker
                | Self::TargetController
                | Self::Battle
                | Self::ObjectAlternatives { .. }
                | Self::SingleTargetSpell
                | Self::StackSpellOrAbility { .. }
                | Self::StackAbility { .. }
                | Self::AnyGraveyard { .. }
                | Self::Exile { .. }
        )
    }

    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::Object { predicate } => {
                if matches!(predicate.target_predicate, Some(TargetPredicateFilter::StackItem(_))) {
                    return Err("stack item filter requires a stack target requirement");
                }
                validate_predicate_in_zone(predicate, None)
            }
            Self::DamageableOrPlayer { predicate } => {
                if *self == Self::creature_token_player_or_planeswalker() {
                    return validate_battlefield_predicate(predicate);
                }
                use super::{CardType, ControllerRelation};
                let legal_types = predicate.types_any == [CardType::Creature, CardType::Planeswalker]
                    || predicate.types_any == [CardType::Creature, CardType::Planeswalker, CardType::Battle];
                if !legal_types || !matches!(predicate.controller, ControllerRelation::Any | ControllerRelation::Opponent)
                    || *predicate != (ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_any: predicate.types_any.clone(),
                        controller: predicate.controller, exclude_source: predicate.exclude_source,
                        subtypes_none: predicate.subtypes_none.clone(), ..Default::default()
                    })
                {
                    return Err("mixed damage target requires a bounded battlefield predicate and a player arm");
                }
                validate_battlefield_predicate(predicate)
            }
            Self::ObjectAlternatives { predicates } => {
                if predicates.len() < 2 {
                    return Err("target alternatives require at least two predicates");
                }
                for predicate in predicates {
                    if predicate.target_predicate == Some(TargetPredicateFilter::PowerAtMostAnnouncedX) {
                        return Err("announced power bound requires a single creature predicate");
                    }
                    validate_battlefield_predicate(predicate)?;
                }
                Ok(())
            }
            Self::OwnGraveyard { predicate, .. } | Self::AnyGraveyard { predicate, .. } => {
                validate_predicate_in_zone(predicate, Some(Zone::Graveyard))
            }
            Self::Exile { predicate } => validate_predicate_in_zone(predicate, Some(Zone::Exile)),
            Self::StackSpell { predicate, .. } | Self::StackSpellOrAbility { predicate, .. } => {
                validate_stack_predicate(predicate.as_ref())?;
                if let Some(TargetPredicateFilter::StackItem(filter)) =
                    predicate.as_ref().and_then(|p| p.target_predicate)
                    && !filter.accepts_domain(matches!(self, Self::StackSpellOrAbility { .. }))
                {
                    return Err("stack item filter cannot be used with this target domain");
                }
                Ok(())
            }
            Self::StackAbility {
                source_predicate, ..
            } => {
                if let Some(predicate) = source_predicate {
                    if matches!(predicate.target_predicate, Some(TargetPredicateFilter::StackItem(_))) {
                        return Err("stack item filter cannot be used as an ability source predicate");
                    }
                    validate_predicate_in_zone(predicate, None)?;
                }
                Ok(())
            }
            Self::AnyTarget
            | Self::PermanentOrSuspended { .. }
            | Self::PermanentOrPlayer
            | Self::Player
            | Self::PlayerOrPlaneswalker
            | Self::OpponentPlayer
            | Self::OpponentPlayerOrPlaneswalker
            | Self::TargetController
            | Self::Creature
            | Self::Planeswalker
            | Self::Battle
            | Self::CreatureOrPlaneswalker
            | Self::PlayerLostLifeThisTurn
            | Self::PlayerDamagedBySourceThisTurn
            | Self::PlayerOtherThanCastActor
            | Self::ActiveOpponent
            | Self::SingleTargetSpell
            | Self::MentorAttackingCreature => Ok(()),
        }
    }

    pub fn matches_zone(&self, zone: Zone) -> bool {
        match self {
            Self::PermanentOrSuspended { .. } => matches!(zone, Zone::Battlefield | Zone::Exile),
            Self::AnyTarget
            | Self::DamageableOrPlayer { .. }
            | Self::PermanentOrPlayer
            | Self::PlayerOrPlaneswalker
            | Self::OpponentPlayerOrPlaneswalker
            | Self::Creature
            | Self::Planeswalker
            | Self::Battle
            | Self::CreatureOrPlaneswalker
            | Self::MentorAttackingCreature => zone == Zone::Battlefield,
            Self::PlayerLostLifeThisTurn | Self::PlayerDamagedBySourceThisTurn
            | Self::PlayerOtherThanCastActor | Self::ActiveOpponent => false,
            Self::Player | Self::OpponentPlayer | Self::TargetController => false,
            Self::Object { predicate } => predicate.zones.contains(&zone),
            Self::ObjectAlternatives { predicates } => predicates
                .iter()
                .any(|predicate| predicate.zones.contains(&zone)),
            Self::OwnGraveyard { .. } | Self::AnyGraveyard { .. } => zone == Zone::Graveyard,
            Self::Exile { .. } => zone == Zone::Exile,
            Self::StackSpell { .. }
            | Self::StackSpellOrAbility { .. }
            | Self::SingleTargetSpell
            | Self::StackAbility { .. } => zone == Zone::Stack,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(transparent)]
pub struct TargetGroupId(pub u16);

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum TargetCount {
    /// Before activation payment, the current source determines the upper bound.
    /// A restored declaration must use the paid departure receipt.
    UpToSourceVerse,
    /// Up to the distinct players attacked through this attack declaration.
    OpponentsAttackedThisTurn,
    Fixed(u16),
    UpTo(u16),
    Range {
        minimum: u16,
        maximum: u16,
    },
    AnnouncedX {
        #[serde(default)]
        minimum: u16,
        #[serde(default = "default_one_u16")]
        coefficient: u16,
        #[serde(default)]
        up_to: bool,
    },
    AnyNumber {
        #[serde(default)]
        minimum: u16,
    },
    PaidAddon {
        slot: CostSlotId,
        base: u16,
    },
}

impl TargetCount {
    /// Construct an "up to `maximum`" target cardinality using the canonical
    /// `Range { minimum: 0, maximum }` wire form (compatible with `grouped_targets.rs`).
    pub fn up_to(maximum: u16) -> Self {
        Self::Range {
            minimum: 0,
            maximum,
        }
    }

    pub fn is_up_to(self) -> bool {
        matches!(self, Self::OpponentsAttackedThisTurn) || matches!(self, Self::UpTo(maximum) if maximum > 0)
            || matches!(self, Self::Range { minimum: 0, maximum } if maximum > 0)
            || matches!(self, Self::UpToSourceVerse | Self::AnnouncedX { up_to: true, .. })
    }

    pub fn is_dynamic(self) -> bool {
        matches!(
            self,
            Self::UpToSourceVerse | Self::OpponentsAttackedThisTurn | Self::AnnouncedX { .. } | Self::AnyNumber { .. } | Self::PaidAddon { .. }
        )
    }

    pub fn minimum(self) -> u16 {
        match self {
            Self::Fixed(count) => count,
            Self::OpponentsAttackedThisTurn => 0,
            Self::UpTo(_) | Self::UpToSourceVerse => 0,
            Self::Range { minimum, .. }
            | Self::AnnouncedX { minimum, .. }
            | Self::AnyNumber { minimum } => minimum,
            Self::PaidAddon { base, .. } => base,
        }
    }

    pub fn fixed_maximum(self) -> Option<u16> {
        match self {
            Self::Fixed(count) | Self::UpTo(count) => Some(count),
            Self::Range { maximum, .. } => Some(maximum),
            Self::UpToSourceVerse | Self::OpponentsAttackedThisTurn | Self::AnnouncedX { .. } | Self::AnyNumber { .. } | Self::PaidAddon { .. } => None,
        }
    }

    pub fn validate(self) -> Result<(), &'static str> {
        match self {
            Self::Fixed(count) => {
                validate_positive_u16(count, "a fixed target group must have an occurrence")
            }
            Self::UpTo(maximum) => {
                validate_positive_u16(maximum, "an up-to target group must have a positive bound")
            }
            Self::Range { minimum, maximum } if minimum > maximum || maximum == 0 => {
                Err("a target group must have valid authored cardinality")
            }
            Self::AnnouncedX { coefficient, .. } if coefficient == 0 => {
                Err("an announced-X target group needs a positive coefficient")
            }
            Self::AnnouncedX {
                up_to: true,
                minimum,
                ..
            } if minimum > 0 => {
                Err("an up-to announced-X target group cannot require a positive minimum")
            }
            Self::PaidAddon { slot, base } if base == 0 || slot == CostSlotId::SOURCE => {
                Err("a repeatable price target group needs a valid printed base")
            }
            _ => Ok(()),
        }
    }

    fn division_maximum(self) -> Result<u16, &'static str> {
        match self {
            Self::Fixed(count) => Ok(count),
            Self::Range { minimum, maximum } if minimum > 0 => Ok(maximum),
            _ => Err("a division needs a positive bounded group"),
        }
    }

    /// Resolve concrete `(minimum, optional_maximum)` selection bounds for this count.
    pub fn eval_bounds(
        self,
        announced_x: Option<u32>,
        addon_count: Option<u32>,
    ) -> Result<(u16, Option<u16>), &'static str> {
        match self {
            Self::Fixed(count) => Ok((count, Some(count))),
            Self::UpTo(maximum) => Ok((0, Some(maximum))),
            Self::Range { minimum, maximum } => Ok((minimum, Some(maximum))),
            Self::AnnouncedX {
                minimum,
                coefficient,
                up_to,
            } => {
                let x = announced_x.ok_or("announced-X target count requires announced X value")?;
                let scaled = x
                    .checked_mul(u32::from(coefficient))
                    .and_then(|value| u16::try_from(value).ok())
                    .ok_or("announced-X target count overflow")?;
                Ok((if up_to { 0 } else { minimum }, Some(scaled)))
            }
            Self::UpToSourceVerse => Err("verse target bounds need an authenticated source"),
            Self::OpponentsAttackedThisTurn => Err("opponents attacked requires a committed attack event"),
            Self::AnyNumber { minimum } => Ok((minimum, None)),
            Self::PaidAddon { base, .. } => {
                let addons = addon_count.ok_or("paid-addon target count requires paid addon count")?;
                let total = u32::from(base)
                    .checked_add(addons)
                    .and_then(|value| u16::try_from(value).ok())
                    .ok_or("paid-addon target count overflow")?;
                Ok((total, Some(total)))
            }
        }
    }

    pub fn matches_count(
        self,
        selected: usize,
        announced_x: Option<u32>,
        addon_count: Option<u32>,
    ) -> Result<bool, &'static str> {
        let (minimum, maximum) = self.eval_bounds(announced_x, addon_count)?;
        Ok(selected >= usize::from(minimum)
            && maximum.is_none_or(|max| selected <= usize::from(max)))
    }
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetDivisionKind {
    #[default]
    Damage,
    Counters,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum TargetDivisionTotal {
    Fixed(u32),
    AnnouncedX {
        #[serde(default)]
        increment: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        double_from: Option<u32>,
    },
}

/// Allocated damage or counter distribution across a target group
/// (`damage-announced-allocation-v1` / `v2` and divided counter effects).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TargetDivision {
    #[serde(default)]
    pub kind: TargetDivisionKind,
    pub total: TargetDivisionTotal,
    #[serde(default = "default_one_u32")]
    pub min_per_target: u32,
}

impl TargetDivision {
    pub fn fixed_damage(total: u32) -> Self {
        Self {
            kind: TargetDivisionKind::Damage,
            total: TargetDivisionTotal::Fixed(total),
            min_per_target: 1,
        }
    }

    pub fn fixed_counters(total: u32) -> Self {
        Self {
            kind: TargetDivisionKind::Counters,
            total: TargetDivisionTotal::Fixed(total),
            min_per_target: 1,
        }
    }

    pub fn validate(&self, count: TargetCount) -> Result<(), &'static str> {
        validate_positive_u32(
            self.min_per_target,
            "a division needs a positive per-target minimum",
        )?;
        match &self.total {
            TargetDivisionTotal::Fixed(total) => {
                validate_positive_u32(*total, "a fixed division needs a positive total")?;
                if let Some(maximum) = count.fixed_maximum() {
                    let required = u32::from(maximum).checked_mul(self.min_per_target);
                    if required.is_none_or(|needed| *total < needed) {
                        return Err(
                            "a division total must cover the per-target minimum across its group maximum",
                        );
                    }
                }
                Ok(())
            }
            TargetDivisionTotal::AnnouncedX {
                increment,
                double_from,
            } => {
                if let Some(threshold) = double_from {
                    validate_positive_u32(
                        *threshold,
                        "a doubled announced-X division needs a positive threshold",
                    )?;
                    if *increment != 0 {
                        return Err(
                            "a doubled announced-X division cannot also apply a flat increment",
                        );
                    }
                }
                Ok(())
            }
        }
    }

    /// Resolve the total damage or counter pool to allocate across the group.
    pub fn eval_total(&self, announced_x: Option<u32>) -> Result<u32, &'static str> {
        match &self.total {
            TargetDivisionTotal::Fixed(total) => Ok(*total),
            TargetDivisionTotal::AnnouncedX {
                increment,
                double_from,
            } => {
                let x = announced_x.ok_or("announced-X division requires announced X value")?;
                if let Some(threshold) = double_from {
                    if x >= *threshold {
                        x.checked_mul(2)
                            .ok_or("doubled announced-X division overflow")
                    } else {
                        Ok(x)
                    }
                } else {
                    x.checked_add(*increment)
                        .ok_or("announced-X division overflow")
                }
            }
        }
    }

    /// Verify that each chosen share meets `min_per_target` and sums to the resolved total.
    pub fn matches_shares(
        &self,
        shares: &[u32],
        announced_x: Option<u32>,
    ) -> Result<bool, &'static str> {
        let total = self.eval_total(announced_x)?;
        if shares.is_empty() {
            return Ok(total == 0);
        }
        let mut sum = 0u32;
        for &share in shares {
            if share < self.min_per_target {
                return Ok(false);
            }
            sum = sum
                .checked_add(share)
                .ok_or("division share total overflow")?;
        }
        Ok(sum == total)
    }
}

/// CR 115.1 / 601.2c / 608.2b scope for a paired permanent target sharing at least
/// one card type with an earlier target group (*Legerdemain*, *Role Reversal*).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SharedPermanentTypeScope {
    /// Shares at least one permanent type (Artifact, Battle, Creature, Enchantment, Land, Planeswalker).
    Permanent,
    /// Shares Artifact or Creature.
    ArtifactOrCreature,
}

/// Paired shared-type constraint linking a later target group to an earlier one.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SharedPermanentTypeLink {
    pub group: TargetGroupId,
    pub scope: SharedPermanentTypeScope,
}

/// Activation-time opponent comparison checked only while choosing targets
/// ("...as you activate this ability", *Keeper of the Mind/Dead/Light/Beasts/Flame*).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ActivationOpponentComparison {
    TwoMoreCardsInHand,
    TwoFewerCreatureCards,
    MoreLife,
    MoreCreatures,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TargetGroup {
    pub id: TargetGroupId,
    pub requirement: TargetRequirement,
    pub count: TargetCount,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub division: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub division_spec: Option<TargetDivision>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub distinct_controllers: bool,
    #[serde(default, skip_serializing_if = "is_false")]
    pub same_owner: bool,
    #[serde(default, skip_serializing_if = "is_false")]
    pub globally_distinct: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub different_from_groups: Vec<TargetGroupId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub same_player_group: Option<TargetGroupId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub shared_permanent_type_group: Option<SharedPermanentTypeLink>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub activation_opponent_comparison: Option<ActivationOpponentComparison>,
}

impl TargetGroup {
    /// Independent optional cards, each matching a different color, with no repeat.
    pub fn optional_owned_graveyard_creature(groups: &[Self]) -> bool {
        matches!(groups, [group] if matches!(group.count, TargetCount::UpTo(1) | TargetCount::Range { minimum: 0, maximum: 1 })
            && *group == Self::new(TargetGroupId(0), TargetRequirement::OwnGraveyard {
                predicate: ObjectPredicate { zones: vec![Zone::Graveyard], types_any: vec![CardType::Creature], ..Default::default() },
                maximum_mana_value: None,
            }, group.count))
    }

    pub fn own_graveyard_per_color(groups: &[Self]) -> bool {
        use super::object_predicate::SeatRelation;
        let colors = super::ManaColor::ALL.into_iter()
            .filter(|&color| color != super::ManaColor::Colorless);
        groups.len() == 5 && groups.iter().zip(colors).enumerate().all(|(index,(group,color))| {
            let expected = ObjectPredicate {
                zones:vec![Zone::Graveyard], colors_any:vec![color], ..Default::default()
            };
            let valid = match &group.requirement {
                TargetRequirement::OwnGraveyard { predicate, maximum_mana_value:None } =>
                    *predicate == expected || *predicate == (ObjectPredicate {
                        owner:Some(SeatRelation::ContextController), ..expected.clone()
                    }),
                TargetRequirement::Object { predicate } =>
                    *predicate == (ObjectPredicate { owner:Some(SeatRelation::ContextController), ..expected }),
                _ => false,
            };
            valid && matches!(group.count, TargetCount::UpTo(1) | TargetCount::Range {minimum:0,maximum:1})
                && *group == (Self { globally_distinct:true,
                    ..Self::new(TargetGroupId(index as u16),group.requirement.clone(),group.count.clone()) })
        })
    }

    /// These target sets are unpriced. A player can choose zero, and each
    /// announced object must still meet the same predicate on resolution.
    pub fn accepts_unpriced_public_move(&self, movement: super::instruction::AnnouncedTargetMove) -> bool {
        use super::instruction::AnnouncedTargetMove;
        use super::object_predicate::{CounterMinimumFilter, ObjectStatePredicate, SeatRelation};

        let mut predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..Default::default()
        };
        match movement {
            AnnouncedTargetMove::BattlefieldToOwnerHand => {
                predicate.owner = Some(SeatRelation::ContextController);
            }
            AnnouncedTargetMove::BattlefieldToExile => {
                predicate.types_any = vec![CardType::Creature];
                predicate.state_predicate = Some(ObjectStatePredicate {
                    counter_minimum: Some(CounterMinimumFilter {
                        counter_name: "-1/-1".into(),
                        minimum: 1,
                    }),
                    ..Default::default()
                });
            }
            _ => return false,
        }
        *self == Self::new(
            TargetGroupId(0), TargetRequirement::Object { predicate },
            TargetCount::AnyNumber { minimum: 0 },
        )
    }

    pub fn paid_x_control_cohort() -> Self {
        Self::new(TargetGroupId(0), TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature, CardType::Planeswalker],
            ..Default::default()
        }}, TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: false })
    }

    pub fn optional_creature_pair(id: TargetGroupId) -> Self {
        Self::new(id, TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature], ..Default::default()
        }}, TargetCount::up_to(2))
    }

    pub fn land_then_optional_creatures() -> [Self; 2] {
        [Self::new(TargetGroupId(0), TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Land], ..Default::default()
        }}, TargetCount::Fixed(1)), Self::optional_creature_pair(TargetGroupId(1))]
    }

    pub fn is_any_number_of_controlled_creatures(&self) -> bool {
        use super::{CardType, ControllerRelation};
        let requirement = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_any: vec![CardType::Creature],
            ..Default::default()
        }};
        *self == Self::new(TargetGroupId(0), requirement, TargetCount::AnyNumber { minimum: 0 })
    }

    /// A paid-X group over exactly one public graveyard, without an owner
    /// restriction. The chosen owner is bound by the group declaration.
    pub fn is_exact_x_single_graveyard(&self) -> bool {
        let bare = ObjectPredicate { zones: vec![Zone::Graveyard], ..Default::default() };
        let canonical = Self {
            same_owner: true,
            ..Self::new(TargetGroupId(0), TargetRequirement::Object { predicate: bare },
                TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: false })
        };
        *self == canonical
    }

    /// The sole optional group on a paid modal exile of up to twice X cards.
    pub(crate) fn is_up_to_twice_x_any_graveyard(&self) -> bool {
        *self == Self::new(
            TargetGroupId(0),
            TargetRequirement::AnyGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..Default::default()
                },
                maximum_mana_value: None,
            },
            TargetCount::AnnouncedX { minimum: 0, coefficient: 2, up_to: true },
        )
    }

    /// Wholly independent player and optional nonland target roles.
    pub fn extra_turn_and_nonland_return(groups: &[Self]) -> Option<[super::Operation; 2]> {
        use super::{CardType, Operation, RecipientRef};
        let [player, permanent] = groups else { return None; };
        if !matches!(player.count, TargetCount::Fixed(1) | TargetCount::Range { minimum:1,maximum:1 })
            || !matches!(permanent.count, TargetCount::UpTo(1) | TargetCount::Range { minimum:0,maximum:1 })
            || *player != Self::new(TargetGroupId(0), TargetRequirement::Player, player.count)
            || *permanent != Self::new(TargetGroupId(1), TargetRequirement::Object {
                predicate:ObjectPredicate {
                    zones:vec![Zone::Battlefield], types_none:vec![CardType::Land], ..ObjectPredicate::default()
                },
            }, permanent.count)
        { return None; }
        Some([
            Operation::ExtraTurn { recipient:RecipientRef::AnnouncedPlayerSet { group:0 } },
            Operation::ReturnToHandTargets { targets:vec![1] },
        ])
    }

    pub(crate) fn ordered_extra_turn_and_return_body(groups: &[Self], body: &[super::Operation]) -> bool {
        use super::Operation;
        use crate::game::state::Zone;
        let Some(expected) = Self::extra_turn_and_nonland_return(groups) else { return false };
        match body {
            [turn, bounce] => [turn, bounce] == [&expected[0], &expected[1]],
            [turn, bounce, Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None }] =>
                [turn, bounce] == [&expected[0], &expected[1]],
            _ => false,
        }
    }

    pub fn any_number_of_other_spells() -> Self {
        Self::new(
            TargetGroupId(0),
            TargetRequirement::StackSpell { exclude_self: true, predicate: None },
            TargetCount::AnyNumber { minimum: 0 },
        )
    }

    pub fn is_up_to_two_own_small_graveyard_creatures(&self) -> bool {
        use super::{CardType, object_predicate::PowerBound};
        *self == Self::new(TargetGroupId(0), TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard], types_any: vec![CardType::Creature],
                power: Some(PowerBound::AtMost(2)), ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }, TargetCount::Range { minimum: 0, maximum: 2 })
    }

    pub fn is_optional_nonland_graveyard_permanent(&self) -> bool {
        use super::CardType;
        let TargetRequirement::AnyGraveyard { predicate, maximum_mana_value: Some(_) } = &self.requirement
        else { return false };
        let expected = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Creature, CardType::Artifact, CardType::Enchantment,
                CardType::Planeswalker, CardType::Battle],
            types_none: vec![CardType::Land],
            ..ObjectPredicate::default()
        };
        // Target schema lowering sorts CardType values. Preserve previously
        // admitted artifact order while comparing exactly the same permanent set.
        let mut canonical = predicate.clone();
        canonical.types_any.sort();
        canonical == expected
            && *self == Self::new(TargetGroupId(0), self.requirement.clone(), TargetCount::Range {
                minimum: 0, maximum: 1,
            })
    }

    pub fn battlefield_then_own_graveyard_return(groups: &[Self]) -> Option<[super::Operation; 2]> {
        use super::{CardType, Operation};
        let [battlefield, graveyard] = groups else { return None };
        if !matches!(battlefield.count, TargetCount::Fixed(1) | TargetCount::Range { minimum: 1, maximum: 1 })
            || !matches!(graveyard.count, TargetCount::Fixed(1) | TargetCount::Range { minimum: 1, maximum: 1 })
        {
            return None;
        }
        let expected_battlefield = Self::new(
            TargetGroupId(0),
            TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], ..ObjectPredicate::default()
            }},
            battlefield.count,
        );
        let expected_graveyard = Self::new(
            TargetGroupId(1),
            TargetRequirement::OwnGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Land, CardType::Creature, CardType::Artifact,
                        CardType::Enchantment, CardType::Planeswalker, CardType::Battle],
                    ..ObjectPredicate::default()
                },
                maximum_mana_value: None,
            },
            graveyard.count,
        );
        // Target lowering sorts its union by CardType. Earlier artifacts may
        // retain the authored order for this same set of permanent types.
        let mut canonical_graveyard = graveyard.clone();
        if let TargetRequirement::OwnGraveyard { predicate, .. } = &mut canonical_graveyard.requirement {
            predicate.types_any.sort_unstable();
        }
        (battlefield == &expected_battlefield && canonical_graveyard == expected_graveyard)
            .then_some([Operation::ReturnToHand { target: 0 }, Operation::ReturnToHand { target: 1 }])
    }

    /// The announced optional graveyard object keeps its own second role.
    pub fn creature_destroy_then_optional_return(groups: &[Self]) -> Option<[super::Operation; 2]> {
        use super::{CardType, Operation};
        let [battlefield, graveyard] = groups else { return None; };
        let creatures = |zone| ObjectPredicate { zones: vec![zone],
            types_any: vec![CardType::Creature], ..Default::default() };
        let battlefield_creature = battlefield.requirement == TargetRequirement::Creature
            || battlefield.requirement == (TargetRequirement::Object { predicate: creatures(Zone::Battlefield) });
        if !battlefield_creature
            || !matches!(battlefield.count, TargetCount::Fixed(1) | TargetCount::Range { minimum:1, maximum:1 })
            || battlefield != &Self::new(TargetGroupId(0), battlefield.requirement.clone(), battlefield.count)
            || !matches!(graveyard.count, TargetCount::UpTo(1) | TargetCount::Range { minimum:0, maximum:1 })
            || graveyard != &Self::new(TargetGroupId(1),TargetRequirement::OwnGraveyard {
                predicate: creatures(Zone::Graveyard), maximum_mana_value:None,
            }, graveyard.count)
        {
            return None;
        }
        Some([Operation::Destroy { target:0 }, Operation::ReturnToHand { target:1 }])
    }

    /// Up to four creature cards from the actor's graveyard with current-turn arrival evidence.
    pub fn own_recent_graveyard_creatures() -> Self {
        use super::object_predicate::TargetPredicateFilter;
        Self::new(
            TargetGroupId(0),
            TargetRequirement::OwnGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![super::CardType::Creature],
                    target_predicate: Some(TargetPredicateFilter::CurrentTurnBattlefieldArrival),
                    ..ObjectPredicate::default()
                },
                maximum_mana_value: None,
            },
            TargetCount::up_to(4),
        )
    }

    pub fn attack_history_creatures(controlled: bool) -> Self {
        use super::object_predicate::ControllerRelation;
        Self::new(TargetGroupId(0), TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![super::CardType::Creature],
            controller: if controlled { ControllerRelation::ContextController } else { ControllerRelation::Any },
            ..Default::default()
        }}, TargetCount::OpponentsAttackedThisTurn)
    }

    /// Discard one card for two draws, with a separate optional Wicked Role host.
    pub fn optional_wicked_role_leading_effect(groups: &[Self]) -> Option<super::Operation> {
        use super::{CardType, ControllerRelation, Operation, RecipientRef};
        use super::instruction::OptionalPaymentCost;
        use super::object_predicate::SeatRelation;

        let [host] = groups else { return None };
        let count = host.count;
        if (count != TargetCount::UpTo(1) && count != TargetCount::up_to(1))
            || *host != Self::new(TargetGroupId(0), TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                    types_any: vec![CardType::Creature], ..Default::default()
                },
            }, count)
        {
            return None;
        }
        Some(Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: OptionalPaymentCost::Discard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Hand], owner: Some(SeatRelation::ContextController),
                    known_to_actor: Some(true), ..Default::default()
                },
                amount: 1,
            },
            mandatory: false,
            then_body: vec![Operation::Draw { amount: 2 }],
            else_body: vec![],
        })
    }

    /// Mandatory destruction or private discard, followed by an independent optional Wicked Role host.
    pub fn wicked_role_leading_effect(groups: &[Self]) -> Option<super::Operation> {
        use super::{ApnapAction, ApnapSelection, ApnapZone, CardType, ControllerRelation, Operation, RecipientRef};
        let [required, optional] = groups else { return None };
        let required_count = (required.count == TargetCount::Fixed(1)
            || required.count == (TargetCount::Range { minimum: 1, maximum: 1 }))
            .then_some(required.count)?;
        let optional_count = (optional.count == TargetCount::UpTo(1)
            || optional.count == (TargetCount::Range { minimum: 0, maximum: 1 }))
            .then_some(optional.count)?;
        let role_host = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            types_any: vec![CardType::Creature], ..Default::default()
        }};
        if *required != Self::new(TargetGroupId(0), required.requirement.clone(), required_count) {
            return None;
        }
        let unrestricted = |requirement: &TargetRequirement| {
            *requirement == TargetRequirement::Creature
                || *requirement == (TargetRequirement::Object { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                    ..Default::default()
                }})
        };
        if unrestricted(&required.requirement) && unrestricted(&optional.requirement)
            && *optional == Self::new(TargetGroupId(1), optional.requirement.clone(), optional_count)
        {
            return Some(Operation::GainControlAnnouncedCreatures);
        }
        if *optional != Self::new(TargetGroupId(1), role_host, optional_count) {
            return None;
        }
        let destruction = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature, CardType::Enchantment],
            ..Default::default()
        }};
        if required.requirement == destruction {
            return Some(Operation::Destroy { target: 0 });
        }
        if required.requirement != TargetRequirement::OpponentPlayer {
            return None;
        }
        Some(Operation::ChooseCardsApnap { selection: ApnapSelection {
            players: RecipientRef::AnnouncedTarget { slot: 0 }, zone: ApnapZone::Hand,
            predicate: ObjectPredicate { zones: vec![Zone::Hand], ..Default::default() },
            count: 2, count_expr: None, minimum: None, alternative_discard: None, hidden: true,
            action: ApnapAction::Discard,
        }})
    }

    /// Fixed same-owner return group followed by one independently targeted result.
    pub fn opposing_return_body(groups: &[Self]) -> Option<[super::Operation; 2]> {
        use super::{CardType, Operation};
        use super::object_predicate::{CombatStateFilter, SeatRelation};
        let [returned, result] = groups else { return None };
        let TargetCount::Fixed(n @ (1..=3)) = returned.count else { return None };
        let first = Self {
            same_owner: true,
            ..Self::new(TargetGroupId(0), TargetRequirement::AnyGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard], owner:Some(SeatRelation::Opponent),
                    ..Default::default()
                },
                maximum_mana_value: None,
            }, TargetCount::Fixed(n))
        };
        if *returned != first || *result != Self::new(
            TargetGroupId(1), result.requirement.clone(), TargetCount::Fixed(1),
        ) { return None }
        let target = u8::try_from(n).ok()?;
        let followup = match (&result.requirement, n) {
            (TargetRequirement::Creature, 1) =>
                Operation::AddCounters { target, kind: super::CounterKind::PlusOnePlusOne, count: 1 },
            (TargetRequirement::Object { predicate }, 1)
                if *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Creature], ..Default::default() }) =>
                Operation::AddCounters { target, kind: super::CounterKind::PlusOnePlusOne, count: 1 },
            (TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: None }, 3)
                if *predicate == (ObjectPredicate { zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Creature], ..Default::default() }) =>
                Operation::Reanimate { target, entry_counter: None },
            (TargetRequirement::Object { predicate }, 2) => {
                let mut types = vec![CardType::Artifact, CardType::Enchantment];
                types.sort();
                let either = ObjectPredicate { zones:vec![Zone::Battlefield], types_any:types,
                    ..Default::default() };
                let attacker = ObjectPredicate { zones:vec![Zone::Battlefield],
                    types_any:vec![CardType::Creature], combat_state:Some(CombatStateFilter::Attacking),
                    ..Default::default() };
                if *predicate != either && *predicate != attacker { return None }
                Operation::Destroy { target }
            }
            _ => return None,
        };
        Some([Operation::ReturnToHandTargets { targets:(0..target).collect() }, followup])
    }

    /// Zero or more distinct controlled objects. The entry grant excludes
    /// its source, whereas the spell excludes lands.
    pub fn controlled_phase_out_group(other_creatures: bool) -> Self {
        use super::{CardType, ControllerRelation};
        let mut predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            exclude_source: other_creatures,
            ..Default::default()
        };
        if other_creatures {
            predicate.types_any.push(CardType::Creature);
        } else {
            predicate.types_none.push(CardType::Land);
        }
        Self::new(TargetGroupId(0), TargetRequirement::Object { predicate },
            TargetCount::AnyNumber { minimum: 0 })
    }

    /// At most one physical creature card from each opponent's graveyard.
    pub fn opposing_graveyard_creatures_per_owner() -> Self {
        use super::{CardType, object_predicate::SeatRelation};
        Self {
            distinct_controllers: true,
            globally_distinct: true,
            ..Self::new(TargetGroupId(0), TargetRequirement::AnyGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard], owner: Some(SeatRelation::Opponent),
                    types_any: vec![CardType::Creature], token: Some(false), ..Default::default()
                },
                maximum_mana_value: None,
            }, TargetCount::AnyNumber { minimum: 0 })
        }
    }

    /// At most one nonland permanent from each opposing controller.
    pub fn opposing_nonlands_per_controller() -> Self {
        use super::{CardType, ControllerRelation};
        Self {
            distinct_controllers: true,
            ..Self::new(TargetGroupId(0), TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::Opponent,
                types_none: vec![CardType::Land], ..ObjectPredicate::default()
            } }, TargetCount::AnyNumber { minimum: 0 })
        }
    }

    /// At most one nonland permanent without the Saga subtype per player.
    pub fn nonsaga_nonlands_per_controller() -> Self {
        use super::CardType;
        Self {
            distinct_controllers: true,
            ..Self::new(TargetGroupId(0), TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_none: vec![CardType::Land],
                subtypes_none: vec!["saga".into()], ..ObjectPredicate::default()
            } }, TargetCount::AnyNumber { minimum: 0 })
        }
    }

    /// Each opponent contributes at most one artifact or creature they control.
    /// The sole announced creature set for the gain-control, untap and haste result.
    pub fn announced_creature_control(groups: &[Self]) -> Option<bool> {
        use super::{CardType, ControllerRelation};
        let [group] = groups else { return None };
        let opponents = group.distinct_controllers;
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Creature],
            controller: if opponents { ControllerRelation::Opponent } else { ControllerRelation::Any },
            ..Default::default()
        };
        let domain_ok = match &group.requirement {
            TargetRequirement::Creature => !opponents,
            TargetRequirement::Object { predicate: actual } => actual == &predicate
                || actual == &ObjectPredicate {
                    types_any: vec![], types_all: vec![CardType::Creature], ..predicate
                },
            _ => false,
        };
        (domain_ok && group == &Self {
            distinct_controllers: opponents,
            ..Self::new(TargetGroupId(0), group.requirement.clone(), TargetCount::AnyNumber { minimum: 0 })
        }).then_some(opponents)
    }

    pub fn opposing_artifacts_and_creatures_per_controller() -> Self {
        use super::{CardType, ControllerRelation};
        let mut types_any = vec![CardType::Artifact, CardType::Creature];
        types_any.sort();
        Self {
            distinct_controllers: true,
            ..Self::new(TargetGroupId(0), TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::Opponent,
                types_any, ..ObjectPredicate::default()
            } }, TargetCount::AnyNumber { minimum: 0 })
        }
    }

    /// A player and up to five independently selected permanents that player controls.
    pub fn player_and_permanents_for_untap_skip() -> [Self; 2] {
        let player = Self::new(TargetGroupId(0), TargetRequirement::Player, TargetCount::Fixed(1));
        let mut permanents = Self::new(TargetGroupId(1), TargetRequirement::Object {
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..ObjectPredicate::default() },
        }, TargetCount::up_to(5));
        permanents.same_player_group = Some(player.id);
        [player, permanents]
    }

    /// A required player and an optional set of cards owned by that player.
    pub fn player_and_graveyard_cards(maximum: u16) -> [Self; 2] {
        let player = Self::new(TargetGroupId(0), TargetRequirement::Player, TargetCount::Fixed(1));
        let mut cards = Self::same_owner_graveyard_cards(maximum);
        cards.id = TargetGroupId(1);
        cards.same_player_group = Some(player.id);
        [player, cards]
    }

    pub(crate) fn is_player_with_graveyard_cards(groups: &[Self]) -> bool {
        matches!(groups, [_, cards]
            if matches!(cards.count, TargetCount::Range { minimum: 0, maximum: 2..=4 })
                && cards.count.fixed_maximum().is_some_and(|max|
                    groups == Self::player_and_graveyard_cards(max)))
    }

    /// One optional set of cards from a single public graveyard.
    /// The discard-source exile ability can name two different graveyards.
    pub fn discard_source_graveyard_exile() -> Self {
        let mut group = Self::same_owner_graveyard_cards(2);
        group.same_owner = false;
        group
    }

    pub fn distinct_permanent_pair() -> [Self; 2] {
        [0, 1].map(|id| Self {
            globally_distinct: true,
            ..Self::new(
                TargetGroupId(id),
                TargetRequirement::Object {
                    predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                },
                TargetCount::Fixed(1),
            )
        })
    }

    pub fn same_owner_graveyard_cards(maximum: u16) -> Self {
        Self { same_owner: true, ..Self::graveyard_cards_up_to(maximum) }
    }

    pub fn graveyard_cards_up_to(maximum: u16) -> Self {
        Self::new(
            TargetGroupId(0),
            TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
            },
            TargetCount::up_to(maximum),
        )
    }

    /// One optional creature target for an exact entry-trigger counter removal.
    pub fn optional_creature_counter_removal() -> Self {
        Self::new(
            TargetGroupId(0), TargetRequirement::Creature, TargetCount::up_to(1),
        )
    }

    /// The X-counter recipient and the independently optional spell to tax.
    pub fn creature_and_optional_counter_spell() -> [Self; 2] {
        use super::{CardType, ControllerRelation};
        [
            Self::new(TargetGroupId(0), TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                types_any: vec![CardType::Creature], ..ObjectPredicate::default()
            }}, TargetCount::Fixed(1)),
            Self::new(TargetGroupId(1), TargetRequirement::StackSpell {
                exclude_self: false, predicate: None,
            }, TargetCount::up_to(1)),
        ]
    }

    /// Three separately assigned and mutually distinct creature roles.
    pub fn three_distinct_creature_roles() -> [Self; 3] {
        [0, 1, 2].map(|id| Self {
            globally_distinct: true,
            ..Self::new(TargetGroupId(id), TargetRequirement::Creature, TargetCount::Fixed(1))
        })
    }

    /// A mandatory pair from the same opposing public graveyard.
    pub fn opposing_graveyard_pair() -> Self {
        use super::object_predicate::SeatRelation;
        Self {
            same_owner: true,
            ..Self::new(
                TargetGroupId(0),
                TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        owner: Some(SeatRelation::Opponent),
                        ..ObjectPredicate::default()
                    },
                },
                TargetCount::Fixed(2),
            )
        }
    }

    /// A bounded zero-minimum group with one mandatory damage per chosen
    /// target may be left completely empty. Nonempty splits conserve the total.
    pub(crate) fn optional_damage_split(&self) -> Option<u32> {
        let TargetCount::Range { minimum: 0, maximum } = self.count else {
            return None;
        };
        let spec = self.division_spec.as_ref()?;
        let TargetDivisionTotal::Fixed(total) = &spec.total else { return None };
        (self.division.is_none()
            && spec.kind == TargetDivisionKind::Damage
            && spec.min_per_target == 1
            && *total > 0
            && u32::from(maximum) == *total)
            .then_some(*total)
    }

    /// The announced total constrains nonempty allocations. An effect
    /// dividing X among any number of combat creatures also permits no targets.
    pub(crate) fn optional_combat_x_split(&self) -> bool {
        use super::{CardType, CombatStateFilter};
        matches!(self.count, TargetCount::AnyNumber { minimum: 0 })
            && self.division.is_none()
            && matches!(&self.division_spec, Some(TargetDivision {
                kind: TargetDivisionKind::Damage,
                total: TargetDivisionTotal::AnnouncedX { increment: 0, double_from: None },
                min_per_target: 1,
            }))
            && matches!(&self.requirement, TargetRequirement::Object { predicate }
                if predicate.zones == [Zone::Battlefield]
                    && (predicate.types_all == [CardType::Creature] || predicate.types_any == [CardType::Creature])
                    && matches!(predicate.combat_state,
                        Some(CombatStateFilter::Attacking | CombatStateFilter::AttackingOrBlocking)))
    }

    pub(crate) fn optional_doubled_damage_split(&self) -> bool {
        use super::CardType;
        matches!(self.count, TargetCount::Range { minimum: 0, maximum: 2 } | TargetCount::UpTo(2))
            && self.division.is_none()
            && matches!(&self.division_spec, Some(TargetDivision {
                kind: TargetDivisionKind::Damage,
                total: TargetDivisionTotal::AnnouncedX { increment: 0, double_from: Some(1..) },
                min_per_target: 1,
            }))
            && (self.requirement == TargetRequirement::CreatureOrPlaneswalker
                || matches!(&self.requirement, TargetRequirement::Object { predicate }
                    if predicate == &ObjectPredicate {
                        zones: vec![crate::game::state::Zone::Battlefield],
                        types_any: vec![CardType::Creature, CardType::Planeswalker],
                        ..Default::default()
                    }))
    }

    pub(crate) fn optional_announced_damage_split(&self) -> bool {
        self.optional_combat_x_split() || self.optional_doubled_damage_split()
    }

    pub fn new(id: TargetGroupId, requirement: TargetRequirement, count: TargetCount) -> Self {
        Self {
            id,
            requirement,
            count,
            division: None,
            division_spec: None,
            distinct_controllers: false,
            same_owner: false,
            globally_distinct: false,
            different_from_groups: Vec::new(),
            same_player_group: None,
            shared_permanent_type_group: None,
            activation_opponent_comparison: None,
        }
    }

    pub fn validate(&self) -> Result<(), &'static str> {
        self.requirement.validate()?;
        self.count.validate()?;
        if self.division.is_some() && self.division_spec.is_some() {
            return Err("a target group cannot declare both legacy division and division_spec");
        }
        if let Some(total) = self.division {
            let maximum = self.count.division_maximum()?;
            if total < u32::from(maximum) || self.distinct_controllers {
                return Err("a division needs positive fixed shares and its exact target domain");
            }
        }
        if let Some(division) = &self.division_spec {
            if self.distinct_controllers {
                return Err("a division cannot require distinct target controllers");
            }
            division.validate(self.count)?;
        }
        if self.distinct_controllers && !self.requirement.is_battlefield_object()
            && *self != Self::opposing_graveyard_creatures_per_owner()
        {
            return Err("distinct target controllers need a battlefield object domain");
        }
        if self.same_owner && !self.requirement.is_graveyard_object() {
            return Err("same_owner requires a graveyard object domain");
        }
        if self.same_owner && self.distinct_controllers {
            return Err("a target group cannot require both same_owner and distinct_controllers");
        }
        validate_unique_group_ids(&self.different_from_groups)?;
        if self.different_from_groups.contains(&self.id) {
            return Err("a target group cannot require distinctness from itself");
        }
        if self.same_player_group == Some(self.id) {
            return Err("a target group cannot bind same_player_group to itself");
        }
        if let Some(link) = self.shared_permanent_type_group {
            if link.group == self.id {
                return Err("a target group cannot bind shared_permanent_type_group to itself");
            }
            if !self.requirement.is_battlefield_object() {
                return Err("shared_permanent_type_group requires a battlefield object domain");
            }
            if self.same_owner {
                return Err("shared_permanent_type_group cannot be combined with same_owner");
            }
        }
        if self.activation_opponent_comparison.is_some() {
            if !matches!(self.requirement, TargetRequirement::OpponentPlayer) {
                return Err(
                    "activation_opponent_comparison requires an opponent player target domain",
                );
            }
            if self.distinct_controllers || self.same_owner {
                return Err(
                    "activation_opponent_comparison cannot be combined with distinct_controllers or same_owner",
                );
            }
            if self.shared_permanent_type_group.is_some() {
                return Err(
                    "activation_opponent_comparison cannot be combined with shared_permanent_type_group",
                );
            }
        }
        Ok(())
    }

    pub fn validates_controllers(&self, controllers: &[SeatId]) -> bool {
        if !self.distinct_controllers {
            return true;
        }
        for (index, controller) in controllers.iter().enumerate() {
            if controllers[..index].contains(controller) {
                return false;
            }
        }
        true
    }

    pub fn validates_owners(&self, owners: &[SeatId]) -> bool {
        if !self.same_owner {
            return true;
        }
        let Some((first, rest)) = owners.split_first() else {
            return true;
        };
        rest.iter().all(|owner| owner == first)
    }

    pub fn validates_distinctness<T: PartialEq>(
        &self,
        chosen: &[T],
        excluded_from_other_groups: &[&T],
    ) -> bool {
        if self.globally_distinct {
            for (index, item) in chosen.iter().enumerate() {
                if chosen[..index].contains(item) {
                    return false;
                }
            }
        }
        if !self.different_from_groups.is_empty()
            && chosen
                .iter()
                .any(|item| excluded_from_other_groups.iter().any(|other| *other == item))
        {
            return false;
        }
        true
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeclaredTargetGroup {
    pub group: TargetGroupId,
    pub count: u16,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub controllers: Vec<crate::game::state::SeatId>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DamageShare {
    pub group: TargetGroupId,
    pub occurrence: u16,
    pub amount: u32,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AffectedSpellController {
    #[default]
    SourceController,
    AllPlayers,
    Opponents,
}

/// Additional constraints or non-generic terms for a V6 cast price.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum CastPriceRule {
    AuraOnAttachedObject,
    InstantOrSorceryTargetColors { reduction: [u8; 5] },
    DistinctTargets { creatures_only: bool },
    FirstFaceDownCreature,
    FirstOwnXSpell,
    FirstMatchingSpell,
    ControlledCreatureTypes { maximum: u16 },
    SecondSpell,
    NotCastersTurn,
    ChosenCreatureType { colored_reduction: [u8; 5] },
    ControllerLifeBelowStart,
    ControllerCommanderCasts,
    OpponentColorlessLandCount,
    BattlefieldAndPlayerCounters,
    OpponentBattlefieldCountAdvantage { card_type: super::CardType, minimum: u16 },
    MaximumOpponentBattlefieldCount { card_type: super::CardType },
    OpponentWithEmptyHand,
    OpponentWithoutBasicLand,
    OpponentLandThreshold { minimum: u16 },
    OpponentGraveyardThreshold { minimum: u16 },
    OpponentCastTwoSpells,
    ColoredPerObject { color: ManaColor },
    FromGraveyard,
    OutsideHand,
    AdventurePermanent,
    Colored { adjustment: [i8; 5] },
    OptionalLifeColoredReduction { color: ManaColor },
    IndependentThresholds { conditions: Box<[PublicCondition; 2]> },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CastCostModifier {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub rule: Option<CastPriceRule>,
    pub predicate: ObjectPredicate,
    #[serde(default)]
    pub generic_reduction: u16,
    #[serde(default)]
    pub generic_increase: u16,
    #[serde(default)]
    pub affected_controller: AffectedSpellController,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub quantity: Option<QueryQuantity>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub applies_to_self: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub condition: Option<PublicCondition>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target_condition: Option<ObjectPredicate>,
}

impl CastCostModifier {
    pub fn optional_life_colored_reduction(color: ManaColor) -> Self {
        use super::CardType::{Artifact, Battle, Creature, Enchantment, Planeswalker};
        Self {
            rule: Some(CastPriceRule::OptionalLifeColoredReduction { color }),
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                colors_any: vec![color],
                types_any: vec![Artifact, Battle, Creature, Enchantment, Planeswalker],
                ..Default::default()
            },
            generic_reduction: 0,
            generic_increase: 0,
            affected_controller: AffectedSpellController::SourceController,
            quantity: None,
            applies_to_self: false,
            condition: None,
            target_condition: None,
        }
    }

    pub fn has_target_discount(&self) -> bool {
        (self.generic_reduction > 0 && (self.target_condition.is_some()
            || matches!(self.rule, Some(CastPriceRule::AuraOnAttachedObject | CastPriceRule::DistinctTargets { .. }))))
            || matches!(self.rule, Some(CastPriceRule::InstantOrSorceryTargetColors { .. }))
    }

    pub fn requires_v6(&self) -> bool {
        self.rule.is_some() || self.condition.is_some()
            || self.target_condition.is_some()
            || self.quantity.as_ref().is_some_and(QueryQuantity::requires_v6)
            || (!self.applies_to_self && self.quantity.is_some())
    }

    pub fn validate(&self) -> Result<(), &'static str> {
        if let Some(rule) = &self.rule {
            if self.target_condition.is_some() {
                return Err("cast price rule cannot also depend on targets");
            }
            let default_shape = self.affected_controller == AffectedSpellController::SourceController
                && self.quantity.is_none() && self.generic_increase == 0;
            if matches!(rule, CastPriceRule::OpponentBattlefieldCountAdvantage { minimum: 0, .. }
                | CastPriceRule::OpponentLandThreshold { minimum: 0 }
                | CastPriceRule::OpponentGraveyardThreshold { minimum: 0 }) {
                return Err("opponent battlefield count advantage requires a positive minimum");
            }
            match rule {
                CastPriceRule::OptionalLifeColoredReduction { color } => {
                    if *color == ManaColor::Colorless
                        || *self != Self::optional_life_colored_reduction(*color)
                    {
                        return Err("optional life reduction must use the matching colored permanent spell domain");
                    }
                }
                CastPriceRule::AuraOnAttachedObject => {
                    if !default_shape || self.applies_to_self || self.condition.is_some()
                        || self.generic_reduction == 0
                        || self.predicate != (ObjectPredicate {
                            zones: vec![Zone::Stack], subtypes_all: vec!["aura".into()],
                            ..Default::default()
                        })
                    {
                        return Err("attached-object spell reduction requires an ambient Aura selector");
                    }
                }
                CastPriceRule::InstantOrSorceryTargetColors { reduction } => {
                    if !default_shape || !self.applies_to_self || self.condition.is_some()
                        || reduction.iter().all(|&value| value == 0)
                        || self.predicate != (ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() })
                    {
                        return Err("stack spell colored reduction requires a fixed self price");
                    }
                }
                CastPriceRule::DistinctTargets { creatures_only } => {
                    let expected = ObjectPredicate {
                        zones: vec![Zone::Stack],
                        types_any: if *creatures_only { vec![super::CardType::Instant, super::CardType::Sorcery] } else { vec![] },
                        ..Default::default()
                    };
                    if self.applies_to_self || self.condition.is_some() || self.quantity.is_some()
                        || self.predicate != expected
                        || (*creatures_only && self.affected_controller != AffectedSpellController::SourceController)
                        || !matches!((self.affected_controller, self.generic_reduction, self.generic_increase),
                            (AffectedSpellController::SourceController, 1, 0)
                            | (AffectedSpellController::Opponents, 0, 1))
                    {
                        return Err("distinct-target price requires the admitted unit adjustment and spell domain");
                    }
                }
                CastPriceRule::NotCastersTurn => {
                    if self.applies_to_self || self.condition.is_some() || self.quantity.is_some()
                        || self.affected_controller != AffectedSpellController::AllPlayers
                        || self.generic_increase == 0 || self.generic_reduction != 0
                    {
                        return Err("caster-turn tax requires an ambient, symmetric fixed increase");
                    }
                }
                CastPriceRule::ChosenCreatureType { colored_reduction } => {
                    let colored = colored_reduction.iter().any(|value| *value != 0);
                    if self.applies_to_self || self.condition.is_some() || self.quantity.is_some()
                        || self.generic_increase != 0 || self.affected_controller == AffectedSpellController::Opponents
                        || colored == (self.generic_reduction != 0)
                    {
                        return Err("chosen creature type requires one fixed ambient reduction");
                    }
                }
                CastPriceRule::OpponentColorlessLandCount => {
                    if !default_shape || !self.applies_to_self || self.condition.is_some()
                        || self.generic_reduction != 1
                        || self.predicate != (ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() })
                    {
                        return Err("opponent colorless land count requires a fixed generic self reduction");
                    }
                }
                CastPriceRule::ControllerCommanderCasts => {
                    if !default_shape || self.applies_to_self || self.condition.is_some()
                        || self.generic_reduction != 1
                        || self.predicate != (ObjectPredicate {
                            zones: vec![Zone::Stack],
                            types_any: vec![super::CardType::Instant, super::CardType::Sorcery],
                            ..Default::default()
                        })
                    {
                        return Err("commander cast history requires a controller's instant and sorcery reduction");
                    }
                }
                CastPriceRule::ControllerLifeBelowStart
                | CastPriceRule::BattlefieldAndPlayerCounters
                | CastPriceRule::OpponentBattlefieldCountAdvantage { .. }
                | CastPriceRule::MaximumOpponentBattlefieldCount { .. }
                | CastPriceRule::OpponentWithEmptyHand
                | CastPriceRule::OpponentWithoutBasicLand
                | CastPriceRule::OpponentLandThreshold { .. }
                | CastPriceRule::OpponentGraveyardThreshold { .. } => {
                    if !default_shape || !self.applies_to_self || self.condition.is_some()
                        || self.generic_reduction == 0
                    {
                        return Err("public-state price requires a generic self reduction");
                    }
                }
                CastPriceRule::OpponentCastTwoSpells => {
                    if !default_shape || !self.applies_to_self || self.condition.is_some()
                        || self.generic_reduction != 0
                    {
                        return Err("opponent cast threshold requires a fixed colored self reduction");
                    }
                }
                CastPriceRule::ColoredPerObject { color } => {
                    if self.affected_controller != AffectedSpellController::SourceController
                        || !self.applies_to_self || self.condition.is_some() || self.generic_increase != 0
                        || self.generic_reduction != 0 || *color == ManaColor::Colorless
                        || !matches!(self.quantity.as_ref(), Some(quantity)
                            if quantity.domain == QueryDomain::Battlefield
                                && quantity.reduction == QueryReduction::Count)
                    {
                        return Err("per-object colored price requires a count of battlefield objects");
                    }
                }
                CastPriceRule::Colored { adjustment } => {
                    if !default_shape {
                        return Err("fixed colored price requires one controller");
                    }
                    let valid = if self.applies_to_self {
                        self.generic_reduction == 2 && self.condition.is_some()
                            && *adjustment == [0, -1, 0, 0, 0]
                    } else {
                        self.condition.is_none() && self.generic_reduction == 0
                            && (matches!(*adjustment, [0, 0, 1, 0, 0] | [0, 0, -1, -1, 0] | [-1, 0, -1, 0, 0])
                                || ManaColor::ALL.into_iter().take(5).any(|color| {
                                    self.predicate.colors_all == [color]
                                        && *adjustment == std::array::from_fn(|index| i8::from(index == color.index()))
                                }))
                    };
                    if !valid { return Err("unsupported colored spell price"); }
                }
                CastPriceRule::IndependentThresholds { conditions } => {
                    if !default_shape || !self.applies_to_self || self.condition.is_some() || self.generic_reduction != 1 {
                        return Err("independent thresholds require a unit self reduction");
                    }
                    for condition in conditions.iter() {
                        if !matches!(condition, PublicCondition::QuantityAtLeast { minimum: 1, quantity, .. }
                            if quantity.domain == QueryDomain::Battlefield && quantity.reduction == QueryReduction::Count)
                        {
                            return Err("expected a battlefield presence test");
                        }
                        condition.validate_stable().map_err(|_| "invalid price threshold")?;
                    }
                }
                CastPriceRule::FirstFaceDownCreature => {
                    if !default_shape || self.applies_to_self || self.condition.is_some()
                        || self.generic_reduction == 0 || self.predicate != (ObjectPredicate {
                            zones: vec![Zone::Stack], types_all: vec![super::CardType::Creature],
                            ..ObjectPredicate::default()
                        })
                    {
                        return Err("first face-down price requires its fixed ambient creature reduction");
                    }
                }
                CastPriceRule::FirstOwnXSpell => {
                    if self.applies_to_self || self.condition.is_some() || self.generic_increase != 0
                        || self.generic_reduction != 1 || self.affected_controller != AffectedSpellController::SourceController
                        || self.predicate != (ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() })
                        || !matches!(self.quantity.as_ref(), Some(QueryQuantity {
                            domain: QueryDomain::SourceCounter { counter: super::CounterKind::PlusOnePlusOne },
                            reduction: QueryReduction::Count, ..
                        }))
                    {
                        return Err("first own X spell requires a source plus-one counter reduction");
                    }
                }
                CastPriceRule::FirstMatchingSpell => {
                    let types_only = ObjectPredicate {
                        zones: vec![Zone::Stack], types_all: self.predicate.types_all.clone(),
                        types_any: self.predicate.types_any.clone(), ..ObjectPredicate::default()
                    };
                    if !default_shape || self.applies_to_self || self.condition.is_some()
                        || self.generic_reduction == 0 || self.predicate != types_only
                        || (types_only.types_all.is_empty() && types_only.types_any.is_empty())
                    {
                        return Err("first matching spell requires a fixed type-only ambient reduction");
                    }
                }
                CastPriceRule::ControlledCreatureTypes { maximum } => {
                    if !default_shape || !self.applies_to_self || self.condition.is_some()
                        || self.generic_reduction == 0 || *maximum == 0
                        || self.predicate != (ObjectPredicate { zones: vec![Zone::Stack], ..ObjectPredicate::default() })
                    {
                        return Err("capped creature types require a generic self discount");
                    }
                }
                CastPriceRule::AdventurePermanent => {
                    let permanent = ObjectPredicate {
                        zones: vec![Zone::Stack],
                        types_any: vec![super::CardType::Artifact, super::CardType::Battle,
                            super::CardType::Creature, super::CardType::Enchantment,
                            super::CardType::Planeswalker],
                        ..ObjectPredicate::default()
                    };
                    if !default_shape || self.applies_to_self || self.condition.is_some()
                        || self.generic_reduction != 1 || self.predicate != permanent
                        || self.affected_controller != AffectedSpellController::SourceController
                    {
                        return Err("Adventure permanent discount requires its fixed controller scope");
                    }
                }
                CastPriceRule::SecondSpell | CastPriceRule::FromGraveyard | CastPriceRule::OutsideHand => {
                    if !default_shape || self.applies_to_self || self.condition.is_some() || self.generic_reduction == 0 {
                        return Err("origin and ordinal require a battlefield spell reduction");
                    }
                }
            }
        }
        if self.generic_reduction == 0 && self.generic_increase == 0
            && !matches!(self.rule, Some(CastPriceRule::Colored { .. } | CastPriceRule::ChosenCreatureType { .. }
                | CastPriceRule::OpponentCastTwoSpells | CastPriceRule::ColoredPerObject { .. }
                | CastPriceRule::InstantOrSorceryTargetColors { .. }
                | CastPriceRule::OptionalLifeColoredReduction { .. })) {
            return Err("cast cost modifiers must be positive");
        }
        if self.generic_reduction > 0 && self.generic_increase > 0 {
            return Err("cast cost modifiers cannot both reduce and increase cost");
        }
        if self.applies_to_self
            && self.rule.is_none()
            && self.quantity.is_none()
            && self.condition.is_none()
            && self.target_condition.is_none()
        {
            return Err("self cast reductions require one admitted quantity or condition");
        }
        if let Some(target_condition) = &self.target_condition {
            if let Some(TargetPredicateFilter::StackItem(filter)) = target_condition.target_predicate
                && (!matches!(filter, StackItemFilter::TargetsControlledCreatureWithPowerAtLeast(power) if power > 0)
                    || !self.applies_to_self || self.affected_controller != AffectedSpellController::SourceController
                    || self.generic_reduction == 0 || self.condition.is_some() || self.quantity.is_some()
                    || self.predicate != (ObjectPredicate { zones: vec![Zone::Stack], ..ObjectPredicate::default() }))
            {
                return Err("stack target cast reduction requires a positive source-local power condition");
            }
            if !self.applies_to_self {
                use super::object_predicate::ControllerRelation;
                let source = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    is_source: true,
                    ..ObjectPredicate::default()
                };
                let commander = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    commander: Some(true),
                    controller: ControllerRelation::ContextController,
                    ..ObjectPredicate::default()
                };
                let spell = ObjectPredicate {
                    zones: vec![Zone::Stack],
                    ..ObjectPredicate::default()
                };
                let creature = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![super::CardType::Creature],
                    ..ObjectPredicate::default()
                };
                let controlled_subject = ObjectPredicate {
                    zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                    ..ObjectPredicate::default()
                };
                let controlled_query =
                    target_condition == &(ObjectPredicate {
                        types_any: vec![super::CardType::Creature, super::CardType::Planeswalker],
                        ..controlled_subject.clone()
                    })
                    || (target_condition.subtypes_all.len() == 1
                        && target_condition == &(ObjectPredicate {
                            subtypes_all: target_condition.subtypes_all.clone(), ..controlled_subject
                        }));
                let tax = self.affected_controller == AffectedSpellController::Opponents
                    && self.generic_increase > 0
                    && (target_condition == &source || target_condition == &commander || controlled_query);
                let reduction = self.generic_reduction == 2 && (
                    (self.affected_controller == AffectedSpellController::SourceController
                        && target_condition == &creature)
                    || (matches!(self.affected_controller,
                        AffectedSpellController::AllPlayers | AffectedSpellController::SourceController)
                        && target_condition == &source));
                if !(tax || reduction) || self.quantity.is_some() || self.condition.is_some()
                    || self.predicate != spell
                {
                    return Err("unsupported ambient target-dependent spell price");
                }
            }
            target_condition
                .validate()
                .map_err(|_| "invalid cast cost modifier target_condition")?;
        }
        if let Some(condition) = &self.condition {
            condition
                .validate_for_effect()
                .map_err(|_| "invalid cast cost modifier condition")?;
        }
        if let Some(quantity) = &self.quantity {
            quantity
                .validate()
                .map_err(|_| "invalid cast cost modifier quantity")?;
            let domain_ok = match &quantity.domain {
                QueryDomain::Battlefield
                | QueryDomain::ControllerDevotion(_)
                | QueryDomain::ControllerDevotionColors(_)
                | QueryDomain::ControllerHandCount
                | QueryDomain::ControllerExperienceCounters
                | QueryDomain::ControllerSpeed
                | QueryDomain::OpponentCount
                | QueryDomain::PartySize
                | QueryDomain::OpponentPoisonCounters
                | QueryDomain::ControllerLifeTotal
                | QueryDomain::ControllerCommanderCastCount
                | QueryDomain::PlayersAtOrBelowHalfStartingLife
                | QueryDomain::OpponentsWithMoreLands
                | QueryDomain::OpponentsWithFewerCreatures
                | QueryDomain::OpponentsBelowHalfStartingLife
                | QueryDomain::ControllerTransformedPermanents
                | QueryDomain::ControlledCreatureAuras
                | QueryDomain::ControllerUnspentMana
                | QueryDomain::OwnedCommandersMaxManaValue
                | QueryDomain::CreaturesAttackingController
                | QueryDomain::PlayersControllingMoreLands => true,
                QueryDomain::BasicLandTypes { scope }
                | QueryDomain::Graveyard { scope }
                | QueryDomain::Exile { scope }
                | QueryDomain::Hand { scope } => {
                    !matches!(scope, ZoneScope::TargetPlayer | ZoneScope::EachPlayer)
                }
                // A spell being cast is not on the battlefield yet, so source
                // counters are only readable for ambient battlefield modifiers.
                QueryDomain::SourceCounter { .. }
                | QueryDomain::SourceTotalCounters
                | QueryDomain::SourceStat { .. }
                | QueryDomain::AttachedObjectTotalCounters
                | QueryDomain::AttachedObjectManaValue
                | QueryDomain::SourceLinkedExile
                | QueryDomain::LinkedOpponentDefinition(_)
                | QueryDomain::LinkedOpponentHand => {
                    !self.applies_to_self
                }
                // These turn-history metrics read journal events emitted live
                // without requiring SpellCast.facts.
                QueryDomain::TurnHistory(metric) => match metric {
                    TurnMetric::OpponentsAttacked
                    | TurnMetric::ControlsGreatestPowerCreature
                    | TurnMetric::PlayersWhoDiscarded => true,
                    TurnMetric::ControllerDamageReceived => false,
                    TurnMetric::SpellsCast { scope }
                    | TurnMetric::CardsDrawn { scope }
                    | TurnMetric::LifeGained { scope }
                    | TurnMetric::LifeLost { scope }
                    | TurnMetric::MaxPlayerLifeLost { scope }
                    | TurnMetric::CreaturesDied { scope }
                    | TurnMetric::PermanentsLeft { scope, .. }
                    | TurnMetric::PermanentsEntered { scope, .. }
                    | TurnMetric::CardsArrivedGraveyard { scope, .. }
                    | TurnMetric::CreaturesAttacked { scope }
                    | TurnMetric::SpellsWarped { scope }
                    | TurnMetric::NonhandSpellsCast { scope }
                    | TurnMetric::CardsDiscarded { scope }
                    | TurnMetric::CardsLeftGraveyard { scope }
                    | TurnMetric::PermanentsSacrificed { scope, .. }
                    | TurnMetric::SpellsCastFromOrigin { scope, .. }
                    | TurnMetric::CardsArrivedExile { scope }
                    | TurnMetric::PermanentsArrivedHand { scope }
                    | TurnMetric::CommittedCrime { scope }
                    | TurnMetric::CompletedDungeon { scope } => {
                        !matches!(scope, ZoneScope::TargetPlayer | ZoneScope::EachPlayer)
                    }
                    // actions.rs currently emits EventKind::SpellCast with facts: None,
                    // so typed spell-history metrics fail closed in read_turn_history.
                    TurnMetric::NoncreatureSpellsCast { .. }
                    | TurnMetric::InstantOrSorcerySpellsCast { .. }
                    | TurnMetric::NontokenCreaturesDied
                    | TurnMetric::NontokenCreaturesDiedIntoOwnGraveyard
                    | TurnMetric::PermanentsOfSubtypeDied { .. }
                    | TurnMetric::ControlledSubtypeEntries { .. }
                    | TurnMetric::ControlledNontokenCreaturesEntered
                    | TurnMetric::OpponentsWhoDrewAtLeastTwo
                    | TurnMetric::OpponentsWhoHadTwoLandsEnter
                    | TurnMetric::CreatureSpellsCast { .. }
                    | TurnMetric::ControllerTokensCreated => false,
                },
                // AttachedToSource has no receiver on cast, Library is hidden, and Sum is not a cast cost modifier domain.
                QueryDomain::AttachedToSource | QueryDomain::Library { .. } => false,
                // A characteristic definition is not an authored cast price.
                QueryDomain::OpponentCharacteristicValue(_) | QueryDomain::ControllerLargestCreatureTypeGroup => false,
                QueryDomain::Sum { terms } => self.applies_to_self && terms.len() == 2
                    && terms[0].domain != terms[1].domain
                    && terms.iter().all(|term| term.reduction == QueryReduction::Count
                        && match term.domain {
                            QueryDomain::Battlefield => term.predicate.controller == super::ControllerRelation::ContextController,
                            QueryDomain::Graveyard { scope: ZoneScope::Controller }
                            | QueryDomain::Exile { scope: ZoneScope::Controller } => true,
                            _ => false,
                        }),
            };
            // The V6 self-price metric counts distinct effective names among
            // the caster's lands. Keep other domains and ambient prices closed.
            let distinct_land_names = quantity.reduction == QueryReduction::DistinctPublicNames
                && self.applies_to_self
                && self.generic_reduction > 0
                && quantity.domain == QueryDomain::Battlefield
                && quantity.predicate == (ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: super::ControllerRelation::ContextController,
                    types_all: vec![super::CardType::Land],
                    ..ObjectPredicate::default()
                });
            if !domain_ok
                || !distinct_land_names && !matches!(
                    quantity.reduction,
                    QueryReduction::Count
                        | QueryReduction::Sum(_)
                        | QueryReduction::Maximum(_)
                        | QueryReduction::MaximumManaValue
                        | QueryReduction::SumManaValue
                        | QueryReduction::DistinctManaValues
                        | QueryReduction::DistinctTypes
                        | QueryReduction::DistinctColors
                        | QueryReduction::Distinct(_)
                        | QueryReduction::NamedCounterTotal(_)
                )
            {
                return Err("cast cost modifier quantity requires an admitted stable domain");
            }
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ActivationAbilityScope {
    #[default]
    All,
    Equip,
    Nonmana,
    Cycling,
    Ninjutsu,
    Boast,
    Loyalty,
    RoomUnlock,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ActivationSubjectRelation {
    #[default]
    Any,
    Query,
    OtherEquipment,
    EnchantedObject,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ActivationTargetRelation {
    #[default]
    Source,
    Attached,
    Query,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationTargetCondition {
    pub relation: ActivationTargetRelation,
    #[serde(default)]
    pub controller_relation: AffectedSpellController,
    #[serde(default)]
    pub predicate: ObjectPredicate,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCostModifier {
    #[serde(default)]
    pub ability_scope: ActivationAbilityScope,
    #[serde(default)]
    pub affected_controller: AffectedSpellController,
    #[serde(default)]
    pub subject_relation: ActivationSubjectRelation,
    #[serde(default)]
    pub predicate: ObjectPredicate,
    #[serde(default)]
    pub generic_reduction: u16,
    #[serde(default)]
    pub generic_increase: u16,
    #[serde(default)]
    pub minimum_mana: u16,
    #[serde(default, skip_serializing_if = "is_false")]
    pub source_is_provider: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target_condition: Option<ActivationTargetCondition>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub scale_by_source_power: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub scale_by_controlled_count: Option<ObjectPredicate>,
}

impl ActivationCostModifier {
    pub fn validate(&self) -> Result<(), &'static str> {
        if self.generic_reduction == 0 && self.generic_increase == 0 {
            return Err("activation cost modifiers must be positive");
        }
        if self.generic_reduction > 0 && self.generic_increase > 0 {
            return Err("activation cost modifiers cannot both reduce and increase cost");
        }
        if self.scale_by_source_power && self.generic_increase > 0 {
            return Err("source-power activation cost scaling only supports reductions");
        }
        if matches!(self.ability_scope, ActivationAbilityScope::Loyalty | ActivationAbilityScope::RoomUnlock) {
            let battlefield = ObjectPredicate { zones:vec![Zone::Battlefield], ..Default::default() };
            let scoped_axes = match self.ability_scope {
                ActivationAbilityScope::Loyalty => self.affected_controller == AffectedSpellController::Opponents
                    && self.subject_relation == ActivationSubjectRelation::Query
                    && self.generic_increase > 0 && self.generic_reduction == 0
                    && self.predicate == (ObjectPredicate { types_all:vec![CardType::Planeswalker], ..battlefield }),
                ActivationAbilityScope::RoomUnlock => self.affected_controller == AffectedSpellController::SourceController
                    && self.subject_relation == ActivationSubjectRelation::Any
                    && self.generic_reduction > 0 && self.generic_increase == 0 && self.predicate == battlefield,
                _ => unreachable!(),
            };
            if !scoped_axes || self.minimum_mana != 0 || self.source_is_provider
                || self.target_condition.is_some() || self.scale_by_source_power || self.scale_by_controlled_count.is_some()
            {
                return Err("loyalty and unlock price modifiers require their exact subject and payment scope");
            }
        }
        if self.ability_scope == ActivationAbilityScope::Ninjutsu
            && (self.affected_controller != AffectedSpellController::SourceController
                || self.subject_relation != ActivationSubjectRelation::Any
                || self.predicate != (ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() })
                || self.generic_reduction == 0 || self.generic_increase != 0 || self.minimum_mana != 0
                || self.source_is_provider || self.target_condition.is_some() || self.scale_by_source_power
                || self.scale_by_controlled_count.is_some())
        {
            return Err("ninjutsu reduction requires the provider controller and a fixed generic reduction");
        }
        if let Some(predicate) = &self.scale_by_controlled_count
            && (self.ability_scope != ActivationAbilityScope::Boast
                || self.affected_controller != AffectedSpellController::SourceController
                || self.subject_relation != ActivationSubjectRelation::Any
                || self.predicate != (ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() })
                || self.generic_reduction == 0 || self.generic_increase != 0 || self.minimum_mana != 0
                || self.source_is_provider || self.target_condition.is_some() || self.scale_by_source_power
                || *predicate != (ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: super::ControllerRelation::ContextController,
                    subtypes_all: vec!["dragon".into()],
                    ..Default::default()
                }))
        {
            return Err("Boast cost scaling requires the exact controlled Dragon count");
        }
        self.predicate
            .validate()
            .map_err(|_| "invalid activation cost modifier predicate")?;
        if let Some(target_condition) = &self.target_condition {
            target_condition
                .predicate
                .validate()
                .map_err(|_| "invalid activation cost modifier target_condition")?;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn battlefield_creature() -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        }
    }

    #[test]
    fn up_to_and_distinct_controllers_validate_strictly() {
        let up_to = TargetCount::up_to(2);
        assert!(up_to.is_up_to());
        assert!(up_to.validate().is_ok());
        assert!(TargetCount::up_to(0).validate().is_err());

        let distinct = TargetGroup {
            distinct_controllers: true,
            ..TargetGroup::new(
                TargetGroupId(0),
                TargetRequirement::Object {
                    predicate: battlefield_creature(),
                },
                up_to,
            )
        };
        assert!(distinct.validate().is_ok());

        let graveyard_distinct = TargetGroup {
            requirement: TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
            },
            ..distinct.clone()
        };
        assert!(graveyard_distinct.validate().is_err());

        let divided_up_to = TargetGroup {
            division: Some(2),
            distinct_controllers: false,
            ..distinct
        };
        assert!(divided_up_to.validate().is_err());

        assert!(TargetRequirement::OpponentPlayer.is_opponent_only());
        assert!(TargetRequirement::OpponentPlayer.requires_v6());
        assert!(!TargetRequirement::Player.requires_v6());
    }

    #[test]
    fn ordered_permanent_returns_accept_both_exact_type_orders() {
        use crate::game::artifacts::{CardType, Operation};
        let battlefield = TargetGroup::new(TargetGroupId(0), TargetRequirement::Object {
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
        }, TargetCount::Fixed(1));
        let mut graveyard = TargetGroup::new(TargetGroupId(1), TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Artifact, CardType::Battle, CardType::Creature,
                    CardType::Enchantment, CardType::Land, CardType::Planeswalker],
                ..Default::default()
            },
            maximum_mana_value: None,
        }, TargetCount::Fixed(1));
        let body = Some([Operation::ReturnToHand { target: 0 }, Operation::ReturnToHand { target: 1 }]);
        assert_eq!(TargetGroup::battlefield_then_own_graveyard_return(&[battlefield.clone(), graveyard.clone()]), body);
        let TargetRequirement::OwnGraveyard { predicate, .. } = &mut graveyard.requirement else { unreachable!() };
        predicate.types_any.sort_unstable();
        assert_eq!(TargetGroup::battlefield_then_own_graveyard_return(&[battlefield.clone(), graveyard.clone()]), body);
        let TargetRequirement::OwnGraveyard { predicate, .. } = &mut graveyard.requirement else { unreachable!() };
        predicate.types_any[0] = CardType::Sorcery;
        assert!(TargetGroup::battlefield_then_own_graveyard_return(&[battlefield, graveyard]).is_none());
    }

    #[test]
    fn expanded_target_requirements_validate_and_classify() {
        let stack_pred = ObjectPredicate {
            zones: vec![Zone::Stack],
            ..ObjectPredicate::default()
        };
        let graveyard_pred = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            ..ObjectPredicate::default()
        };
        let exile_pred = ObjectPredicate {
            zones: vec![Zone::Exile],
            ..ObjectPredicate::default()
        };

        assert!(TargetRequirement::TargetController.is_player());
        assert!(TargetRequirement::TargetController.requires_v6());
        assert!(TargetRequirement::Planeswalker.is_battlefield_object());
        assert!(TargetRequirement::Planeswalker.requires_v4());
        assert!(TargetRequirement::Battle.requires_v6());
        assert!(TargetRequirement::CreatureOrPlaneswalker.requires_v4());
        assert!(
            TargetRequirement::StackSpellOrAbility {
                exclude_self: true,
                predicate: Some(stack_pred.clone()),
            }
            .is_stack()
        );
        assert!(
            TargetRequirement::StackSpellOrAbility {
                exclude_self: true,
                predicate: Some(stack_pred),
            }
            .validate()
            .is_ok()
        );
        assert!(
            TargetRequirement::AnyGraveyard {
                predicate: graveyard_pred,
                maximum_mana_value: Some(3),
            }
            .validate()
            .is_ok()
        );
        assert!(
            TargetRequirement::AnyGraveyard {
                predicate: battlefield_creature(),
                maximum_mana_value: None,
            }
            .validate()
            .is_err()
        );
        assert!(
            TargetRequirement::Exile {
                predicate: exile_pred,
            }
            .validate()
            .is_ok()
        );
        assert!(
            TargetRequirement::Exile {
                predicate: battlefield_creature(),
            }
            .validate()
            .is_err()
        );
    }

    #[test]
    fn target_count_variants_and_division_spec_validate() {
        assert!(TargetCount::UpTo(3).is_up_to());
        assert!(TargetCount::UpTo(0).validate().is_err());
        assert!(
            TargetCount::AnnouncedX {
                minimum: 0,
                coefficient: 1,
                up_to: true,
            }
            .is_dynamic()
        );
        assert!(
            TargetCount::AnnouncedX {
                minimum: 1,
                coefficient: 1,
                up_to: true,
            }
            .validate()
            .is_err()
        );
        assert!(
            TargetCount::AnnouncedX {
                minimum: 0,
                coefficient: 0,
                up_to: false,
            }
            .validate()
            .is_err()
        );
        assert!(TargetCount::AnyNumber { minimum: 0 }.validate().is_ok());

        let divided = TargetGroup {
            division_spec: Some(TargetDivision::fixed_damage(3)),
            ..TargetGroup::new(
                TargetGroupId(0),
                TargetRequirement::AnyTarget,
                TargetCount::Range {
                    minimum: 0,
                    maximum: 3,
                },
            )
        };
        assert!(divided.validate().is_ok());

        let underflow = TargetGroup {
            division_spec: Some(TargetDivision::fixed_damage(2)),
            ..divided.clone()
        };
        assert!(underflow.validate().is_err());

        let conflict = TargetGroup {
            division: Some(3),
            ..divided
        };
        assert!(conflict.validate().is_err());

        let variable = TargetDivision {
            kind: TargetDivisionKind::Damage,
            total: TargetDivisionTotal::AnnouncedX {
                increment: 0,
                double_from: Some(6),
            },
            min_per_target: 1,
        };
        assert!(variable.validate(TargetCount::AnyNumber { minimum: 0 }).is_ok());
        assert!(
            TargetDivision {
                total: TargetDivisionTotal::AnnouncedX {
                    increment: 1,
                    double_from: Some(6),
                },
                ..variable
            }
            .validate(TargetCount::AnyNumber { minimum: 0 })
            .is_err()
        );
    }

    #[test]
    fn group_distinctness_and_serde_backwards_compat() {
        let valid = TargetGroup {
            globally_distinct: true,
            different_from_groups: vec![TargetGroupId(0)],
            ..TargetGroup::new(
                TargetGroupId(1),
                TargetRequirement::Creature,
                TargetCount::Fixed(1),
            )
        };
        assert!(valid.validate().is_ok());

        let self_ref = TargetGroup {
            different_from_groups: vec![TargetGroupId(1)],
            ..valid.clone()
        };
        assert!(self_ref.validate().is_err());

        let dup_ref = TargetGroup {
            different_from_groups: vec![TargetGroupId(0), TargetGroupId(0)],
            ..valid.clone()
        };
        assert!(dup_ref.validate().is_err());

        // Legacy JSON without new #[serde(default)] fields must still deserialize.
        let legacy_json = r#"{"id":0,"requirement":"creature","count":{"fixed":1}}"#;
        let decoded: TargetGroup = serde_json::from_str(legacy_json).expect("legacy TargetGroup");
        assert!(!decoded.same_owner);
        assert!(!decoded.globally_distinct);
        assert!(decoded.different_from_groups.is_empty());
        assert!(decoded.division_spec.is_none());

        // `same_owner: false` is skipped on serialization; `same_owner: true` round-trips.
        let skipped = serde_json::to_string(&decoded).expect("serialize legacy TargetGroup");
        assert!(!skipped.contains("same_owner"));

        let same_owner_gy = TargetGroup {
            same_owner: true,
            ..TargetGroup::new(
                TargetGroupId(0),
                TargetRequirement::AnyGraveyard {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        ..ObjectPredicate::default()
                    },
                    maximum_mana_value: None,
                },
                TargetCount::up_to(2),
            )
        };
        assert!(same_owner_gy.validate().is_ok());
        assert!(same_owner_gy.validates_owners(&[]));
        assert!(same_owner_gy.validates_owners(&[SeatId(1)]));
        assert!(same_owner_gy.validates_owners(&[SeatId(1), SeatId(1)]));
        assert!(!same_owner_gy.validates_owners(&[SeatId(0), SeatId(1)]));
        let rt_json = serde_json::to_string(&same_owner_gy).expect("serialize same_owner group");
        assert!(rt_json.contains("\"same_owner\":true"));
        let rt_decoded: TargetGroup =
            serde_json::from_str(&rt_json).expect("deserialize same_owner group");
        assert_eq!(rt_decoded, same_owner_gy);

        let bad_bf_same_owner = TargetGroup {
            same_owner: true,
            ..TargetGroup::new(
                TargetGroupId(0),
                TargetRequirement::Creature,
                TargetCount::up_to(2),
            )
        };
        assert!(bad_bf_same_owner.validate().is_err());

        let bad_both = TargetGroup {
            distinct_controllers: true,
            ..same_owner_gy
        };
        assert!(bad_both.validate().is_err());

        assert!(valid.validates_distinctness(&[10u32], &[&20u32]));
        assert!(!valid.validates_distinctness(&[10u32], &[&10u32]));
        assert!(!valid.validates_distinctness(&[10u32, 10u32], &[]));

        let distinct_ctrl = TargetGroup {
            distinct_controllers: true,
            ..TargetGroup::new(
                TargetGroupId(0),
                TargetRequirement::Creature,
                TargetCount::up_to(2),
            )
        };
        assert!(distinct_ctrl.validates_controllers(&[SeatId(0), SeatId(1)]));
        assert!(!distinct_ctrl.validates_controllers(&[SeatId(0), SeatId(0)]));

        assert!(
            TargetCount::AnnouncedX {
                minimum: 0,
                coefficient: 2,
                up_to: true,
            }
            .matches_count(3, Some(2), None)
            .unwrap()
        );
        assert!(
            !TargetCount::AnnouncedX {
                minimum: 0,
                coefficient: 2,
                up_to: true,
            }
            .matches_count(5, Some(2), None)
            .unwrap()
        );
        assert!(
            TargetDivision {
                kind: TargetDivisionKind::Damage,
                total: TargetDivisionTotal::AnnouncedX {
                    increment: 0,
                    double_from: Some(6),
                },
                min_per_target: 1,
            }
            .matches_shares(&[6, 6], Some(6))
            .unwrap()
        );
        assert!(TargetRequirement::Creature.matches_zone(Zone::Battlefield));
        assert!(!TargetRequirement::Player.matches_zone(Zone::Battlefield));
    }

    #[test]
    fn opponent_player_or_planeswalker_and_cost_modifier_extensions() {
        let req = TargetRequirement::OpponentPlayerOrPlaneswalker;
        assert!(req.is_opponent_only());
        assert!(req.is_player());
        assert!(req.requires_v6());
        assert!(!req.requires_v4());
        assert!(req.validate().is_ok());
        assert!(req.matches_zone(Zone::Battlefield));
        assert!(!req.matches_zone(Zone::Graveyard));

        let pop_req = TargetRequirement::PlayerOrPlaneswalker;
        assert!(!pop_req.is_opponent_only());
        assert!(pop_req.is_player());
        assert!(!pop_req.is_stack());
        assert!(!pop_req.is_battlefield_object());
        assert!(pop_req.requires_v6());
        assert!(!pop_req.requires_v4());
        assert!(pop_req.validate().is_ok());
        assert!(pop_req.matches_zone(Zone::Battlefield));
        assert!(!pop_req.matches_zone(Zone::Graveyard));
        let pop_json = serde_json::to_string(&pop_req).expect("serialize PlayerOrPlaneswalker");
        assert_eq!(pop_json, r#""player_or_planeswalker""#);
        let pop_roundtrip: TargetRequirement =
            serde_json::from_str(&pop_json).expect("deserialize PlayerOrPlaneswalker");
        assert_eq!(pop_roundtrip, pop_req);

        let legacy_mod_json = r#"{"predicate":{},"generic_reduction":1}"#;
        let legacy_mod: CastCostModifier =
            serde_json::from_str(legacy_mod_json).expect("legacy CastCostModifier");
        assert_eq!(legacy_mod.generic_reduction, 1);
        assert_eq!(legacy_mod.generic_increase, 0);
        assert_eq!(
            legacy_mod.affected_controller,
            AffectedSpellController::SourceController
        );
        assert!(legacy_mod.validate().is_ok());

        let tax_mod = CastCostModifier {
            rule: None,
            predicate: ObjectPredicate::default(),
            generic_reduction: 0,
            generic_increase: 2,
            affected_controller: AffectedSpellController::Opponents,
            quantity: None,
            applies_to_self: false,
            condition: None,
            target_condition: None,
        };
        assert!(tax_mod.validate().is_ok());
        assert!(!tax_mod.requires_v6());
        assert_eq!(legacy_mod.condition, None);
        assert!(!legacy_mod.requires_v6());

        let zero_mod = CastCostModifier {
            generic_increase: 0,
            ..tax_mod.clone()
        };
        assert!(zero_mod.validate().is_err());

        let both_mod = CastCostModifier {
            generic_reduction: 1,
            ..tax_mod
        };
        assert!(both_mod.validate().is_err());
    }

    #[test]
    fn cast_cost_modifier_condition_and_quantity_domains_validate() {
        use crate::game::artifacts::instruction::CounterKind;
        use crate::game::artifacts::quantity::{EffectiveStat, TurnMetric, ZoneScope};
        use crate::game::artifacts::{CardType, ManaColor};

        let base = CastCostModifier {
            rule: None,
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                ..ObjectPredicate::default()
            },
            generic_reduction: 1,
            generic_increase: 0,
            affected_controller: AffectedSpellController::SourceController,
            quantity: None,
            applies_to_self: false,
            condition: None,
            target_condition: None,
        };

        let cond_mod = CastCostModifier {
            condition: Some(PublicCondition::ControllerControlsOwnCommander),
            ..base.clone()
        };
        assert!(cond_mod.validate().is_ok());
        assert!(cond_mod.requires_v6());
        let json = serde_json::to_string(&cond_mod).expect("serialize conditioned CastCostModifier");
        let roundtrip: CastCostModifier =
            serde_json::from_str(&json).expect("deserialize conditioned CastCostModifier");
        assert_eq!(roundtrip, cond_mod);

        let bad_cond = CastCostModifier {
            condition: Some(PublicCondition::SourceCounterAtLeast {
                counter: CounterKind::PlusOnePlusOne,
                minimum: 0,
            }),
            ..base.clone()
        };
        assert!(bad_cond.validate().is_err());

        let self_no_qty = CastCostModifier {
            applies_to_self: true,
            ..base.clone()
        };
        assert!(self_no_qty.validate().is_err());

        let self_cond_only = CastCostModifier {
            applies_to_self: true,
            condition: Some(PublicCondition::ControllerControlsOwnCommander),
            ..base.clone()
        };
        assert!(self_cond_only.validate().is_ok());
        assert!(self_cond_only.requires_v6());

        let bf_qty = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: battlefield_creature(),
            reduction: QueryReduction::Count,
        };
        let ambient_scaled = CastCostModifier {
            quantity: Some(bf_qty),
            applies_to_self: false,
            ..base.clone()
        };
        assert!(ambient_scaled.validate().is_ok());
        assert!(ambient_scaled.requires_v6());

        for domain in [
            QueryDomain::BasicLandTypes {
                scope: ZoneScope::Controller,
            },
            QueryDomain::ControllerDevotion(ManaColor::Green),
        ] {
            let m = CastCostModifier {
                quantity: Some(QueryQuantity {
                    domain,
                    predicate: battlefield_creature(),
                    reduction: QueryReduction::Count,
                }),
                applies_to_self: true,
                ..base.clone()
            };
            assert!(m.validate().is_ok());
            assert!(m.requires_v6());
        }

        let exp_mod = CastCostModifier {
            quantity: Some(QueryQuantity {
                domain: QueryDomain::ControllerExperienceCounters,
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            }),
            applies_to_self: false,
            ..base.clone()
        };
        assert!(exp_mod.validate().is_ok());
        assert!(exp_mod.requires_v6());

        let source_counter_qty = QueryQuantity {
            domain: QueryDomain::SourceCounter {
                counter: CounterKind::PlusOnePlusOne,
            },
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        let ambient_counter = CastCostModifier {
            quantity: Some(source_counter_qty.clone()),
            applies_to_self: false,
            ..base.clone()
        };
        assert!(ambient_counter.validate().is_ok());
        let self_counter = CastCostModifier {
            quantity: Some(source_counter_qty),
            applies_to_self: true,
            ..base.clone()
        };
        assert!(self_counter.validate().is_err());

        for metric in [
            TurnMetric::OpponentsAttacked,
            TurnMetric::SpellsCast {
                scope: ZoneScope::Controller,
            },
            TurnMetric::CardsDrawn {
                scope: ZoneScope::Controller,
            },
            TurnMetric::LifeGained {
                scope: ZoneScope::Controller,
            },
            TurnMetric::LifeLost {
                scope: ZoneScope::Opponent,
            },
        ] {
            let turn_history = CastCostModifier {
                quantity: Some(QueryQuantity {
                    domain: QueryDomain::TurnHistory(metric),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                }),
                applies_to_self: false,
                ..base.clone()
            };
            assert!(turn_history.validate().is_ok());
            assert!(turn_history.requires_v6());
        }

        for metric in [
            TurnMetric::NoncreatureSpellsCast {
                scope: ZoneScope::Controller,
            },
            TurnMetric::InstantOrSorcerySpellsCast {
                scope: ZoneScope::Controller,
            },
        ] {
            let turn_history_typed = CastCostModifier {
                quantity: Some(QueryQuantity {
                    domain: QueryDomain::TurnHistory(metric),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                }),
                applies_to_self: false,
                ..base.clone()
            };
            assert!(turn_history_typed.validate().is_err());
        }

        let bf_creatures = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        for stat in [EffectiveStat::Power, EffectiveStat::Toughness] {
            let max_stat = CastCostModifier {
                quantity: Some(QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: bf_creatures.clone(),
                    reduction: QueryReduction::Maximum(stat),
                }),
                applies_to_self: true,
                ..base.clone()
            };
            assert!(max_stat.validate().is_ok());
        }

        let max_non_creature = CastCostModifier {
            quantity: Some(QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: battlefield_creature(),
                reduction: QueryReduction::Maximum(EffectiveStat::Power),
            }),
            applies_to_self: true,
            ..base.clone()
        };
        assert!(max_non_creature.validate().is_err());

        let distinct_types_gy = CastCostModifier {
            quantity: Some(QueryQuantity {
                domain: QueryDomain::Graveyard {
                    scope: ZoneScope::Controller,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::DistinctTypes,
            }),
            applies_to_self: true,
            ..base.clone()
        };
        assert!(distinct_types_gy.validate().is_ok());
        assert!(distinct_types_gy.requires_v6());

        let distinct_colors_bf = CastCostModifier {
            quantity: Some(QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: battlefield_creature(),
                reduction: QueryReduction::DistinctColors,
            }),
            applies_to_self: true,
            ..base.clone()
        };
        assert!(distinct_colors_bf.validate().is_ok());
        assert!(distinct_colors_bf.requires_v6());

        for reduction in [
            QueryReduction::Minimum(EffectiveStat::Power),
            QueryReduction::DistinctSubtypes,
            QueryReduction::MaximumNameCount,
        ] {
            let rejected = CastCostModifier {
                quantity: Some(QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: bf_creatures.clone(),
                    reduction,
                }),
                applies_to_self: false,
                ..base.clone()
            };
            assert!(rejected.validate().is_err());
        }

        let attached_mod = CastCostModifier {
            quantity: Some(QueryQuantity {
                domain: QueryDomain::AttachedToSource,
                predicate: battlefield_creature(),
                reduction: QueryReduction::Count,
            }),
            applies_to_self: false,
            ..base.clone()
        };
        assert!(attached_mod.validate().is_err());

        let library_mod = CastCostModifier {
            quantity: Some(QueryQuantity {
                domain: QueryDomain::Library {
                    scope: ZoneScope::Controller,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Library],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            }),
            applies_to_self: false,
            ..base
        };
        assert!(library_mod.validate().is_err());
    }

    #[test]
    fn cast_cost_modifier_maximum_mana_value_requires_v6() {
        let base = CastCostModifier {
            rule: None,
            predicate: ObjectPredicate::default(),
            generic_reduction: 1,
            generic_increase: 0,
            affected_controller: AffectedSpellController::SourceController,
            condition: None,
            target_condition: None,
            quantity: Some(QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: battlefield_creature(),
                reduction: QueryReduction::MaximumManaValue,
            }),
            applies_to_self: true,
        };
        assert!(base.validate().is_ok());
        assert!(base.requires_v6());
    }

    #[test]
    fn cast_cost_modifier_target_condition_validates_and_requires_v6() {
        let valid = CastCostModifier {
            rule: None,
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                ..ObjectPredicate::default()
            },
            generic_reduction: 2,
            generic_increase: 0,
            affected_controller: AffectedSpellController::SourceController,
            quantity: None,
            applies_to_self: true,
            condition: None,
            target_condition: Some(battlefield_creature()),
        };
        assert!(valid.validate().is_ok());
        assert!(valid.requires_v6());
        let json = serde_json::to_string(&valid).expect("serialize target_condition modifier");
        let roundtrip: CastCostModifier =
            serde_json::from_str(&json).expect("deserialize target_condition modifier");
        assert_eq!(roundtrip, valid);

        let non_self = CastCostModifier {
            applies_to_self: false,
            ..valid.clone()
        };
        assert!(non_self.validate().is_err());

        let mut tax = CastCostModifier {
            generic_increase: 2,
            generic_reduction: 0,
            affected_controller: AffectedSpellController::Opponents,
            ..non_self
        };
        assert!(tax.validate().is_err());
        tax.target_condition = Some(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            is_source: true,
            ..ObjectPredicate::default()
        });
        assert!(tax.validate().is_ok());
        assert!(tax.requires_v6());
        tax.affected_controller = AffectedSpellController::AllPlayers;
        assert!(tax.validate().is_err());

        let invalid_predicate = CastCostModifier {
            target_condition: Some(ObjectPredicate {
                zones: Vec::new(),
                ..ObjectPredicate::default()
            }),
            ..valid
        };
        assert!(invalid_predicate.validate().is_err());
    }

    #[test]
    fn stack_ability_kind_and_source_predicate_validate_and_roundtrip() {
        use crate::game::artifacts::CardType;

        assert_eq!(StackAbilityKind::default(), StackAbilityKind::Any);
        assert!(StackAbilityKind::Any.is_any());
        assert!(!StackAbilityKind::Activated.is_any());
        assert!(!StackAbilityKind::Triggered.is_any());

        let any_ability = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Any,
            source_predicate: None,
        };
        assert!(any_ability.is_stack());
        assert!(!any_ability.is_player());
        assert!(!any_ability.is_opponent_only());
        assert!(!any_ability.is_battlefield_object());
        assert!(any_ability.requires_v6());
        assert!(!any_ability.requires_v4());
        assert!(any_ability.matches_zone(Zone::Stack));
        assert!(!any_ability.matches_zone(Zone::Battlefield));
        assert!(any_ability.validate().is_ok());

        let any_json = serde_json::to_string(&any_ability).expect("serialize any StackAbility");
        assert_eq!(any_json, r#"{"stack_ability":{}}"#);
        let any_roundtrip: TargetRequirement =
            serde_json::from_str(&any_json).expect("deserialize any StackAbility");
        assert_eq!(any_roundtrip, any_ability);

        let activated = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Activated,
            source_predicate: None,
        };
        let activated_json =
            serde_json::to_string(&activated).expect("serialize activated StackAbility");
        assert_eq!(activated_json, r#"{"stack_ability":{"kind":"activated"}}"#);
        assert_eq!(
            serde_json::from_str::<TargetRequirement>(&activated_json)
                .expect("deserialize activated StackAbility"),
            activated
        );

        let triggered = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Triggered,
            source_predicate: None,
        };
        let triggered_json =
            serde_json::to_string(&triggered).expect("serialize triggered StackAbility");
        assert_eq!(triggered_json, r#"{"stack_ability":{"kind":"triggered"}}"#);
        assert_eq!(
            serde_json::from_str::<TargetRequirement>(&triggered_json)
                .expect("deserialize triggered StackAbility"),
            triggered
        );

        // Source predicates describe the ability's source object (not the stack entry itself).
        let artifact_or_enchantment_source = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Artifact, CardType::Enchantment],
            ..ObjectPredicate::default()
        };
        let green_slime = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Any,
            source_predicate: Some(artifact_or_enchantment_source.clone()),
        };
        assert!(green_slime.validate().is_ok());
        assert!(green_slime.requires_v6());
        assert!(!green_slime.requires_v4());
        let slime_json = serde_json::to_string(&green_slime).expect("serialize filtered StackAbility");
        let slime_roundtrip: TargetRequirement =
            serde_json::from_str(&slime_json).expect("deserialize filtered StackAbility");
        assert_eq!(slime_roundtrip, green_slime);

        let multi_zone_source = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Activated,
            source_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield, Zone::Graveyard],
                ..ObjectPredicate::default()
            }),
        };
        assert!(multi_zone_source.validate().is_ok());

        let v4_source = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Triggered,
            source_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_none: vec![CardType::Land],
                ..ObjectPredicate::default()
            }),
        };
        assert!(v4_source.validate().is_ok());
        assert!(v4_source.requires_v4());
        assert!(v4_source.requires_v6());

        let empty_zone_source = TargetRequirement::StackAbility {
            kind: StackAbilityKind::Any,
            source_predicate: Some(ObjectPredicate {
                zones: Vec::new(),
                ..ObjectPredicate::default()
            }),
        };
        assert!(empty_zone_source.validate().is_err());

        assert!(
            serde_json::from_str::<TargetRequirement>(r#"{"stack_ability":{"exclude_self":true}}"#)
                .is_err()
        );
    }

    #[test]
    fn distinct_name_price_is_limited_to_controlled_battlefield_lands() {
        use crate::game::artifacts::{CardType, ControllerRelation};

        let mut modifier = CastCostModifier {
            rule: None,
            generic_reduction: 1,
            generic_increase: 0,
            predicate: ObjectPredicate::default(),
            applies_to_self: true,
            quantity: Some(QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Land],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::DistinctPublicNames,
            }),
            condition: None,
            target_condition: None,
            affected_controller: AffectedSpellController::default(),
        };
        modifier.validate().unwrap();
        assert!(modifier.requires_v6());
        modifier.applies_to_self = false;
        assert!(modifier.validate().is_err());
        modifier.applies_to_self = true;
        modifier.quantity.as_mut().unwrap().predicate.controller = ControllerRelation::Opponent;
        assert!(modifier.validate().is_err());
        let quantity = modifier.quantity.as_mut().unwrap();
        quantity.predicate.controller = ControllerRelation::ContextController;
        quantity.domain = QueryDomain::Graveyard { scope: ZoneScope::Controller };
        quantity.predicate.zones = vec![Zone::Graveyard];
        assert!(modifier.validate().is_err());
    }

    #[test]
    fn characteristic_only_queries_are_refused_for_self_and_ambient_cast_prices() {
        use super::super::quantity::OpponentCharacteristicMetric as Metric;

        for applies_to_self in [false, true] {
            let modifier = |domain| CastCostModifier {
                rule: None,
                generic_reduction: 1,
                generic_increase: 0,
                predicate: ObjectPredicate::default(),
                applies_to_self,
                quantity: Some(QueryQuantity {
                    domain, predicate: ObjectPredicate::default(), reduction: QueryReduction::Count,
                }),
                condition: None,
                target_condition: None,
                affected_controller: AffectedSpellController::default(),
            };
            assert!(modifier(QueryDomain::ControllerLifeTotal).validate().is_ok());
            for metric in [Metric::LargestHand, Metric::HalfHighestLifeRoundedUp, Metric::PermanentsOfSourceChosenColor] {
                assert_eq!(modifier(QueryDomain::OpponentCharacteristicValue(metric)).validate(),
                    Err("cast cost modifier quantity requires an admitted stable domain"));
            }
        }
    }

    #[test]
    fn wave4_quantity_domains_reductions_and_unbound_scopes_validate_strictly() {
        use crate::game::artifacts::CardType;
        let base = CastCostModifier {
            rule: None,
            generic_reduction: 1,
            generic_increase: 0,
            predicate: ObjectPredicate::default(),
            applies_to_self: false,
            quantity: None,
            condition: None,
            target_condition: None,
            affected_controller: AffectedSpellController::default(),
        };
        for domain in [
            QueryDomain::ControllerSpeed,
            QueryDomain::OpponentCount,
            QueryDomain::PartySize,
            QueryDomain::OpponentPoisonCounters,
            QueryDomain::ControllerLifeTotal,
            QueryDomain::ControllerCommanderCastCount,
            QueryDomain::PlayersAtOrBelowHalfStartingLife,
            QueryDomain::OpponentsWithMoreLands,
            QueryDomain::CreaturesAttackingController,
            QueryDomain::PlayersControllingMoreLands,
        ] {
            let m = CastCostModifier {
                quantity: Some(QueryQuantity {
                    domain,
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                }),
                ..base.clone()
            };
            assert!(m.validate().is_ok());
            assert!(m.requires_v6());
        }

        let sum_mv = CastCostModifier {
            quantity: Some(QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::SumManaValue,
            }),
            ..base.clone()
        };
        assert!(sum_mv.validate().is_ok());
        assert!(sum_mv.requires_v6());

        let creature_cast = CastCostModifier {
            quantity: Some(QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::CreatureSpellsCast {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            }),
            ..base.clone()
        };
        assert!(creature_cast.validate().is_err());

        for scope in [ZoneScope::TargetPlayer, ZoneScope::EachPlayer] {
            let bad_graveyard = CastCostModifier {
                quantity: Some(QueryQuantity {
                    domain: QueryDomain::Graveyard { scope },
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Count,
                }),
                ..base.clone()
            };
            assert!(bad_graveyard.validate().is_err());

            let bad_history = CastCostModifier {
                quantity: Some(QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast { scope }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                }),
                ..base.clone()
            };
            assert!(bad_history.validate().is_err());
        }
    }
}
