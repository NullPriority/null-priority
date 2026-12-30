//! Typed declaration restrictions and shared evasion matrix evaluated against current combat pairs.

use super::protection::{ProtectionSource, hexproof_from_blocks, protected_from};
use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardType, ControllerRelation, Keyword, ManaColor,
    ObjectPredicate, PowerBound,
};
use crate::game::layers::{
    CharacteristicFacts, CharacteristicRead, MatchContext, ReadStage, matches, read_quantity_wide,
};
use crate::game::state::{SeatId, Zone};
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

/// Minimum number of blockers required to legally block a creature with menace (CR 702.111b).
pub const MENACE_MIN_BLOCKERS: usize = 2;

/// Whether the assigned blocker count satisfies menace for this attacker.
pub fn menace_satisfied(attacker: &CharacteristicFacts, blocker_count: usize) -> bool {
    !attacker.has_keyword(Keyword::Menace) || blocker_count == 0 || blocker_count >= MENACE_MIN_BLOCKERS
}

/// Specific reason a candidate blocker cannot legally block an attacker.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum BlockRejection {
    CantBlock,
    CantBeBlocked,
    CantBeBlockedExcept,
    CantBeBlockedByPowerAtMost(i32),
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

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DeclarationRestriction {
    CantAttack,
    CantBlock,
    CantBeBlocked,
    CantBeBlockedExcept {
        allow: ObjectPredicate,
    },
    CantBeBlockedByPowerAtMost {
        maximum: i32,
    },
    CantBeBlockedByPowerGreater,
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
    RequiresAnotherAttacker,
    CantAttackOrBlockUnless {
        other_creatures: QueryQuantity,
        minimum: u32,
    },
}

impl DeclarationRestriction {
    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        if !matches!(schema_version, 5 | 6) {
            return Err(invalid_rule(
                "declaration grants require their reviewed source profile",
            ));
        }
        match self {
            Self::CantBlock | Self::CantBeBlocked => Ok(()),
            Self::CantAttack
            | Self::CantBeBlockedByPowerGreater
            | Self::Flying
            | Self::Shadow
            | Self::Horsemanship
            | Self::Fear
            | Self::Intimidate
            | Self::Skulk
            | Self::RequiresAnotherAttacker => {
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
                let power_at_most = schema_version >= 6
                    && matches!(allow.power, Some(PowerBound::AtMost(_)))
                    && *allow
                        == (ObjectPredicate {
                            power: allow.power,
                            ..creature
                        });
                if !(subtype || haste || power_at_most) {
                    return Err(invalid_rule(
                        "The admitted exception is one current creature subtype, Haste, or a power upper bound",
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
    }
    Ok(true)
}

/// Test whether a creature may be declared as an attacker under its own restrictions.
pub(super) fn attacker_allows_own_declaration(
    read: &CharacteristicRead<'_>,
    creature: &CharacteristicFacts,
) -> Result<bool, Error> {
    if creature
        .declaration_rules
        .contains(&DeclarationRestriction::CantAttack)
    {
        return Ok(false);
    }
    allows_own_declaration(read, creature)
}

/// Test whether a creature may be declared as a blocker under its own restrictions.
pub(super) fn blocker_allows_own_declaration(
    read: &CharacteristicRead<'_>,
    creature: &CharacteristicFacts,
) -> Result<bool, Error> {
    if creature
        .declaration_rules
        .contains(&DeclarationRestriction::CantBlock)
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

/// Collect lowercase subtypes of all unphased battlefield lands controlled by `defender`.
pub fn defender_land_subtypes(
    read: &CharacteristicRead<'_>,
    defender: SeatId,
) -> Result<BTreeSet<String>, Error> {
    let mut subtypes = BTreeSet::new();
    for card in read
        .state()
        .battlefield()
        .filter(|card| card.controller == defender && !card.phased_out)
    {
        if let Some(facts) = read.current(card.reference())?
            && facts.has_type(CardType::Land)
        {
            for subtype in facts.subtypes {
                subtypes.insert(subtype.to_ascii_lowercase());
            }
        }
    }
    Ok(subtypes)
}

/// Returns whether a creature currently has flying via either keyword or declaration grant.
pub fn has_flying(creature: &CharacteristicFacts) -> bool {
    creature.has_keyword(Keyword::Flying)
        || creature
            .declaration_rules
            .contains(&DeclarationRestriction::Flying)
}

/// Returns whether a creature currently has shadow (CR 702.28).
pub fn has_shadow(creature: &CharacteristicFacts) -> bool {
    creature
        .declaration_rules
        .contains(&DeclarationRestriction::Shadow)
}

/// Returns whether a creature currently has horsemanship (CR 702.31).
pub fn has_horsemanship(creature: &CharacteristicFacts) -> bool {
    creature
        .declaration_rules
        .contains(&DeclarationRestriction::Horsemanship)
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
    {
        return Some(BlockRejection::CantBlock);
    }
    if has_flying(attacker) && !(has_flying(blocker) || blocker.has_keyword(Keyword::Reach)) {
        return Some(BlockRejection::Flying);
    }
    if has_shadow(attacker) != has_shadow(blocker) {
        return Some(BlockRejection::Shadow);
    }
    if has_horsemanship(attacker) && !has_horsemanship(blocker) {
        return Some(BlockRejection::Horsemanship);
    }
    for rule in &attacker.declaration_rules {
        match rule {
            DeclarationRestriction::CantAttack
            | DeclarationRestriction::CantBlock
            | DeclarationRestriction::CantAttackOrBlockUnless { .. }
            | DeclarationRestriction::Flying
            | DeclarationRestriction::Shadow
            | DeclarationRestriction::Horsemanship
            | DeclarationRestriction::BlockCap { .. }
            | DeclarationRestriction::RequiresAnotherAttacker => {}
            DeclarationRestriction::CantBeBlocked => return Some(BlockRejection::CantBeBlocked),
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
            DeclarationRestriction::Landwalk { land_type } => {
                if defender_land_subtypes.contains(&land_type.to_ascii_lowercase()) {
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
            legendary: false,
            snow: false,
            colors,
            mana_value: None,
            power: Some(power),
            toughness: Some(2),
            keywords,
            protection: Vec::new(),
            hexproof_from: Vec::new(),
            declaration_rules,
            band_qualities: Vec::new(),
        }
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
