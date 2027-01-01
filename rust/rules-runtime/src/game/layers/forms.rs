//! Copiable and earlier-layer facts of an exact current occurrence.

use std::borrow::Cow;

use serde::{Deserialize, Serialize};

use super::definition;
use super::modifiers::Duration;
use super::predicates::{MatchContext, PredicateFacts};
use crate::game::artifacts::continuous::{
    AttachedFormChange, QualifiedContinuousModifier, RecipientBinding,
};
use crate::game::artifacts::object_predicate::ObjectPredicate;
use crate::game::artifacts::instruction::{CounterKind, TokenCopyException};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardFaceDefinition, CardLayout, CardType,
    Catalog, Keyword, ManaColor,
};
use crate::game::attachments::current_object_attachment;
use crate::game::state::{
    AttachmentEffect, Card, FaceDownForm, FaceState, ObjectRef, SeatId, State, SyntheticTokenForm,
    Zone,
};
use crate::game::wire::{Error, ErrorCode};

pub(super) struct EarlyFacts<'a> {
    pub printed: Option<&'a CardDefinition>,
    pub face_name: Option<&'a str>,
    pub printed_mana_value_override: Option<u32>,
    pub synthetic_name: Option<String>,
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
    pub basic_land_type_override_at: Option<u64>,
    pub removed_keywords: Vec<(u64, &'a [Keyword])>,
}

fn has_all_creature_types_in_face(
    keywords: &[Keyword],
    abilities: &[AbilityDefinition],
    battlefield: bool,
) -> bool {
    if keywords.contains(&Keyword::Changeling) {
        return true;
    }
    abilities.iter().any(|ability| {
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

fn has_all_creature_types_cda(printed: &CardDefinition, battlefield: bool) -> bool {
    has_all_creature_types_in_face(&printed.keywords, &printed.abilities, battlefield)
}

fn has_all_creature_types_cda_for_card(
    printed: &CardDefinition,
    card: &Card,
    battlefield: bool,
) -> bool {
    match printed.layout {
        CardLayout::Transform | CardLayout::ModalDfc | CardLayout::Flip => {
            if card.face_state() == FaceState::Back
                && let Some(secondary) = printed.secondary_face.as_ref()
            {
                return has_all_creature_types_in_face(
                    &secondary.keywords,
                    &secondary.abilities,
                    battlefield,
                );
            }
            has_all_creature_types_cda(printed, battlefield)
        }
        CardLayout::Adventure => {
            if card.face_state() == FaceState::Back
                && card.zone == Zone::Stack
                && let Some(secondary) = printed.secondary_face.as_ref()
            {
                return has_all_creature_types_in_face(
                    &secondary.keywords,
                    &secondary.abilities,
                    battlefield,
                );
            }
            has_all_creature_types_cda(printed, battlefield)
        }
        CardLayout::Split => {
            if card.zone == Zone::Stack {
                if card.face_state() == FaceState::Back
                    && let Some(secondary) = printed.secondary_face.as_ref()
                {
                    return has_all_creature_types_in_face(
                        &secondary.keywords,
                        &secondary.abilities,
                        battlefield,
                    );
                }
                has_all_creature_types_cda(printed, battlefield)
            } else {
                has_all_creature_types_cda(printed, battlefield)
                    || printed.secondary_face.as_ref().is_some_and(|secondary| {
                        has_all_creature_types_in_face(
                            &secondary.keywords,
                            &secondary.abilities,
                            battlefield,
                        )
                    })
            }
        }
        CardLayout::Single | CardLayout::Prepare => {
            has_all_creature_types_cda(printed, battlefield)
        }
    }
}

/// True for closed CR 205.3i land subtypes (basic and nonbasic).
pub(super) fn is_land_subtype(subtype: &str) -> bool {
    let lower = subtype.trim().to_ascii_lowercase();
    matches!(
        lower.as_str(),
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
    )
}

/// True for closed CR 205.3 non-creature subtypes that Changeling never grants.
pub(super) fn is_non_creature_subtype(subtype: &str) -> bool {
    if is_land_subtype(subtype) {
        return true;
    }
    let lower = subtype.trim().to_ascii_lowercase();
    matches!(
        lower.as_str(),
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
            // Battle subtypes (CR 205.3p)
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
            face_name: None,
            printed_mana_value_override: None,
            synthetic_name: None,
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
            basic_land_type_override_at: None,
            removed_keywords: Vec::new(),
        }
    }

    fn printed_secondary(
        printed: &'a CardDefinition,
        secondary: &'a CardFaceDefinition,
        card: &Card,
    ) -> Self {
        // CR 702.114a: Devoid is a Layer 5 CDA making the object colorless in all zones.
        let colors = if secondary.keywords.contains(&Keyword::Devoid) {
            Cow::Borrowed(&[][..])
        } else {
            Cow::Borrowed(secondary.colors.as_slice())
        };
        // CR 702.73a: Changeling and SourceAllZones all-creature-types CDAs apply in all zones.
        let all_creature_types =
            has_all_creature_types_in_face(&secondary.keywords, &secondary.abilities, false);
        let printed_mana_value_override = Some(super::facts::printed_mana_value_for_face(
            printed,
            card.face_state(),
            card.zone,
        ));
        Self {
            printed: Some(printed),
            face_name: Some(secondary.name.as_str()),
            printed_mana_value_override,
            synthetic_name: None,
            types: Cow::Borrowed(&secondary.card_types),
            subtypes: Cow::Borrowed(&secondary.subtypes),
            colors,
            legendary: secondary.legendary,
            snow: secondary.snow,
            world: secondary.world,
            basic: secondary.basic,
            all_creature_types,
            base_override: secondary.power.zip(secondary.toughness),
            ability_loss_at: None,
            basic_land_type_override_at: None,
            removed_keywords: Vec::new(),
        }
    }

    fn printed_split_combined(
        printed: &'a CardDefinition,
        secondary: &'a CardFaceDefinition,
        card: &Card,
    ) -> Self {
        let mut types = Cow::Borrowed(printed.card_types.as_slice());
        if secondary
            .card_types
            .iter()
            .any(|kind| !printed.card_types.contains(kind))
        {
            apply_type_add(types.to_mut(), &secondary.card_types);
        }
        let mut subtypes = Cow::Borrowed(printed.subtypes.as_slice());
        if secondary.subtypes.iter().any(|subtype| {
            !printed
                .subtypes
                .iter()
                .any(|existing| existing.eq_ignore_ascii_case(subtype))
        }) {
            apply_subtype_add(subtypes.to_mut(), &secondary.subtypes);
        }
        // CR 702.114a: Devoid is a Layer 5 CDA making the object colorless in all zones.
        let colors = if printed.keywords.contains(&Keyword::Devoid)
            || secondary.keywords.contains(&Keyword::Devoid)
        {
            Cow::Borrowed(&[][..])
        } else {
            let mut combined = Cow::Borrowed(printed.colors.as_slice());
            for &color in &secondary.colors {
                if !combined.contains(&color) {
                    combined.to_mut().push(color);
                }
            }
            combined
        };
        let all_creature_types = has_all_creature_types_cda(printed, false)
            || has_all_creature_types_in_face(&secondary.keywords, &secondary.abilities, false);
        let printed_mana_value_override = Some(super::facts::printed_mana_value_for_face(
            printed,
            card.face_state(),
            card.zone,
        ));
        Self {
            printed: Some(printed),
            face_name: None,
            printed_mana_value_override,
            synthetic_name: None,
            types,
            subtypes,
            colors,
            legendary: printed.legendary || secondary.legendary,
            snow: printed.snow || secondary.snow,
            world: printed.world || secondary.world,
            basic: printed.basic || secondary.basic,
            all_creature_types,
            base_override: None,
            ability_loss_at: None,
            basic_land_type_override_at: None,
            removed_keywords: Vec::new(),
        }
    }

    pub(super) fn printed_for_card(printed: &'a CardDefinition, card: &Card) -> Self {
        match printed.layout {
            CardLayout::Transform | CardLayout::ModalDfc | CardLayout::Flip => {
                if card.face_state() == FaceState::Back
                    && let Some(secondary) = printed.secondary_face.as_ref()
                {
                    Self::printed_secondary(printed, secondary, card)
                } else {
                    Self::printed(printed)
                }
            }
            CardLayout::Adventure => {
                // CR 715.4: Adventure characteristics apply only on the stack.
                if card.face_state() == FaceState::Back
                    && card.zone == Zone::Stack
                    && let Some(secondary) = printed.secondary_face.as_ref()
                {
                    Self::printed_secondary(printed, secondary, card)
                } else {
                    Self::printed(printed)
                }
            }
            CardLayout::Split => {
                if card.zone == Zone::Stack {
                    if card.face_state() == FaceState::Back
                        && let Some(secondary) = printed.secondary_face.as_ref()
                    {
                        Self::printed_secondary(printed, secondary, card)
                    } else {
                        Self::printed(printed)
                    }
                } else if let Some(secondary) = printed.secondary_face.as_ref() {
                    // CR 709.4: Off the stack, a split card has the combined characteristics of both halves.
                    Self::printed_split_combined(printed, secondary, card)
                } else {
                    Self::printed(printed)
                }
            }
            CardLayout::Single | CardLayout::Prepare => Self::printed(printed),
        }
    }

    pub(super) fn face_down(form: FaceDownForm) -> Self {
        Self {
            printed: None,
            face_name: None,
            printed_mana_value_override: None,
            synthetic_name: None,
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
            basic_land_type_override_at: None,
            removed_keywords: Vec::new(),
        }
    }

    pub(super) fn synthetic_token(form: &SyntheticTokenForm, face: FaceState) -> Self {
        Self {
            printed: None,
            face_name: None,
            printed_mana_value_override: None,
            synthetic_name: Some(form.face_name(face)),
            types: Cow::Borrowed(form.face_card_types(face)),
            subtypes: Cow::Owned(form.face_subtypes(face)),
            colors: Cow::Borrowed(form.colors()),
            legendary: false,
            snow: false,
            world: false,
            basic: false,
            all_creature_types: false,
            base_override: form.face_base_power_toughness(face),
            ability_loss_at: None,
            basic_land_type_override_at: None,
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

    pub(super) fn supertypes(&self) -> Vec<String> {
        let mut out = Vec::new();
        if self.legendary {
            out.push("Legendary".to_owned());
        }
        if self.snow {
            out.push("Snow".to_owned());
        }
        if self.world {
            out.push("World".to_owned());
        }
        if self.basic {
            out.push("Basic".to_owned());
        }
        out
    }

    pub(super) fn mana_value(&self) -> u32 {
        self.printed_mana_value_override
            .unwrap_or_else(|| self.printed.map_or(0, super::facts::printed_mana_value))
    }

    pub(super) fn name(&self) -> &str {
        self.synthetic_name
            .as_deref()
            .or(self.face_name)
            .or_else(|| self.printed.map(|p| p.name.as_str()))
            .unwrap_or("")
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

#[derive(Clone, Copy)]
enum FormEdit<'a> {
    Attached(&'a AttachedFormChange),
    GlobalForm {
        controller: SeatId,
        source: ObjectRef,
        predicate: &'a ObjectPredicate,
        changes: &'a [AttachedFormChange],
    },
    RemoveCreature,
}

fn is_global_form_change(change: &AttachedFormChange) -> bool {
    matches!(
        change,
        AttachedFormChange::AddCardType { .. }
            | AttachedFormChange::SetCardTypes { .. }
            | AttachedFormChange::AddColor { .. }
            | AttachedFormChange::SetColors { .. }
            | AttachedFormChange::AddCreatureSubtype { .. }
            | AttachedFormChange::AllCreatureTypes
            | AttachedFormChange::RemoveAllAbilities
            | AttachedFormChange::RemoveKeywords { .. }
            | AttachedFormChange::AddBasicLandTypes { .. }
            | AttachedFormChange::SetBasicLandTypes { .. }
            | AttachedFormChange::SetCreatureSubtypes { .. }
            | AttachedFormChange::RemoveCreatureSubtypes { .. }
            | AttachedFormChange::AddSupertype { .. }
    )
}

fn form_change_applies_in_layer(change: &AttachedFormChange, layer: u8) -> bool {
    match (layer, change) {
        (
            4,
            AttachedFormChange::CreatureForm { .. }
            | AttachedFormChange::AddCreatureSubtype { .. }
            | AttachedFormChange::AddCardType { .. }
            | AttachedFormChange::SetCardTypes { .. }
            | AttachedFormChange::RemoveCreature
            | AttachedFormChange::AllCreatureTypes
            | AttachedFormChange::AddBasicLandTypes { .. }
            | AttachedFormChange::SetBasicLandTypes { .. }
            | AttachedFormChange::SetCreatureSubtypes { .. }
            | AttachedFormChange::RemoveCreatureSubtypes { .. }
            | AttachedFormChange::AddSupertype { .. },
        ) => true,
        (
            5,
            AttachedFormChange::CreatureForm { color: Some(_), .. }
            | AttachedFormChange::AddColor { .. }
            | AttachedFormChange::SetColors { .. },
        ) => true,
        (
            6,
            AttachedFormChange::CreatureForm { .. }
            | AttachedFormChange::SetBasicLandTypes { .. }
            | AttachedFormChange::RemoveAllAbilities
            | AttachedFormChange::RemoveKeywords { .. },
        ) => true,
        (
            7,
            AttachedFormChange::CreatureForm { .. }
            | AttachedFormChange::SetBasePowerToughness { .. },
        ) => true,
        _ => false,
    }
}

fn apply_attached_form_change_in_layer<'a>(
    facts: &mut EarlyFacts<'a>,
    timestamp: u64,
    change: &'a AttachedFormChange,
    layer: u8,
) -> Result<(), Error> {
    match (layer, change) {
        (4, AttachedFormChange::CreatureForm { subtype, .. }) => {
            facts.types = Cow::Borrowed(&[CardType::Creature]);
            facts.subtypes = Cow::Borrowed(std::slice::from_ref(subtype));
            facts.all_creature_types = false;
        }
        (4, AttachedFormChange::AddCreatureSubtype { subtype }) => {
            if facts.types.contains(&CardType::Creature)
                || facts.types.contains(&CardType::Kindred)
            {
                apply_subtype_add(facts.subtypes.to_mut(), std::slice::from_ref(subtype));
            }
        }
        (4, AttachedFormChange::AddCardType { card_type }) => {
            apply_type_add(facts.types.to_mut(), std::slice::from_ref(card_type));
        }
        (4, AttachedFormChange::SetCardTypes { card_types }) => {
            apply_type_set(facts.types.to_mut(), card_types);
            if !facts.types.contains(&CardType::Creature)
                && !facts.types.contains(&CardType::Kindred)
            {
                facts.all_creature_types = false;
            }
        }
        (4, AttachedFormChange::RemoveCreature) => {
            // CR 613.1d / CR 205.1a: removing Creature strips creature subtypes
            // unless the object still has Kindred; non-creature subtypes remain.
            if facts.types.contains(&CardType::Creature) {
                apply_type_remove(facts.types.to_mut(), &[CardType::Creature]);
                if !facts.types.contains(&CardType::Kindred) {
                    facts.all_creature_types = false;
                    facts
                        .subtypes
                        .to_mut()
                        .retain(|subtype| is_non_creature_subtype(subtype));
                }
            }
        }
        (4, AttachedFormChange::AllCreatureTypes) => {
            if facts.types.contains(&CardType::Creature)
                || facts.types.contains(&CardType::Kindred)
            {
                facts.all_creature_types = true;
            }
        }
        (4, AttachedFormChange::AddBasicLandTypes { basic_types }) => {
            for &basic_type in basic_types {
                let subtype = basic_type.as_str().to_string();
                apply_subtype_add(facts.subtypes.to_mut(), std::slice::from_ref(&subtype));
            }
        }
        (4, AttachedFormChange::SetBasicLandTypes { basic_types }) => {
            if facts.types.contains(&CardType::Land) {
                crate::game::artifacts::land_type_override::replace_land_subtypes_with_basic(
                    facts.subtypes.to_mut(),
                    basic_types,
                );
            }
        }
        (4, AttachedFormChange::SetCreatureSubtypes { subtypes }) => {
            if facts.types.contains(&CardType::Creature)
                || facts.types.contains(&CardType::Kindred)
            {
                facts
                    .subtypes
                    .to_mut()
                    .retain(|existing| is_non_creature_subtype(existing));
                apply_subtype_add(facts.subtypes.to_mut(), subtypes);
                facts.all_creature_types = false;
            }
        }
        (4, AttachedFormChange::RemoveCreatureSubtypes { subtypes }) => {
            if facts.types.contains(&CardType::Creature)
                || facts.types.contains(&CardType::Kindred)
            {
                apply_subtype_remove(facts.subtypes.to_mut(), subtypes);
            }
        }
        (4, AttachedFormChange::AddSupertype { supertype }) => match supertype.as_str() {
            "legendary" => facts.legendary = true,
            "snow" => facts.snow = true,
            "world" => facts.world = true,
            "basic" => facts.basic = true,
            _ => {}
        },
        (
            5,
            AttachedFormChange::CreatureForm {
                color: Some(color), ..
            },
        ) => {
            facts.colors = Cow::Borrowed(std::slice::from_ref(color));
        }
        (5, AttachedFormChange::AddColor { color }) => {
            apply_color_add(facts.colors.to_mut(), std::slice::from_ref(color))?;
        }
        (5, AttachedFormChange::SetColors { colors }) => {
            apply_color_set(facts.colors.to_mut(), colors)?;
        }
        (6, AttachedFormChange::CreatureForm { .. })
        | (6, AttachedFormChange::RemoveAllAbilities) => {
            facts.ability_loss_at = Some(
                facts
                    .ability_loss_at
                    .map_or(timestamp, |prev| prev.max(timestamp)),
            );
        }
        (6, AttachedFormChange::SetBasicLandTypes { .. }) => {
            if facts.types.contains(&CardType::Land) {
                facts.ability_loss_at = Some(
                    facts
                        .ability_loss_at
                        .map_or(timestamp, |prev| prev.max(timestamp)),
                );
                facts.basic_land_type_override_at = Some(
                    facts
                        .basic_land_type_override_at
                        .map_or(timestamp, |prev| prev.max(timestamp)),
                );
            }
        }
        (6, AttachedFormChange::RemoveKeywords { keywords }) => {
            facts.removed_keywords.push((timestamp, keywords.as_slice()));
        }
        (
            7,
            AttachedFormChange::CreatureForm {
                base_power,
                base_toughness,
                ..
            },
        )
        | (
            7,
            AttachedFormChange::SetBasePowerToughness {
                base_power,
                base_toughness,
            },
        ) => {
            facts.base_override = Some((*base_power, *base_toughness));
        }
        _ => {}
    }
    Ok(())
}

pub(super) fn early_facts<'a>(
    state: &State,
    catalog: &'a Catalog,
    card: &Card,
) -> Result<EarlyFacts<'a>, Error> {
    early_facts_inner(state, catalog, card, true)
}

fn copiable_facts<'a>(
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
    } else if let Some(form) = state.synthetic_token_form(reference) {
        if catalog.schema_version() < 6 {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "synthetic token characteristics require schema version 6",
            ));
        }
        EarlyFacts::synthetic_token(form, card.face_state())
    } else {
        EarlyFacts::printed_for_card(definition(catalog, card)?, card)
    };
    if card.zone != Zone::Battlefield || catalog.schema_version() < 6 {
        return Ok(facts);
    }
    if !card.face_down
        && let Some(form) = state.copied_token_form(reference)
    {
        if let Some(additional_type) = form.additional_type
            && !facts.types.contains(&additional_type)
        {
            facts.types.to_mut().push(additional_type);
        }
        if let Some(exc) = &form.exception {
            if let Some(name) = &exc.name {
                facts.synthetic_name = Some(name.clone());
            }
            if !exc.add_card_types.is_empty() {
                apply_type_add(facts.types.to_mut(), &exc.add_card_types);
            }
            if let Some(next_creature_subtypes) = &exc.set_creature_subtypes {
                let subtypes = facts.subtypes.to_mut();
                subtypes.retain(|subtype| is_non_creature_subtype(subtype));
                apply_subtype_add(subtypes, next_creature_subtypes);
            }
            if !exc.add_subtypes.is_empty() {
                apply_subtype_add(facts.subtypes.to_mut(), &exc.add_subtypes);
            }
            if let Some(colors) = &exc.set_colors {
                apply_color_set(facts.colors.to_mut(), colors)?;
            }
            if !exc.add_colors.is_empty() {
                apply_color_add(facts.colors.to_mut(), &exc.add_colors)?;
            }
            match (exc.power, exc.toughness) {
                (Some(power), Some(toughness)) => {
                    facts.base_override = Some((power, toughness));
                }
                (Some(power), None) => {
                    let toughness = facts
                        .base_override
                        .map(|(_, t)| t)
                        .or_else(|| facts.printed.and_then(|p| p.toughness));
                    if let Some(toughness) = toughness {
                        facts.base_override = Some((power, toughness));
                    }
                }
                (None, Some(toughness)) => {
                    let power = facts
                        .base_override
                        .map(|(p, _)| p)
                        .or_else(|| facts.printed.and_then(|p| p.power));
                    if let Some(power) = power {
                        facts.base_override = Some((power, toughness));
                    }
                }
                (None, None) => {}
            }
            if exc.remove_mana_cost {
                facts.printed_mana_value_override = Some(0);
            }
            if exc.remove_legendary {
                facts.legendary = false;
            }
        }
    }
    Ok(facts)
}

fn copiable_keywords(
    state: &State,
    catalog: &Catalog,
    facts: &EarlyFacts<'_>,
    card: &Card,
) -> Vec<Keyword> {
    if card.face_down {
        return Vec::new();
    }
    let mut keywords = if let Some(printed) = facts.printed {
        match printed.layout {
            CardLayout::Transform | CardLayout::ModalDfc | CardLayout::Flip => {
                if card.face_state() == FaceState::Back
                    && let Some(secondary) = printed.secondary_face.as_ref()
                {
                    secondary.keywords.clone()
                } else {
                    printed.keywords.clone()
                }
            }
            CardLayout::Adventure => {
                if card.face_state() == FaceState::Back
                    && card.zone == Zone::Stack
                    && let Some(secondary) = printed.secondary_face.as_ref()
                {
                    secondary.keywords.clone()
                } else {
                    printed.keywords.clone()
                }
            }
            CardLayout::Split => {
                if card.zone == Zone::Stack {
                    if card.face_state() == FaceState::Back
                        && let Some(secondary) = printed.secondary_face.as_ref()
                    {
                        secondary.keywords.clone()
                    } else {
                        printed.keywords.clone()
                    }
                } else {
                    let mut combined = printed.keywords.clone();
                    if let Some(secondary) = printed.secondary_face.as_ref() {
                        for &keyword in &secondary.keywords {
                            if !combined.contains(&keyword) {
                                combined.push(keyword);
                            }
                        }
                    }
                    combined
                }
            }
            CardLayout::Single | CardLayout::Prepare => printed.keywords.clone(),
        }
    } else {
        Vec::new()
    };
    if card.zone == Zone::Battlefield
        && catalog.schema_version() >= 6
        && let Some(form) = state.copied_token_form(card.reference())
        && let Some(exc) = &form.exception
    {
        for &keyword in &exc.add_keywords {
            if !keywords.contains(&keyword) {
                keywords.push(keyword);
            }
        }
    }
    keywords
}

fn copy_duration_survived_cleanup(duration: Duration, applied_turn: u64, current_turn: u64) -> bool {
    ((duration.expires_on_turn_end() || duration.expires_on_combat_end())
        && applied_turn != current_turn)
        || ((duration.expires_on_end_of_next_turn()
            || duration.expires_on_next_turn()
            || duration.expires_on_next_upkeep())
            && current_turn > applied_turn.saturating_add(1))
}

fn early_facts_inner<'a>(
    state: &State,
    catalog: &'a Catalog,
    card: &Card,
    apply_global_forms: bool,
) -> Result<EarlyFacts<'a>, Error> {
    let reference = card.reference();
    let mut facts = copiable_facts(state, catalog, card)?;
    if card.zone != Zone::Battlefield || catalog.schema_version() < 6 {
        return Ok(facts);
    }

    // CR 613.1a / 707.2: Apply active Layer 1a CopyValues patches strictly before
    // Layers 4-7b form edits and timed type/subtype additions, ordered by copy_timestamp
    // with insertion-index tie breaking. Never recurses back into early_facts_inner.
    let mut copy_values_replaced_keywords = false;
    let mut copy_effects: Vec<(u64, usize, &CopyValues)> = state
        .continuous_effects
        .iter()
        .enumerate()
        .filter(|(_, effect)| {
            effect.target == reference
                && !copy_duration_survived_cleanup(
                    effect.duration,
                    effect.applied_turn,
                    state.turn_sequence(),
                )
        })
        .filter_map(|(idx, effect)| {
            effect
                .copy_values
                .as_ref()
                .map(|copy| (effect.copy_timestamp.unwrap_or(0), idx, copy))
        })
        .collect();
    if !copy_effects.is_empty() {
        copy_effects.sort_by_key(|&(timestamp, idx, _)| (timestamp, idx));
        for (_, _, copy) in copy_effects {
            if let Some(name) = &copy.name {
                facts.synthetic_name = Some(name.clone());
            }
            if let Some(mana_value) = copy.mana_value {
                let value = u32::try_from(mana_value).map_err(|_| {
                    Error::new(
                        ErrorCode::InvalidArtifact,
                        "copy_values mana_value must fit in u32",
                    )
                })?;
                facts.printed_mana_value_override = Some(value);
            }
            if let Some(card_types) = &copy.card_types {
                apply_type_set(facts.types.to_mut(), card_types);
                if !facts.types.contains(&CardType::Creature)
                    && !facts.types.contains(&CardType::Kindred)
                {
                    facts.all_creature_types = false;
                }
            }
            if let Some(subtypes) = &copy.subtypes {
                apply_subtype_set(facts.subtypes.to_mut(), subtypes);
            }
            if let Some(supertypes) = &copy.supertypes {
                facts.legendary = false;
                facts.snow = false;
                facts.world = false;
                facts.basic = false;
                for supertype in supertypes {
                    if supertype.eq_ignore_ascii_case("legendary") {
                        facts.legendary = true;
                    } else if supertype.eq_ignore_ascii_case("snow") {
                        facts.snow = true;
                    } else if supertype.eq_ignore_ascii_case("world") {
                        facts.world = true;
                    } else if supertype.eq_ignore_ascii_case("basic") {
                        facts.basic = true;
                    }
                }
            }
            if let Some(colors) = &copy.colors {
                apply_color_set(facts.colors.to_mut(), colors)?;
            }
            if let Some(keywords) = &copy.keywords {
                copy_values_replaced_keywords = true;
                facts.all_creature_types = keywords.contains(&Keyword::Changeling);
            }
        }
    }

    if !copy_values_replaced_keywords
        && let Some(printed) = facts.printed
        && has_all_creature_types_cda_for_card(printed, card, true)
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
    if apply_global_forms {
        for source in state
            .battlefield()
            .filter(|source| !source.phased_out && !source.face_down)
        {
            if !source.attachments.is_empty()
                && early_facts_inner(state, catalog, source, false)?
                    .ability_loss_at
                    .is_some()
            {
                continue;
            }
            let owner = definition(catalog, source)?;
            let timestamp = source.timestamp;
            let controller = source.controller;
            let source_ref = source.reference();
            let push_global = |edits: &mut Vec<(u64, FormEdit<'a>)>,
                               modifier: &'a QualifiedContinuousModifier| {
                let RecipientBinding::Battlefield { predicate } = &modifier.base.recipients else {
                    return;
                };
                if modifier.condition.is_some()
                    || modifier.quantity.is_some()
                    || modifier.recipient_quantity.is_some()
                    || modifier.form_changes.is_empty()
                    || !modifier.form_changes.iter().all(is_global_form_change)
                {
                    return;
                }
                edits.push((
                    timestamp,
                    FormEdit::GlobalForm {
                        controller,
                        source: source_ref,
                        predicate,
                        changes: &modifier.form_changes,
                    },
                ));
            };
            for ability in &owner.abilities {
                if !super::modifiers::leveler_ability_active(source, owner, &ability.id)
                    || !super::modifiers::station_ability_active(source, owner, &ability.id)
                    || !super::modifiers::class_level_ability_active(source, owner, &ability.id)
                {
                    continue;
                }
                match &ability.kind {
                    AbilityKind::QualifiedContinuous { modifier } => {
                        push_global(&mut edits, modifier);
                    }
                    AbilityKind::QualifiedContinuousGroup { modifiers } => {
                        for modifier in modifiers {
                            push_global(&mut edits, modifier);
                        }
                    }
                    _ => {}
                }
            }
        }
    }
    edits.sort_by_key(|(timestamp, _)| *timestamp);
    // Apply Layer 4 -> Layer 5 -> Layer 6 -> Layer 7b in timestamp order within each layer,
    // persisting matches across layers per CR 613.6 when an earlier layer modifies the object.
    let mut global_matched = vec![false; edits.len()];
    for layer in [4u8, 5u8, 6u8, 7u8] {
        for (idx, &(timestamp, edit)) in edits.iter().enumerate() {
            match edit {
                FormEdit::Attached(change) => {
                    if form_change_applies_in_layer(change, layer) {
                        apply_attached_form_change_in_layer(&mut facts, timestamp, change, layer)?;
                    }
                }
                FormEdit::GlobalForm {
                    controller,
                    source,
                    predicate,
                    changes,
                } => {
                    if !changes
                        .iter()
                        .any(|change| form_change_applies_in_layer(change, layer))
                    {
                        continue;
                    }
                    let matches = global_matched[idx]
                        || PredicateFacts::before_modifiers(card, &facts).matches(
                            predicate,
                            MatchContext {
                                controller,
                                source: Some(source),
                            },
                        );
                    if matches {
                        global_matched[idx] = true;
                        for change in changes {
                            if form_change_applies_in_layer(change, layer) {
                                apply_attached_form_change_in_layer(
                                    &mut facts, timestamp, change, layer,
                                )?;
                            }
                        }
                    }
                }
                FormEdit::RemoveCreature => {
                    if layer == 4 && facts.types.contains(&CardType::Creature) {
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
    }
    // CR 722.1: A Spacecraft/permanent with an active Station symbol carrying base P/T
    // becomes a creature in Layer 4 while its charge counter threshold is met.
    if !card.face_down
        && !card.phased_out
        && !facts.types.contains(&CardType::Creature)
        && let Some(printed) = facts.printed
    {
        let charge_count = card
            .counters
            .get(CounterKind::Charge.name())
            .copied()
            .unwrap_or(0);
        let station_animates = printed.abilities.iter().any(|ability| {
            let check = |modifier: &QualifiedContinuousModifier| -> bool {
                modifier
                    .station_symbols
                    .as_ref()
                    .is_some_and(|symbols| symbols.eval_stats(charge_count).is_some())
            };
            match &ability.kind {
                AbilityKind::QualifiedContinuous { modifier } => check(modifier),
                AbilityKind::QualifiedContinuousGroup { modifiers } => {
                    modifiers.iter().any(check)
                }
                _ => false,
            }
        });
        if station_animates
            && !facts
                .ability_loss_at
                .is_some_and(|loss| card.timestamp < loss)
        {
            apply_type_add(facts.types.to_mut(), &[CardType::Creature]);
        }
    }
    for effect in &state.continuous_effects {
        if effect.target == reference && !effect.added_card_types.is_empty() {
            if effect.retain_types {
                apply_type_add(facts.types.to_mut(), &effect.added_card_types);
            } else {
                let types = facts.types.to_mut();
                types.clear();
                apply_type_add(types, &effect.added_card_types);
                if !effect.retain_creature_subtypes {
                    facts.subtypes.to_mut().clear();
                    facts.all_creature_types = false;
                }
            }
        }
        if effect.target == reference
            && !effect.added_subtypes.is_empty()
            && !effect.added_card_types.is_empty()
            && !effect.retain_creature_subtypes
            && effect.retain_types
            && facts.types.contains(&CardType::Creature)
        {
            facts
                .subtypes
                .to_mut()
                .retain(|subtype| is_non_creature_subtype(subtype));
            facts.all_creature_types = false;
        }
        if effect.target == reference && !effect.added_subtypes.is_empty() {
            apply_subtype_add(facts.subtypes.to_mut(), &effect.added_subtypes);
        }
        if effect.target == reference
            && let Some(replacement) = effect.replaced_creature_type.as_ref()
            && (facts.types.contains(&CardType::Creature)
                || facts.types.contains(&CardType::Kindred))
        {
            let subtypes = facts.subtypes.to_mut();
            subtypes.retain(|subtype| is_non_creature_subtype(subtype));
            facts.all_creature_types = false;
            apply_subtype_add(subtypes, std::slice::from_ref(replacement));
        }
        if effect.target == reference
            && let Some(basic_type) = effect.replaced_basic_land_type
            && facts.types.contains(&CardType::Land)
        {
            // CR 305.7: replacing a land's subtype with a basic land type removes
            // its prior land subtypes while keeping non-land subtypes (e.g., Dryad).
            let subtypes = facts.subtypes.to_mut();
            subtypes.retain(|subtype| !is_land_subtype(subtype));
            let replacement = basic_type.as_str().to_string();
            apply_subtype_add(subtypes, std::slice::from_ref(&replacement));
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

/// Snapshots Layer 1a copiable values of a live battlefield or graveyard object (CR 707.2).
/// Returns `Ok(None)` if `model_ref` is missing, stale, phased out, or outside battlefield/graveyard.
pub fn copy_values_from_object(
    state: &State,
    catalog: &Catalog,
    model_ref: ObjectRef,
) -> Result<Option<CopyValues>, Error> {
    let Ok(card) = state.object(model_ref) else {
        return Ok(None);
    };
    if !matches!(card.zone, Zone::Battlefield | Zone::Graveyard) || card.phased_out {
        return Ok(None);
    }
    let facts = copiable_facts(state, catalog, card)?;
    let name = facts.name().to_owned();
    let mana_value = i64::from(facts.mana_value());
    let supertypes = facts.supertypes();
    let (power, toughness) = match facts.base_override {
        Some((p, t)) => (Some(p), Some(t)),
        None => (
            facts.printed.and_then(|p| p.power),
            facts.printed.and_then(|p| p.toughness),
        ),
    };
    let keywords = copiable_keywords(state, catalog, &facts, card);
    Ok(Some(CopyValues {
        name: Some(name),
        mana_value: Some(mana_value),
        card_types: Some(facts.types.into_owned()),
        subtypes: Some(facts.subtypes.into_owned()),
        supertypes: Some(supertypes),
        colors: Some(facts.colors.into_owned()),
        power: Some(power),
        toughness: Some(toughness),
        text: None,
        executable_text: None,
        abilities: None,
        keywords: Some(keywords),
    }))
}

impl CopyValues {
    /// Captures Layer 1a copiable values from a `TextBoxSnapshot` (CR 707.2).
    pub fn from_snapshot(snapshot: &TextBoxSnapshot) -> Self {
        Self {
            name: Some(snapshot.name.clone()),
            mana_value: snapshot.mana_value,
            card_types: Some(snapshot.card_types.clone()),
            subtypes: Some(snapshot.subtypes.clone()),
            supertypes: Some(snapshot.supertypes.clone()),
            colors: Some(snapshot.colors.clone()),
            power: Some(snapshot.power),
            toughness: Some(snapshot.toughness),
            text: Some(snapshot.text.clone()),
            executable_text: Some(snapshot.executable_text.clone()),
            abilities: Some(snapshot.abilities.clone()),
            keywords: None,
        }
    }

    /// Applies CR 707.9a/b/d `TokenCopyException` overrides onto this `CopyValues` patch.
    pub fn apply_token_copy_exception(
        &mut self,
        exception: &TokenCopyException,
    ) -> Result<(), Error> {
        exception.validate()?;
        if let Some(name) = &exception.name {
            self.name = Some(name.clone());
        }
        if !exception.add_card_types.is_empty() {
            apply_type_add(
                self.card_types.get_or_insert_with(Vec::new),
                &exception.add_card_types,
            );
        }
        if let Some(creature_subtypes) = &exception.set_creature_subtypes {
            let subtypes = self.subtypes.get_or_insert_with(Vec::new);
            subtypes.retain(|subtype| is_non_creature_subtype(subtype));
            apply_subtype_add(subtypes, creature_subtypes);
        }
        if !exception.add_subtypes.is_empty() {
            apply_subtype_add(
                self.subtypes.get_or_insert_with(Vec::new),
                &exception.add_subtypes,
            );
        }
        if !exception.add_keywords.is_empty() {
            let keywords = self.keywords.get_or_insert_with(Vec::new);
            for &keyword in &exception.add_keywords {
                if !keywords.contains(&keyword) {
                    keywords.push(keyword);
                }
            }
        }
        if let Some(colors) = &exception.set_colors {
            self.colors = Some(colors.clone());
        }
        if !exception.add_colors.is_empty() {
            let colors = self.colors.get_or_insert_with(Vec::new);
            for &color in &exception.add_colors {
                if !colors.contains(&color) {
                    colors.push(color);
                }
            }
        }
        if let Some(power) = exception.power {
            self.power = Some(Some(power));
        }
        if let Some(toughness) = exception.toughness {
            self.toughness = Some(Some(toughness));
        }
        if exception.remove_legendary {
            self.apply_nonlegendary();
        }
        if exception.remove_mana_cost {
            self.mana_value = Some(0);
        }
        Ok(())
    }

    /// Strips `"Legendary"` (case-insensitively) from `self.supertypes` for `*Nonlegendary` scopes (CR 707.9d).
    pub fn apply_nonlegendary(&mut self) {
        if let Some(supertypes) = &mut self.supertypes {
            supertypes.retain(|supertype| !supertype.eq_ignore_ascii_case("legendary"));
        }
    }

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

    fn copy_test_def(
        id: &str,
        name: &str,
        card_types: Vec<CardType>,
        legendary: bool,
        subtypes: Vec<&str>,
        colors: Vec<ManaColor>,
        power: Option<i32>,
        toughness: Option<i32>,
    ) -> CardDefinition {
        use crate::game::artifacts::{AbilityDefinition, CardProvenance, ManaCost};
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types,
            world: false,
            legendary,
            snow: false,
            basic: false,
            token: false,
            subtypes: subtypes.into_iter().map(str::to_owned).collect(),
            power,
            toughness,
            keywords: Vec::new(),
            color_identity: colors.clone(),
            colors,
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:fixture:spell"),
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
            }],
            source: CardProvenance {
                oracle_source_hash: "a".repeat(64),
                rulings_source_hash: "b".repeat(64),
                card_program_fingerprint: "c".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn copy_test_state_and_catalog() -> (State, Catalog) {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::state::{GameConfig, SeatId};

        let legend = copy_test_def(
            "92000000-0000-0000-0000-000000000001",
            "Original Legend",
            vec![CardType::Creature],
            true,
            vec!["Equipment", "Human", "Wizard"],
            vec![ManaColor::Blue],
            Some(2),
            Some(3),
        );
        let relic = copy_test_def(
            "92000000-0000-0000-0000-000000000002",
            "Test Relic",
            vec![CardType::Artifact],
            true,
            vec!["Vehicle"],
            Vec::new(),
            None,
            None,
        );
        let catalog = fixture_catalog_v6(vec![legend, relic]).unwrap();
        let state = State::empty(
            "forms-copy-exception-test".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();
        (state, catalog)
    }

    fn insert_bf_card(
        state: &mut State,
        def_id: &str,
        seat: crate::game::state::SeatId,
    ) -> crate::game::state::ObjectRef {
        use crate::game::state::{FixtureCard, ObjectKind};
        state
            .insert_card(
                FixtureCard {
                    definition: def_id.into(),
                    owner: seat,
                    controller: seat,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap()
    }

    #[test]
    fn copied_token_exception_name_and_copyable_values_override_early_facts_and_characteristics() {
        use crate::game::artifacts::instruction::TokenCopyException;
        use crate::game::layers::current_characteristics;
        use crate::game::state::SeatId;

        let (mut state, catalog) = copy_test_state_and_catalog();
        let seat = SeatId(0);
        let legend = insert_bf_card(&mut state, "92000000-0000-0000-0000-000000000001", seat);
        let relic = insert_bf_card(&mut state, "92000000-0000-0000-0000-000000000002", seat);

        // Case A: full named copy exception (Mishra's Warform style) across Layer 1 fields.
        let warform_exc = TokenCopyException {
            name: Some("Mishra's Warform".into()),
            add_card_types: vec![CardType::Creature],
            add_subtypes: vec!["Warform".into()],
            add_keywords: vec![Keyword::Flying],
            set_colors: Some(vec![ManaColor::Red]),
            add_colors: vec![ManaColor::Black],
            power: Some(4),
            toughness: Some(4),
            remove_legendary: true,
            ..TokenCopyException::default()
        };
        let warform = state
            .create_token_copy_of_permanent_with_exception(
                &catalog,
                seat,
                seat,
                relic,
                false,
                None,
                Some(warform_exc),
            )
            .unwrap();
        let early = early_facts(&state, &catalog, state.object(warform).unwrap()).unwrap();
        assert_eq!(early.name(), "Mishra's Warform");
        assert!(!early.legendary);
        assert!(!early.has_supertype("legendary"));
        assert!(early.has_type(CardType::Artifact));
        assert!(early.has_type(CardType::Creature));
        assert!(early.has_subtype("Vehicle"));
        assert!(early.has_subtype("Warform"));
        assert_eq!(
            early.colors.as_ref(),
            &[ManaColor::Red, ManaColor::Black][..]
        );
        assert_eq!(early.base_override, Some((4, 4)));

        let facts = current_characteristics(&state, &catalog, warform)
            .unwrap()
            .unwrap();
        assert_eq!(facts.name, "Mishra's Warform");
        assert!(!facts.legendary);
        assert_eq!(facts.power, Some(4));
        assert_eq!(facts.toughness, Some(4));
        assert!(facts.keywords.contains(&Keyword::Flying));
        assert_eq!(facts.colors, vec![ManaColor::Red, ManaColor::Black]);
        assert!(facts.types.contains(&CardType::Artifact));
        assert!(facts.types.contains(&CardType::Creature));
        assert!(facts.subtypes.iter().any(|s| s == "Vehicle"));
        assert!(facts.subtypes.iter().any(|s| s == "Warform"));

        // Case B: renamed legendary copy with set_creature_subtypes and partial P/T override.
        let renamed_exc = TokenCopyException {
            name: Some("Renamed Legend".into()),
            set_creature_subtypes: Some(vec!["Balloon".into()]),
            power: Some(1),
            ..TokenCopyException::default()
        };
        let renamed = state
            .create_token_copy_of_permanent_with_exception(
                &catalog,
                seat,
                seat,
                legend,
                false,
                None,
                Some(renamed_exc),
            )
            .unwrap();
        let renamed_early =
            early_facts(&state, &catalog, state.object(renamed).unwrap()).unwrap();
        assert_eq!(renamed_early.name(), "Renamed Legend");
        assert!(renamed_early.legendary);
        assert!(renamed_early.has_supertype("legendary"));
        assert!(renamed_early.has_subtype("Equipment"));
        assert!(!renamed_early.has_subtype("Human"));
        assert!(!renamed_early.has_subtype("Wizard"));
        assert!(renamed_early.has_subtype("Balloon"));
        assert_eq!(renamed_early.base_override, Some((1, 3)));

        let original_facts = current_characteristics(&state, &catalog, legend)
            .unwrap()
            .unwrap();
        let renamed_facts = current_characteristics(&state, &catalog, renamed)
            .unwrap()
            .unwrap();
        assert_eq!(original_facts.name, "Original Legend");
        assert_eq!(renamed_facts.name, "Renamed Legend");
        assert!(original_facts.legendary && renamed_facts.legendary);
        assert_ne!(original_facts.name, renamed_facts.name);
        assert_eq!((renamed_facts.power, renamed_facts.toughness), (Some(1), Some(3)));
    }

    #[test]
    fn copied_token_without_name_exception_preserves_original_name_and_legendary() {
        use crate::game::artifacts::instruction::TokenCopyException;
        use crate::game::layers::current_characteristics;
        use crate::game::state::SeatId;

        let (mut state, catalog) = copy_test_state_and_catalog();
        let seat = SeatId(0);
        let legend = insert_bf_card(&mut state, "92000000-0000-0000-0000-000000000001", seat);

        // Plain copy with no exception preserves name and legendary status (legend rule matches).
        let plain_copy = state
            .create_token_copy_of_permanent_with_exception(
                &catalog, seat, seat, legend, false, None, None,
            )
            .unwrap();
        let plain_early =
            early_facts(&state, &catalog, state.object(plain_copy).unwrap()).unwrap();
        assert_eq!(plain_early.name(), "Original Legend");
        assert!(plain_early.legendary);
        let plain_facts = current_characteristics(&state, &catalog, plain_copy)
            .unwrap()
            .unwrap();
        assert_eq!(plain_facts.name, "Original Legend");
        assert!(plain_facts.legendary);

        // Copy with additional_type and non-name exception still preserves original name and legendary.
        let subtype_only_exc = TokenCopyException {
            add_subtypes: vec!["Construct".into()],
            ..TokenCopyException::default()
        };
        let typed_copy = state
            .create_token_copy_of_permanent_with_exception(
                &catalog,
                seat,
                seat,
                legend,
                false,
                Some(CardType::Artifact),
                Some(subtype_only_exc),
            )
            .unwrap();
        let typed_early =
            early_facts(&state, &catalog, state.object(typed_copy).unwrap()).unwrap();
        assert_eq!(typed_early.name(), "Original Legend");
        assert!(typed_early.legendary);
        assert!(typed_early.has_type(CardType::Artifact));
        assert!(typed_early.has_subtype("Construct"));
    }

    #[test]
    fn add_basic_land_types_applies_globally_attached_and_with_ashaya() {
        use crate::game::artifacts::entry::BasicLandType;
        use crate::game::artifacts::object_predicate::ControllerRelation;
        use crate::game::artifacts::{
            AbilityDefinition, CardProvenance, ContinuousModifier, fixture_catalog_v6,
        };
        use crate::game::layers::{CharacteristicFacts, Modifier, current_characteristics};
        use crate::game::state::{FixtureCard, GameConfig, ObjectKind, SeatId};

        let has_subtype = |facts: &CharacteristicFacts, subtype: &str| {
            facts
                .subtypes
                .iter()
                .any(|actual| actual.eq_ignore_ascii_case(subtype))
        };

        let make_land_type_ability =
            |id: &str, recipients: RecipientBinding, form_changes: Vec<AttachedFormChange>| {
                AbilityDefinition {
                    id: id.into(),
                    kind: AbilityKind::QualifiedContinuous {
                        modifier: QualifiedContinuousModifier {
                            base: ContinuousModifier {
                                recipients,
                                modifier: Modifier {
                                    granted_abilities: Vec::new(),
                                    power: 0,
                                    toughness: 0,
                                    keywords: Vec::new(),
                                    remove_keywords: Vec::new(),
                                    protection: Vec::new(),
                                },
                            },
                            condition: None,
                            quantity: None,
                            exclude_recipient_from_quantity: false,
                            recipient_quantity: None,
                            protection: Vec::new(),
                            declaration_rules: Vec::new(),
                            form: None,
                            form_changes,
                            hexproof_from: Vec::new(),
                            hexproof_from_qualities: Vec::new(),
                            granted_abilities: Vec::new(),
                            all_creature_types: false,
                            leveler_bands: None,
                            control_change: None,
                            station_symbols: None,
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
                }
            };
        let prov = || CardProvenance {
            oracle_source_hash: "a".repeat(64),
            rulings_source_hash: "b".repeat(64),
            card_program_fingerprint: "c".repeat(64),
            commander_legal: true,
        };
        let spell_ab = |id: &str, targets: Vec<crate::game::artifacts::TargetRequirement>| {
            AbilityDefinition {
                id: format!("{id}:fixture:spell"),
                kind: AbilityKind::Spell,
                targets,
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }
        };
        let cost_2 = || {
            Some(crate::game::artifacts::ManaCost {
                generic: 2,
                colored: [0, 0, 0, 0, 0, 0],
            })
        };

        let ashaya = CardDefinition {
            id: "93000000-0000-0000-0000-000000000001".into(),
            name: "Ashaya".into(),
            card_types: vec![CardType::Creature],
            world: false,
            legendary: true,
            snow: false,
            basic: false,
            token: false,
            subtypes: vec!["Elemental".into()],
            power: Some(1),
            toughness: Some(1),
            keywords: Vec::new(),
            color_identity: vec![ManaColor::Green],
            colors: vec![ManaColor::Green],
            mana_cost: cost_2(),
            aura_enchant: None,
            abilities: vec![
                spell_ab("93000000-0000-0000-0000-000000000001", Vec::new()),
                make_land_type_ability(
                    "93000000-0000-0000-0000-000000000001:static:front:n1",
                    RecipientBinding::Battlefield {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Creature],
                            token: Some(false),
                            ..ObjectPredicate::default()
                        },
                    },
                    vec![
                        AttachedFormChange::AddCardType {
                            card_type: CardType::Land,
                        },
                        AttachedFormChange::AddBasicLandTypes {
                            basic_types: vec![BasicLandType::Forest],
                        },
                    ],
                ),
            ],
            source: prov(),
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };
        let stormtide = CardDefinition {
            id: "93000000-0000-0000-0000-000000000002".into(),
            name: "Stormtide".into(),
            card_types: vec![CardType::Creature],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: vec!["Leviathan".into()],
            power: Some(8),
            toughness: Some(8),
            keywords: Vec::new(),
            color_identity: vec![ManaColor::Blue],
            colors: vec![ManaColor::Blue],
            mana_cost: cost_2(),
            aura_enchant: None,
            abilities: vec![
                spell_ab("93000000-0000-0000-0000-000000000002", Vec::new()),
                make_land_type_ability(
                    "93000000-0000-0000-0000-000000000002:static:front:n1",
                    RecipientBinding::Battlefield {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                    },
                    vec![AttachedFormChange::AddBasicLandTypes {
                        basic_types: vec![BasicLandType::Island],
                    }],
                ),
            ],
            source: prov(),
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };
        let omen = CardDefinition {
            id: "93000000-0000-0000-0000-000000000003".into(),
            name: "Omen".into(),
            card_types: vec![CardType::Enchantment],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            color_identity: vec![ManaColor::Green],
            colors: vec![ManaColor::Green],
            mana_cost: cost_2(),
            aura_enchant: None,
            abilities: vec![
                spell_ab("93000000-0000-0000-0000-000000000003", Vec::new()),
                make_land_type_ability(
                    "93000000-0000-0000-0000-000000000003:static:front:n1",
                    RecipientBinding::Battlefield {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                    },
                    vec![AttachedFormChange::AddBasicLandTypes {
                        basic_types: vec![
                            BasicLandType::Forest,
                            BasicLandType::Island,
                            BasicLandType::Mountain,
                            BasicLandType::Plains,
                            BasicLandType::Swamp,
                        ],
                    }],
                ),
            ],
            source: prov(),
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };
        let mut plain_land = copy_test_def(
            "93000000-0000-0000-0000-000000000004",
            "Wastes",
            vec![CardType::Land],
            false,
            vec!["Desert"],
            Vec::new(),
            None,
            None,
        );
        plain_land.mana_cost = None;
        plain_land.abilities = vec![crate::game::artifacts::fixture_ability(
            "93000000-0000-0000-0000-000000000004:mana",
            AbilityKind::Activated {
                activation: crate::game::artifacts::ActivationSpec {
                    access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                    timing: crate::game::artifacts::ActivationTiming::Priority,
                    cost: crate::game::artifacts::ActivationCost {
                        mana: crate::game::artifacts::ManaCost {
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
                    result: crate::game::artifacts::ActivationResult::Mana(
                        crate::game::artifacts::ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]),
                    ),
                    spend_restriction: None,
                    requirements: crate::game::artifacts::ActivationRequirements::default(),
                },
            },
            Vec::new(),
            Vec::new(),
        )];
        let bear = copy_test_def(
            "93000000-0000-0000-0000-000000000005",
            "Grizzly",
            vec![CardType::Creature],
            false,
            vec!["Bear"],
            vec![ManaColor::Green],
            Some(2),
            Some(2),
        );
        let enchant_land = crate::game::artifacts::AuraEnchant {
            ability: "93000000-0000-0000-0000-000000000006:static:front:n1".into(),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            player: None,
        };
        let enchant_target = enchant_land.target_requirement();
        let presence = CardDefinition {
            id: "93000000-0000-0000-0000-000000000006".into(),
            name: "Presence".into(),
            card_types: vec![CardType::Enchantment],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: vec!["aura".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            color_identity: vec![ManaColor::Green],
            colors: vec![ManaColor::Green],
            mana_cost: cost_2(),
            aura_enchant: Some(enchant_land),
            abilities: vec![
                spell_ab("93000000-0000-0000-0000-000000000006", vec![enchant_target]),
                make_land_type_ability(
                    "93000000-0000-0000-0000-000000000006:static:front:n2",
                    RecipientBinding::AttachedObject {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                    },
                    vec![AttachedFormChange::AddBasicLandTypes {
                        basic_types: vec![BasicLandType::Swamp, BasicLandType::Mountain],
                    }],
                ),
            ],
            source: prov(),
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };

        let catalog =
            fixture_catalog_v6(vec![ashaya, stormtide, omen, plain_land, bear, presence]).unwrap();
        let mut state = State::empty(
            "forms-basic-land-types".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();

        let a_ashaya = insert_bf_card(&mut state, "93000000-0000-0000-0000-000000000001", SeatId(0));
        let a_stormtide =
            insert_bf_card(&mut state, "93000000-0000-0000-0000-000000000002", SeatId(0));
        let a_land = insert_bf_card(&mut state, "93000000-0000-0000-0000-000000000004", SeatId(0));
        let b_land = insert_bf_card(&mut state, "93000000-0000-0000-0000-000000000004", SeatId(1));
        let a_bear = insert_bf_card(&mut state, "93000000-0000-0000-0000-000000000005", SeatId(0));
        let a_token = state
            .insert_card(
                FixtureCard {
                    definition: "93000000-0000-0000-0000-000000000005".into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Token,
            )
            .unwrap();
        let _a_omen = insert_bf_card(&mut state, "93000000-0000-0000-0000-000000000003", SeatId(0));
        let b_presence =
            insert_bf_card(&mut state, "93000000-0000-0000-0000-000000000006", SeatId(1));
        state
            .attach_to_object(b_presence, b_land)
            .unwrap();

        // Nontoken bear gets Land + Forest (Ashaya), Island (Stormtide), and all 5 basics (Omen).
        let bear_facts = current_characteristics(&state, &catalog, a_bear)
            .unwrap()
            .unwrap();
        assert!(bear_facts.has_type(CardType::Creature));
        assert!(bear_facts.has_type(CardType::Land));
        assert!(has_subtype(&bear_facts, "Bear"));
        assert!(has_subtype(&bear_facts, "forest"));
        assert!(has_subtype(&bear_facts, "island"));
        assert!(has_subtype(&bear_facts, "plains"));

        // Ashaya itself is a nontoken creature so it also becomes a Land.
        let ashaya_facts = current_characteristics(&state, &catalog, a_ashaya)
            .unwrap()
            .unwrap();
        assert!(ashaya_facts.has_type(CardType::Land));
        assert!(has_subtype(&ashaya_facts, "forest"));

        // Stormtide has later timestamp than Ashaya, so Ashaya turns Stormtide into a Land too.
        let st_facts = current_characteristics(&state, &catalog, a_stormtide)
            .unwrap()
            .unwrap();
        assert!(st_facts.has_type(CardType::Land));
        assert!(has_subtype(&st_facts, "island"));

        // Token creature is NOT affected by Ashaya or Omen or Stormtide.
        let token_facts = current_characteristics(&state, &catalog, a_token)
            .unwrap()
            .unwrap();
        assert!(!token_facts.has_type(CardType::Land));
        assert!(!has_subtype(&token_facts, "forest"));

        // Controller land keeps Desert and gains all 5 basic land types from Omen.
        let a_land_facts = current_characteristics(&state, &catalog, a_land)
            .unwrap()
            .unwrap();
        assert!(has_subtype(&a_land_facts, "Desert"));
        for basic in ["plains", "island", "swamp", "mountain", "forest"] {
            assert!(has_subtype(&a_land_facts, basic));
        }

        // Opponent land gets Island (Stormtide all_lands) + Swamp/Mountain (attached Presence), NOT Forest/Plains (A's Omen).
        let b_land_facts = current_characteristics(&state, &catalog, b_land)
            .unwrap()
            .unwrap();
        assert!(has_subtype(&b_land_facts, "Desert"));
        assert!(has_subtype(&b_land_facts, "island"));
        assert!(has_subtype(&b_land_facts, "swamp"));
        assert!(has_subtype(&b_land_facts, "mountain"));
        assert!(!has_subtype(&b_land_facts, "forest"));
        assert!(!has_subtype(&b_land_facts, "plains"));
    }

    fn test_global_form_ability(
        id: &str,
        predicate: ObjectPredicate,
        form_changes: Vec<AttachedFormChange>,
        condition: Option<crate::game::artifacts::quantity::PublicCondition>,
    ) -> crate::game::artifacts::AbilityDefinition {
        use crate::game::artifacts::{AbilityDefinition, ContinuousModifier};
        use crate::game::layers::Modifier;
        AbilityDefinition {
            id: id.into(),
            kind: AbilityKind::QualifiedContinuous {
                modifier: QualifiedContinuousModifier {
                    base: ContinuousModifier {
                        recipients: RecipientBinding::Battlefield { predicate },
                        modifier: Modifier {
                            granted_abilities: Vec::new(),
                            power: 0,
                            toughness: 0,
                            keywords: Vec::new(),
                            remove_keywords: Vec::new(),
                            protection: Vec::new(),
                        },
                    },
                    condition,
                    quantity: None,
                    exclude_recipient_from_quantity: false,
                    recipient_quantity: None,
                    protection: Vec::new(),
                    declaration_rules: Vec::new(),
                    form: None,
                    form_changes,
                    hexproof_from: Vec::new(),
                    hexproof_from_qualities: Vec::new(),
                    granted_abilities: Vec::new(),
                    all_creature_types: false,
                    leveler_bands: None,
                    control_change: None,
                    station_symbols: None,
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
        }
    }

    fn test_creature_predicate() -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }
    }

    #[test]
    fn global_form_changes_apply_layer_4_5_6_and_cr_613_6() {
        use crate::game::artifacts::object_predicate::ControllerRelation;
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::layers::current_characteristics;
        use crate::game::state::{GameConfig, SeatId};

        let mut zombie_silencer = copy_test_def(
            "94000000-0000-0000-0000-000000000001",
            "Zombie Silencer",
            vec![CardType::Enchantment],
            false,
            Vec::new(),
            Vec::new(),
            None,
            None,
        );
        zombie_silencer.abilities.push(test_global_form_ability(
            "94000000-0000-0000-0000-000000000001:static:front:n1",
            ObjectPredicate {
                subtypes_any: vec!["zombie".into()],
                ..test_creature_predicate()
            },
            vec![AttachedFormChange::RemoveAllAbilities],
            None,
        ));

        let mut dralnu_crusade = copy_test_def(
            "94000000-0000-0000-0000-000000000002",
            "Dralnu's Crusade",
            vec![CardType::Enchantment],
            false,
            Vec::new(),
            vec![ManaColor::Black, ManaColor::Red],
            None,
            None,
        );
        dralnu_crusade.abilities.push(test_global_form_ability(
            "94000000-0000-0000-0000-000000000002:static:front:n1",
            ObjectPredicate {
                subtypes_any: vec!["goblin".into()],
                ..test_creature_predicate()
            },
            vec![
                AttachedFormChange::AddCreatureSubtype {
                    subtype: "zombie".into(),
                },
                AttachedFormChange::AddColor {
                    color: ManaColor::Black,
                },
            ],
            None,
        ));

        let mut maskwood = copy_test_def(
            "94000000-0000-0000-0000-000000000003",
            "Maskwood Nexus",
            vec![CardType::Artifact],
            false,
            Vec::new(),
            Vec::new(),
            None,
            None,
        );
        maskwood.abilities.push(test_global_form_ability(
            "94000000-0000-0000-0000-000000000003:static:front:n1",
            ObjectPredicate {
                controller: ControllerRelation::ContextController,
                ..test_creature_predicate()
            },
            vec![AttachedFormChange::AllCreatureTypes],
            None,
        ));

        let mut keyword_stripper = copy_test_def(
            "94000000-0000-0000-0000-000000000004",
            "Grounded Aura",
            vec![CardType::Enchantment],
            false,
            Vec::new(),
            Vec::new(),
            None,
            None,
        );
        keyword_stripper.abilities.push(test_global_form_ability(
            "94000000-0000-0000-0000-000000000004:static:front:n1",
            test_creature_predicate(),
            vec![AttachedFormChange::RemoveKeywords {
                keywords: vec![Keyword::Flying],
            }],
            None,
        ));

        let mut goblin = copy_test_def(
            "94000000-0000-0000-0000-000000000005",
            "Sky Goblin",
            vec![CardType::Creature],
            false,
            vec!["Goblin"],
            vec![ManaColor::Red],
            Some(1),
            Some(1),
        );
        goblin.keywords = vec![Keyword::Flying, Keyword::Trample];

        let mut elf = copy_test_def(
            "94000000-0000-0000-0000-000000000006",
            "Sky Elf",
            vec![CardType::Creature],
            false,
            vec!["Elf"],
            vec![ManaColor::Green],
            Some(2),
            Some(2),
        );
        elf.keywords = vec![Keyword::Flying, Keyword::Trample];

        let mut lattice_set = copy_test_def(
            "94000000-0000-0000-0000-000000000007",
            "Artifact Shift",
            vec![CardType::Artifact],
            false,
            Vec::new(),
            Vec::new(),
            None,
            None,
        );
        lattice_set.abilities.push(test_global_form_ability(
            "94000000-0000-0000-0000-000000000007:static:front:n1",
            test_creature_predicate(),
            vec![
                AttachedFormChange::SetCardTypes {
                    card_types: vec![CardType::Artifact],
                },
                AttachedFormChange::SetColors { colors: Vec::new() },
            ],
            None,
        ));

        let mut changeling = copy_test_def(
            "94000000-0000-0000-0000-000000000008",
            "Shapeshifter",
            vec![CardType::Creature],
            false,
            Vec::new(),
            vec![ManaColor::Blue],
            Some(2),
            Some(2),
        );
        changeling.keywords = vec![Keyword::Changeling];

        let mut thran_lens = copy_test_def(
            "94000000-0000-0000-0000-000000000009",
            "Thran Lens",
            vec![CardType::Artifact],
            false,
            Vec::new(),
            Vec::new(),
            None,
            None,
        );
        thran_lens.abilities.push(test_global_form_ability(
            "94000000-0000-0000-0000-000000000009:static:front:n1",
            test_creature_predicate(),
            vec![AttachedFormChange::SetColors { colors: Vec::new() }],
            None,
        ));

        let mut blue_grant = copy_test_def(
            "94000000-0000-0000-0000-000000000010",
            "Blue Wash",
            vec![CardType::Enchantment],
            false,
            Vec::new(),
            vec![ManaColor::Blue],
            None,
            None,
        );
        blue_grant.abilities.push(test_global_form_ability(
            "94000000-0000-0000-0000-000000000010:static:front:n1",
            test_creature_predicate(),
            vec![AttachedFormChange::AddColor {
                color: ManaColor::Blue,
            }],
            None,
        ));

        let catalog = fixture_catalog_v6(vec![
            zombie_silencer,
            dralnu_crusade,
            maskwood,
            keyword_stripper,
            goblin,
            elf,
            lattice_set,
            changeling,
            thran_lens,
            blue_grant,
        ])
        .unwrap();

        // Scenario 1: Layer 4 -> Layer 5 -> Layer 6 ordering with earlier Zombie Silencer.
        let mut state = State::empty(
            "forms-global-layers".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();
        let silencer = insert_bf_card(&mut state, "94000000-0000-0000-0000-000000000001", SeatId(0));
        let _crusade = insert_bf_card(&mut state, "94000000-0000-0000-0000-000000000002", SeatId(0));
        let _maskwood = insert_bf_card(&mut state, "94000000-0000-0000-0000-000000000003", SeatId(0));
        let a_goblin = insert_bf_card(&mut state, "94000000-0000-0000-0000-000000000005", SeatId(0));
        let a_elf = insert_bf_card(&mut state, "94000000-0000-0000-0000-000000000006", SeatId(0));
        let b_elf = insert_bf_card(&mut state, "94000000-0000-0000-0000-000000000006", SeatId(1));

        let silencer_ts = state.object(silencer).unwrap().timestamp;
        let goblin_early = early_facts(&state, &catalog, state.object(a_goblin).unwrap()).unwrap();
        assert!(goblin_early.has_subtype("Goblin"));
        assert!(goblin_early.has_subtype("zombie"));
        assert!(goblin_early.colors.contains(&ManaColor::Red));
        assert!(goblin_early.colors.contains(&ManaColor::Black));
        assert_eq!(goblin_early.ability_loss_at, Some(silencer_ts));

        let goblin_facts = current_characteristics(&state, &catalog, a_goblin)
            .unwrap()
            .unwrap();
        assert!(!goblin_facts.keywords.contains(&Keyword::Flying));
        assert!(!goblin_facts.keywords.contains(&Keyword::Trample));

        // Controlled Elf gains all_creature_types in Layer 4, then matches Crusade (L5) and Silencer (L6).
        let a_elf_early = early_facts(&state, &catalog, state.object(a_elf).unwrap()).unwrap();
        assert!(a_elf_early.all_creature_types);
        assert!(a_elf_early.colors.contains(&ManaColor::Green));
        assert!(a_elf_early.colors.contains(&ManaColor::Black));
        assert_eq!(a_elf_early.ability_loss_at, Some(silencer_ts));

        // Opponent Elf is unaffected by A's Maskwood, Crusade, or Zombie Silencer.
        let b_elf_facts = current_characteristics(&state, &catalog, b_elf)
            .unwrap()
            .unwrap();
        assert!(!b_elf_facts.all_creature_types);
        assert_eq!(b_elf_facts.colors, vec![ManaColor::Green]);
        assert!(b_elf_facts.keywords.contains(&Keyword::Flying));
        assert!(b_elf_facts.keywords.contains(&Keyword::Trample));

        // Scenario 2: RemoveKeywords removes only targeted keyword.
        let mut kw_state = State::empty(
            "forms-global-remove-kw".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();
        let _stripper = insert_bf_card(&mut kw_state, "94000000-0000-0000-0000-000000000004", SeatId(0));
        let kw_elf = insert_bf_card(&mut kw_state, "94000000-0000-0000-0000-000000000006", SeatId(0));
        let kw_facts = current_characteristics(&kw_state, &catalog, kw_elf)
            .unwrap()
            .unwrap();
        assert!(!kw_facts.keywords.contains(&Keyword::Flying));
        assert!(kw_facts.keywords.contains(&Keyword::Trample));

        // Scenario 3: SetCardTypes([Artifact]) + SetColors([]) persists across L4 -> L5 (CR 613.6)
        // and clears all_creature_types when Creature/Kindred are removed.
        let mut cr_state = State::empty(
            "forms-global-cr613-6".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();
        let _shift = insert_bf_card(&mut cr_state, "94000000-0000-0000-0000-000000000007", SeatId(0));
        let sh = insert_bf_card(&mut cr_state, "94000000-0000-0000-0000-000000000008", SeatId(0));
        let sh_facts = current_characteristics(&cr_state, &catalog, sh)
            .unwrap()
            .unwrap();
        assert_eq!(sh_facts.types, vec![CardType::Artifact]);
        assert!(!sh_facts.all_creature_types);
        assert!(sh_facts.colors.is_empty());

        // Scenario 4: Layer 5 timestamp ordering between SetColors([]) and AddColor(Blue).
        let mut l5_lens_first = State::empty(
            "forms-global-l5-lens-first".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();
        let _lens1 = insert_bf_card(&mut l5_lens_first, "94000000-0000-0000-0000-000000000009", SeatId(0));
        let _wash1 = insert_bf_card(&mut l5_lens_first, "94000000-0000-0000-0000-000000000010", SeatId(0));
        let elf1 = insert_bf_card(&mut l5_lens_first, "94000000-0000-0000-0000-000000000006", SeatId(0));
        let elf1_early = early_facts(&l5_lens_first, &catalog, l5_lens_first.object(elf1).unwrap()).unwrap();
        assert_eq!(elf1_early.colors.as_ref(), &[ManaColor::Blue][..]);

        let mut l5_wash_first = State::empty(
            "forms-global-l5-wash-first".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();
        let _wash2 = insert_bf_card(&mut l5_wash_first, "94000000-0000-0000-0000-000000000010", SeatId(0));
        let _lens2 = insert_bf_card(&mut l5_wash_first, "94000000-0000-0000-0000-000000000009", SeatId(0));
        let elf2 = insert_bf_card(&mut l5_wash_first, "94000000-0000-0000-0000-000000000006", SeatId(0));
        let elf2_early = early_facts(&l5_wash_first, &catalog, l5_wash_first.object(elf2).unwrap()).unwrap();
        assert!(elf2_early.colors.is_empty());
    }

    #[test]
    fn global_form_changes_reject_unsupported_shapes_and_non_creature_subtypes() {
        use crate::game::artifacts::quantity::{ConditionSubject, PublicCondition};
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::state::{GameConfig, SeatId};

        assert!(!is_global_form_change(&AttachedFormChange::SetBasePowerToughness {
            base_power: 1,
            base_toughness: 1,
        }));
        assert!(!is_global_form_change(&AttachedFormChange::CreatureForm {
            subtype: "elk".into(),
            color: Some(ManaColor::Green),
            base_power: 3,
            base_toughness: 3,
        }));
        for allowed in [
            AttachedFormChange::AddCardType {
                card_type: CardType::Artifact,
            },
            AttachedFormChange::SetCardTypes {
                card_types: vec![CardType::Enchantment],
            },
            AttachedFormChange::AddColor {
                color: ManaColor::Black,
            },
            AttachedFormChange::SetColors { colors: Vec::new() },
            AttachedFormChange::AddCreatureSubtype {
                subtype: "zombie".into(),
            },
            AttachedFormChange::AllCreatureTypes,
            AttachedFormChange::RemoveAllAbilities,
            AttachedFormChange::RemoveKeywords {
                keywords: vec![Keyword::Flying],
            },
        ] {
            assert!(is_global_form_change(&allowed));
        }

        // CR 205.3m: AddCreatureSubtype and AllCreatureTypes never apply to non-creature/non-kindred objects.
        let artifact_def = copy_test_def(
            "94000000-0000-0000-0000-000000000020",
            "Plain Relic",
            vec![CardType::Artifact],
            false,
            Vec::new(),
            Vec::new(),
            None,
            None,
        );
        let add_zombie = AttachedFormChange::AddCreatureSubtype {
            subtype: "zombie".into(),
        };
        let all_types = AttachedFormChange::AllCreatureTypes;
        let mut artifact_early = EarlyFacts::printed(&artifact_def);
        apply_attached_form_change_in_layer(&mut artifact_early, 1, &add_zombie, 4).unwrap();
        apply_attached_form_change_in_layer(&mut artifact_early, 2, &all_types, 4).unwrap();
        assert!(!artifact_early.has_subtype("zombie"));
        assert!(!artifact_early.all_creature_types);

        // Global modifier containing SetBasePowerToughness or a condition is skipped by push_global.
        let mut mixed_pt = copy_test_def(
            "94000000-0000-0000-0000-000000000021",
            "Mixed PT",
            vec![CardType::Enchantment],
            false,
            Vec::new(),
            Vec::new(),
            None,
            None,
        );
        mixed_pt.abilities.push(test_global_form_ability(
            "94000000-0000-0000-0000-000000000021:static:front:n1",
            test_creature_predicate(),
            vec![
                AttachedFormChange::AddCardType {
                    card_type: CardType::Artifact,
                },
                AttachedFormChange::SetBasePowerToughness {
                    base_power: 9,
                    base_toughness: 9,
                },
            ],
            None,
        ));

        let mut conditional = copy_test_def(
            "94000000-0000-0000-0000-000000000022",
            "Conditional Form",
            vec![CardType::Enchantment],
            false,
            Vec::new(),
            Vec::new(),
            None,
            None,
        );
        conditional.abilities.push(test_global_form_ability(
            "94000000-0000-0000-0000-000000000022:static:front:n1",
            test_creature_predicate(),
            vec![AttachedFormChange::AddCardType {
                card_type: CardType::Enchantment,
            }],
            Some(PublicCondition::ObjectMatches {
                subject: ConditionSubject::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
            }),
        ));

        let bear = copy_test_def(
            "94000000-0000-0000-0000-000000000023",
            "Grizzly",
            vec![CardType::Creature],
            false,
            vec!["Bear"],
            vec![ManaColor::Green],
            Some(2),
            Some(2),
        );

        let catalog = fixture_catalog_v6(vec![mixed_pt, conditional, bear]).unwrap();
        let mut state = State::empty(
            "forms-global-reject".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();
        let _mixed = insert_bf_card(&mut state, "94000000-0000-0000-0000-000000000021", SeatId(0));
        let _cond = insert_bf_card(&mut state, "94000000-0000-0000-0000-000000000022", SeatId(0));
        let bear_ref = insert_bf_card(&mut state, "94000000-0000-0000-0000-000000000023", SeatId(0));
        let bear_early = early_facts(&state, &catalog, state.object(bear_ref).unwrap()).unwrap();
        assert!(!bear_early.has_type(CardType::Artifact));
        assert!(!bear_early.has_type(CardType::Enchantment));
        assert_eq!(bear_early.base_override, None);
    }

    #[test]
    fn global_form_changes_stop_when_source_loses_abilities_or_phases_out() {
        use crate::game::artifacts::{
            AbilityDefinition, AuraEnchant, CardProvenance, ContinuousModifier,
            fixture_catalog_v6,
        };
        use crate::game::layers::Modifier;
        use crate::game::state::{GameConfig, SeatId};

        let mut enchant_creatures = copy_test_def(
            "94000000-0000-0000-0000-000000000030",
            "Global Enchant",
            vec![CardType::Enchantment],
            false,
            Vec::new(),
            vec![ManaColor::White],
            None,
            None,
        );
        enchant_creatures.abilities.push(test_global_form_ability(
            "94000000-0000-0000-0000-000000000030:static:front:n1",
            test_creature_predicate(),
            vec![
                AttachedFormChange::AddCardType {
                    card_type: CardType::Enchantment,
                },
                AttachedFormChange::SetColors { colors: Vec::new() },
            ],
            None,
        ));

        let enchant_perm = AuraEnchant {
            ability: "94000000-0000-0000-0000-000000000031:static:front:n1".into(),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            player: None,
        };
        let enchant_target = enchant_perm.target_requirement();
        let compleation = CardDefinition {
            id: "94000000-0000-0000-0000-000000000031".into(),
            name: "Compleation".into(),
            card_types: vec![CardType::Enchantment],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: vec!["aura".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            color_identity: vec![ManaColor::Blue],
            colors: vec![ManaColor::Blue],
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: Some(enchant_perm),
            abilities: vec![
                AbilityDefinition {
                    id: "94000000-0000-0000-0000-000000000031:fixture:spell".into(),
                    kind: AbilityKind::Spell,
                    targets: vec![enchant_target],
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
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    id: "94000000-0000-0000-0000-000000000031:static:front:n2".into(),
                    kind: AbilityKind::QualifiedContinuous {
                        modifier: QualifiedContinuousModifier {
                            control_change: None,
                            base: ContinuousModifier {
                                recipients: RecipientBinding::AttachedObject {
                                    predicate: ObjectPredicate {
                                        zones: vec![Zone::Battlefield],
                                        ..ObjectPredicate::default()
                                    },
                                },
                                modifier: Modifier {
                                    granted_abilities: Vec::new(),
                                    power: 0,
                                    toughness: 0,
                                    keywords: Vec::new(),
                                    remove_keywords: Vec::new(),
                                    protection: Vec::new(),
                                },
                            },
                            condition: None,
                            quantity: None,
                            exclude_recipient_from_quantity: false,
                            recipient_quantity: None,
                            protection: Vec::new(),
                            declaration_rules: Vec::new(),
                            form: None,
                            form_changes: vec![AttachedFormChange::RemoveAllAbilities],
                            hexproof_from: Vec::new(),
                            hexproof_from_qualities: Vec::new(),
                            granted_abilities: Vec::new(),
                            all_creature_types: false,
                            leveler_bands: None,
                            station_symbols: None,
                        },
                    },
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    target_groups: Vec::new(),
                },
            ],
            source: CardProvenance {
                oracle_source_hash: "a".repeat(64),
                rulings_source_hash: "b".repeat(64),
                card_program_fingerprint: "c".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };

        let bear = copy_test_def(
            "94000000-0000-0000-0000-000000000032",
            "Grizzly",
            vec![CardType::Creature],
            false,
            vec!["Bear"],
            vec![ManaColor::Green],
            Some(2),
            Some(2),
        );

        let catalog = fixture_catalog_v6(vec![enchant_creatures, compleation, bear]).unwrap();
        let mut state = State::empty(
            "forms-global-suppress".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();
        let source = insert_bf_card(&mut state, "94000000-0000-0000-0000-000000000030", SeatId(0));
        let bear_ref = insert_bf_card(&mut state, "94000000-0000-0000-0000-000000000032", SeatId(0));

        // Active baseline.
        let active = early_facts(&state, &catalog, state.object(bear_ref).unwrap()).unwrap();
        assert!(active.has_type(CardType::Enchantment));
        assert!(active.colors.is_empty());

        // Phasing out the global source stops its form changes; phasing back in restores them.
        state.object_mut(source).unwrap().phased_out = true;
        let phased = early_facts(&state, &catalog, state.object(bear_ref).unwrap()).unwrap();
        assert!(!phased.has_type(CardType::Enchantment));
        assert_eq!(phased.colors.as_ref(), &[ManaColor::Green][..]);
        state.object_mut(source).unwrap().phased_out = false;
        let restored = early_facts(&state, &catalog, state.object(bear_ref).unwrap()).unwrap();
        assert!(restored.has_type(CardType::Enchantment));
        assert!(restored.colors.is_empty());

        // Attaching RemoveAllAbilities suppresses the global source's form changes.
        let aura = insert_bf_card(&mut state, "94000000-0000-0000-0000-000000000031", SeatId(1));
        state.attach_to_object(aura, source).unwrap();
        let silenced = early_facts(&state, &catalog, state.object(bear_ref).unwrap()).unwrap();
        assert!(!silenced.has_type(CardType::Enchantment));
        assert_eq!(silenced.colors.as_ref(), &[ManaColor::Green][..]);
    }

    #[test]
    fn attached_form_change_remove_creature_strips_creature_type_in_layer_four() {
        assert!(!form_change_applies_in_layer(
            &AttachedFormChange::RemoveCreature,
            3
        ));
        assert!(form_change_applies_in_layer(
            &AttachedFormChange::RemoveCreature,
            4
        ));
        assert!(!form_change_applies_in_layer(
            &AttachedFormChange::RemoveCreature,
            5
        ));
        assert!(!form_change_applies_in_layer(
            &AttachedFormChange::RemoveCreature,
            6
        ));
        assert!(!form_change_applies_in_layer(
            &AttachedFormChange::RemoveCreature,
            7
        ));

        let god = copy_test_def(
            "94000000-0000-0000-0000-000000000040",
            "Heliod, God Fixture",
            vec![CardType::Enchantment, CardType::Creature],
            true,
            vec!["God", "Shrine"],
            vec![ManaColor::White],
            Some(5),
            Some(6),
        );
        let mut facts = EarlyFacts::printed(&god);
        facts.all_creature_types = true;
        apply_attached_form_change_in_layer(&mut facts, 1, &AttachedFormChange::RemoveCreature, 4)
            .unwrap();
        assert_eq!(facts.types.as_ref(), &[CardType::Enchantment]);
        assert_eq!(facts.subtypes.as_ref(), &["Shrine".to_string()]);
        assert!(!facts.all_creature_types);

        // Kindred keeps creature subtypes when Creature is removed.
        let kindred = copy_test_def(
            "94000000-0000-0000-0000-000000000041",
            "Kindred God Fixture",
            vec![CardType::Kindred, CardType::Creature],
            false,
            vec!["God"],
            vec![ManaColor::White],
            Some(2),
            Some(2),
        );
        let mut kindred_facts = EarlyFacts::printed(&kindred);
        kindred_facts.all_creature_types = true;
        apply_attached_form_change_in_layer(
            &mut kindred_facts,
            1,
            &AttachedFormChange::RemoveCreature,
            4,
        )
        .unwrap();
        assert_eq!(kindred_facts.types.as_ref(), &[CardType::Kindred]);
        assert_eq!(kindred_facts.subtypes.as_ref(), &["God".to_string()]);
        assert!(kindred_facts.all_creature_types);
    }

    #[test]
    fn synthetic_token_incubator_uses_active_face_characteristics() {
        let form = SyntheticTokenForm::Incubator {
            source: ObjectRef {
                id: crate::game::state::ObjectId(1),
                incarnation: 1,
            },
        };
        let front = EarlyFacts::synthetic_token(&form, FaceState::Front);
        assert_eq!(front.name(), "Incubator Token");
        assert_eq!(front.types.as_ref(), &[CardType::Artifact]);
        assert_eq!(front.subtypes.as_ref(), &["Incubator".to_string()]);
        assert!(front.colors.is_empty());
        assert_eq!(front.base_override, None);

        let back = EarlyFacts::synthetic_token(&form, FaceState::Back);
        assert_eq!(back.name(), "Phyrexian Token");
        assert_eq!(
            back.types.as_ref(),
            &[CardType::Artifact, CardType::Creature]
        );
        assert_eq!(back.subtypes.as_ref(), &["Phyrexian".to_string()]);
        assert!(back.colors.is_empty());
        assert_eq!(back.base_override, Some((0, 0)));
    }

    #[test]
    fn copy_values_from_snapshot_and_token_copy_exception_override() {
        let model = TextBoxSnapshot {
            name: "Ragavan, Nimble Pilferer".into(),
            additional_rules_names: vec!["Old Alias".into()],
            text: "Whenever Ragavan deals combat damage...".into(),
            executable_text: "Whenever Ragavan deals combat damage...".into(),
            display_only: false,
            abilities: vec!["Dash {1}{R}".into()],
            mana_value: Some(1),
            colors: vec![ManaColor::Red],
            supertypes: vec!["Legendary".into(), "Snow".into()],
            card_types: vec![CardType::Creature],
            subtypes: vec!["Monkey".into(), "Pirate".into(), "Treasure".into()],
            power: Some(2),
            toughness: Some(1),
        };

        let mut values = CopyValues::from_snapshot(&model);
        assert_eq!(values.name.as_deref(), Some("Ragavan, Nimble Pilferer"));
        assert_eq!(values.mana_value, Some(1));
        assert_eq!(values.card_types.as_deref(), Some(&[CardType::Creature][..]));
        assert_eq!(
            values.subtypes.as_deref(),
            Some(&["Monkey".to_owned(), "Pirate".to_owned(), "Treasure".to_owned()][..])
        );
        assert_eq!(
            values.supertypes.as_deref(),
            Some(&["Legendary".to_owned(), "Snow".to_owned()][..])
        );
        assert_eq!(values.colors.as_deref(), Some(&[ManaColor::Red][..]));
        assert_eq!(values.power, Some(Some(2)));
        assert_eq!(values.toughness, Some(Some(1)));
        assert_eq!(values.abilities.as_deref(), Some(&["Dash {1}{R}".to_owned()][..]));
        assert_eq!(values.keywords, None);

        // Blank name exception is rejected before mutating CopyValues.
        let invalid = TokenCopyException {
            name: Some("   ".into()),
            ..TokenCopyException::default()
        };
        assert!(values.apply_token_copy_exception(&invalid).is_err());
        assert_eq!(values.name.as_deref(), Some("Ragavan, Nimble Pilferer"));

        // Apply valid CR 707.9 exception: rename, add Artifact + Construct + Flying,
        // replace creature subtypes while retaining non-creature "Treasure",
        // set/add colors, override P/T, remove Legendary, remove mana cost.
        let exception = TokenCopyException {
            name: Some("Mycosynth Copy".into()),
            add_card_types: vec![CardType::Artifact, CardType::Creature],
            add_subtypes: vec!["Construct".into(), "treasure".into()],
            add_keywords: vec![Keyword::Flying, Keyword::Haste],
            set_colors: Some(vec![ManaColor::Blue]),
            add_colors: vec![ManaColor::Blue, ManaColor::Black],
            set_creature_subtypes: Some(vec!["Spirit".into()]),
            power: Some(3),
            toughness: Some(4),
            remove_legendary: true,
            remove_mana_cost: true,
        };
        values.apply_token_copy_exception(&exception).unwrap();

        assert_eq!(values.name.as_deref(), Some("Mycosynth Copy"));
        assert_eq!(values.mana_value, Some(0));
        assert_eq!(
            values.card_types.as_deref(),
            Some(&[CardType::Creature, CardType::Artifact][..])
        );
        assert_eq!(
            values.subtypes.as_deref(),
            Some(&["Treasure".to_owned(), "Spirit".to_owned(), "Construct".to_owned()][..])
        );
        assert_eq!(values.supertypes.as_deref(), Some(&["Snow".to_owned()][..]));
        assert_eq!(
            values.colors.as_deref(),
            Some(&[ManaColor::Blue, ManaColor::Black][..])
        );
        assert_eq!(
            values.keywords.as_deref(),
            Some(&[Keyword::Flying, Keyword::Haste][..])
        );
        assert_eq!(values.power, Some(Some(3)));
        assert_eq!(values.toughness, Some(Some(4)));

        let mut target = TextBoxSnapshot {
            name: "Original".into(),
            additional_rules_names: vec!["Stale".into()],
            ..TextBoxSnapshot::default()
        };
        values.apply_to_snapshot(&mut target).unwrap();
        assert_eq!(target.name, "Mycosynth Copy");
        assert!(target.additional_rules_names.is_empty());
        assert_eq!(target.mana_value, Some(0));
        assert_eq!(target.card_types, vec![CardType::Creature, CardType::Artifact]);
        assert_eq!(target.subtypes, vec!["Treasure", "Spirit", "Construct"]);
        assert_eq!(target.supertypes, vec!["Snow"]);
        assert_eq!(target.colors, vec![ManaColor::Blue, ManaColor::Black]);
        assert_eq!(target.power, Some(3));
        assert_eq!(target.toughness, Some(4));
        assert_eq!(target.abilities, vec!["Dash {1}{R}"]);
    }

    #[test]
    fn copy_values_apply_nonlegendary_strips_case_insensitively() {
        let mut values = CopyValues {
            supertypes: Some(vec!["legendary".into(), "Snow".into(), "LEGENDARY".into()]),
            ..CopyValues::default()
        };
        values.apply_nonlegendary();
        assert_eq!(values.supertypes.as_deref(), Some(&["Snow".to_owned()][..]));

        let mut none_supertypes = CopyValues::default();
        none_supertypes.apply_nonlegendary();
        assert_eq!(none_supertypes.supertypes, None);
    }

    #[test]
    fn copy_values_from_object_snapshots_battlefield_and_graveyard_and_ignores_missing() {
        use crate::game::state::{FixtureCard, ObjectId, ObjectKind, SeatId};

        let mut legend = copy_test_def(
            "94000000-0000-0000-0000-000000000050",
            "Legendary Bear Fixture",
            vec![CardType::Creature],
            true,
            vec!["Bear"],
            vec![ManaColor::Green],
            Some(3),
            Some(2),
        );
        legend.snow = true;
        legend.keywords = vec![Keyword::Vigilance];

        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::state::GameConfig;

        let catalog = fixture_catalog_v6(vec![legend]).unwrap();
        let mut state = State::empty(
            "forms-copy-values-from-object".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();

        let bf_ref = insert_bf_card(&mut state, "94000000-0000-0000-0000-000000000050", SeatId(0));
        let gy_ref = state
            .insert_card(
                FixtureCard {
                    definition: "94000000-0000-0000-0000-000000000050".into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();
        let hand_ref = state
            .insert_card(
                FixtureCard {
                    definition: "94000000-0000-0000-0000-000000000050".into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();

        let missing_ref = ObjectRef {
            id: ObjectId(9999),
            incarnation: 1,
        };
        assert_eq!(copy_values_from_object(&state, &catalog, missing_ref).unwrap(), None);
        assert_eq!(copy_values_from_object(&state, &catalog, hand_ref).unwrap(), None);

        let mut bf_values = copy_values_from_object(&state, &catalog, bf_ref)
            .unwrap()
            .expect("battlefield object should produce CopyValues");
        assert_eq!(bf_values.name.as_deref(), Some("Legendary Bear Fixture"));
        assert_eq!(bf_values.mana_value, Some(2));
        assert_eq!(bf_values.card_types.as_deref(), Some(&[CardType::Creature][..]));
        assert_eq!(bf_values.subtypes.as_deref(), Some(&["Bear".to_owned()][..]));
        assert_eq!(
            bf_values.supertypes.as_deref(),
            Some(&["Legendary".to_owned(), "Snow".to_owned()][..])
        );
        assert_eq!(bf_values.colors.as_deref(), Some(&[ManaColor::Green][..]));
        assert_eq!(bf_values.power, Some(Some(3)));
        assert_eq!(bf_values.toughness, Some(Some(2)));
        assert_eq!(bf_values.keywords.as_deref(), Some(&[Keyword::Vigilance][..]));

        bf_values.apply_nonlegendary();
        assert_eq!(bf_values.supertypes.as_deref(), Some(&["Snow".to_owned()][..]));

        let gy_values = copy_values_from_object(&state, &catalog, gy_ref)
            .unwrap()
            .expect("graveyard object should produce CopyValues");
        assert_eq!(gy_values.name.as_deref(), Some("Legendary Bear Fixture"));
        assert_eq!(gy_values.supertypes.as_deref(), Some(&["Legendary".to_owned(), "Snow".to_owned()][..]));

        // Phased-out permanents return Ok(None).
        state.object_mut(bf_ref).unwrap().phased_out = true;
        assert_eq!(copy_values_from_object(&state, &catalog, bf_ref).unwrap(), None);
    }

    #[test]
    fn replaced_basic_land_type_replaces_land_subtypes_and_preserves_nonland_subtypes() {
        use crate::game::artifacts::entry::BasicLandType;
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::layers::{current_characteristics, set_basic_land_type_until_end_of_turn};
        use crate::game::state::{GameConfig, SeatId};

        let dual_id = "94000000-0000-0000-0000-000000000060";
        let dryad_id = "94000000-0000-0000-0000-000000000061";
        let bear_id = "94000000-0000-0000-0000-000000000062";
        let land_def = |id: &str, name: &str, card_types: Vec<CardType>, subtypes: Vec<&str>, colors: Vec<ManaColor>, power: Option<i32>, toughness: Option<i32>| {
            use crate::game::artifacts::{
                AbilityDefinition, ActivationAccess, ActivationCost, ActivationRequirements,
                ActivationResult, ActivationSpec, ActivationTiming, ManaCost, ManaOutput,
            };
            let mut def = copy_test_def(id, name, card_types, false, subtypes, colors, power, toughness);
            def.mana_cost = None;
            def.abilities = vec![AbilityDefinition {
                id: format!("{id}:fixture:mana"),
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
                        result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0])),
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
            }];
            def
        };
        let catalog = fixture_catalog_v6(vec![
            land_def(
                dual_id,
                "Dual Land Fixture",
                vec![CardType::Land],
                vec!["Forest", "Desert"],
                vec![],
                None,
                None,
            ),
            land_def(
                dryad_id,
                "Dryad Arbor Fixture",
                vec![CardType::Land, CardType::Creature],
                vec!["Forest", "Dryad"],
                vec![ManaColor::Green],
                Some(1),
                Some(1),
            ),
            copy_test_def(
                bear_id,
                "Bear Fixture",
                vec![CardType::Creature],
                false,
                vec!["Bear"],
                vec![ManaColor::Green],
                Some(2),
                Some(2),
            ),
        ])
        .unwrap();
        let mut state = State::empty(
            "forms-replaced-basic-land-type".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();
        let dual = insert_bf_card(&mut state, dual_id, SeatId(0));
        let dryad = insert_bf_card(&mut state, dryad_id, SeatId(0));
        let bear = insert_bf_card(&mut state, bear_id, SeatId(0));

        // Positive: replaces both basic and nonbasic land subtypes with Island.
        assert!(
            set_basic_land_type_until_end_of_turn(
                &mut state,
                &catalog,
                &[dual, dryad],
                BasicLandType::Island,
            )
            .unwrap()
        );
        let dual_facts = current_characteristics(&state, &catalog, dual)
            .unwrap()
            .unwrap();
        assert_eq!(dual_facts.subtypes, vec!["island".to_owned()]);
        // Positive: preserves non-land subtypes (Dryad) on a Land Creature.
        let dryad_facts = current_characteristics(&state, &catalog, dryad)
            .unwrap()
            .unwrap();
        assert!(dryad_facts.subtypes.iter().any(|s| s.eq_ignore_ascii_case("island")));
        assert!(dryad_facts.subtypes.iter().any(|s| s.eq_ignore_ascii_case("dryad")));
        assert!(!dryad_facts.subtypes.iter().any(|s| s.eq_ignore_ascii_case("forest")));

        // Negative: non-land permanent subtypes are unchanged even if a modifier exists.
        assert!(
            set_basic_land_type_until_end_of_turn(
                &mut state,
                &catalog,
                &[bear],
                BasicLandType::Swamp,
            )
            .unwrap()
        );
        let bear_facts = current_characteristics(&state, &catalog, bear)
            .unwrap()
            .unwrap();
        assert_eq!(bear_facts.subtypes, vec!["Bear".to_owned()]);
    }
}
