//! Immutable physical deck registration, independent of the capability review profile.

use super::{ArtifactError, CardId, CardType, Catalog, CapabilityProfile, fingerprint};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RegistrationScope {
    Commander,
    ConstructedPrivate,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum RegistrationRole {
    Main,
    Commander { ordinal: u8 },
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
}

fn original_display(value: &str) -> bool {
    !value.is_empty() && value.trim() == value && value.chars().count() <= 256
        && !value.contains(char::is_control)
}

impl CardPrinting {
    fn is_valid(&self) -> bool {
        let fields = [&self.set_code, &self.collector_number, &self.language, &self.finish, &self.provider_id];
        let visible_mark = self.marks.as_ref().map(|marks| {
            [&marks.rarity, &marks.promotion, &marks.version, &marks.credit, &marks.legal]
                .into_iter()
                .flatten()
                .collect::<Vec<_>>()
        });
        self.scryfall_id.as_deref().is_none_or(super::validation::oracle_id)
            && fields.into_iter().filter_map(Option::as_deref).all(original_display)
            && self.faces.iter().all(|face| original_display(face))
            && visible_mark.is_none_or(|marks| !marks.is_empty() && marks.into_iter().all(|mark| original_display(mark)))
            && self != &Self::default()
    }
}

impl RegisteredDeck {
    pub(super) fn validate(&self, catalog: &Catalog) -> Result<(), ArtifactError> {
        let invalid = |reason| ArtifactError::new(format!("Registration {}: {reason}", self.name));
        if self.name.trim().is_empty() || self.id != format!("deck:{}", fingerprint(self, "id")?) {
            return Err(invalid("invalid exact registration identity"));
        }
        if catalog.profile() != CapabilityProfile::CommanderReview {
            return Err(invalid("this registration requires distinct Commander review source approval"));
        }
        let mut commander = None;
        let mut main = Vec::new();
        for (position, entry) in self.entries.iter().enumerate() {
            if usize::from(entry.slot) != position || entry.quantity == 0
                || entry.printing.as_ref().is_some_and(|printing| !printing.is_valid())
                || catalog.card(&entry.card).is_none_or(|card| card.token)
            {
                return Err(invalid("invalid original physical card slot, printing or definition"));
            }
            match entry.role {
                RegistrationRole::Main => main.push((entry.card.as_str(), usize::from(entry.quantity))),
                RegistrationRole::Commander { ordinal: 0 } if entry.quantity == 1 && commander.is_none() => {
                    commander = Some(entry.card.as_str());
                }
                RegistrationRole::Commander { .. } => {
                    return Err(invalid("commander designation lacks an admitted ordinal or pairing"));
                }
            }
        }
        match self.scope {
            RegistrationScope::Commander => {
                let commander = commander.ok_or_else(|| invalid("expected a verified commander designation"))?;
                super::validation::validate_deck(catalog, commander, main)
            }
            RegistrationScope::ConstructedPrivate => {
                if commander.is_some() || main.iter().map(|(_, quantity)| quantity).sum::<usize>() < 60 {
                    return Err(invalid("private Constructed registration requires at least 60 main cards and no commander"));
                }
                let mut copies = BTreeMap::new();
                for (id, quantity) in main {
                    let card = catalog.card(id).expect("validated original registration card");
                    let (count, basic_only) = copies.entry(card.name.as_str()).or_insert((0_usize, true));
                    *count += quantity;
                    *basic_only &= card.basic && card.has_type(CardType::Land);
                }
                if copies.values().any(|(quantity, basic_only)| *quantity > 4 && !*basic_only) {
                    return Err(invalid("private Constructed copy limit exceeded across canonical card names"));
                }
                Ok(())
            }
        }
    }
}
