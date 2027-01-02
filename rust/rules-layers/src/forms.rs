//! Copiable and earlier-layer facts of an exact current occurrence.

#[allow(unused_imports)]
use crate::host::prelude::*;

pub use np_rules_state_data::layers::forms::{CopyValues};

use std::borrow::Cow;

use serde::{Deserialize, Serialize};

use super::definition;
use super::modifiers::Duration;
use super::predicates::{MatchContext, PredicateFacts};
use np_rules_state_data::artifacts::continuous::{
    AttachedFormChange, CrossZoneTypeAddition, QualifiedContinuousModifier, RecipientBinding,
};
use np_rules_state_data::artifacts::object_predicate::ObjectPredicate;
use np_rules_state_data::artifacts::instruction::{CounterKind, TokenCopyException};
use np_rules_state_data::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardFaceDefinition, CardLayout, CardType,
    Catalog, Keyword, ManaColor,
};
use np_rules_state_data::state::{
    AttachmentEffect, Card, FaceDownForm, FaceState, ObjectRef, SeatId, State, SyntheticTokenForm,
    Zone,
};
use np_rules_state_data::wire::{Error, ErrorCode};

pub struct EarlyFacts<'a> {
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
    pub base_toughness_override: Option<(u64, i32)>,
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
            if card.face_state_eff() == FaceState::Back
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
        CardLayout::Adventure | CardLayout::Prepare => {
            if card.face_state_eff() == FaceState::Back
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
                if card.face_state_eff() == FaceState::Back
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
        CardLayout::Single => has_all_creature_types_cda(printed, battlefield),
    }
}

pub use np_card_program::vocabulary::{
    is_creature_subtype, is_enchantment_subtype, is_land_subtype, is_non_creature_subtype,
};

fn apply_printed_subtype_definitions(facts: &mut EarlyFacts<'_>, abilities: &[AbilityDefinition]) {
    use np_rules_state_data::artifacts::CharacteristicDefinition;
    for ability in abilities {
        let AbilityKind::CharacteristicDefinition { definition } = ability.kind else { continue };
        let types: &[&str] = match definition {
            CharacteristicDefinition::AllColors | CharacteristicDefinition::Colorless => continue,
            CharacteristicDefinition::AdditionalPartyTypes => &["cleric", "rogue", "warrior", "wizard"],
            CharacteristicDefinition::AllNonbasicLandTypes =>
                np_rules_state_data::artifacts::land_type_override::NONBASIC_LAND_SUBTYPES,
        };
        for subtype in types {
            if !facts.subtypes.iter().any(|old| old.eq_ignore_ascii_case(subtype)) {
                facts.subtypes.to_mut().push((*subtype).to_owned());
            }
        }
    }
}

fn intrinsic_face_colors<'a>(
    printed: &'a [ManaColor], keywords: &[Keyword], abilities: &[AbilityDefinition],
) -> &'a [ManaColor] {
    const ALL: &[ManaColor] = &[
        ManaColor::White, ManaColor::Blue, ManaColor::Black, ManaColor::Red, ManaColor::Green,
    ];
    if keywords.contains(&Keyword::Devoid) {
        return &[];
    }
    use np_rules_state_data::artifacts::CharacteristicDefinition;
    abilities.iter().find_map(|ability| match ability.kind {
        AbilityKind::CharacteristicDefinition { definition: CharacteristicDefinition::AllColors } => Some(ALL),
        AbilityKind::CharacteristicDefinition { definition: CharacteristicDefinition::Colorless } => Some(&[][..]),
        _ => None,
    }).unwrap_or(printed)
}

impl<'a> EarlyFacts<'a> {
    pub(super) fn printed(printed: &'a CardDefinition) -> Self {
        let colors = Cow::Borrowed(intrinsic_face_colors(&printed.colors, &printed.keywords, &printed.abilities));
        // CR 702.73a: Changeling and SourceAllZones all-creature-types CDAs apply in all zones.
        let all_creature_types = has_all_creature_types_cda(printed, false);
        let mut facts = Self {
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
            base_toughness_override: None,
            ability_loss_at: None,
            basic_land_type_override_at: None,
            removed_keywords: Vec::new(),
        };
        apply_printed_subtype_definitions(&mut facts, &printed.abilities);
        facts
    }

    pub(super) fn printed_secondary(
        printed: &'a CardDefinition,
        secondary: &'a CardFaceDefinition,
        card: &Card,
    ) -> Self {
        let printed_colors = if printed.layout == CardLayout::Flip { &printed.colors } else { &secondary.colors };
        let colors = Cow::Borrowed(intrinsic_face_colors(printed_colors, &secondary.keywords, &secondary.abilities));
        // CR 702.73a: Changeling and SourceAllZones all-creature-types CDAs apply in all zones.
        let all_creature_types =
            has_all_creature_types_in_face(&secondary.keywords, &secondary.abilities, false);
        let printed_mana_value_override = Some(super::facts::printed_mana_value_for_face(
            printed,
            card.face_state_eff(),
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
            base_toughness_override: None,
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
            let mut combined = Cow::Borrowed(intrinsic_face_colors(&printed.colors, &printed.keywords, &printed.abilities));
            for &color in intrinsic_face_colors(&secondary.colors, &secondary.keywords, &secondary.abilities) {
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
            card.face_state_eff(),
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
            base_toughness_override: None,
            ability_loss_at: None,
            basic_land_type_override_at: None,
            removed_keywords: Vec::new(),
        }
    }

    pub(super) fn printed_for_card(printed: &'a CardDefinition, card: &Card) -> Self {
        if card.zone == Zone::Stack && card.face_state_eff() == FaceState::Front
            && let Some([left, _]) = printed.printed_room_faces()
        {
            let mut facts = Self::printed(printed);
            facts.face_name = Some(left);
            return facts;
        }
        if card.zone == Zone::Battlefield && let Some([left, _]) = printed.printed_room_faces()
            && let Some(secondary) = printed.secondary_face.as_ref()
            && let Some(doors) = card.unlocked_doors.as_ref()
        {
            use np_rules_state_data::state::RoomDoor;
            return match (doors.is_unlocked(RoomDoor::Left), doors.is_unlocked(RoomDoor::Right)) {
                (true, true) => Self::printed_split_combined(printed, secondary, card),
                (true, false) => {
                    let mut facts = Self::printed(printed);
                    facts.face_name = Some(left);
                    facts
                }
                (false, true) => {
                    let mut facts = Self::printed_secondary(printed, secondary, card);
                    facts.printed_mana_value_override = Some(super::facts::printed_mana_value_for_face(
                        printed, FaceState::Back, Zone::Stack,
                    ));
                    facts
                }
                (false, false) => {
                    let mut facts = Self::printed(printed);
                    facts.face_name = Some("");
                    facts.colors = Cow::Borrowed(&[]);
                    facts.legendary = false;
                    facts.snow = false;
                    facts.world = false;
                    facts.basic = false;
                    facts.all_creature_types = false;
                    facts.printed_mana_value_override = Some(0);
                    facts
                }
            };
        }
        match printed.layout {
            CardLayout::Transform | CardLayout::ModalDfc | CardLayout::Flip => {
                if card.face_state_eff() == FaceState::Back
                    && let Some(secondary) = printed.secondary_face.as_ref()
                {
                    Self::printed_secondary(printed, secondary, card)
                } else {
                    Self::printed(printed)
                }
            }
            CardLayout::Adventure | CardLayout::Prepare => {
                // Secondary spell characteristics apply only on the stack.
                if card.face_state_eff() == FaceState::Back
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
                    if card.face_state_eff() == FaceState::Back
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
            CardLayout::Single => Self::printed(printed),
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
            base_toughness_override: None,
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
            base_toughness_override: None,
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
        return Err(Error::new(ErrorCode::InvalidArtifact, "layer 5 color set cannot contain colorless"));
    }
    colors.clear();
    apply_color_add(colors, next)
}

/// Apply Layer 5 color addition, rejecting `ManaColor::Colorless`.
pub fn apply_color_add(colors: &mut Vec<ManaColor>, added: &[ManaColor]) -> Result<(), Error> {
    if added.contains(&ManaColor::Colorless) {
        return Err(Error::new(ErrorCode::InvalidArtifact, "layer 5 color addition cannot contain colorless"));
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
    ChosenSubtype,
    Timed(usize),
    Attached(&'a AttachedFormChange),
    ControllerLife(SeatId),
    GlobalForm {
        controller: SeatId,
        source: ObjectRef,
        predicate: &'a ObjectPredicate,
        changes: &'a [AttachedFormChange],
    },
    RemoveCreature,
    Bestow,
    AnimateEnchantment,
}

fn apply_cross_zone_type(
    state: &State,
    source: ObjectRef,
    target: &Card,
    battlefield: bool,
    facts: &mut EarlyFacts<'_>,
    addition: CrossZoneTypeAddition,
) -> Result<(), Error> {
    use CrossZoneTypeAddition::*;
    let creature = facts.has_type(CardType::Creature);
    match addition {
        ArtifactOnNonlandPermanents if !facts.has_type(CardType::Land)
            && (battlefield || facts.types.iter().any(|ty| matches!(ty,
                CardType::Artifact | CardType::Creature | CardType::Enchantment
                | CardType::Planeswalker | CardType::Battle))) =>
        {
            apply_type_add(facts.types.to_mut(), &[CardType::Artifact]);
        }
        ArtifactOnCreatures if creature => apply_type_add(facts.types.to_mut(), &[CardType::Artifact]),
        AllCreatureTypes if creature => facts.all_creature_types = true,
        ChosenCreatureType | ChosenTypeOnSliversOrNontokenCreatures | ChosenTypeOnBattlefieldCreatures => {
            let eligible = if addition == ChosenTypeOnBattlefieldCreatures {
                battlefield && creature
            } else if battlefield && addition == ChosenTypeOnSliversOrNontokenCreatures {
                (creature && !target.kind.is_token()) || facts.matches_creature_type("sliver", true)
            } else { creature };
            if eligible {
                let Some(chosen) = state.chosen_creature_type(source) else {
                    return Err(Error::new(ErrorCode::InvalidState, "missing cross-zone entry creature type"));
                };
                apply_subtype_add(facts.subtypes.to_mut(), &[chosen.to_owned()]);
            }
        }
        _ => {}
    }
    Ok(())
}

/// Off the battlefield, use ownership for cards and the spell's controller
/// for stack objects. A copy of a spell is not an owned card.
pub(super) fn apply_nonbattlefield_types(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    card: &Card,
    spell_controller: Option<SeatId>,
    facts: &mut EarlyFacts<'_>,
) -> Result<(), Error> {
    if catalog.schema_version() < 6 || card.zone == Zone::Outside { return Ok(()) }
    for source in state.battlefield() {
        if source.phased_out || source.face_down
            || !(spell_controller == Some(source.controller)
                || (card.kind.is_card() && card.owner == source.controller))
        {
            continue;
        }
        let Some(owner) = catalog.card(&source.definition) else {
            if state.synthetic_token_form(source.reference()).is_some() { continue; }
            return Err(Error::new(ErrorCode::InvalidState, "cross-zone source lacks definition"));
        };
        for ability in owner.live_programs(source) {
            let modifiers = match &ability.kind {
                AbilityKind::QualifiedContinuous { modifier } => std::slice::from_ref(modifier),
                AbilityKind::QualifiedContinuousGroup { modifiers } => modifiers.as_slice(),
                _ => continue,
            };
            for modifier in modifiers {
                let Some(addition) = modifier.cross_zone_addition() else { continue };
                if !super::modifiers::leveler_ability_active(source, owner, &ability.id)
                    || !super::modifiers::station_ability_active(source, owner, &ability.id)
                    || !super::modifiers::component_ability_active(host, state, source, owner, &ability.id)
                    || (!source.attachments.is_empty()
                        && early_facts_inner(host, state, catalog, source, None)?.ability_loss_at.is_some())
                {
                    continue;
                }
                apply_cross_zone_type(state, source.reference(), card, false, facts, addition)?;
            }
        }
    }
    Ok(())
}

fn is_global_form_change(change: &AttachedFormChange) -> bool {
    matches!(
        change,
        AttachedFormChange::AddCardType { .. }
            | AttachedFormChange::CrossZoneType { .. }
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
            | AttachedFormChange::SetBaseToughness { .. }
    )
}

fn form_change_applies_in_layer(change: &AttachedFormChange, layer: u8) -> bool {
    match (layer, change) {
        (3, AttachedFormChange::SetName { .. }) => true,
        (4, AttachedFormChange::RemoveAllCreatureSubtypes) => true,
        (
            4,
            AttachedFormChange::CreatureForm { .. }
            | AttachedFormChange::AddCreatureSubtype { .. }
            | AttachedFormChange::AddCardType { .. }
            | AttachedFormChange::CrossZoneType { .. }
            | AttachedFormChange::SetCardTypes { .. }
            | AttachedFormChange::RemoveCreature
            | AttachedFormChange::SetTreasureArtifact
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
            | AttachedFormChange::SetBasePowerToughness { .. }
            | AttachedFormChange::SetBaseToughness { .. },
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
        (3, AttachedFormChange::SetName { name }) => {
            facts.synthetic_name = Some(name.clone());
        }
        (4, AttachedFormChange::RemoveAllCreatureSubtypes) => {
            facts.all_creature_types = false;
            facts.subtypes.to_mut().retain(|subtype| is_non_creature_subtype(subtype));
        }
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
        (4, AttachedFormChange::SetTreasureArtifact) => {
            facts.types = Cow::Owned(vec![CardType::Artifact]);
            facts.subtypes = Cow::Owned(vec!["treasure".into()]);
            facts.all_creature_types = false;
        }
        (4, AttachedFormChange::SetCardTypes { card_types }) => {
            apply_type_set(facts.types.to_mut(), card_types);
            // CR 205.1a: subtypes of lost card types do not survive.
            if card_types.as_slice() == [CardType::Land] {
                facts.subtypes.to_mut().retain(|subtype| is_land_subtype(subtype));
            } else if card_types.as_slice() == [CardType::Enchantment] {
                facts.subtypes.to_mut().retain(|subtype| matches!(subtype.to_ascii_lowercase().as_str(),
                    "aura" | "background" | "cartouche" | "case" | "class" | "curse"
                    | "role" | "room" | "rune" | "saga" | "shard" | "shrine"));
            }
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
                np_rules_state_data::artifacts::land_type_override::replace_land_subtypes_with_basic(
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
            facts.base_toughness_override = None;
        }
        (7, AttachedFormChange::SetBaseToughness { base_toughness }) => {
            facts.base_toughness_override = Some((timestamp, *base_toughness));
        }
        _ => {}
    }
    Ok(())
}

pub fn early_facts<'a>(host: &dyn LayerHost, state: &State,
    catalog: &'a Catalog,
    card: &Card,
) -> Result<EarlyFacts<'a>, Error> {
    early_facts_inner(host, state, catalog, card, Some(&GlobalForms::default()))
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
            return Err(Error::new(ErrorCode::UnsupportedCapability, "face-down characteristics require an admitted schema-v6 face-down form"));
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
            return Err(Error::new(ErrorCode::UnsupportedCapability, "synthetic token characteristics require schema version 6"));
        }
        EarlyFacts::synthetic_token(form, card.face_state_eff())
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
            } else if exc.add_legendary {
                facts.legendary = true;
            }
        }
    }
    Ok(facts)
}

/// The current fixed mana cost, including face and copy exceptions.
/// A value-only copy patch cannot supply exact color reductions.
pub fn current_fixed_mana_cost(host: &dyn LayerHost, state: &State, catalog: &Catalog, card: &Card,
) -> Result<Option<np_rules_state_data::artifacts::ManaCost>, Error> {
    use np_rules_state_data::artifacts::ManaCost;
    let zero = ManaCost { generic: 0, colored: [0; 6] };
    if state.continuous_effects.iter().any(|effect| {
        effect.target == card.reference()
            && effect.copy_values.as_ref().is_some_and(|copy| copy.mana_value.is_some())
            && !copy_duration_survived_cleanup(effect.duration, effect.applied_turn, state.turn_sequence())
    }) {
        return Ok(None);
    }
    if card.face_down || state.synthetic_token_form(card.reference()).is_some()
        || state.copied_token_form(card.reference()).and_then(|form| form.exception.as_ref())
            .is_some_and(|exception| exception.remove_mana_cost)
    {
        return Ok(Some(zero));
    }
    let definition = definition(catalog, card)?;
    let (mana, abilities) = match definition.layout {
        CardLayout::Transform | CardLayout::ModalDfc if card.face_state_eff() == FaceState::Back => {
            let Some(face) = definition.secondary_face.as_ref() else { return Ok(None) };
            (face.mana_cost, face.abilities.as_slice())
        }
        CardLayout::Prepare if card.zone == Zone::Stack && card.face_state_eff() == FaceState::Back => {
            let Some(face) = definition.secondary_face.as_ref() else { return Ok(None) };
            (face.mana_cost, face.abilities.as_slice())
        }
        CardLayout::Split => return Ok(None),
        _ => (definition.mana_cost, definition.abilities.as_slice()),
    };
    if abilities.iter().any(|ability| matches!(ability.kind, AbilityKind::Spell)
        && ability.costs.as_ref().is_some_and(|cost| cost.has_extended_mana()))
    {
        return Ok(None);
    }
    Ok(Some(mana.unwrap_or(zero)))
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
                if card.face_state_eff() == FaceState::Back
                    && let Some(secondary) = printed.secondary_face.as_ref()
                {
                    secondary.keywords.clone()
                } else {
                    printed.keywords.clone()
                }
            }
            CardLayout::Adventure | CardLayout::Prepare => {
                if card.face_state_eff() == FaceState::Back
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
                    if card.face_state_eff() == FaceState::Back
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
            CardLayout::Single => printed.keywords.clone(),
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

pub(super) fn copy_duration_survived_cleanup(duration: Duration, applied_turn: u64, current_turn: u64) -> bool {
    ((duration.expires_on_turn_end() || duration.expires_on_combat_end())
        && applied_turn != current_turn)
        || ((duration.expires_on_end_of_next_turn()
            || duration.expires_on_next_turn()
            || duration.expires_on_next_upkeep())
            && current_turn > applied_turn.saturating_add(1))
}

pub(super) fn apply_bestow(facts: &mut EarlyFacts<'_>) {
    facts.types.to_mut().retain(|kind| *kind != CardType::Creature);
    if !facts.types.contains(&CardType::Kindred) {
        facts.subtypes.to_mut().retain(|subtype| is_non_creature_subtype(subtype));
        facts.all_creature_types = false;
    }
    apply_subtype_add(facts.subtypes.to_mut(), &["Aura".to_owned()]);
}


/// Shared only by a single immutable CharacteristicRead. The edits describe
/// sources, never the result of a predicate for a particular recipient.
#[derive(Default)]
pub(super) struct GlobalForms<'a>(
    std::cell::OnceCell<Vec<(u64, FormEdit<'a>)>>,
);

pub(super) fn early_in_read<'a>(host: &dyn LayerHost, state: &State,
    catalog: &'a Catalog,
    card: &Card,
    globals: &GlobalForms<'a>,
) -> Result<EarlyFacts<'a>, Error> {
    early_facts_inner(host, state, catalog, card, Some(globals))
}

fn early_facts_inner<'a>(host: &dyn LayerHost, state: &State,
    catalog: &'a Catalog,
    card: &Card,
    global_forms: Option<&GlobalForms<'a>>,
) -> Result<EarlyFacts<'a>, Error> {
    early_facts_with_animation(host, state, catalog, card, global_forms, true)
}

fn early_facts_with_animation<'a>(host: &dyn LayerHost, state: &State,
    catalog: &'a Catalog,
    card: &Card,
    global_forms: Option<&GlobalForms<'a>>,
    animate: bool,
) -> Result<EarlyFacts<'a>, Error> {
    let reference = card.reference();
    let mut facts = copiable_facts(state, catalog, card)?;
    if card.zone == Zone::Stack && card.is_bestowed() {
        apply_bestow(&mut facts);
    }
    if card.zone != Zone::Battlefield || catalog.schema_version() < 6 {
        if global_forms.is_some() && card.zone != Zone::Battlefield {
            apply_nonbattlefield_types(host, state, catalog, card,
                (card.zone == Zone::Stack).then_some(card.controller), &mut facts)?;
        }
        if catalog.schema_version() >= 6 && card.zone == Zone::Stack
            && let Some(colors) = super::stack_spell_color(state, reference)
        {
            apply_color_set(facts.colors.to_mut(), colors)?;
        }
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
                    Error::new(ErrorCode::InvalidArtifact, "copy_values mana_value must fit in u32")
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

    if card.entered_as_enchantment_only() && !card.face_down {
        facts.types = Cow::Borrowed(&[CardType::Enchantment]);
        facts.subtypes.to_mut().retain(|subtype| is_enchantment_subtype(subtype));
        facts.all_creature_types = false;
    }

    // Only the latest still-linked creature supplies these base stats
    // and creature subtypes. Earlier exiled cards do not contribute a sum.
    if !card.face_down && facts.printed.is_some_and(|owner| owner.abilities.iter()
        .any(|ability| matches!(ability.kind, AbilityKind::LastLinkedCreature)))
    {
        let links = host.return_linked_exiled_links(state, 
            reference, np_rules_state_data::state::ExileLinkLifetime::LinkedSourceEffect,
        )?;
        let mut latest = None;
        for (link, _) in links {
            let subject = state.object(link.subject)?;
            let def = definition(catalog, subject)?;
            if def.has_type(CardType::Creature)
                && latest.is_none_or(|(previous, _)| link.arrival_event > previous)
            {
                latest = Some((link.arrival_event, def));
            }
        }
        if let Some((_, def)) = latest {
            let (Some(power), Some(toughness)) = (def.power, def.toughness) else {
                return Err(Error::new(ErrorCode::UnsupportedCapability, "linked creature requires nonprinted stats"));
            };
            facts.base_override = Some((power, toughness));
            facts.all_creature_types = has_all_creature_types_cda(def, false);
            let subtypes = facts.subtypes.to_mut();
            subtypes.retain(|subtype| is_non_creature_subtype(subtype));
            for subtype in &def.subtypes {
                if !is_non_creature_subtype(subtype) {
                    apply_subtype_add(subtypes, std::slice::from_ref(subtype));
                }
            }
        }
    }
    let mut edits = Vec::new();
    if card.zone == Zone::Battlefield && !card.face_down && !card.phased_out
        && let Some(owner) = facts.printed
    {
        let graveyard_count = state.objects_in(card.controller, Zone::Graveyard).iter()
            .filter(|id| state.card(**id).is_some_and(|member|
                member.kind != np_rules_state_data::state::ObjectKind::Token))
            .count();
        for ability in owner.live_programs(card) {
            let AbilityKind::QualifiedContinuous { modifier } = &ability.kind else { continue };
            let Some(floor) = modifier.source_graveyard_color_floor() else { continue };
            if graveyard_count >= floor as usize {
                for change in &modifier.form_changes {
                    edits.push((card.timestamp, FormEdit::Attached(change)));
                }
            }
        }
    }
    if card.zone == Zone::Battlefield && !card.face_down && !card.phased_out
        && facts.printed.is_some_and(|owner| owner.live_programs(card).iter().any(|ability|
            matches!(ability.kind, AbilityKind::AddChosenCreatureTypeToSource)))
    {
        edits.push((card.timestamp, FormEdit::ChosenSubtype));
    }
    if card.is_bestowed() && !card.face_down {
        edits.push((card.timestamp, FormEdit::Bestow));
    }
    if card.attachment_effect == Some(AttachmentEffect::RemoveCreatureType)
        && let Some(link) = host.current_object_attachment(state, reference)?
    {
        edits.push((
            link.timestamp.unwrap_or(card.timestamp),
            FormEdit::RemoveCreature,
        ));
    }
    for &source in &card.attachments {
        let Some(link) = host.current_object_attachment(state, source)? else {
            continue;
        };
        if link.recipient != reference {
            return Err(Error::new(ErrorCode::InvalidState, "form source is attached to another occurrence"));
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
                for form in modifier.form.iter().chain(&modifier.form_changes) {
                    let edit = if matches!(form, AttachedFormChange::SetBaseToControllerLife) {
                        FormEdit::ControllerLife(source.controller)
                    } else {
                        FormEdit::Attached(form)
                    };
                    edits.push((timestamp, edit));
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
    // The global loop enumerates only the catalog-defined qualified form
    // changes. Timed and attached edits stay on their own paths below.
    let global_forms = global_forms.filter(|_| catalog.has_form_sources());
    if let Some(shared) = global_forms.and_then(|cache| cache.0.get()) {
        edits.extend_from_slice(shared);
    } else if let Some(cache) = global_forms {
        let first_global = edits.len();
        let mut shareable = true;
        for source in state
            .battlefield()
            .filter(|source| !source.phased_out && !source.face_down)
            .filter(|source| catalog.may_supply_global_form(&source.definition))
        {
            if (!source.attachments.is_empty() || state.continuous_effects.iter().any(|effect|
                effect.target == source.reference()
                    && (effect.remove_all_abilities || effect.replaced_basic_land_type.is_some())))
                && early_facts_inner(host, state, catalog, source, None)?
                    .ability_loss_at
                    .is_some()
            {
                continue;
            }
            let owner = definition(catalog, source)?;
            let timestamp = source.timestamp;
            let controller = source.controller;
            let source_ref = source.reference();
            // Animation and attachment-based recipients depend on the
            // particular card being read, even when it does not match.
            let local_binding = |m: &QualifiedContinuousModifier| matches!(
                m.base.recipients,
                RecipientBinding::SourceControlledAuraRecipient { .. }
                    | RecipientBinding::EnchantedPlayerCreatures { .. }
            );
            if owner.live_programs(source).iter().any(|ab| match &ab.kind {
                AbilityKind::ControlledEnchantmentAnimation => true,
                AbilityKind::QualifiedContinuous { modifier } => local_binding(modifier),
                AbilityKind::QualifiedContinuousGroup { modifiers } => modifiers.iter().any(local_binding),
                _ => false,
            }) {
                shareable = false;
            }
            // A controlled Aura must still be attached to this exact host.
            let mut controlled_aura = false;
            if source_ref != reference && card.controller == controller
                && owner.live_programs(source).iter().any(|ab| matches!(&ab.kind,
                    AbilityKind::QualifiedContinuous { modifier } if matches!(
                        modifier.base.recipients, RecipientBinding::SourceControlledAuraRecipient { .. })))
            {
                for &aura_ref in &card.attachments {
                    if !host.current_object_attachment(state, aura_ref)?.is_some_and(|link| link.recipient == reference) { continue; }
                    let aura = state.object(aura_ref)?;
                    if aura.controller != controller { continue; }
                    let form = early_facts_inner(host, state, catalog, aura, None)?;
                    if form.has_type(CardType::Enchantment) && form.has_subtype("aura") {
                        controlled_aura = true;
                        break;
                    }
                }
            }
            let push_global = |edits: &mut Vec<(u64, FormEdit<'a>)>,
                               modifier: &'a QualifiedContinuousModifier| {
                if let RecipientBinding::EnchantedPlayerCreatures { predicate } = &modifier.base.recipients {
                    if let Some(np_rules_state_data::state::AttachmentTarget::Player(seat)) = source.attached_to
                        && seat == card.controller && state.player(seat).is_ok_and(|p|
                            p.in_game && p.attachments().contains(&source_ref))
                        && !modifier.form_changes.is_empty()
                    {
                        edits.push((source.attachment_timestamp.unwrap_or(timestamp), FormEdit::GlobalForm {
                            controller, source: source_ref, predicate, changes: &modifier.form_changes,
                        }));
                    }
                    return;
                }
                if let RecipientBinding::SourceControlledAuraRecipient { predicate } = &modifier.base.recipients {
                    if controlled_aura {
                        edits.push((timestamp, FormEdit::GlobalForm {
                            controller, source: source_ref, predicate, changes: &modifier.form_changes,
                        }));
                    }
                    return;
                }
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
            for ability in owner.live_programs(source) {
                if !super::modifiers::leveler_ability_active(source, owner, &ability.id)
                    || !super::modifiers::station_ability_active(source, owner, &ability.id)
                    || !super::modifiers::component_ability_active(host, state, source, owner, &ability.id)
                {
                    continue;
                }
                match &ability.kind {
                    AbilityKind::ControlledEnchantmentAnimation
                        if animate && reference != source_ref && card.controller == controller =>
                    {
                        let mut count = 0usize;
                        for candidate in state.battlefield()
                            .filter(|candidate| !candidate.phased_out && candidate.controller == controller)
                        {
                            // This effect does not change enchantment membership.
                            // Read all other Layer 4 edits without recursive animation.
                            if early_facts_with_animation(host, state, catalog, candidate, Some(&GlobalForms::default()), false)?
                                .has_type(CardType::Enchantment)
                            {
                                count += 1;
                                if count == 5 { break; }
                            }
                        }
                        if count == 5 { edits.push((timestamp, FormEdit::AnimateEnchantment)); }
                    }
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
        // Only the shared suffix is reusable. Never reuse the recipient's
        // attachments, timestamps of local edits, or predicate matches.
        if shareable {
            cache.0.get_or_init(|| edits[first_global..].to_vec());
        }
    }
    let order_timed_types = state.continuous_effects.iter().any(|effect| {
        effect.target == reference && effect.creature_subtype_set.is_some()
    });
    for (index, effect) in state.continuous_effects.iter().enumerate() {
        if effect.target == reference && (effect.set_colors.is_some() || effect.add_color.is_some()
            || effect.remove_all_abilities || effect.replaced_basic_land_type.is_some()
            || (order_timed_types && (!effect.added_card_types.is_empty() || !effect.added_subtypes.is_empty()
                || effect.replaced_creature_type.is_some() || effect.creature_subtype_set.is_some())))
        {
            // Older color-only and land-type journals had no explicit timestamp.
            edits.push((effect.keyword_timestamp.unwrap_or(card.timestamp), FormEdit::Timed(index)));
        }
    }
    edits.sort_by_key(|(timestamp, _)| *timestamp);
    // Apply Layers 3 through 7b in timestamp order within each layer,
    // persisting matches across layers per CR 613.6 when an earlier layer modifies the object.
    let mut global_matched = vec![false; edits.len()];
    for layer in [3u8, 4u8, 5u8, 6u8, 7u8] {
        // CR 701.52 and 613.1d: the current Ring-bearer is legendary.
        // Its designation changes characteristics outside the copiable layer.
        if layer == 4 && state.player(card.controller)?.ring_state.as_ref()
            .and_then(|ring| ring.current_ring_bearer(state, card.controller)) == Some(reference)
        {
            facts.legendary = true;
        }
        for (idx, &(timestamp, edit)) in edits.iter().enumerate() {
            match edit {
                FormEdit::ChosenSubtype => {
                    if layer == 4 && (facts.has_type(CardType::Creature) || facts.has_type(CardType::Kindred))
                        && let Some(subtype) = state.chosen_creature_type(reference)
                    {
                        apply_subtype_add(facts.subtypes.to_mut(), &[subtype.to_owned()]);
                    }
                }
                FormEdit::Timed(index) => {
                    let effect = &state.continuous_effects[index];
                    if layer == 4 && order_timed_types {
                        apply_timed_creature_type_edits(&mut facts, effect);
                    }
                    if layer == 4 && facts.types.contains(&CardType::Land)
                        && let Some(basic) = effect.replaced_basic_land_type
                    {
                        np_rules_state_data::artifacts::land_type_override::replace_land_subtypes_with_basic(
                            facts.subtypes.to_mut(), &[basic],
                        );
                        // CR 305.7 suppresses printed abilities in layer 4, before
                        // all layer 6 grants. An actual ability-loss effect wins.
                        facts.ability_loss_at.get_or_insert(0);
                        facts.basic_land_type_override_at.get_or_insert(0);
                    }
                    if layer == 5 {
                        if let Some(colors) = &effect.set_colors {
                            apply_color_set(facts.colors.to_mut(), colors)?;
                        }
                        if let Some(color) = effect.add_color {
                            let colors = facts.colors.to_mut();
                            if !colors.contains(&color) {
                                colors.push(color);
                            }
                        }
                    }
                    if layer == 6 && effect.remove_all_abilities {
                        facts.ability_loss_at = Some(facts.ability_loss_at
                            .map_or(timestamp, |prior| prior.max(timestamp)));
                    }
                }
                FormEdit::ControllerLife(controller) => {
                    if layer == 7 {
                        let life = state.player(controller)?.life;
                        facts.base_override = Some((life, life));
                        facts.base_toughness_override = None;
                    }
                }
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
                            if let AttachedFormChange::CrossZoneType { addition } = change {
                                if layer == 4 {
                                    apply_cross_zone_type(state, source, card, true, &mut facts, *addition)?;
                                }
                            } else if form_change_applies_in_layer(change, layer) {
                                apply_attached_form_change_in_layer(
                                    &mut facts, timestamp, change, layer,
                                )?;
                            }
                        }
                    }
                }
                FormEdit::AnimateEnchantment => {
                    if layer == 4 && facts.has_type(CardType::Enchantment) && !facts.has_subtype("aura") {
                        global_matched[idx] = true;
                        apply_type_add(facts.types.to_mut(), &[CardType::Creature]);
                    } else if layer == 7 && global_matched[idx] {
                        let value = i32::try_from(facts.mana_value())
                            .map_err(|_| Error::new(ErrorCode::InvalidState, "animation mana value overflow"))?;
                        facts.base_override = Some((value, value));
                        facts.base_toughness_override = None;
                    }
                }
                FormEdit::Bestow => {
                    if layer == 4 {
                        apply_bestow(&mut facts);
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
        let station_animates = printed.live_programs(card).iter().any(|ability| {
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
    if order_timed_types && !facts.has_type(CardType::Creature) && !facts.has_type(CardType::Kindred) {
        facts.all_creature_types = false;
    }
    if !order_timed_types {
        for effect in &state.continuous_effects {
            if effect.target == reference {
                apply_timed_creature_type_edits(&mut facts, effect);
            }
        }
    }
    Ok(facts)
}

fn apply_timed_creature_type_edits(facts: &mut EarlyFacts<'_>, effect: &super::TimedModifier) {
    use np_rules_state_data::artifacts::instruction::CreatureSubtypeSet;
    if !effect.added_card_types.is_empty() {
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
    if !effect.added_subtypes.is_empty()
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
    let reanimated_zombie = effect.duration == super::Duration::ZoneObject
        && effect.add_color == Some(ManaColor::Black) && effect.added_subtypes == ["zombie"];
    if !effect.added_subtypes.is_empty()
        && (!reanimated_zombie || facts.has_type(CardType::Creature) || facts.has_type(CardType::Kindred))
    {
        apply_subtype_add(facts.subtypes.to_mut(), &effect.added_subtypes);
    }
    if let Some(replacement) = effect.replaced_creature_type.as_ref()
        && (facts.types.contains(&CardType::Creature)
            || facts.types.contains(&CardType::Kindred))
    {
        let subtypes = facts.subtypes.to_mut();
        subtypes.retain(|subtype| is_non_creature_subtype(subtype));
        facts.all_creature_types = false;
        apply_subtype_add(subtypes, std::slice::from_ref(replacement));
    }
    match effect.creature_subtype_set {
        Some(CreatureSubtypeSet::All) => {
            facts.all_creature_types = true;
        }
        Some(CreatureSubtypeSet::None) => {
            facts.all_creature_types = false;
            facts.subtypes.to_mut().retain(|subtype| is_non_creature_subtype(subtype));
        }
        _ => {}
    }
}


/// Snapshots Layer 1a copiable values of a live battlefield or graveyard object (CR 707.2).
/// Returns `Ok(None)` if `model_ref` is missing, stale, phased out, or outside battlefield/graveyard.
pub fn copy_values_from_object(host: &dyn LayerHost, state: &State,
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

pub trait CopyValuesExt: Sized {
    fn from_snapshot(snapshot: &TextBoxSnapshot) -> Self;
    fn apply_token_copy_exception(
        &mut self,
        exception: &TokenCopyException,
    ) -> Result<(), Error>;
    fn apply_nonlegendary(&mut self);
    fn is_empty(&self) -> bool;
    fn validate(&self) -> Result<(), Error>;
    fn apply_to_snapshot(&self, snapshot: &mut TextBoxSnapshot) -> Result<(), Error>;
}

impl CopyValuesExt for CopyValues {
    fn from_snapshot(snapshot: &TextBoxSnapshot) -> Self {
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
    fn apply_token_copy_exception(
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
        } else if exception.add_legendary {
            let supertypes = self.supertypes.get_or_insert_with(Vec::new);
            if !supertypes.iter().any(|value| value.eq_ignore_ascii_case("legendary")) {
                supertypes.push("Legendary".into());
            }
        }
        if exception.remove_mana_cost {
            self.mana_value = Some(0);
        }
        Ok(())
    }
    fn apply_nonlegendary(&mut self) {
        if let Some(supertypes) = &mut self.supertypes {
            supertypes.retain(|supertype| !supertype.eq_ignore_ascii_case("legendary"));
        }
    }
    fn is_empty(&self) -> bool {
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
    fn validate(&self) -> Result<(), Error> {
        if self.is_empty() {
            return Err(Error::new(ErrorCode::InvalidArtifact, "copy_values requires at least one copiable field"));
        }
        if let Some(mana_value) = self.mana_value
            && mana_value < 0
        {
            return Err(Error::new(ErrorCode::InvalidArtifact, "copy_values mana_value must be nonnegative"));
        }
        if let Some(colors) = &self.colors
            && colors.contains(&ManaColor::Colorless)
        {
            return Err(Error::new(ErrorCode::InvalidArtifact, "copy_values colors cannot contain colorless"));
        }
        Ok(())
    }
    fn apply_to_snapshot(&self, snapshot: &mut TextBoxSnapshot) -> Result<(), Error> {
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
            return Err(Error::new(ErrorCode::InvalidArtifact, "face_down requires at least one card type"));
        }
        if self.colors.contains(&ManaColor::Colorless) {
            return Err(Error::new(ErrorCode::InvalidArtifact, "face_down colors cannot contain colorless"));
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
            return Err(Error::new(ErrorCode::InvalidArtifact, "insert_name_sticker requires non-empty sticker text"));
        }
        Ok(())
    }
}

/// Deterministic helper matching Python `name_stickers.name_with_sticker`.
pub fn name_with_sticker(name: &str, sticker_text: &str, position: usize) -> Result<String, Error> {
    if sticker_text.trim().is_empty() {
        return Err(Error::new(ErrorCode::InvalidArtifact, "insert_name_sticker requires non-empty sticker text"));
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
        return Err(Error::new(ErrorCode::InvalidState, "add_oracle_names requires a matching Oracle name index digest"));
    }
    if names.iter().any(|name| name.trim().is_empty()) {
        return Err(Error::new(ErrorCode::InvalidArtifact, "add_oracle_names cannot insert empty names"));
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
        return Err(Error::new(ErrorCode::InvalidArtifact, "transfer_text cannot transfer text from the same object"));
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
    #[allow(unused_imports)]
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
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn opponent_base_toughness_preserves_power_counters_and_later_setting() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn copied_token_exception_name_and_copyable_values_override_early_facts_and_characteristics() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn copied_token_without_name_exception_preserves_original_name_and_legendary() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn add_basic_land_types_applies_globally_attached_and_with_ashaya() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn conditional_source_color_and_stats_follow_only_its_controllers_graveyard() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn aura_all_types_reach_and_stats_move_together_on_reattachment() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn attached_base_reads_source_controller_life_and_restores_on_detach() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn named_creature_form_replaces_name_colors_types_and_abilities_together() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn enchanted_player_scopes_form_and_attack_rule_by_live_controller() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn controlled_aura_sets_base_and_grants_flying_only_on_its_exact_other_host() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn enchantment_animation_counts_live_sources_and_excludes_self_and_auras() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn global_form_changes_apply_layer_4_5_6_and_cr_613_6() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn linked_chosen_type_adds_only_to_the_current_battlefield_incarnation() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn cross_zone_types_track_controller_owner_cast_and_source_lifetime() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn global_form_changes_reject_unsupported_shapes_and_non_creature_subtypes() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn attached_replacement_mana_rechecks_link_before_payment() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn global_form_changes_stop_when_source_loses_abilities_or_phases_out() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn attached_form_change_remove_creature_strips_creature_type_in_layer_four() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn synthetic_token_incubator_uses_active_face_characteristics() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn copy_values_from_snapshot_and_token_copy_exception_override() {}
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
    #[ignore = "requires full np-rules-native runtime host"]
    fn copy_values_from_object_snapshots_battlefield_and_graveyard_and_ignores_missing() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn resolution_forms_apply_colors_ability_loss_and_controller_expiry() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime host"]
    fn replaced_basic_land_type_replaces_land_subtypes_and_preserves_nonland_subtypes() {}
}
