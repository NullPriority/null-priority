//! Closed pregame deck-construction rules (CR 100.2a, 101.1, 113.6n, 903.5b, 903.5e).
//!
//! Covers:
//! - `deck.construction.copy-limit.v1`:
//!   - Unlimited copies (`maximum = None`): Persistent Petitioners, Relentless Rats,
//!     Hare Apparent, Tempest Hawk, Cid, Timeless Artificer, Rat Colony,
//!     Shadowborn Apostle, Dragon's Approach, Sphinx's Approach,
//!     Slime Against Humanity, Templar Knight.
//!   - Finite copies (`maximum = Some(n)`): Seven Dwarves (7), Nazgûl (9).
//! - `deck.construction.designated.v1`:
//!   - Rulebreaker designated-commander construction permissions:
//!     `unbounded_maximum`, `land`, `angel`, `phyrexian`, `aura`,
//!     `artifact_creature_or_equipment`, `large_creature`, `shared_spell_color`.

use serde::{Deserialize, Serialize};

use super::{CardDefinition, CardType};

/// Current schema version for serialized [`DeckConstructionRule`] descriptors.
pub const DECK_CONSTRUCTION_RULE_SCHEMA_VERSION: u8 = 1;

/// Closed construction permissions of a designated commander (never its color identity).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ConstructionGrant {
    UnboundedMaximum,
    Land,
    Angel,
    Phyrexian,
    Aura,
    ArtifactCreatureOrEquipment,
    LargeCreature,
    SharedSpellColor,
}

impl ConstructionGrant {
    /// True when this permission allows an off-color card to be included directly.
    ///
    /// Mirrors `quorune/designated_construction.py::DesignatedConstructionSpec.permits_off_color`.
    /// `SharedSpellColor` is validated across the whole deck list (at most one shared extra color
    /// among off-color instants and sorceries), and `Angel`/`Phyrexian` additionally admit
    /// Changeling cards via [`Self::allows_changeling_off_color`].
    pub fn permits_off_color(self, card: &CardDefinition, mana_value: u32) -> bool {
        match self {
            Self::UnboundedMaximum => false,
            Self::Land => card.has_type(CardType::Land),
            _ if card.basic && card.has_type(CardType::Land) => true,
            Self::LargeCreature => card.has_type(CardType::Creature) && mana_value >= 7,
            Self::ArtifactCreatureOrEquipment => {
                (card.has_type(CardType::Artifact) && card.has_type(CardType::Creature))
                    || card_has_subtype_ci(card, "equipment")
            }
            Self::Angel => card_has_subtype_ci(card, "angel"),
            Self::Phyrexian => card_has_subtype_ci(card, "phyrexian"),
            Self::Aura => card_has_subtype_ci(card, "aura"),
            Self::SharedSpellColor => false,
        }
    }

    /// True when this permission also admits off-color cards with all creature types (CR 702.73a).
    pub const fn allows_changeling_off_color(self) -> bool {
        matches!(self, Self::Angel | Self::Phyrexian)
    }
}

fn card_has_subtype_ci(card: &CardDefinition, target: &str) -> bool {
    card.subtypes
        .iter()
        .any(|subtype| subtype.eq_ignore_ascii_case(target))
}

/// Closed descriptor variants for static `deck.construction` rules.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DeckConstructionRuleKind {
    /// `deck.construction.copy-limit.v1` — printed copy limit for one English card name.
    CopyLimit {
        card_name: String,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        maximum: Option<u32>,
    },
    /// `deck.construction.designated.v1` — construction permission of a designated commander.
    Designated { grant: ConstructionGrant },
}

/// Serialized static rule governing deck construction outside an active game.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeckConstructionRule {
    pub schema_version: u8,
    pub rule: DeckConstructionRuleKind,
}

impl DeckConstructionRule {
    pub fn copy_limit(card_name: String, maximum: Option<u32>) -> Self {
        Self {
            schema_version: DECK_CONSTRUCTION_RULE_SCHEMA_VERSION,
            rule: DeckConstructionRuleKind::CopyLimit { card_name, maximum },
        }
    }

    pub const fn designated(grant: ConstructionGrant) -> Self {
        Self {
            schema_version: DECK_CONSTRUCTION_RULE_SCHEMA_VERSION,
            rule: DeckConstructionRuleKind::Designated { grant },
        }
    }

    pub const fn handler_id(&self) -> &'static str {
        match &self.rule {
            DeckConstructionRuleKind::CopyLimit { .. } => "deck.construction.copy-limit.v1",
            DeckConstructionRuleKind::Designated { .. } => "deck.construction.designated.v1",
        }
    }

    pub fn validate(&self) -> Result<(), &'static str> {
        if self.schema_version != DECK_CONSTRUCTION_RULE_SCHEMA_VERSION {
            return Err("deck construction rule requires schema_version 1");
        }
        match &self.rule {
            DeckConstructionRuleKind::CopyLimit { card_name, maximum } => {
                if card_name.is_empty() {
                    return Err("deck copy limit requires one printed card name");
                }
                let normalized = card_name.split_whitespace().collect::<Vec<_>>().join(" ");
                if *card_name != normalized || card_name.chars().any(|c| (c as u32) < 32) {
                    return Err("deck copy limit requires one normalized printed card name");
                }
                if matches!(maximum, Some(0)) {
                    return Err("finite deck copy limit must be a positive integer");
                }
            }
            DeckConstructionRuleKind::Designated { .. } => {}
        }
        Ok(())
    }

    pub fn validate_for(&self, card: &CardDefinition) -> Result<(), &'static str> {
        self.validate()?;
        match &self.rule {
            DeckConstructionRuleKind::CopyLimit { card_name, .. } => {
                if card_name != &card.name {
                    return Err("deck copy limit card_name must match card name");
                }
            }
            DeckConstructionRuleKind::Designated { .. } => {
                if !card.legendary {
                    return Err(
                        "designated deck construction permission requires a legendary source",
                    );
                }
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{CardLayout, CardProvenance};

    fn sample_card(name: &str, card_types: Vec<CardType>, subtypes: Vec<&str>) -> CardDefinition {
        CardDefinition {
            id: "00000000-0000-0000-0000-000000000001".to_owned(),
            name: name.to_owned(),
            layout: CardLayout::Single,
            secondary_face: None,
            card_types,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: subtypes.into_iter().map(str::to_owned).collect(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            saga_final_chapter: None,
            abilities: Vec::new(),
            source: CardProvenance {
                oracle_source_hash: "0".repeat(64),
                rulings_source_hash: "0".repeat(64),
                card_program_fingerprint: "0".repeat(64),
                commander_legal: true,
            },
        }
    }

    #[test]
    fn copy_limit_rule_validates_and_roundtrips() {
        let unlimited = DeckConstructionRule::copy_limit("Persistent Petitioners".to_owned(), None);
        assert_eq!(unlimited.handler_id(), "deck.construction.copy-limit.v1");
        assert!(unlimited.validate().is_ok());
        let json = serde_json::to_value(&unlimited).expect("serialize");
        let back: DeckConstructionRule = serde_json::from_value(json).expect("deserialize");
        assert_eq!(back, unlimited);

        let seven = DeckConstructionRule::copy_limit("Seven Dwarves".to_owned(), Some(7));
        assert!(seven.validate().is_ok());
        let dwarves = sample_card("Seven Dwarves", vec![CardType::Creature], vec!["dwarf"]);
        assert!(seven.validate_for(&dwarves).is_ok());
        let other = sample_card("Nazgûl", vec![CardType::Creature], vec!["wraith"]);
        assert!(seven.validate_for(&other).is_err());

        assert!(DeckConstructionRule::copy_limit("Seven Dwarves".to_owned(), Some(0))
            .validate()
            .is_err());
        assert!(DeckConstructionRule::copy_limit(" Bad  Name ".to_owned(), None)
            .validate()
            .is_err());
        assert!(DeckConstructionRule::copy_limit(String::new(), None)
            .validate()
            .is_err());
    }

    #[test]
    fn designated_grants_match_off_color_semantics() {
        let mut basic_swamp = sample_card("Swamp", vec![CardType::Land], vec!["swamp"]);
        basic_swamp.basic = true;
        let nonbasic_land = sample_card("Blood Crypt", vec![CardType::Land], vec!["swamp", "mountain"]);
        let angel = sample_card("Serra Angel", vec![CardType::Creature], vec!["Angel"]);
        let phyrexian = sample_card("Phyrexian Arena", vec![CardType::Enchantment], vec!["phyrexian"]);
        let aura = sample_card("Rancor", vec![CardType::Enchantment], vec!["Aura"]);
        let artifact_creature = sample_card(
            "Solemn Simulacrum",
            vec![CardType::Artifact, CardType::Creature],
            vec!["golem"],
        );
        let equipment = sample_card("Skullclamp", vec![CardType::Artifact], vec!["Equipment"]);
        let big_creature = sample_card("Colossal Dreadmaw", vec![CardType::Creature], vec!["dinosaur"]);

        assert!(!ConstructionGrant::UnboundedMaximum.permits_off_color(&basic_swamp, 0));
        assert!(ConstructionGrant::Land.permits_off_color(&nonbasic_land, 0));
        assert!(!ConstructionGrant::Land.permits_off_color(&angel, 5));
        assert!(ConstructionGrant::Angel.permits_off_color(&angel, 5));
        assert!(ConstructionGrant::Angel.permits_off_color(&basic_swamp, 0));
        assert!(!ConstructionGrant::Angel.permits_off_color(&nonbasic_land, 0));
        assert!(ConstructionGrant::Angel.allows_changeling_off_color());
        assert!(ConstructionGrant::Phyrexian.permits_off_color(&phyrexian, 3));
        assert!(ConstructionGrant::Phyrexian.allows_changeling_off_color());
        assert!(ConstructionGrant::Aura.permits_off_color(&aura, 1));
        assert!(!ConstructionGrant::Aura.allows_changeling_off_color());
        assert!(ConstructionGrant::ArtifactCreatureOrEquipment.permits_off_color(&artifact_creature, 4));
        assert!(ConstructionGrant::ArtifactCreatureOrEquipment.permits_off_color(&equipment, 1));
        assert!(ConstructionGrant::LargeCreature.permits_off_color(&big_creature, 7));
        assert!(!ConstructionGrant::LargeCreature.permits_off_color(&big_creature, 6));
        assert!(ConstructionGrant::SharedSpellColor.permits_off_color(&basic_swamp, 0));
        assert!(!ConstructionGrant::SharedSpellColor.permits_off_color(&angel, 5));

        let mut commander = sample_card("Seluma, Light of Aysen", vec![CardType::Creature], vec!["angel"]);
        assert!(DeckConstructionRule::designated(ConstructionGrant::Angel)
            .validate_for(&commander)
            .is_err());
        commander.legendary = true;
        assert!(DeckConstructionRule::designated(ConstructionGrant::Angel)
            .validate_for(&commander)
            .is_ok());
    }
}
