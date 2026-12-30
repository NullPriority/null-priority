//! Typed declaration restrictions evaluated against the current blocking pair.

use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
use crate::game::artifacts::{CardType, ControllerRelation, Keyword, ObjectPredicate, PowerBound};
use crate::game::layers::{
    CharacteristicFacts, CharacteristicRead, MatchContext, ReadStage, matches, read_quantity_wide,
};
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DeclarationRestriction {
    CantBlock,
    CantBeBlocked,
    CantBeBlockedExcept {
        allow: ObjectPredicate,
    },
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
        if let Self::CantBeBlockedExcept { allow } = self {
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
                        ..creature
                    });
            if !(subtype || haste) {
                return Err(invalid_rule(
                    "The admitted exception is one current creature subtype or Haste",
                ));
            }
        }
        if let Self::CantAttackOrBlockUnless {
            other_creatures,
            minimum,
        } = self
        {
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
        }
        Ok(())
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
            DeclarationRestriction::CantBlock
            | DeclarationRestriction::CantAttackOrBlockUnless { .. } => true,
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

pub mod bands {
//! Draft typed declaration bands and current damage assignment control.

use crate::game::combat::{AttackRecipient, BlockAssignment};
use crate::game::artifacts::{Keyword, ManaColor};
use crate::game::state::{ObjectRef, SeatId};
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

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
    use crate::game::state::ObjectId;

    fn object(id: u64) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        }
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
