//! Immutable physical deck registration, independent of the capability review profile.

use super::{
    ArtifactError, CapabilityProfile, CardDefinition, CardId, CardType, Catalog, ManaColor,
    fingerprint,
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

const MAX_PRINTING_FACES: usize = 4;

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
    pub(super) fn validate(&self) -> Result<(), ArtifactError> {
        let fields = [
            ("set_code", &self.set_code),
            ("collector_number", &self.collector_number),
            ("language", &self.language),
            ("finish", &self.finish),
            ("provider_id", &self.provider_id),
        ];
        if !self
            .scryfall_id
            .as_deref()
            .is_none_or(super::validation::oracle_id)
        {
            return Err(ArtifactError::new("invalid printing scryfall_id"));
        }
        for (name, field) in fields {
            if field.as_deref().is_some_and(|value| !original_display(value)) {
                return Err(ArtifactError::new(format!("invalid printing {name}")));
            }
        }
        if self.faces.len() > MAX_PRINTING_FACES {
            return Err(ArtifactError::new(
                "printing declares more faces than supported",
            ));
        }
        let mut seen_faces = BTreeSet::new();
        for face in &self.faces {
            if !original_display(face) {
                return Err(ArtifactError::new("invalid printing face metadata"));
            }
            if !seen_faces.insert(face.to_ascii_lowercase()) {
                return Err(ArtifactError::new("duplicate printing face metadata"));
            }
        }
        if let Some(marks) = &self.marks {
            let populated: Vec<_> = [
                &marks.rarity,
                &marks.promotion,
                &marks.version,
                &marks.credit,
                &marks.legal,
            ]
            .into_iter()
            .flatten()
            .collect();
            if populated.is_empty() || !populated.into_iter().all(|mark| original_display(mark)) {
                return Err(ArtifactError::new("invalid printing marks metadata"));
            }
        }
        if self == &Self::default() {
            return Err(ArtifactError::new("printing metadata cannot be empty"));
        }
        Ok(())
    }

    #[cfg(test)]
    fn is_valid(&self) -> bool {
        self.validate().is_ok()
    }
}

pub(super) fn is_basic_land(card: &CardDefinition) -> bool {
    card.basic && card.has_type(CardType::Land) && card.card_types.len() == 1
}

fn is_legendary_card(card: &CardDefinition) -> bool {
    !card.token && card.legendary
}

fn is_legendary_creature(card: &CardDefinition) -> bool {
    is_legendary_card(card) && card.has_type(CardType::Creature)
}

fn has_saga_subtype(card: &CardDefinition) -> bool {
    card.subtypes
        .iter()
        .any(|subtype| subtype.eq_ignore_ascii_case("saga"))
}

pub(super) fn validate_registered_card_metadata(
    card: &CardDefinition,
    schema_version: u16,
) -> Result<(), ArtifactError> {
    let invalid = |reason: &str| {
        ArtifactError::new(format!("Card {} ({}): {reason}", card.name, card.id))
    };
    if card.token {
        return Err(invalid("token definitions cannot be registered in a deck"));
    }
    if card.snow && schema_version < 5 {
        return Err(invalid("Snow card registration requires schema-v5"));
    }
    if card.world && (schema_version < 6 || card.card_types != [CardType::Enchantment]) {
        return Err(invalid(
            "World card registration requires a schema-v6 Enchantment",
        ));
    }
    if (card.has_type(CardType::Planeswalker) || card.has_type(CardType::Battle))
        && schema_version < 6
    {
        return Err(invalid(
            "Planeswalker or Battle registration requires schema-v6",
        ));
    }
    if has_saga_subtype(card) && (schema_version < 6 || !card.has_type(CardType::Enchantment)) {
        return Err(invalid(
            "Saga registration requires a schema-v6 Enchantment",
        ));
    }
    let mut seen_permissions = Vec::new();
    for permission in commander_permissions(card) {
        if schema_version < 6 || !permission.valid_for(card) {
            return Err(invalid("invalid commander permission for registration"));
        }
        if seen_permissions.contains(&permission) {
            return Err(invalid("duplicate commander permission"));
        }
        seen_permissions.push(permission);
    }
    Ok(())
}

fn validate_registered_entries<'a>(
    deck: &'a RegisteredDeck,
    catalog: &Catalog,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<([Option<&'a str>; 2], Vec<(&'a str, usize)>), ArtifactError> {
    let mut commanders = [None, None];
    let mut main = Vec::new();
    for (position, entry) in deck.entries.iter().enumerate() {
        if usize::from(entry.slot) != position || entry.quantity == 0 {
            return Err(invalid(
                "invalid original physical card slot, printing or definition",
            ));
        }
        if let Some(printing) = &entry.printing {
            printing
                .validate()
                .map_err(|error| invalid(&error.to_string()))?;
        }
        let card = catalog
            .card(&entry.card)
            .ok_or_else(|| invalid("missing catalog card definition"))?;
        validate_registered_card_metadata(card, catalog.schema_version())?;
        match entry.role {
            RegistrationRole::Main => {
                main.push((entry.card.as_str(), usize::from(entry.quantity)));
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
    Ok((commanders, main))
}

fn validate_constructed_private<'a>(
    catalog: &Catalog,
    commanders: [Option<&str>; 2],
    commander_pairing: Option<CommanderPairingKind>,
    main: Vec<(&'a str, usize)>,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<(), ArtifactError> {
    if commanders.iter().any(Option::is_some)
        || commander_pairing.is_some()
        || main.iter().map(|(_, quantity)| quantity).sum::<usize>() < 60
    {
        return Err(invalid(
            "private Constructed registration requires at least 60 main cards and no commander",
        ));
    }
    let mut copies = BTreeMap::new();
    for (id, quantity) in main {
        catalog.card(id)
            .expect("validated original registration card")
            .record_deck_copies(&mut copies, quantity, 4);
    }
    if copies.values().any(|(quantity, limit)| quantity > limit) {
        return Err(invalid(
            "private Constructed copy limit exceeded across canonical card names",
        ));
    }
    Ok(())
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
        let invalid =
            |reason: &str| ArtifactError::new(format!("Registration {}: {reason}", self.name));
        if self.name.trim().is_empty() || self.id != format!("deck:{}", fingerprint(self, "id")?) {
            return Err(invalid("invalid exact registration identity"));
        }
        if catalog.profile() != CapabilityProfile::CommanderReview {
            return Err(invalid(
                "this registration requires distinct Commander review source approval",
            ));
        }
        let (commanders, main) = validate_registered_entries(self, catalog, &invalid)?;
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
                validate_constructed_private(
                    catalog,
                    commanders,
                    self.commander_pairing,
                    main,
                    &invalid,
                )
            }
        }
    }
}

impl CommanderPermission {
    pub(super) fn valid_for(&self, card: &CardDefinition) -> bool {
        is_legendary_card(card)
            && match self {
                Self::MayBeCommander => true,
                Self::Pairing {
                    pairing,
                    partner_name,
                } => match (pairing, partner_name) {
                    (CommanderPairingKind::PartnerWith, Some(name)) => {
                        original_display(name) && !name.eq_ignore_ascii_case(&card.name)
                    }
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

    if first.id == second.id {
        return Err(ArtifactError::new(
            "commander pair must designate two distinct cards",
        ));
    }
    let mut matches = Vec::new();
    for (speaker, receiver) in [(first, second), (second, first)] {
        for permission in commander_permissions(speaker) {
            if !permission.valid_for(speaker) {
                continue;
            }
            let CommanderPermission::Pairing { pairing, .. } = permission else {
                continue;
            };
            let allows = match pairing {
                Kind::ChooseABackground => {
                    is_legendary_card(receiver)
                        && receiver.has_type(CardType::Enchantment)
                        && receiver.subtypes.iter().any(|name| name == "background")
                }
                Kind::DoctorsCompanion => {
                    is_legendary_creature(speaker)
                        && is_legendary_creature(receiver)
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
        if !left.valid_for(first) {
            continue;
        }
        let CommanderPermission::Pairing {
            pairing,
            partner_name,
        } = left
        else {
            continue;
        };
        for right in commander_permissions(second) {
            if !right.valid_for(second) {
                continue;
            }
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
                Kind::Partner => is_legendary_creature(first) && is_legendary_creature(second),
                Kind::PartnerWith => {
                    is_legendary_creature(first)
                        && is_legendary_creature(second)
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
                | Kind::Survivors => is_legendary_card(first) && is_legendary_card(second),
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
    match count {
        1 => Ok(()),
        0 => Err(ArtifactError::new(
            "commander pair lacks an authenticated setup permission",
        )),
        _ => Err(ArtifactError::new(
            "commander pair has ambiguous setup permissions",
        )),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::activation::{
        ActivationAccess, ActivationCost, ActivationResult, ActivationTiming,
    };
    use crate::game::artifacts::entry::{EntryRule, IntrinsicCounterType};
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationRequirements, ActivationSpec, CardProvenance,
        CounterKind, ManaCost, ManaOutput,
    };

    const CMD_A: &str = "20000000-0000-4000-8000-000000000001";
    const CMD_B: &str = "20000000-0000-4000-8000-000000000002";
    const LAND_ID: &str = "20000000-0000-4000-8000-000000000003";

    fn card_base(id: &str, name: &str, card_types: Vec<CardType>) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: Vec::new(),
            source: CardProvenance {
                oracle_source_hash: "0".repeat(64),
                rulings_source_hash: "0".repeat(64),
                card_program_fingerprint: "0".repeat(64),
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn permission_ability(id: &str, permission: CommanderPermission) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind: AbilityKind::CommanderPermission { permission },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    #[test]
    fn rules_setup_profile_resolves_by_seat_count() {
        assert!(RulesSetupProfile::Auto.resolve(0).is_err());
        assert!(RulesSetupProfile::Auto.resolve(1).is_err());
        assert_eq!(
            RulesSetupProfile::Auto.resolve(2).unwrap(),
            RulesSetupProfile::CommanderDuel
        );
        assert_eq!(
            RulesSetupProfile::Auto.resolve(4).unwrap(),
            RulesSetupProfile::CommanderMultiplayer
        );
        assert!(RulesSetupProfile::CommanderDuel.resolve(3).is_err());
        assert!(RulesSetupProfile::CommanderMultiplayer.resolve(2).is_err());
    }

    #[test]
    fn printing_metadata_rejects_empty_duplicate_and_oversized_faces() {
        let valid = CardPrinting {
            set_code: Some("tst".into()),
            faces: vec!["Front Face".into(), "Back Face".into()],
            ..CardPrinting::default()
        };
        assert!(valid.is_valid());

        assert!(!CardPrinting::default().is_valid());

        let dup_faces = CardPrinting {
            faces: vec!["Front".into(), "front".into()],
            ..CardPrinting::default()
        };
        assert!(!dup_faces.is_valid());

        let too_many_faces = CardPrinting {
            faces: vec![
                "F1".into(),
                "F2".into(),
                "F3".into(),
                "F4".into(),
                "F5".into(),
            ],
            ..CardPrinting::default()
        };
        assert!(!too_many_faces.is_valid());

        let control_face = CardPrinting {
            faces: vec!["Bad\nFace".into()],
            ..CardPrinting::default()
        };
        assert!(!control_face.is_valid());
    }

    #[test]
    fn registered_card_metadata_gates_planeswalker_battle_saga_snow_world_and_permissions() {
        let mut pw = card_base(CMD_A, "Walker", vec![CardType::Planeswalker]);
        pw.legendary = true;
        pw.abilities.push(permission_ability(
            &format!("{CMD_A}:static:cmd"),
            CommanderPermission::MayBeCommander,
        ));
        assert!(validate_registered_card_metadata(&pw, 6).is_ok());
        assert!(validate_registered_card_metadata(&pw, 5).is_err());

        // Duplicate commander permission fails closed.
        pw.abilities.push(permission_ability(
            &format!("{CMD_A}:static:cmd2"),
            CommanderPermission::MayBeCommander,
        ));
        assert!(validate_registered_card_metadata(&pw, 6).is_err());

        let battle = card_base(CMD_A, "Siege", vec![CardType::Battle]);
        assert!(validate_registered_card_metadata(&battle, 6).is_ok());
        assert!(validate_registered_card_metadata(&battle, 5).is_err());

        let mut saga = card_base(CMD_A, "Saga Card", vec![CardType::Enchantment]);
        saga.subtypes = vec!["saga".into()];
        assert!(validate_registered_card_metadata(&saga, 6).is_ok());
        assert!(validate_registered_card_metadata(&saga, 5).is_err());

        let mut bad_saga = card_base(CMD_A, "Bad Saga", vec![CardType::Artifact]);
        bad_saga.subtypes = vec!["saga".into()];
        assert!(validate_registered_card_metadata(&bad_saga, 6).is_err());

        let mut world = card_base(CMD_A, "World Card", vec![CardType::Enchantment]);
        world.world = true;
        assert!(validate_registered_card_metadata(&world, 6).is_ok());
        assert!(validate_registered_card_metadata(&world, 5).is_err());

        let mut snow = card_base(LAND_ID, "Snow Plains", vec![CardType::Land]);
        snow.snow = true;
        snow.basic = true;
        snow.mana_cost = None;
        assert!(validate_registered_card_metadata(&snow, 5).is_ok());
        assert!(validate_registered_card_metadata(&snow, 4).is_err());
    }

    #[test]
    fn commander_permission_and_pair_enforce_strict_reciprocity_and_no_self_partner() {
        let mut a = card_base(CMD_A, "Alpha", vec![CardType::Creature]);
        a.legendary = true;
        a.power = Some(2);
        a.toughness = Some(2);
        a.abilities.push(permission_ability(
            &format!("{CMD_A}:static:p"),
            CommanderPermission::Pairing {
                pairing: CommanderPairingKind::PartnerWith,
                partner_name: Some("Beta".into()),
            },
        ));
        let mut b = card_base(CMD_B, "Beta", vec![CardType::Creature]);
        b.legendary = true;
        b.power = Some(2);
        b.toughness = Some(2);
        b.abilities.push(permission_ability(
            &format!("{CMD_B}:static:p"),
            CommanderPermission::Pairing {
                pairing: CommanderPairingKind::PartnerWith,
                partner_name: Some("Alpha".into()),
            },
        ));
        assert!(validate_pair(&a, &b, None).is_ok());
        assert!(validate_pair(&a, &b, Some(CommanderPairingKind::PartnerWith)).is_ok());
        assert!(validate_pair(&a, &b, Some(CommanderPairingKind::Partner)).is_err());
        assert!(validate_pair(&a, &a, None).is_err());

        let self_partner = CommanderPermission::Pairing {
            pairing: CommanderPairingKind::PartnerWith,
            partner_name: Some("Alpha".into()),
        };
        assert!(!self_partner.valid_for(&a));

        // Choose a Background requires a legendary Background Enchantment.
        let mut bg_cmd = card_base(CMD_A, "Hero", vec![CardType::Creature]);
        bg_cmd.legendary = true;
        bg_cmd.abilities.push(permission_ability(
            &format!("{CMD_A}:static:bg"),
            CommanderPermission::Pairing {
                pairing: CommanderPairingKind::ChooseABackground,
                partner_name: None,
            },
        ));
        let mut bg = card_base(CMD_B, "Origin", vec![CardType::Enchantment]);
        bg.legendary = true;
        bg.subtypes = vec!["background".into()];
        assert!(validate_pair(&bg_cmd, &bg, None).is_ok());
        bg.legendary = false;
        assert!(validate_pair(&bg_cmd, &bg, None).is_err());
    }

    #[test]
    fn registered_constructed_and_commander_decks_validate_deterministically() {
        let mut commander = card_base(CMD_A, "Test Walker", vec![CardType::Planeswalker]);
        commander.legendary = true;
        commander.color_identity = vec![ManaColor::White];
        commander.mana_cost = Some(ManaCost {
            generic: 2,
            colored: [1, 0, 0, 0, 0, 0],
        });
        commander.colors = vec![ManaColor::White];
        commander.abilities = vec![
            AbilityDefinition {
                id: format!("{CMD_A}:spell:front"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{CMD_A}:entry:loyalty"),
                kind: AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Loyalty,
                        amount: 3,
                        required_type: Some(IntrinsicCounterType::Planeswalker),
                    },
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            permission_ability(
                &format!("{CMD_A}:static:cmd"),
                CommanderPermission::MayBeCommander,
            ),
        ];

        let mut plains = card_base(LAND_ID, "Snow-Covered Plains", vec![CardType::Land]);
        plains.basic = true;
        plains.snow = true;
        plains.mana_cost = None;
        plains.subtypes = vec!["plains".into()];
        plains.color_identity = vec![ManaColor::White];
        plains.abilities.push(AbilityDefinition {
            id: format!("{LAND_ID}:mana:0"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: true,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Mana(ManaOutput::FixedBundle([1, 0, 0, 0, 0, 0])),
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });

        // Copy exceptions apply to both formats and to every slot with
        // this name, including the physical card designated as commander.
        let mut repeatable = card_base(CMD_B, "Many", vec![CardType::Creature]);
        repeatable.legendary = true;
        repeatable.color_identity = vec![ManaColor::White];
        repeatable.power = Some(2);
        repeatable.toughness = Some(2);
        let mut spell = commander.abilities[0].clone();
        spell.id = format!("{CMD_B}:spell");
        let mut rule = spell.clone();
        rule.id = format!("{CMD_B}:copies");
        rule.kind = AbilityKind::DeckConstructionRule {
            rule: super::super::DeckConstructionRule::copy_limit("Many".into(), None),
        };
        repeatable.abilities = vec![spell, rule];
        let mut finite = repeatable.clone();
        finite.abilities[1].kind = AbilityKind::DeckConstructionRule {
            rule: super::super::DeckConstructionRule::copy_limit("Many".into(), Some(7)),
        };
        let seven = super::super::fixture_catalog_v6_with_tokens(
            vec![finite.clone(), plains.clone()], vec![],
        ).unwrap();
        let unlimited = super::super::fixture_catalog_v6_with_tokens(
            vec![repeatable.clone(), plains.clone()], vec![],
        ).unwrap();
        let registered = |scope, quantity: u16| {
            let commander = scope == RegistrationScope::Commander;
            let mut entries = vec![
                RegisteredDeckEntry {
                    slot: 0, card: CMD_B.into(), quantity: 3,
                    role: RegistrationRole::Main, printing: None,
                },
                RegisteredDeckEntry {
                    slot: 1, card: CMD_B.into(), quantity: quantity - 3,
                    role: RegistrationRole::Main, printing: None,
                },
                RegisteredDeckEntry {
                    slot: 2, card: LAND_ID.into(), quantity: (if commander { 99 } else { 60 }) - quantity,
                    role: RegistrationRole::Main, printing: None,
                },
            ];
            if commander {
                entries.push(RegisteredDeckEntry {
                    slot: 3, card: CMD_B.into(), quantity: 1,
                    role: RegistrationRole::Commander { ordinal: 0 }, printing: None,
                });
            }
            let mut deck = RegisteredDeck {
                id: String::new(), name: "Copy Limits".into(), scope, entries, commander_pairing: None,
            };
            deck.id = format!("deck:{}", fingerprint(&deck, "id").unwrap());
            deck
        };
        for (scope, allowed) in [
            (RegistrationScope::Commander, 6),
            (RegistrationScope::ConstructedPrivate, 7),
        ] {
            assert!(registered(scope, allowed).validate(&seven).is_ok());
            assert!(registered(scope, allowed + 1).validate(&seven).is_err());
            assert!(registered(scope, 12).validate(&unlimited).is_ok());
        }
        let mut conflicting = finite.abilities[1].clone();
        conflicting.id = format!("{CMD_B}:other-copy-limit");
        repeatable.abilities.push(conflicting);
        assert!(super::super::fixture_catalog_v6_with_tokens(vec![repeatable], vec![]).is_err());

        let catalog = super::super::fixture_catalog_v6_with_tokens(vec![commander, plains], vec![])
            .expect("valid v6 catalog");

        let mut cmd_deck = RegisteredDeck {
            id: String::new(),
            name: "Walker Test".into(),
            scope: RegistrationScope::Commander,
            entries: vec![
                RegisteredDeckEntry {
                    slot: 0,
                    card: CMD_A.into(),
                    quantity: 1,
                    role: RegistrationRole::Commander { ordinal: 0 },
                    printing: Some(CardPrinting {
                        faces: vec!["Test Walker".into()],
                        ..CardPrinting::default()
                    }),
                },
                RegisteredDeckEntry {
                    slot: 1,
                    card: LAND_ID.into(),
                    quantity: 99,
                    role: RegistrationRole::Main,
                    printing: None,
                },
            ],
            commander_pairing: None,
        };
        cmd_deck.id = format!("deck:{}", fingerprint(&cmd_deck, "id").unwrap());
        assert!(cmd_deck.validate(&catalog).is_ok());

        let mut constructed = RegisteredDeck {
            id: String::new(),
            name: "Constructed Test".into(),
            scope: RegistrationScope::ConstructedPrivate,
            entries: vec![RegisteredDeckEntry {
                slot: 0,
                card: LAND_ID.into(),
                quantity: 60,
                role: RegistrationRole::Main,
                printing: None,
            }],
            commander_pairing: None,
        };
        constructed.id = format!("deck:{}", fingerprint(&constructed, "id").unwrap());
        assert!(constructed.validate(&catalog).is_ok());

        // Nonbasic copy limit rejection (5 copies of Test Walker).
        let mut over_copies = RegisteredDeck {
            id: String::new(),
            name: "Over Limit".into(),
            scope: RegistrationScope::ConstructedPrivate,
            entries: vec![
                RegisteredDeckEntry {
                    slot: 0,
                    card: CMD_A.into(),
                    quantity: 5,
                    role: RegistrationRole::Main,
                    printing: None,
                },
                RegisteredDeckEntry {
                    slot: 1,
                    card: LAND_ID.into(),
                    quantity: 55,
                    role: RegistrationRole::Main,
                    printing: None,
                },
            ],
            commander_pairing: None,
        };
        over_copies.id = format!("deck:{}", fingerprint(&over_copies, "id").unwrap());
        assert!(over_copies.validate(&catalog).is_err());
    }
}
