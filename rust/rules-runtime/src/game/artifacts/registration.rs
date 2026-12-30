//! Immutable physical deck registration, independent of the capability review profile.

use super::{
    ArtifactError, CapabilityProfile, CardDefinition, CardId, CardType, Catalog, ManaColor,
    fingerprint,
};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RegistrationScope {
    Commander,
    ConstructedPrivate,
}

/// Setup classification by original seat count. Capability review is separate.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RulesSetupProfile {
    #[default]
    Auto,
    CommanderDuel,
    CommanderMultiplayer,
}

impl RulesSetupProfile {
    pub fn is_auto(&self) -> bool {
        *self == Self::Auto
    }

    pub fn resolve(self, original_seats: usize) -> Result<Self, ArtifactError> {
        let expected = match original_seats {
            0 | 1 => {
                return Err(ArtifactError::new(
                    "setup profile requires at least two original seats",
                ));
            }
            2 => Self::CommanderDuel,
            _ => Self::CommanderMultiplayer,
        };
        if self.is_auto() || self == expected {
            return Ok(expected);
        }
        Err(ArtifactError::new(
            "setup profile differs from the original seat count",
        ))
    }
}

/// Printed registration as read from the Catalog's original definition.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize)]
pub struct OriginalCardIdentity<'a> {
    pub oracle_id: &'a str,
    pub printed_name: &'a str,
    pub printed_colors: &'a [ManaColor],
}

impl<'a> OriginalCardIdentity<'a> {
    pub(super) fn from_definition(card: &'a CardDefinition) -> Option<Self> {
        (!card.token).then_some(Self {
            oracle_id: &card.id,
            printed_name: &card.name,
            printed_colors: &card.color_identity,
        })
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum RegistrationRole {
    Main,
    Commander { ordinal: u8 },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CommanderPairingKind {
    Partner,
    #[serde(rename = "partner with")]
    PartnerWith,
    #[serde(rename = "choose a background")]
    ChooseABackground,
    #[serde(rename = "doctor's companion")]
    DoctorsCompanion,
    #[serde(rename = "partner—character select")]
    CharacterSelect,
    #[serde(rename = "partner—father & son")]
    FatherAndSon,
    #[serde(rename = "partner—friends forever")]
    FriendsForever,
    #[serde(rename = "partner—survivors")]
    Survivors,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum CommanderPermission {
    MayBeCommander,
    Pairing {
        pairing: CommanderPairingKind,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        partner_name: Option<String>,
    },
}

/// Retained stock presentation metadata. None is an honest absent printing.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct CardPrinting {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub scryfall_id: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub set_code: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub collector_number: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub language: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub finish: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub provider_id: Option<String>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub faces: Vec<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub marks: Option<PrintingMarks>,
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct PrintingMarks {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub rarity: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub promotion: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub version: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub credit: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub legal: Option<String>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RegisteredDeckEntry {
    pub slot: u16,
    pub card: CardId,
    pub quantity: u16,
    pub role: RegistrationRole,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub printing: Option<CardPrinting>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RegisteredDeck {
    pub id: String,
    pub name: String,
    pub scope: RegistrationScope,
    pub entries: Vec<RegisteredDeckEntry>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub commander_pairing: Option<CommanderPairingKind>,
}

pub(super) fn is_trimmed_no_control(value: &str) -> bool {
    !value.is_empty() && value.trim() == value && !value.contains(char::is_control)
}

fn original_display(value: &str) -> bool {
    is_trimmed_no_control(value) && value.chars().count() <= 256
}

impl CardPrinting {
    fn is_valid(&self) -> bool {
        let fields = [
            &self.set_code,
            &self.collector_number,
            &self.language,
            &self.finish,
            &self.provider_id,
        ];
        let visible_mark = self.marks.as_ref().map(|marks| {
            [
                &marks.rarity,
                &marks.promotion,
                &marks.version,
                &marks.credit,
                &marks.legal,
            ]
            .into_iter()
            .flatten()
            .collect::<Vec<_>>()
        });
        self.scryfall_id
            .as_deref()
            .is_none_or(super::validation::oracle_id)
            && fields
                .into_iter()
                .filter_map(Option::as_deref)
                .all(original_display)
            && self.faces.iter().all(|face| original_display(face))
            && visible_mark.is_none_or(|marks| {
                !marks.is_empty() && marks.into_iter().all(|mark| original_display(mark))
            })
            && self != &Self::default()
    }
}

impl RegisteredDeck {
    pub fn commanders(&self) -> impl Iterator<Item = &RegisteredDeckEntry> {
        (0..2).filter_map(|ordinal| {
            self.entries
                .iter()
                .find(|entry| entry.role == (RegistrationRole::Commander { ordinal }))
        })
    }

    pub(super) fn validate(&self, catalog: &Catalog) -> Result<(), ArtifactError> {
        let invalid = |reason| ArtifactError::new(format!("Registration {}: {reason}", self.name));
        if self.name.trim().is_empty() || self.id != format!("deck:{}", fingerprint(self, "id")?) {
            return Err(invalid("invalid exact registration identity"));
        }
        if catalog.profile() != CapabilityProfile::CommanderReview {
            return Err(invalid(
                "this registration requires distinct Commander review source approval",
            ));
        }
        let mut commanders = [None, None];
        let mut main = Vec::new();
        for (position, entry) in self.entries.iter().enumerate() {
            if usize::from(entry.slot) != position
                || entry.quantity == 0
                || entry
                    .printing
                    .as_ref()
                    .is_some_and(|printing| !printing.is_valid())
                || catalog.card(&entry.card).is_none_or(|card| card.token)
            {
                return Err(invalid(
                    "invalid original physical card slot, printing or definition",
                ));
            }
            match entry.role {
                RegistrationRole::Main => {
                    main.push((entry.card.as_str(), usize::from(entry.quantity)))
                }
                RegistrationRole::Commander { ordinal } => {
                    if entry.quantity != 1
                        || usize::from(ordinal) >= commanders.len()
                        || commanders[usize::from(ordinal)]
                            .replace(entry.card.as_str())
                            .is_some()
                    {
                        return Err(invalid("invalid or repeated commander designation ordinal"));
                    }
                }
            }
        }
        match self.scope {
            RegistrationScope::Commander => {
                if commanders[0].is_none()
                    || (catalog.schema_version() < 6
                        && (commanders[1].is_some() || self.commander_pairing.is_some()))
                {
                    return Err(invalid(
                        "expected a commander designation supported by this schema",
                    ));
                }
                super::validation::validate_commander_deck(
                    catalog,
                    commanders.into_iter().flatten(),
                    self.commander_pairing,
                    main,
                )
            }
            RegistrationScope::ConstructedPrivate => {
                if commanders.iter().any(Option::is_some)
                    || self.commander_pairing.is_some()
                    || main.iter().map(|(_, quantity)| quantity).sum::<usize>() < 60
                {
                    return Err(invalid(
                        "private Constructed registration requires at least 60 main cards and no commander",
                    ));
                }
                let mut copies = BTreeMap::new();
                for (id, quantity) in main {
                    let card = catalog
                        .card(id)
                        .expect("validated original registration card");
                    let (count, basic_only) =
                        copies.entry(card.name.as_str()).or_insert((0_usize, true));
                    *count += quantity;
                    *basic_only &= card.basic && card.has_type(CardType::Land);
                }
                if copies
                    .values()
                    .any(|(quantity, basic_only)| *quantity > 4 && !*basic_only)
                {
                    return Err(invalid(
                        "private Constructed copy limit exceeded across canonical card names",
                    ));
                }
                Ok(())
            }
        }
    }
}

impl CommanderPermission {
    pub(super) fn valid_for(&self, card: &CardDefinition) -> bool {
        card.legendary
            && match self {
                Self::MayBeCommander => true,
                Self::Pairing {
                    pairing,
                    partner_name,
                } => match (pairing, partner_name) {
                    (CommanderPairingKind::PartnerWith, Some(name)) => original_display(name),
                    (CommanderPairingKind::PartnerWith, None) | (_, Some(_)) => false,
                    (_, None) => true,
                },
            }
    }
}

pub(super) fn commander_permissions(
    card: &CardDefinition,
) -> impl Iterator<Item = &CommanderPermission> {
    card.abilities
        .iter()
        .filter_map(|ability| match &ability.kind {
            super::AbilityKind::CommanderPermission { permission } => Some(permission),
            _ => None,
        })
}

pub(super) fn validate_pair(
    first: &CardDefinition,
    second: &CardDefinition,
    declared: Option<CommanderPairingKind>,
) -> Result<(), ArtifactError> {
    use CommanderPairingKind as Kind;

    let legendary_creature =
        |card: &CardDefinition| card.legendary && card.has_type(CardType::Creature);
    let mut matches = Vec::new();
    for (speaker, receiver) in [(first, second), (second, first)] {
        for permission in commander_permissions(speaker) {
            let CommanderPermission::Pairing { pairing, .. } = permission else {
                continue;
            };
            let allows = match pairing {
                Kind::ChooseABackground => {
                    receiver.has_type(CardType::Enchantment)
                        && receiver.subtypes.iter().any(|name| name == "background")
                }
                Kind::DoctorsCompanion => {
                    legendary_creature(speaker)
                        && legendary_creature(receiver)
                        && receiver.subtypes.len() == 2
                        && receiver.subtypes.iter().any(|name| name == "doctor")
                        && receiver.subtypes.iter().any(|name| name == "time lord")
                }
                _ => false,
            };
            if allows {
                matches.push(*pairing);
            }
        }
    }
    for left in commander_permissions(first) {
        let CommanderPermission::Pairing {
            pairing,
            partner_name,
        } = left
        else {
            continue;
        };
        for right in commander_permissions(second) {
            let CommanderPermission::Pairing {
                pairing: matching,
                partner_name: reciprocal,
            } = right
            else {
                continue;
            };
            if pairing != matching {
                continue;
            }
            let allows = match pairing {
                Kind::Partner => legendary_creature(first) && legendary_creature(second),
                Kind::PartnerWith => {
                    legendary_creature(first)
                        && legendary_creature(second)
                        && partner_name
                            .as_ref()
                            .is_some_and(|name| name.eq_ignore_ascii_case(&second.name))
                        && reciprocal
                            .as_ref()
                            .is_some_and(|name| name.eq_ignore_ascii_case(&first.name))
                }
                Kind::CharacterSelect
                | Kind::FatherAndSon
                | Kind::FriendsForever
                | Kind::Survivors => true,
                _ => false,
            };
            if allows {
                matches.push(*pairing);
            }
        }
    }
    let count = matches
        .into_iter()
        .filter(|candidate| declared.is_none_or(|kind| kind == *candidate))
        .count();
    if count != 1 {
        return Err(ArtifactError::new(
            "commander pair lacks a unique authenticated setup permission",
        ));
    }
    Ok(())
}
