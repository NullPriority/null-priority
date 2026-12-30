//! Immutable, source-pinned gameplay input emitted by the offline CardProgram exporter.

mod validation;

use super::layers::StaticModifier;
use super::wire::{Error, ErrorCode};
use ring::digest::{SHA256, digest};
use serde::{Deserialize, Serialize};
use std::{collections::BTreeMap, fmt};

pub const PACK_SCHEMA_VERSION: u16 = 1;
pub type CardId = String;
pub type AbilityId = String;

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CardType {
    Land,
    Creature,
    Artifact,
    Enchantment,
    Instant,
    Sorcery,
    Planeswalker,
    Battle,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ManaColor {
    White,
    Blue,
    Black,
    Red,
    Green,
    Colorless,
}

impl ManaColor {
    pub const ALL: [Self; 6] = [
        Self::White,
        Self::Blue,
        Self::Black,
        Self::Red,
        Self::Green,
        Self::Colorless,
    ];

    pub const fn index(self) -> usize {
        self as usize
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Keyword {
    Flying,
    Reach,
    Vigilance,
    Haste,
    Defender,
    FirstStrike,
    DoubleStrike,
    Trample,
    Deathtouch,
    Lifelink,
    Menace,
    Hexproof,
    Indestructible,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ManaCost {
    pub generic: u16,
    pub colored: [u16; 6],
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetRequirement {
    AnyTarget,
    Creature,
    Player,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TriggerEvent {
    SelfEnteredBattlefield,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum AbilityKind {
    Spell,
    Mana { output: ManaColor },
    Triggered { event: TriggerEvent },
    Static,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterKind {
    PlusOnePlusOne,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Operation {
    Damage {
        amount: u32,
        target: u8,
    },
    Draw {
        amount: u32,
    },
    GainLife {
        amount: u32,
    },
    ReturnToHand {
        target: u8,
    },
    Destroy {
        target: u8,
    },
    Exile {
        target: u8,
    },
    AddCounters {
        target: u8,
        kind: CounterKind,
        count: u32,
    },
    CreateToken {
        token: CardId,
        count: u32,
    },
    TargetedTemporaryModifier {
        target: u8,
        power: i32,
        toughness: i32,
        keywords: Vec<Keyword>,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityDefinition {
    pub id: AbilityId,
    pub kind: AbilityKind,
    pub targets: Vec<TargetRequirement>,
    pub instructions: Vec<Operation>,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CardDefinition {
    pub id: CardId,
    pub name: String,
    pub card_types: Vec<CardType>,
    pub legendary: bool,
    pub basic: bool,
    pub token: bool,
    pub subtypes: Vec<String>,
    pub power: Option<i32>,
    pub toughness: Option<i32>,
    pub keywords: Vec<Keyword>,
    pub color_identity: Vec<ManaColor>,
    pub mana_cost: Option<ManaCost>,
    pub abilities: Vec<AbilityDefinition>,
    pub static_modifiers: Vec<StaticModifier>,
    pub source: CardProvenance,
}

impl CardDefinition {
    pub fn has_type(&self, card_type: CardType) -> bool {
        self.card_types.contains(&card_type)
    }

    pub fn spell_ability(&self) -> Option<&AbilityDefinition> {
        self.abilities
            .iter()
            .find(|ability| ability.kind == AbilityKind::Spell)
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeckEntry {
    pub card: CardId,
    pub quantity: u16,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeckDefinition {
    pub name: String,
    pub commander: CardId,
    pub main: Vec<DeckEntry>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CardProvenance {
    pub oracle_source_hash: String,
    pub rulings_source_hash: String,
    pub card_program_fingerprint: String,
    pub commander_legal: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PackProvenance {
    pub source_revision: String,
    pub compiler_version: String,
    pub card_program_schema_version: u16,
    pub profile: String,
    pub rules_source_sha256: String,
    pub oracle_source_sha256: String,
    pub rulings_source_sha256: String,
    pub capability_registry_fingerprint: String,
    pub capability_evidence_fingerprint: String,
}

#[derive(Debug)]
pub struct ArtifactError(String);

impl ArtifactError {
    fn new(message: impl Into<String>) -> Self {
        Self(message.into())
    }
}

impl fmt::Display for ArtifactError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.0.fmt(out)
    }
}

impl std::error::Error for ArtifactError {}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Pack {
    schema_version: u16,
    fingerprint: String,
    provenance: PackProvenance,
    cards: Vec<CardDefinition>,
    decks: Vec<DeckDefinition>,
}

#[derive(Debug)]
pub struct Catalog {
    pack_fingerprint: String,
    provenance: PackProvenance,
    cards: Vec<CardDefinition>,
    card_index: BTreeMap<CardId, usize>,
    ability_index: BTreeMap<AbilityId, (usize, usize)>,
    decks: Vec<DeckDefinition>,
}

impl Catalog {
    pub fn from_json(bytes: &[u8]) -> Result<Self, ArtifactError> {
        let pack: Pack = serde_json::from_slice(bytes)
            .map_err(|error| ArtifactError::new(format!("Invalid native card pack: {error}")))?;
        if pack.schema_version != PACK_SCHEMA_VERSION {
            return Err(ArtifactError::new(format!(
                "Unsupported native card pack schema {}",
                pack.schema_version
            )));
        }
        let computed_fingerprint = pack_fingerprint(&pack)?;
        if pack.fingerprint != computed_fingerprint {
            return Err(ArtifactError::new("Native card pack fingerprint mismatch"));
        }
        validation::validate_provenance(&pack.provenance)?;
        if pack.cards.is_empty() {
            return Err(ArtifactError::new(
                "Native card pack has no card definitions",
            ));
        }
        let mut card_index = BTreeMap::new();
        let mut ability_index = BTreeMap::new();
        for (card_index_value, card) in pack.cards.iter().enumerate() {
            validation::validate_card(card)?;
            if card_index
                .insert(card.id.clone(), card_index_value)
                .is_some()
            {
                return Err(ArtifactError::new(format!(
                    "Duplicate card definition {}",
                    card.id
                )));
            }
            for (ability_index_value, ability) in card.abilities.iter().enumerate() {
                let previous = ability_index
                    .insert(ability.id.clone(), (card_index_value, ability_index_value));
                if previous.is_some() {
                    return Err(ArtifactError::new(format!(
                        "Duplicate ability definition {}",
                        ability.id
                    )));
                }
            }
        }
        let catalog = Self {
            pack_fingerprint: pack.fingerprint,
            provenance: pack.provenance,
            cards: pack.cards,
            card_index,
            ability_index,
            decks: pack.decks,
        };
        validation::validate_links_and_decks(&catalog)?;
        Ok(catalog)
    }

    pub fn card(&self, id: &str) -> Option<&CardDefinition> {
        self.card_index.get(id).map(|&index| &self.cards[index])
    }

    pub fn ability(&self, id: &str) -> Option<&AbilityDefinition> {
        self.ability_index
            .get(id)
            .map(|&(card, ability)| &self.cards[card].abilities[ability])
    }

    pub fn cards(&self) -> impl ExactSizeIterator<Item = &CardDefinition> {
        self.cards.iter()
    }

    pub fn decks(&self) -> &[DeckDefinition] {
        &self.decks
    }

    pub fn validate_deck(&self, commanders: &[CardId], library: &[CardId]) -> Result<(), Error> {
        let [commander] = commanders else {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Expected one supported commander",
            ));
        };
        validation::validate_deck(
            self,
            commander,
            library.iter().map(|id| (id.as_str(), 1usize)),
        )
        .map_err(|error| Error::new(ErrorCode::InvalidArtifact, error.to_string()))
    }

    pub fn fingerprint(&self) -> &str {
        &self.pack_fingerprint
    }

    pub fn provenance(&self) -> &PackProvenance {
        &self.provenance
    }
}

fn pack_fingerprint(pack: &Pack) -> Result<String, ArtifactError> {
    let mut payload = serde_json::to_value(pack).map_err(|error| {
        ArtifactError::new(format!("Cannot canonicalize native card pack: {error}"))
    })?;
    payload
        .as_object_mut()
        .expect("a serialized pack is an object")
        .remove("fingerprint");
    let mut canonical = Vec::new();
    validation::write_canonical(&payload, &mut canonical).map_err(|error| {
        ArtifactError::new(format!("Cannot canonicalize native card pack: {error}"))
    })?;
    Ok(sha256_hex(&canonical))
}

#[cfg(test)]
pub(super) fn fixture_catalog(cards: Vec<CardDefinition>) -> Result<Catalog, ArtifactError> {
    let mut pack = Pack {
        schema_version: PACK_SCHEMA_VERSION,
        fingerprint: String::new(),
        provenance: PackProvenance {
            source_revision: "0".repeat(40),
            compiler_version: "oracle-ir-v0-test-fixture".into(),
            card_program_schema_version: 2,
            profile: "commander_review".into(),
            rules_source_sha256: "0".repeat(64),
            oracle_source_sha256: "0".repeat(64),
            rulings_source_sha256: "0".repeat(64),
            capability_registry_fingerprint: "0".repeat(64),
            capability_evidence_fingerprint: "0".repeat(64),
        },
        cards,
        decks: Vec::new(),
    };
    pack.fingerprint = pack_fingerprint(&pack)?;
    let bytes = serde_json::to_vec(&pack)
        .map_err(|error| ArtifactError::new(format!("Cannot serialize native fixture: {error}")))?;
    Catalog::from_json(&bytes)
}

fn sha256_hex(bytes: &[u8]) -> String {
    use fmt::Write as _;
    let mut hex = String::with_capacity(64);
    for byte in digest(&SHA256, bytes).as_ref() {
        write!(hex, "{byte:02x}").expect("writing to a String succeeds");
    }
    hex
}
