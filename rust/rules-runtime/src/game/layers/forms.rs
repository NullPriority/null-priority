//! Copiable and earlier-layer facts of an exact current occurrence.

use std::borrow::Cow;

use serde::{Deserialize, Serialize};

use super::definition;
use crate::game::artifacts::continuous::{
    AttachedFormChange, QualifiedContinuousModifier, RecipientBinding,
};
use crate::game::artifacts::{AbilityKind, CardDefinition, CardType, Catalog, Keyword, ManaColor};
use crate::game::attachments::current_object_attachment;
use crate::game::state::{AttachmentEffect, Card, FaceDownForm, State, Zone};
use crate::game::wire::{Error, ErrorCode};

pub(super) struct EarlyFacts<'a> {
    pub printed: Option<&'a CardDefinition>,
    pub types: Cow<'a, [CardType]>,
    pub subtypes: Cow<'a, [String]>,
    pub colors: Cow<'a, [ManaColor]>,
    pub legendary: bool,
    pub snow: bool,
    pub world: bool,
    pub basic: bool,
    pub all_creature_types: bool,
    pub base_override: Option<(i32, i32)>,
    pub ability_loss_at: Option<u64>,
    pub removed_keywords: Vec<(u64, &'a [Keyword])>,
}

fn has_all_creature_types_cda(printed: &CardDefinition, battlefield: bool) -> bool {
    if printed.keywords.contains(&Keyword::Changeling) {
        return true;
    }
    printed.abilities.iter().any(|ability| {
        let matches_modifier = |modifier: &QualifiedContinuousModifier| {
            modifier.all_creature_types
                && match modifier.base.recipients {
                    RecipientBinding::SourceAllZones { .. } => true,
                    RecipientBinding::SourceObject { .. } => battlefield,
                    _ => false,
                }
        };
        match &ability.kind {
            AbilityKind::QualifiedContinuous { modifier } => matches_modifier(modifier),
            AbilityKind::QualifiedContinuousGroup { modifiers } => {
                modifiers.iter().any(matches_modifier)
            }
            _ => false,
        }
    })
}

/// True for closed CR 205.3 non-creature subtypes that Changeling never grants.
pub(super) fn is_non_creature_subtype(subtype: &str) -> bool {
    let lower = subtype.trim().to_ascii_lowercase();
    matches!(
        lower.as_str(),
        // Land subtypes (CR 205.3i)
        "plains"
            | "island"
            | "swamp"
            | "mountain"
            | "forest"
            | "desert"
            | "gate"
            | "lair"
            | "locus"
            | "mine"
            | "power-plant"
            | "sphere"
            | "tower"
            | "urza's"
            | "cave"
            | "town"
            | "planet"
            // Artifact subtypes (CR 205.3g)
            | "equipment"
            | "fortification"
            | "vehicle"
            | "treasure"
            | "clue"
            | "food"
            | "blood"
            | "map"
            | "powerstone"
            | "gold"
            | "junk"
            | "contraption"
            | "attraction"
            | "bobblehead"
            | "spacecraft"
            | "incubator"
            | "shard"
            // Enchantment subtypes (CR 205.3h)
            | "aura"
            | "saga"
            | "curse"
            | "shrine"
            | "rune"
            | "cartouche"
            | "case"
            | "class"
            | "role"
            | "room"
            | "background"
            // Spell subtypes (CR 205.3k)
            | "arcane"
            | "lesson"
            | "trap"
            | "adventure"
            | "omen"
            // Battle subtypes (CR 205.3m)
            | "siege"
    )
}

impl<'a> EarlyFacts<'a> {
    pub(super) fn printed(printed: &'a CardDefinition) -> Self {
        // CR 702.114a: Devoid is a Layer 5 CDA making the object colorless in all zones.
        let colors = if printed.keywords.contains(&Keyword::Devoid) {
            Cow::Borrowed(&[][..])
        } else {
            Cow::Borrowed(printed.colors.as_slice())
        };
        // CR 702.73a: Changeling and SourceAllZones all-creature-types CDAs apply in all zones.
        let all_creature_types = has_all_creature_types_cda(printed, false);
        Self {
            printed: Some(printed),
            types: Cow::Borrowed(&printed.card_types),
            subtypes: Cow::Borrowed(&printed.subtypes),
            colors,
            legendary: printed.legendary,
            snow: printed.snow,
            world: printed.world,
            basic: printed.basic,
            all_creature_types,
            base_override: None,
            ability_loss_at: None,
            removed_keywords: Vec::new(),
        }
    }

    pub(super) fn face_down(form: FaceDownForm) -> Self {
        Self {
            printed: None,
            types: Cow::Borrowed(&[CardType::Creature]),
            subtypes: Cow::Borrowed(&[]),
            colors: Cow::Borrowed(&[]),
            legendary: false,
            snow: false,
            world: false,
            basic: false,
            all_creature_types: false,
            base_override: Some(form.base_power_toughness()),
            ability_loss_at: None,
            removed_keywords: Vec::new(),
        }
    }

    pub(super) fn has_type(&self, kind: CardType) -> bool {
        self.types.contains(&kind)
    }

    pub(super) fn has_subtype(&self, subtype: &str) -> bool {
        self.subtypes
            .iter()
            .any(|actual| actual.eq_ignore_ascii_case(subtype))
    }

    /// CR 702.73a: Match a subtype while respecting Changeling when the caller
    /// has confirmed `subtype` is a creature type (never non-creature subtypes
    /// such as `equipment`, `aura`, or basic land types).
    #[allow(dead_code)]
    pub(super) fn matches_creature_type(&self, subtype: &str, is_creature_type: bool) -> bool {
        (is_creature_type && self.all_creature_types) || self.has_subtype(subtype)
    }

    pub(super) fn has_supertype(&self, supertype: &str) -> bool {
        if supertype.eq_ignore_ascii_case("legendary") {
            self.legendary
        } else if supertype.eq_ignore_ascii_case("snow") {
            self.snow
        } else if supertype.eq_ignore_ascii_case("world") {
            self.world
        } else if supertype.eq_ignore_ascii_case("basic") {
            self.basic
        } else {
            false
        }
    }

    pub(super) fn mana_value(&self) -> u32 {
        self.printed.map_or(0, super::facts::printed_mana_value)
    }

    pub(super) fn name(&self) -> &'a str {
        self.printed.map_or("", |printed| printed.name.as_str())
    }
}

/// True for the CR 702.73a Changeling ability label.
pub fn is_changeling_label(label: &str) -> bool {
    label.trim().eq_ignore_ascii_case("changeling")
}

/// Apply Layer 4 card-type replacement (deduplicated).
pub fn apply_type_set(types: &mut Vec<CardType>, next: &[CardType]) {
    types.clear();
    apply_type_add(types, next);
}

/// Apply Layer 4 card-type addition (deduplicated).
pub fn apply_type_add(types: &mut Vec<CardType>, added: &[CardType]) {
    for &kind in added {
        if !types.contains(&kind) {
            types.push(kind);
        }
    }
}

/// Apply Layer 4 card-type removal.
pub fn apply_type_remove(types: &mut Vec<CardType>, removed: &[CardType]) {
    types.retain(|kind| !removed.contains(kind));
}

/// Apply Layer 4 subtype replacement (case-insensitive deduplicated).
pub fn apply_subtype_set(subtypes: &mut Vec<String>, next: &[String]) {
    subtypes.clear();
    apply_subtype_add(subtypes, next);
}

/// Apply Layer 4 subtype addition (case-insensitive deduplicated).
pub fn apply_subtype_add(subtypes: &mut Vec<String>, added: &[String]) {
    for subtype in added {
        if !subtypes
            .iter()
            .any(|existing| existing.eq_ignore_ascii_case(subtype))
        {
            subtypes.push(subtype.clone());
        }
    }
}

/// Apply Layer 4 subtype removal (case-insensitive).
pub fn apply_subtype_remove(subtypes: &mut Vec<String>, removed: &[String]) {
    subtypes.retain(|existing| {
        !removed
            .iter()
            .any(|target| existing.eq_ignore_ascii_case(target))
    });
}

/// Apply Layer 5 color replacement, rejecting `ManaColor::Colorless`.
pub fn apply_color_set(colors: &mut Vec<ManaColor>, next: &[ManaColor]) -> Result<(), Error> {
    if next.contains(&ManaColor::Colorless) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "layer 5 color set cannot contain colorless",
        ));
    }
    colors.clear();
    apply_color_add(colors, next)
}

/// Apply Layer 5 color addition, rejecting `ManaColor::Colorless`.
pub fn apply_color_add(colors: &mut Vec<ManaColor>, added: &[ManaColor]) -> Result<(), Error> {
    if added.contains(&ManaColor::Colorless) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "layer 5 color addition cannot contain colorless",
        ));
    }
    for &color in added {
        if !colors.contains(&color) {
            colors.push(color);
        }
    }
    Ok(())
}

/// Apply Layer 5 color removal.
pub fn apply_color_remove(colors: &mut Vec<ManaColor>, removed: &[ManaColor]) {
    colors.retain(|color| !removed.contains(color));
}

enum FormEdit<'a> {
    Attached(&'a AttachedFormChange),
    RemoveCreature,
}

pub(super) fn early_facts<'a>(
    state: &State,
    catalog: &'a Catalog,
    card: &Card,
) -> Result<EarlyFacts<'a>, Error> {
    let reference = card.reference();
    let mut facts = if card.face_down {
        let Some(form) = state
            .face_down_form(reference)
            .filter(|_| catalog.schema_version() >= 6)
        else {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "face-down characteristics require an admitted schema-v6 face-down form",
            ));
        };
        match form {
            FaceDownForm::Manifest
            | FaceDownForm::Morph
            | FaceDownForm::Disguise
            | FaceDownForm::Cloak
            | FaceDownForm::Megamorph => EarlyFacts::face_down(form),
        }
    } else {
        EarlyFacts::printed(definition(catalog, card)?)
    };
    if card.zone != Zone::Battlefield || catalog.schema_version() < 6 {
        return Ok(facts);
    }
    if let Some(additional_type) = state
        .copied_token_form(reference)
        .and_then(|form| form.additional_type)
        && !facts.types.contains(&additional_type)
    {
        facts.types.to_mut().push(additional_type);
    }

    if let Some(printed) = facts.printed
        && has_all_creature_types_cda(printed, true)
    {
        facts.all_creature_types = true;
    }

    let mut edits = Vec::new();
    if card.attachment_effect == Some(AttachmentEffect::RemoveCreatureType)
        && let Some(link) = current_object_attachment(state, reference)?
    {
        edits.push((
            link.timestamp.unwrap_or(card.timestamp),
            FormEdit::RemoveCreature,
        ));
    }
    for &source in &card.attachments {
        let Some(link) = current_object_attachment(state, source)? else {
            continue;
        };
        if link.recipient != reference {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "form source is attached to another occurrence",
            ));
        }
        let source = state.object(source)?;
        if source.face_down || source.phased_out {
            continue;
        }
        let timestamp = link.timestamp.unwrap_or(source.timestamp);
        let push_modifier =
            |edits: &mut Vec<(u64, FormEdit<'a>)>, modifier: &'a QualifiedContinuousModifier| {
                if !matches!(
                    modifier.base.recipients,
                    RecipientBinding::AttachedObject { .. }
                ) {
                    return;
                }
                if let Some(form) = &modifier.form {
                    edits.push((timestamp, FormEdit::Attached(form)));
                }
                for form in &modifier.form_changes {
                    edits.push((timestamp, FormEdit::Attached(form)));
                }
            };
        for ability in &definition(catalog, source)?.abilities {
            match &ability.kind {
                AbilityKind::QualifiedContinuous { modifier } => {
                    push_modifier(&mut edits, modifier);
                }
                AbilityKind::QualifiedContinuousGroup { modifiers } => {
                    for modifier in modifiers {
                        push_modifier(&mut edits, modifier);
                    }
                }
                _ => {}
            }
        }
    }
    edits.sort_by_key(|(timestamp, _)| *timestamp);
    for (timestamp, edit) in edits {
        match edit {
            FormEdit::Attached(AttachedFormChange::CreatureForm {
                subtype,
                color,
                base_power,
                base_toughness,
            }) => {
                facts.types = Cow::Borrowed(&[CardType::Creature]);
                facts.subtypes = Cow::Borrowed(std::slice::from_ref(subtype));
                facts.all_creature_types = false;
                if let Some(color) = color {
                    facts.colors = Cow::Borrowed(std::slice::from_ref(color));
                }
                facts.base_override = Some((*base_power, *base_toughness));
                facts.ability_loss_at = Some(timestamp);
            }
            FormEdit::Attached(AttachedFormChange::AddCreatureSubtype { subtype }) => {
                if facts.types.contains(&CardType::Creature)
                    || facts.types.contains(&CardType::Kindred)
                {
                    apply_subtype_add(facts.subtypes.to_mut(), std::slice::from_ref(subtype));
                }
            }
            FormEdit::Attached(AttachedFormChange::AddColor { color }) => {
                apply_color_add(facts.colors.to_mut(), std::slice::from_ref(color))?;
            }
            FormEdit::Attached(AttachedFormChange::SetColors { colors }) => {
                apply_color_set(facts.colors.to_mut(), colors)?;
            }
            FormEdit::Attached(AttachedFormChange::AddCardType { card_type }) => {
                apply_type_add(facts.types.to_mut(), std::slice::from_ref(card_type));
            }
            FormEdit::Attached(AttachedFormChange::SetCardTypes { card_types }) => {
                apply_type_set(facts.types.to_mut(), card_types);
                if !facts.types.contains(&CardType::Creature)
                    && !facts.types.contains(&CardType::Kindred)
                {
                    facts.all_creature_types = false;
                }
            }
            FormEdit::Attached(AttachedFormChange::RemoveAllAbilities) => {
                facts.ability_loss_at = Some(timestamp);
            }
            FormEdit::Attached(AttachedFormChange::RemoveKeywords { keywords }) => {
                facts.removed_keywords.push((timestamp, keywords.as_slice()));
            }
            FormEdit::Attached(AttachedFormChange::SetBasePowerToughness {
                base_power,
                base_toughness,
            }) => {
                facts.base_override = Some((*base_power, *base_toughness));
            }
            FormEdit::Attached(AttachedFormChange::AllCreatureTypes) => {
                facts.all_creature_types = true;
            }
            FormEdit::RemoveCreature => {
                if facts.types.contains(&CardType::Creature) {
                    facts
                        .types
                        .to_mut()
                        .retain(|kind| *kind != CardType::Creature);
                    if !facts.types.contains(&CardType::Kindred) {
                        facts.all_creature_types = false;
                    }
                    let remains_equipment = facts.types.contains(&CardType::Artifact);
                    let remains_kindred = facts.types.contains(&CardType::Kindred);
                    facts.subtypes.to_mut().retain(|subtype| {
                        remains_kindred
                            || (remains_equipment && subtype.eq_ignore_ascii_case("equipment"))
                    });
                }
            }
        }
    }
    Ok(facts)
}

/// Typed Layer 1a copiable-value assignment patch (CR 707.2).
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CopyValues {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub name: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_value: Option<i64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub card_types: Option<Vec<CardType>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub subtypes: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub supertypes: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub colors: Option<Vec<ManaColor>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub power: Option<Option<i32>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub toughness: Option<Option<i32>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub text: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub executable_text: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub abilities: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub keywords: Option<Vec<Keyword>>,
}

impl CopyValues {
    pub fn is_empty(&self) -> bool {
        self.name.is_none()
            && self.mana_value.is_none()
            && self.card_types.is_none()
            && self.subtypes.is_none()
            && self.supertypes.is_none()
            && self.colors.is_none()
            && self.power.is_none()
            && self.toughness.is_none()
            && self.text.is_none()
            && self.executable_text.is_none()
            && self.abilities.is_none()
            && self.keywords.is_none()
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "copy_values requires at least one copiable field",
            ));
        }
        if let Some(mana_value) = self.mana_value
            && mana_value < 0
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "copy_values mana_value must be nonnegative",
            ));
        }
        if let Some(colors) = &self.colors
            && colors.contains(&ManaColor::Colorless)
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "copy_values colors cannot contain colorless",
            ));
        }
        Ok(())
    }

    pub fn apply_to_snapshot(&self, snapshot: &mut TextBoxSnapshot) -> Result<(), Error> {
        self.validate()?;
        if let Some(name) = &self.name {
            snapshot.name = name.clone();
            snapshot.additional_rules_names.clear();
        }
        if let Some(mana_value) = self.mana_value {
            snapshot.mana_value = Some(mana_value);
        }
        if let Some(card_types) = &self.card_types {
            snapshot.card_types = card_types.clone();
        }
        if let Some(subtypes) = &self.subtypes {
            snapshot.subtypes = subtypes.clone();
        }
        if let Some(supertypes) = &self.supertypes {
            snapshot.supertypes = supertypes.clone();
        }
        if let Some(colors) = &self.colors {
            snapshot.colors = colors.clone();
        }
        if let Some(power) = self.power {
            snapshot.power = power;
        }
        if let Some(toughness) = self.toughness {
            snapshot.toughness = toughness;
        }
        let has_executable = self.executable_text.is_some();
        if self.text.is_some() || has_executable {
            snapshot.display_only = self
                .executable_text
                .as_deref()
                .is_some_and(str::is_empty);
        }
        if let Some(text) = &self.text {
            snapshot.text = text.clone();
            if !has_executable {
                snapshot.executable_text = text.clone();
            }
        }
        if let Some(executable_text) = &self.executable_text {
            snapshot.executable_text = executable_text.clone();
        }
        if let Some(abilities) = &self.abilities {
            snapshot.abilities = abilities.clone();
        }
        Ok(())
    }
}

/// Typed Layer 1b face-down characteristic preset (CR 708.2).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum FaceDownPreset {
    Manifest2x2,
    Morph2x2,
    Disguise2x2Ward2,
    Cloak2x2Ward2,
    Megamorph2x2,
}

impl FaceDownPreset {
    pub const fn face_down_form(self) -> FaceDownForm {
        match self {
            Self::Manifest2x2 => FaceDownForm::Manifest,
            Self::Morph2x2 => FaceDownForm::Morph,
            Self::Disguise2x2Ward2 => FaceDownForm::Disguise,
            Self::Cloak2x2Ward2 => FaceDownForm::Cloak,
            Self::Megamorph2x2 => FaceDownForm::Megamorph,
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FaceDownValues {
    pub card_types: Vec<CardType>,
    #[serde(default)]
    pub subtypes: Vec<String>,
    #[serde(default)]
    pub colors: Vec<ManaColor>,
    pub power: i32,
    pub toughness: i32,
    #[serde(default)]
    pub abilities: Vec<String>,
}

impl FaceDownValues {
    /// CR 708.2 / 701.58a / 702.168a: Derive face-down characteristics for any `FaceDownForm`.
    pub fn from_face_down_form(form: FaceDownForm) -> Self {
        let (power, toughness) = form.base_power_toughness();
        let abilities = if form.grants_ward_two() {
            vec!["Ward {2}".to_owned()]
        } else {
            Vec::new()
        };
        Self {
            card_types: vec![CardType::Creature],
            subtypes: Vec::new(),
            colors: Vec::new(),
            power,
            toughness,
            abilities,
        }
    }

    pub fn from_preset(preset: FaceDownPreset) -> Self {
        Self::from_face_down_form(preset.face_down_form())
    }

    /// True when this face-down characteristic set carries Ward {2} (Disguise / Cloak).
    pub fn grants_ward_two(&self) -> bool {
        self.abilities
            .iter()
            .any(|ability| ability.eq_ignore_ascii_case("ward {2}"))
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.card_types.is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "face_down requires at least one card type",
            ));
        }
        if self.colors.contains(&ManaColor::Colorless) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "face_down colors cannot contain colorless",
            ));
        }
        Ok(())
    }

    pub fn apply_to_snapshot(&self, snapshot: &mut TextBoxSnapshot) -> Result<(), Error> {
        self.validate()?;
        snapshot.additional_rules_names.clear();
        snapshot.name.clear();
        snapshot.mana_value = Some(0);
        snapshot.display_only = false;
        snapshot.text.clear();
        snapshot.executable_text.clear();
        snapshot.supertypes.clear();
        snapshot.card_types = self.card_types.clone();
        snapshot.subtypes = self.subtypes.clone();
        snapshot.colors = self.colors.clone();
        snapshot.abilities = self.abilities.clone();
        snapshot.power = Some(self.power);
        snapshot.toughness = Some(self.toughness);
        Ok(())
    }
}

/// Layer 3 name sticker insertion edit (CR 123.3 / Unfinity).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct NameStickerEdit {
    pub text: String,
    pub position: usize,
}

impl NameStickerEdit {
    pub fn validate(&self) -> Result<(), Error> {
        if self.text.trim().is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "insert_name_sticker requires non-empty sticker text",
            ));
        }
        Ok(())
    }
}

/// Deterministic helper matching Python `name_stickers.name_with_sticker`.
pub fn name_with_sticker(name: &str, sticker_text: &str, position: usize) -> Result<String, Error> {
    if sticker_text.trim().is_empty() {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "insert_name_sticker requires non-empty sticker text",
        ));
    }
    let mut words: Vec<&str> = name
        .split_whitespace()
        .filter(|word| !word.bytes().all(|byte| byte == b'_'))
        .collect();
    let index = position.min(words.len());
    words.insert(index, sticker_text);
    Ok(words.join(" "))
}

/// Layer 3 text transfer mask (CR 612.1 / CR 701.12h).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TextTransferMode {
    ExchangeBoxes,
    FullText,
}

/// Detached Layer 1/3 characteristic snapshot for deterministic text rewrites.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TextBoxSnapshot {
    pub name: String,
    #[serde(default)]
    pub additional_rules_names: Vec<String>,
    #[serde(default)]
    pub text: String,
    #[serde(default)]
    pub executable_text: String,
    #[serde(default)]
    pub display_only: bool,
    #[serde(default)]
    pub abilities: Vec<String>,
    #[serde(default)]
    pub mana_value: Option<i64>,
    #[serde(default)]
    pub colors: Vec<ManaColor>,
    #[serde(default)]
    pub supertypes: Vec<String>,
    #[serde(default)]
    pub card_types: Vec<CardType>,
    #[serde(default)]
    pub subtypes: Vec<String>,
    #[serde(default)]
    pub power: Option<i32>,
    #[serde(default)]
    pub toughness: Option<i32>,
}

/// Layer 3 `add_oracle_names`: requires a matching verified Oracle-name digest.
pub fn add_oracle_names(
    snapshot: &mut TextBoxSnapshot,
    expected_digest: &str,
    provided_digest: Option<&str>,
    names: &[String],
) -> Result<(), Error> {
    if expected_digest.trim().is_empty() || provided_digest != Some(expected_digest) {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "add_oracle_names requires a matching Oracle name index digest",
        ));
    }
    if names.iter().any(|name| name.trim().is_empty()) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "add_oracle_names cannot insert empty names",
        ));
    }
    for name in names {
        if !snapshot.additional_rules_names.contains(name) {
            snapshot.additional_rules_names.push(name.clone());
        }
    }
    snapshot.additional_rules_names.sort();
    Ok(())
}

/// Layer 3 `insert_name_sticker`.
pub fn insert_name_sticker(
    snapshot: &mut TextBoxSnapshot,
    edit: &NameStickerEdit,
) -> Result<(), Error> {
    edit.validate()?;
    snapshot.name = name_with_sticker(&snapshot.name, &edit.text, edit.position)?;
    Ok(())
}

/// Layer 3 `set_captured_text_box`: replaces only text-box fields from a frozen capture.
pub fn set_captured_text_box(
    recipient: &mut TextBoxSnapshot,
    captured: &TextBoxSnapshot,
) -> Result<(), Error> {
    recipient.text = captured.text.clone();
    recipient.executable_text = captured.executable_text.clone();
    recipient.display_only = captured.display_only;
    recipient.abilities = captured.abilities.clone();
    Ok(())
}

/// Layer 3 `transfer_text`: copies text-box or full-text fields from `donor` onto `recipient`.
pub fn transfer_text(
    mode: TextTransferMode,
    recipient: &mut TextBoxSnapshot,
    donor: &TextBoxSnapshot,
    same_object: bool,
) -> Result<(), Error> {
    if same_object {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "transfer_text cannot transfer text from the same object",
        ));
    }
    set_captured_text_box(recipient, donor)?;
    if mode == TextTransferMode::FullText {
        recipient.name = donor.name.clone();
        recipient.additional_rules_names = donor.additional_rules_names.clone();
        recipient.mana_value = donor.mana_value;
        recipient.colors = donor.colors.clone();
        recipient.supertypes = donor.supertypes.clone();
        recipient.card_types = donor.card_types.clone();
        recipient.subtypes = donor.subtypes.clone();
        recipient.power = donor.power;
        recipient.toughness = donor.toughness;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_five_face_down_forms_derive_expected_characteristics_and_ward() {
        for (preset, form, expects_ward) in [
            (FaceDownPreset::Manifest2x2, FaceDownForm::Manifest, false),
            (FaceDownPreset::Morph2x2, FaceDownForm::Morph, false),
            (
                FaceDownPreset::Disguise2x2Ward2,
                FaceDownForm::Disguise,
                true,
            ),
            (FaceDownPreset::Cloak2x2Ward2, FaceDownForm::Cloak, true),
            (FaceDownPreset::Megamorph2x2, FaceDownForm::Megamorph, false),
        ] {
            assert_eq!(preset.face_down_form(), form);
            let values = FaceDownValues::from_preset(preset);
            assert_eq!(values, FaceDownValues::from_face_down_form(form));
            assert_eq!(values.card_types, vec![CardType::Creature]);
            assert!(values.subtypes.is_empty());
            assert!(values.colors.is_empty());
            assert_eq!((values.power, values.toughness), (2, 2));
            assert_eq!(values.grants_ward_two(), expects_ward);
            assert!(values.validate().is_ok());

            let mut snap = TextBoxSnapshot {
                name: "Original".into(),
                additional_rules_names: vec!["Alias".into()],
                text: "Flying".into(),
                executable_text: "Flying".into(),
                display_only: true,
                abilities: vec!["Flying".into()],
                mana_value: Some(5),
                colors: vec![ManaColor::Blue],
                supertypes: vec!["legendary".into()],
                card_types: vec![CardType::Artifact, CardType::Creature],
                subtypes: vec!["bird".into()],
                power: Some(4),
                toughness: Some(5),
            };
            values.apply_to_snapshot(&mut snap).unwrap();
            assert_eq!(snap.name, "");
            assert!(snap.additional_rules_names.is_empty());
            assert_eq!(snap.mana_value, Some(0));
            assert!(snap.colors.is_empty());
            assert!(snap.supertypes.is_empty());
            assert_eq!(snap.card_types, vec![CardType::Creature]);
            assert!(snap.subtypes.is_empty());
            assert_eq!((snap.power, snap.toughness), (Some(2), Some(2)));
            assert_eq!(
                snap.abilities,
                if expects_ward {
                    vec!["Ward {2}".to_owned()]
                } else {
                    Vec::new()
                }
            );
        }
    }

    #[test]
    fn changeling_and_layer_4_5_helpers_respect_types_and_reject_colorless() {
        assert!(is_changeling_label("Changeling"));
        assert!(is_changeling_label("  changeling "));
        assert!(!is_changeling_label("Flying"));

        let mut early = EarlyFacts::face_down(FaceDownForm::Morph);
        early.all_creature_types = true;
        assert!(early.matches_creature_type("elf", true));
        assert!(!early.matches_creature_type("equipment", false));
        assert!(early.has_supertype("legendary") == false);

        let mut types = vec![CardType::Creature];
        apply_type_add(&mut types, &[CardType::Artifact, CardType::Creature]);
        assert_eq!(types, vec![CardType::Creature, CardType::Artifact]);
        apply_type_remove(&mut types, &[CardType::Creature]);
        assert_eq!(types, vec![CardType::Artifact]);
        apply_type_set(&mut types, &[CardType::Land, CardType::Land]);
        assert_eq!(types, vec![CardType::Land]);

        let mut subtypes = vec!["Elf".to_owned()];
        apply_subtype_add(&mut subtypes, &["elf".to_owned(), "Warrior".to_owned()]);
        assert_eq!(subtypes, vec!["Elf", "Warrior"]);
        apply_subtype_remove(&mut subtypes, &["ELF".to_owned()]);
        assert_eq!(subtypes, vec!["Warrior"]);
        apply_subtype_set(&mut subtypes, &["Bear".to_owned(), "bear".to_owned()]);
        assert_eq!(subtypes, vec!["Bear"]);

        let mut colors = vec![ManaColor::Green];
        assert!(apply_color_set(&mut colors, &[ManaColor::Colorless]).is_err());
        assert!(apply_color_add(&mut colors, &[ManaColor::Colorless]).is_err());
        apply_color_add(&mut colors, &[ManaColor::Blue, ManaColor::Green]).unwrap();
        assert_eq!(colors, vec![ManaColor::Green, ManaColor::Blue]);
        apply_color_remove(&mut colors, &[ManaColor::Green]);
        assert_eq!(colors, vec![ManaColor::Blue]);
        apply_color_set(&mut colors, &[ManaColor::Red, ManaColor::Red]).unwrap();
        assert_eq!(colors, vec![ManaColor::Red]);
    }
}
