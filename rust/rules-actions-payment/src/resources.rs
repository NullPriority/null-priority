//! Detached resources for one scoped mana quote or an ordered funding prefix.

use crate::game::artifacts::{CardType, ManaBundle, ManaColor, ManaSpendRestriction};
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};
use np_mana::mana_search::Pool;
use np_mana::mana_solver::SolverDemand;

/// Compact `u16` bit for a `CardType` (10 closed variants including `Dungeon`).
pub const fn card_type_bit(kind: CardType) -> u16 {
    match kind {
        CardType::Land => 1 << 0,
        CardType::Creature => 1 << 1,
        CardType::Artifact => 1 << 2,
        CardType::Enchantment => 1 << 3,
        CardType::Instant => 1 << 4,
        CardType::Sorcery => 1 << 5,
        CardType::Planeswalker => 1 << 6,
        CardType::Battle => 1 << 7,
        CardType::Kindred => 1 << 8,
        CardType::Dungeon => 1 << 9,
    }
}

/// Compact `u8` bit for a WUBRG+C `ManaColor` (indices 0..=5).
pub const fn mana_color_bit(color: ManaColor) -> u8 {
    1 << match color {
        ManaColor::White => 0,
        ManaColor::Blue => 1,
        ManaColor::Black => 2,
        ManaColor::Red => 3,
        ManaColor::Green => 4,
        ManaColor::Colorless => 5,
    }
}

/// Compact `u8` bit for a `Zone` (8 closed variants).
pub const fn zone_bit(zone: Zone) -> u8 {
    match zone {
        Zone::Library => 1 << 0,
        Zone::Hand => 1 << 1,
        Zone::Battlefield => 1 << 2,
        Zone::Graveyard => 1 << 3,
        Zone::Exile => 1 << 4,
        Zone::Command => 1 << 5,
        Zone::Stack => 1 << 6,
        Zone::Outside => 1 << 7,
    }
}

#[derive(Clone, Copy, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
pub enum SpendPurpose {
    SpecialAction,
    Spell,
    ActivatedAbility,
    ResolutionPayment,
}

const MAX_SPELL_SUBTYPES: usize = 8;
pub const CREATURE_TYPE_WORDS: usize = np_card_program::vocabulary::CREATURE_SUBTYPES.len().div_ceil(64);

#[derive(Clone, Copy, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
pub struct CreatureTypes([u64; CREATURE_TYPE_WORDS]);

impl CreatureTypes {
    pub const EMPTY: Self = Self([0; CREATURE_TYPE_WORDS]);
    pub const ALL: Self = Self([u64::MAX; CREATURE_TYPE_WORDS]);

    pub const fn bits(self) -> [u64; CREATURE_TYPE_WORDS] {
        self.0
    }

    pub const fn from_bits(bits: [u64; CREATURE_TYPE_WORDS]) -> Self {
        Self(bits)
    }

    fn index(subtype: &str) -> Option<usize> {
        let subtype = subtype.trim().to_ascii_lowercase();
        np_card_program::vocabulary::CREATURE_SUBTYPES.binary_search(&subtype.as_str()).ok()
    }

    fn insert(&mut self, subtype: &str) {
        if let Some(index) = Self::index(subtype) {
            self.0[index / 64] |= 1u64 << (index % 64);
        }
    }

    fn contains(&self, subtype: &str) -> bool {
        Self::index(subtype).is_some_and(|index| self.0[index / 64] & (1u64 << (index % 64)) != 0)
    }
}

/// Deterministic 64-bit FNV-1a hash of a trimmed ASCII-lowercased subtype name.
fn normalized_subtype_hash(subtype: &str) -> u64 {
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    for byte in subtype.trim().bytes() {
        hash ^= u64::from(byte.to_ascii_lowercase());
        hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
    }
    hash
}

/// Complete spend context used to evaluate general mana spend restrictions
/// (spell type, color, cast origin zone, activated ability, snow, kicked, and subtypes).
#[derive(Clone, Copy, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
pub struct SpendContext {
    pub purpose: SpendPurpose,
    pub card_types: u16,
    pub colors: u8,
    pub origin_zone: Option<u8>,
    pub requires_snow: bool,
    pub is_kicked: bool,
    pub spell_identity: Option<SpellSpendIdentity>,
    pub face_up_creature: Option<bool>,
    pub is_equip_ability: bool,
    pub ability_source_colors_known: bool,
    pub has_equipment_subtype: bool,
    pub creature_types: CreatureTypes,
    pub subtype_count: u8,
    pub subtype_hashes: [u64; MAX_SPELL_SUBTYPES],
}

#[derive(Clone, Copy, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
pub struct SpellSpendIdentity {
    pub legendary: bool,
    pub has_devoid: bool,
    pub owned_by_caster: bool,
    pub facedown: bool,
    pub mana_value: Option<u32>,
    pub printed_x: bool,
    pub own_commander: bool,
}

impl SpendContext {
    pub const CREATURE_SPELL: Self = Self {
        purpose: SpendPurpose::Spell,
        card_types: card_type_bit(CardType::Creature),
        colors: 0,
        origin_zone: None,
        requires_snow: false,
        is_kicked: false,
        spell_identity: None,
        face_up_creature: None,
        is_equip_ability: false,
        ability_source_colors_known: false,
        has_equipment_subtype: false,
        creature_types: CreatureTypes::EMPTY,
        subtype_count: 0,
        subtype_hashes: [0; MAX_SPELL_SUBTYPES],
    };

    pub const OTHER: Self = Self {
        purpose: SpendPurpose::ActivatedAbility,
        card_types: 0,
        colors: 0,
        origin_zone: None,
        requires_snow: false,
        is_kicked: false,
        spell_identity: None,
        face_up_creature: None,
        is_equip_ability: false,
        ability_source_colors_known: false,
        has_equipment_subtype: false,
        creature_types: CreatureTypes::EMPTY,
        subtype_count: 0,
        subtype_hashes: [0; MAX_SPELL_SUBTYPES],
    };

    pub const SPECIAL_ACTION: Self = Self {
        purpose: SpendPurpose::SpecialAction,
        ..Self::RESOLUTION
    };

    pub const RESOLUTION: Self = Self {
        purpose: SpendPurpose::ResolutionPayment,
        card_types: 0,
        colors: 0,
        origin_zone: None,
        requires_snow: false,
        is_kicked: false,
        spell_identity: None,
        face_up_creature: None,
        is_equip_ability: false,
        ability_source_colors_known: false,
        has_equipment_subtype: false,
        creature_types: CreatureTypes::EMPTY,
        subtype_count: 0,
        subtype_hashes: [0; MAX_SPELL_SUBTYPES],
    };

    pub fn spell(
        types: impl IntoIterator<Item = CardType>,
        colors: impl IntoIterator<Item = ManaColor>,
        origin: Zone,
        requires_snow: bool,
    ) -> Self {
        let card_types = types.into_iter().fold(0u16, |acc, kind| acc | card_type_bit(kind));
        let colors = colors.into_iter().fold(0u8, |acc, color| acc | mana_color_bit(color));
        Self {
            purpose: SpendPurpose::Spell,
            card_types,
            colors,
            origin_zone: Some(zone_bit(origin)),
            requires_snow,
            is_kicked: false,
            spell_identity: None,
            face_up_creature: None,
            is_equip_ability: false,
            ability_source_colors_known: false,
            has_equipment_subtype: false,
            creature_types: CreatureTypes::EMPTY,
            subtype_count: 0,
            subtype_hashes: [0; MAX_SPELL_SUBTYPES],
        }
    }

    pub fn activated_ability(types: impl IntoIterator<Item = CardType>) -> Self {
        let card_types = types
            .into_iter()
            .fold(0u16, |acc, kind| acc | card_type_bit(kind));
        Self {
            purpose: SpendPurpose::ActivatedAbility,
            card_types,
            colors: 0,
            origin_zone: None,
            requires_snow: false,
            is_kicked: false,
            spell_identity: None,
            face_up_creature: None,
            is_equip_ability: false,
            ability_source_colors_known: false,
            has_equipment_subtype: false,
            creature_types: CreatureTypes::EMPTY,
            subtype_count: 0,
            subtype_hashes: [0; MAX_SPELL_SUBTYPES],
        }
    }

    pub fn with_activation_zone(mut self, zone: Zone) -> Self {
        self.origin_zone = Some(zone_bit(zone));
        self
    }

    pub fn with_spell_identity(
        mut self,
        legendary: bool,
        has_devoid: bool,
        owned_by_caster: bool,
    ) -> Self {
        self.spell_identity = Some(SpellSpendIdentity {
            legendary, has_devoid, owned_by_caster,
            facedown: false, mana_value: None, printed_x: false, own_commander: false,
        });
        self
    }

    pub fn with_prospective_cast(
        mut self,
        face_down: bool,
        mana_value: Option<u32>,
        printed_x: bool,
    ) -> Self {
        if let Some(identity) = self.spell_identity.as_mut() {
            identity.facedown = face_down;
            identity.mana_value = if face_down { None } else { mana_value };
            identity.printed_x = !face_down && printed_x;
        }
        self
    }

    pub fn with_own_commander(mut self, own_commander: bool) -> Self {
        if let Some(identity) = self.spell_identity.as_mut() {
            identity.own_commander = own_commander;
        }
        self
    }

    pub fn for_turn_face_up(is_creature: bool) -> Self {
        Self { face_up_creature: Some(is_creature), ..Self::SPECIAL_ACTION }
    }

    pub fn with_activation_spend_facts(
        mut self,
        colors: Option<&[ManaColor]>,
        is_equip: bool,
    ) -> Self {
        self.ability_source_colors_known = colors.is_some();
        if let Some(colors) = colors {
            self.colors = colors.iter().copied().fold(0, |mask, color| mask | mana_color_bit(color));
        }
        self.is_equip_ability = is_equip;
        self
    }

    pub const fn with_kicked(mut self, is_kicked: bool) -> Self {
        self.is_kicked = is_kicked;
        self
    }

    pub fn with_all_creature_types(mut self, all_types: bool) -> Self {
        if all_types {
            self.creature_types = CreatureTypes::ALL;
        }
        self
    }

    pub fn with_subtypes<'a>(
        mut self,
        subtypes: impl IntoIterator<Item = &'a str>,
    ) -> Self {
        let mut count = 0usize;
        let mut hashes = [0u64; MAX_SPELL_SUBTYPES];
        for subtype in subtypes {
            self.creature_types.insert(subtype);
            self.has_equipment_subtype |= subtype.eq_ignore_ascii_case("equipment");
            if subtype.trim().is_empty() {
                continue;
            }
            let hash = normalized_subtype_hash(subtype);
            if hashes[..count].contains(&hash) {
                continue;
            }
            if count == MAX_SPELL_SUBTYPES {
                continue;
            }
            hashes[count] = hash;
            count += 1;
        }
        hashes[..count].sort_unstable();
        self.subtype_count = count as u8;
        self.subtype_hashes = hashes;
        self
    }

    pub const fn allows_creature_only(self) -> bool {
        matches!(self.purpose, SpendPurpose::Spell)
            && (self.card_types & card_type_bit(CardType::Creature)) != 0
    }

    pub const fn allows_nonartifact_prohibited(self) -> bool {
        !matches!(self.purpose, SpendPurpose::Spell)
            || (self.card_types & card_type_bit(CardType::Artifact)) != 0
    }

    pub const fn allows_kicked_only(self) -> bool {
        matches!(self.purpose, SpendPurpose::Spell) && self.is_kicked
    }

    fn matches_any_subtype(self, subtypes: &[String]) -> bool {
        if subtypes.iter().any(|subtype| self.creature_types.contains(subtype)) {
            return true;
        }
        if self.subtype_count == 0 || subtypes.is_empty() {
            return false;
        }
        let count = usize::from(self.subtype_count).min(MAX_SPELL_SUBTYPES);
        let hashes = &self.subtype_hashes[..count];
        subtypes.iter().any(|required| {
            !required.trim().is_empty() && hashes.contains(&normalized_subtype_hash(required))
        })
    }

    pub fn allows_spell_subtypes_any(self, subtypes: &[String]) -> bool {
        matches!(self.purpose, SpendPurpose::Spell) && self.matches_any_subtype(subtypes)
    }

    pub fn allows_ability_subtypes_any(self, subtypes: &[String]) -> bool {
        matches!(self.purpose, SpendPurpose::ActivatedAbility)
            && self.matches_any_subtype(subtypes)
    }

    pub fn permits_restriction(&self, restriction: &ManaSpendRestriction) -> bool {
        match restriction {
            ManaSpendRestriction::CreatureSpellOnly => self.allows_creature_only(),
            ManaSpendRestriction::NoncastPayment => !matches!(self.purpose, SpendPurpose::Spell),
            ManaSpendRestriction::NonartifactSpellProhibited => {
                self.allows_nonartifact_prohibited()
            }
            ManaSpendRestriction::SpellTypesAny(types) => {
                let mask = types
                    .iter()
                    .copied()
                    .fold(0u16, |acc, kind| acc | card_type_bit(kind));
                self.permits(ManaSpendRule::SpellTypesAny(mask))
            }
            ManaSpendRestriction::SpellTypesNone(types) => {
                self.spell_identity.is_some()
                    && matches!(self.purpose, SpendPurpose::Spell)
                    && !types.iter().any(|kind| self.card_types & card_type_bit(*kind) != 0)
            }
            ManaSpendRestriction::LegendarySpell => matches!(self.purpose, SpendPurpose::Spell)
                && self.spell_identity
                .is_some_and(|facts| facts.legendary),
            ManaSpendRestriction::ColorlessSpell => matches!(self.purpose, SpendPurpose::Spell)
                && self.spell_identity.is_some()
                && (self.colors & 0b1_1111) == 0,
            ManaSpendRestriction::MulticoloredSpell => matches!(self.purpose, SpendPurpose::Spell)
                && self.spell_identity.is_some()
                && (self.colors & 0b1_1111).count_ones() >= 2,
            ManaSpendRestriction::DevoidSpell => matches!(self.purpose, SpendPurpose::Spell)
                && self.spell_identity
                .is_some_and(|facts| facts.has_devoid),
            ManaSpendRestriction::SpellFromZone(zone @ (Zone::Graveyard | Zone::Exile)) =>
                self.permits(ManaSpendRule::CastFromZonesAny(zone_bit(*zone))),
            ManaSpendRestriction::SpellFromZone(_) => false,
            ManaSpendRestriction::SpellNotFromHand =>
                matches!(self.purpose, SpendPurpose::Spell)
                    && self.origin_zone.is_some_and(|zone| zone != zone_bit(Zone::Hand)),
            ManaSpendRestriction::SpellOwnedByAnother => matches!(self.purpose, SpendPurpose::Spell)
                && self.spell_identity
                .is_some_and(|facts| !facts.owned_by_caster),
            ManaSpendRestriction::ProhibitSpellFromHand =>
                !matches!(self.purpose, SpendPurpose::Spell)
                    || self.origin_zone.is_some_and(|zone| zone != zone_bit(Zone::Hand)),
            ManaSpendRestriction::AbilityAny => {
                self.permits(ManaSpendRule::ActivatedAbilityOnly)
            }
            ManaSpendRestriction::AbilityTypesAny(types)
            | ManaSpendRestriction::BattlefieldAbilityTypesAny(types) => {
                matches!(self.purpose, SpendPurpose::ActivatedAbility)
                    && (!matches!(restriction, ManaSpendRestriction::BattlefieldAbilityTypesAny(_))
                        || self.origin_zone == Some(zone_bit(Zone::Battlefield)))
                    && types.iter().any(|kind| self.card_types & card_type_bit(*kind) != 0)
            }
            ManaSpendRestriction::KickedSpellOnly => self.allows_kicked_only(),
            ManaSpendRestriction::CreatureSpellSubtype(subtype) =>
                self.allows_creature_only() && self.creature_types.contains(subtype),
            ManaSpendRestriction::PlaneswalkerSpellSubtypesAny(subtypes) =>
                (self.card_types & card_type_bit(CardType::Planeswalker)) != 0
                    && self.allows_spell_subtypes_any(subtypes),
            ManaSpendRestriction::SpellSubtypesAny(subtypes) => {
                self.allows_spell_subtypes_any(subtypes) || matches!(self.purpose, SpendPurpose::Spell)
                    && subtypes.iter().any(|subtype| self.creature_types.contains(subtype))
            }
            ManaSpendRestriction::AbilitySubtypesAny(subtypes) => {
                self.allows_ability_subtypes_any(subtypes)
            }
            ManaSpendRestriction::ChosenMonocoloredSpell | ManaSpendRestriction::ChosenCreatureType(_) => false,
            ManaSpendRestriction::BoundCreatureType { rule, subtype } => {
                use crate::game::artifacts::activation::ChosenCreatureTypeSpend as Rule;
                let named = subtype.as_ref().is_some_and(|name| self.creature_types.contains(name));
                let spell = matches!(self.purpose, SpendPurpose::Spell);
                let ability = matches!(self.purpose, SpendPurpose::ActivatedAbility);
                match rule {
                    Rule::CreatureSpell | Rule::CreatureSpellUncounterable =>
                        self.allows_creature_only() && named,
                    Rule::CreatureSpellOrAbility =>
                        named && (self.allows_creature_only() || (ability
                            && self.origin_zone == Some(zone_bit(Zone::Battlefield))
                            && (self.card_types & card_type_bit(CardType::Creature)) != 0)),
                    Rule::SpellOrAbility => named && (spell || ability),
                    Rule::CreatureSpellOrLegendaryCreature =>
                        self.allows_creature_only()
                            && (named || self.spell_identity.is_some_and(|facts| facts.legendary)),
                }
            }
            ManaSpendRestriction::LegendarySpellUncounterable =>
                self.permits_restriction(&ManaSpendRestriction::LegendarySpell),
            ManaSpendRestriction::InstantOrSorceryUncounterable
            | ManaSpendRestriction::CreatureCastRider(_) => true,
            ManaSpendRestriction::FaceUpPermanent =>
                matches!(self.purpose, SpendPurpose::SpecialAction) && self.face_up_creature.is_some(),
            ManaSpendRestriction::FaceDownCastOrCreatureFaceUp =>
                match self.purpose {
                    SpendPurpose::Spell => self.spell_identity.is_some_and(|facts| facts.facedown),
                    SpendPurpose::SpecialAction => self.face_up_creature == Some(true),
                    _ => false,
                },
            ManaSpendRestriction::EquipmentSpellOrEquip =>
                match self.purpose {
                    SpendPurpose::Spell => self.has_equipment_subtype
                        && (self.card_types & card_type_bit(CardType::Artifact)) != 0,
                    SpendPurpose::ActivatedAbility => self.is_equip_ability,
                    _ => false,
                },
            ManaSpendRestriction::ColorlessEldraziSpellOrAbility =>
                (match self.purpose {
                    SpendPurpose::Spell => self.spell_identity.is_some(),
                    SpendPurpose::ActivatedAbility => self.ability_source_colors_known,
                    _ => false,
                }) && (self.colors & 0b1_1111) == 0 && self.creature_types.contains("eldrazi"),
            ManaSpendRestriction::SpellManaValueAtLeastFiveOrPrintedX =>
                matches!(self.purpose, SpendPurpose::Spell)
                    && self.spell_identity.is_some_and(|facts| facts.mana_value.is_some_and(|value| value >= 5) || facts.printed_x),
            ManaSpendRestriction::CreatureSpellManaValueAtLeastFourOrPrintedX =>
                self.allows_creature_only()
                    && self.spell_identity.is_some_and(|facts| facts.mana_value.is_some_and(|value| value >= 4) || facts.printed_x),
            ManaSpendRestriction::OwnCommanderSpell =>
                matches!(self.purpose, SpendPurpose::Spell)
                    && self.spell_identity.is_some_and(|facts| facts.own_commander),
            ManaSpendRestriction::MonocoloredSpellOfColor(color) => {
                matches!(self.purpose, SpendPurpose::Spell)
                    && *color != ManaColor::Colorless
                    && self.colors == mana_color_bit(*color)
            }
            ManaSpendRestriction::AnyOf(restrictions) => {
                restrictions.iter().any(|item| self.permits_restriction(item))
            }
        }
    }

    pub const fn permits(self, rule: ManaSpendRule) -> bool {
        match rule {
            ManaSpendRule::CreatureSpellOnly => self.allows_creature_only(),
            ManaSpendRule::NonartifactSpellProhibited => self.allows_nonartifact_prohibited(),
            ManaSpendRule::SpellTypesAny(mask) => {
                matches!(self.purpose, SpendPurpose::Spell) && (self.card_types & mask) != 0
            }
            ManaSpendRule::SpellColorsAny(mask) => {
                matches!(self.purpose, SpendPurpose::Spell) && (self.colors & mask) != 0
            }
            ManaSpendRule::CastFromZonesAny(mask) => {
                matches!(self.purpose, SpendPurpose::Spell)
                    && matches!(self.origin_zone, Some(origin) if (origin & mask) != 0)
            }
            ManaSpendRule::ActivatedAbilityOnly => {
                matches!(self.purpose, SpendPurpose::ActivatedAbility)
            }
            ManaSpendRule::SnowOnly => self.requires_snow,
        }
    }
}

/// Closed rule set for generalized mana spend restrictions.
#[derive(Clone, Copy, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
pub enum ManaSpendRule {
    CreatureSpellOnly,
    NonartifactSpellProhibited,
    SpellTypesAny(u16),
    SpellColorsAny(u8),
    CastFromZonesAny(u8),
    ActivatedAbilityOnly,
    SnowOnly,
}

impl TryFrom<&ManaSpendRestriction> for ManaSpendRule {
    type Error = &'static str;

    fn try_from(value: &ManaSpendRestriction) -> Result<Self, Self::Error> {
        match value {
            ManaSpendRestriction::CreatureSpellOnly => Ok(Self::CreatureSpellOnly),
            ManaSpendRestriction::NonartifactSpellProhibited => {
                Ok(Self::NonartifactSpellProhibited)
            }
            ManaSpendRestriction::SpellTypesAny(types) => Ok(Self::SpellTypesAny(
                types
                    .iter()
                    .copied()
                    .fold(0u16, |acc, kind| acc | card_type_bit(kind)),
            )),
            ManaSpendRestriction::AbilityAny => Ok(Self::ActivatedAbilityOnly),
            ManaSpendRestriction::SpellFromZone(zone @ (Zone::Graveyard | Zone::Exile)) => {
                Ok(Self::CastFromZonesAny(zone_bit(*zone)))
            }
            ManaSpendRestriction::NoncastPayment
            | ManaSpendRestriction::SpellTypesNone(_)
            | ManaSpendRestriction::LegendarySpell
            | ManaSpendRestriction::ColorlessSpell
            | ManaSpendRestriction::MulticoloredSpell
            | ManaSpendRestriction::DevoidSpell
            | ManaSpendRestriction::SpellFromZone(_)
            | ManaSpendRestriction::SpellNotFromHand
            | ManaSpendRestriction::SpellOwnedByAnother
            | ManaSpendRestriction::ProhibitSpellFromHand
            | ManaSpendRestriction::FaceUpPermanent
            | ManaSpendRestriction::FaceDownCastOrCreatureFaceUp
            | ManaSpendRestriction::EquipmentSpellOrEquip
            | ManaSpendRestriction::ColorlessEldraziSpellOrAbility
            | ManaSpendRestriction::SpellManaValueAtLeastFiveOrPrintedX
            | ManaSpendRestriction::CreatureSpellManaValueAtLeastFourOrPrintedX
            | ManaSpendRestriction::OwnCommanderSpell => Err(
                "restriction needs a complete prospective spell spend context",
            ),
            ManaSpendRestriction::AbilityTypesAny(_)
            | ManaSpendRestriction::BattlefieldAbilityTypesAny(_) => Err(
                "AbilityTypesAny mana restriction is not representable in Copy ManaSpendRule",
            ),
            ManaSpendRestriction::KickedSpellOnly => Err(
                "KickedSpellOnly mana restriction is not representable in Copy ManaSpendRule",
            ),
            ManaSpendRestriction::SpellSubtypesAny(_)
            | ManaSpendRestriction::PlaneswalkerSpellSubtypesAny(_)
            | ManaSpendRestriction::CreatureSpellSubtype(_) => Err(
                "SpellSubtypesAny mana restriction is not representable in Copy ManaSpendRule",
            ),
            ManaSpendRestriction::AbilitySubtypesAny(_) => Err(
                "AbilitySubtypesAny mana restriction is not representable in Copy ManaSpendRule",
            ),
            ManaSpendRestriction::ChosenCreatureType(_)
            | ManaSpendRestriction::BoundCreatureType { .. }
            | ManaSpendRestriction::LegendarySpellUncounterable
            | ManaSpendRestriction::InstantOrSorceryUncounterable
            | ManaSpendRestriction::CreatureCastRider(_)
            | ManaSpendRestriction::ChosenMonocoloredSpell => Err(
                "ChosenMonocoloredSpell mana restriction is not representable in Copy ManaSpendRule",
            ),
            ManaSpendRestriction::MonocoloredSpellOfColor(_) => Err(
                "MonocoloredSpellOfColor mana restriction is not representable in Copy ManaSpendRule",
            ),
            ManaSpendRestriction::AnyOf(_) => {
                Err("AnyOf mana restriction is not representable in Copy ManaSpendRule")
            }
        }
    }
}

impl TryFrom<ManaSpendRestriction> for ManaSpendRule {
    type Error = &'static str;

    fn try_from(value: ManaSpendRestriction) -> Result<Self, Self::Error> {
        Self::try_from(&value)
    }
}

#[derive(Clone, Copy, Debug, Eq, Hash, PartialEq)]
pub enum SpendScope {
    CreatureSpell,
    Other,
    Context(SpendContext),
    ExiledSpellAnyColor(SpendContext),
    ExiledSpellAnyType(SpendContext),
}

impl SpendScope {
    pub fn with_kicked(self, paid: bool) -> Self {
        match self {
            Self::Context(ctx) => Self::Context(ctx.with_kicked(paid)),
            Self::ExiledSpellAnyColor(ctx) => Self::ExiledSpellAnyColor(ctx.with_kicked(paid)),
            Self::ExiledSpellAnyType(ctx) => Self::ExiledSpellAnyType(ctx.with_kicked(paid)),
            _ => self,
        }
    }


    pub const fn context(self) -> SpendContext {
        match self {
            Self::CreatureSpell => SpendContext::CREATURE_SPELL,
            Self::Other => SpendContext::OTHER,
            Self::Context(ctx) | Self::ExiledSpellAnyColor(ctx) | Self::ExiledSpellAnyType(ctx) => ctx,
        }
    }

    pub const fn allows_restricted(self) -> bool {
        self.context().allows_creature_only()
    }

    pub const fn permits_rule(self, rule: ManaSpendRule) -> bool {
        self.context().permits(rule)
    }

    pub fn permits_restriction(self, restriction: &ManaSpendRestriction) -> bool {
        self.context().permits_restriction(restriction)
    }
}

/// Quote-only projection of the one State pool and its attributed restricted
/// and snow units. Snow tiers are tracked separately per restriction class so
/// snow+restricted intersections stay exact without double-counting.
#[derive(Clone, Copy, Debug, Eq, Hash, PartialEq)]
pub struct Funds {
    // A payment window has one purpose. Its eligible restricted units share
    // a selectable tier, while unmatched lots can only satisfy reserve.
    bound_scope: Option<SpendScope>,
    unavailable: Pool,
    total: Pool,
    creature_only: Pool,
    snow_unrestricted: Pool,
    snow_creature_only: Pool,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ScopedSpend {
    pub total: ManaBundle,
    pub creature_only: ManaBundle,
}

impl Funds {
    pub fn ordinary(total: Pool) -> Self {
        Self {
            total,
            bound_scope: None,
            unavailable: [0; 6],
            creature_only: [0; 6],
            snow_unrestricted: [0; 6],
            snow_creature_only: [0; 6],
        }
    }

    pub fn from_pool(total: ManaBundle, creature_only: ManaBundle) -> Result<Self, Error> {
        Self::from_pool_with_snow(total, creature_only, [0; 6], [0; 6])
    }

    pub fn from_pool_with_snow(
        total: ManaBundle,
        creature_only: ManaBundle,
        snow_unrestricted: ManaBundle,
        snow_creature_only: ManaBundle,
    ) -> Result<Self, Error> {
        for color in 0..6 {
            let total_c = total[color];
            let restricted_c = creature_only[color];
            if restricted_c > total_c {
                return Err(Error::new(
                    ErrorCode::InvalidState,
                    "Restricted mana exceeds the actual pool",
                ));
            }
            if snow_creature_only[color] > restricted_c
                || snow_unrestricted[color] > total_c - restricted_c
            {
                return Err(Error::new(
                    ErrorCode::InvalidState,
                    "Snow mana attribution exceeds its corresponding pool tier",
                ));
            }
        }
        Ok(Self {
            total: total.map(i64::from),
            bound_scope: None,
            unavailable: [0; 6],
            creature_only: creature_only.map(i64::from),
            snow_unrestricted: snow_unrestricted.map(i64::from),
            snow_creature_only: snow_creature_only.map(i64::from),
        })
    }

    pub fn bind_scope(
        mut self,
        scope: SpendScope,
        eligible: ManaBundle,
    ) -> Result<Self, Error> {
        for (color, units) in eligible.into_iter().enumerate() {
            let units = i64::from(units);
            if units > self.creature_only[color] || self.snow_creature_only[color] > units {
                return Err(Error::new(ErrorCode::InvalidState, "Invalid eligible mana tier"));
            }
            self.unavailable[color] = self.creature_only[color] - units;
            self.creature_only[color] = units;
        }
        self.bound_scope = Some(scope);
        Ok(self)
    }

    fn allows_tier(self, scope: SpendScope) -> bool {
        self.bound_scope.map_or_else(|| scope.allows_restricted(), |bound| bound == scope)
    }

    pub fn has_eligible_restricted(self, scope: SpendScope) -> bool {
        self.allows_tier(scope) && self.creature_only != [0; 6]
    }

    pub fn total(self) -> Pool {
        self.total
    }

    pub fn has_restricted(self) -> bool {
        self.creature_only != [0; 6] || self.unavailable != [0; 6]
    }

    pub fn snow_total(self) -> Pool {
        std::array::from_fn(|c| self.snow_unrestricted[c] + self.snow_creature_only[c])
    }

    pub fn snow_spendable(self, scope: SpendScope, reserve: Pool) -> Option<Pool> {
        let allow_restricted = self.allows_tier(scope);
        let mut spendable = [0; 6];
        for (color, amount) in spendable.iter_mut().enumerate() {
            let reserve = reserve[color];
            if reserve < 0 || self.total[color] < reserve {
                return None;
            }
            let eligible = if allow_restricted {
                self.snow_unrestricted[color] + self.snow_creature_only[color]
            } else {
                self.snow_unrestricted[color]
            };
            *amount = eligible.min(self.total[color] - reserve);
        }
        Some(spendable)
    }

    fn unrestricted(self, color: usize) -> i64 {
        self.total[color] - self.creature_only[color] - self.unavailable[color]
    }

    /// Add only output actually computed by the shared mana production owner.
    /// The input is paid under the producer activation scope before its output.
    pub fn after(
        self,
        input: Option<ManaColor>,
        lots: impl IntoIterator<Item = (ManaBundle, Option<ManaSpendRestriction>)>,
    ) -> Option<Self> {
        self.after_lots(
            input,
            lots.into_iter()
                .map(|(bundle, restriction)| (bundle, restriction, false)),
        )
    }

    pub fn after_lots(
        mut self,
        input: Option<ManaColor>,
        lots: impl IntoIterator<Item = (ManaBundle, Option<ManaSpendRestriction>, bool)>,
    ) -> Option<Self> {
        if let Some(color) = input {
            let color = color.index();
            let unrestricted = self.unrestricted(color);
            if unrestricted == 0 {
                return None;
            }
            // Prefer consuming non-snow unrestricted units before snow unrestricted
            // units so snow provenance stays preserved whenever feasible.
            if self.snow_unrestricted[color] == unrestricted {
                self.snow_unrestricted[color] -= 1;
            }
            self.total[color] -= 1;
        }
        for (units, restriction, snow) in lots {
            let denied = restriction.as_ref().is_some_and(|rule| {
                self.bound_scope.map_or_else(
                    || *rule != ManaSpendRestriction::CreatureSpellOnly,
                    |scope| !scope.permits_restriction(rule),
                )
            });
            for (color, amount) in units.into_iter().enumerate() {
                let amount = i64::from(amount);
                self.total[color] = self.total[color].checked_add(amount)?;
                if self.total[color] > i64::from(u32::MAX) {
                    return None;
                }
                if denied {
                    self.unavailable[color] += amount;
                } else if restriction.is_some() {
                    self.creature_only[color] += amount;
                    if snow {
                        self.snow_creature_only[color] += amount;
                    }
                } else if snow {
                    self.snow_unrestricted[color] += amount;
                }
            }
        }
        Some(self)
    }

    /// Reserve is an exact aggregate to keep. An ineligible lot may be left
    /// to meet reserve, but it cannot contribute to the cost itself.
    pub fn spendable(self, scope: SpendScope, reserve: Pool) -> Option<Pool> {
        let ctx = scope.context();
        let allow_restricted = self.allows_tier(scope);
        let mut spendable = [0; 6];
        for (color, amount) in spendable.iter_mut().enumerate() {
            let reserve = reserve[color];
            if reserve < 0 || self.total[color] < reserve {
                return None;
            }
            let eligible = if ctx.requires_snow {
                if allow_restricted {
                    self.snow_unrestricted[color] + self.snow_creature_only[color]
                } else {
                    self.snow_unrestricted[color]
                }
            } else if allow_restricted {
                self.total[color] - self.unavailable[color]
            } else {
                self.unrestricted(color)
            };
            *amount = eligible.min(self.total[color] - reserve);
        }
        Some(spendable)
    }

    /// Evaluate spendable units for an explicit general mana spend rule
    /// layered on top of the active `SpendScope`.
    pub fn spendable_for_rule(
        self,
        scope: SpendScope,
        rule: ManaSpendRule,
        reserve: Pool,
    ) -> Option<Pool> {
        if !scope.permits_rule(rule) {
            return Some([0; 6]);
        }
        self.spendable(scope, reserve)
    }

    pub fn satisfies(self, scope: SpendScope, demand: SolverDemand) -> bool {
        self.spendable(scope, demand.reserve).is_some_and(|pool| {
            SolverDemand {
                reserve: [0; 6],
                ..demand
            }
            .satisfied_by(pool)
        })
    }

    pub fn satisfies_with_snow(
        self,
        scope: SpendScope,
        demand: SolverDemand,
        snow_required: i64,
    ) -> bool {
        if snow_required < 0 {
            return false;
        }
        if snow_required == 0 {
            return self.satisfies(scope, demand);
        }
        let Some(pool) = self.spendable(scope, demand.reserve) else {
            return false;
        };
        let Some(snow_pool) = self.snow_spendable(scope, demand.reserve) else {
            return false;
        };
        SolverDemand {
            reserve: [0; 6],
            ..demand
        }
        .satisfied_by_with_snow(pool, snow_pool, snow_required)
    }

    /// Allocate exact authenticated snow units from the surplus above `fixed`
    /// colored requirements without stealing from fixed colored pips.
    pub fn allocate_snow(
        self,
        scope: SpendScope,
        spent: Pool,
        reserve: Pool,
        chosen: [Option<u32>; 6],
        fixed: Pool,
        snow_required: i64,
    ) -> Option<(ScopedSpend, ManaBundle, ManaBundle)> {
        if snow_required < 0 {
            return None;
        }
        let allocation = self.allocate(scope, spent, reserve, chosen)?;
        if scope.context().requires_snow {
            let total_spent: i128 = allocation.total.into_iter().map(i128::from).sum();
            if total_spent < i128::from(snow_required) {
                return None;
            }
            let snow_restricted = allocation.creature_only;
            let snow_ordinary = std::array::from_fn(|c| {
                allocation.total[c].saturating_sub(snow_restricted[c])
            });
            return Some((allocation, snow_ordinary, snow_restricted));
        }
        if snow_required == 0 {
            return Some((allocation, [0; 6], [0; 6]));
        }
        let mut extra_rem = [0i64; 6];
        for color in 0..6 {
            let extra = spent[color].checked_sub(fixed[color])?;
            if extra < 0 {
                return None;
            }
            extra_rem[color] = extra;
        }
        let mut remaining = snow_required;
        let mut snow_ordinary = [0u32; 6];
        let mut snow_restricted = [0u32; 6];
        // Prefer drawing snow units from unrestricted spent surplus first,
        // preserving restricted snow provenance when feasible.
        for color in [5, 0, 1, 2, 3, 4] {
            if remaining == 0 {
                break;
            }
            let ord_spent =
                i64::from(allocation.total[color].saturating_sub(allocation.creature_only[color]));
            let cap = ord_spent
                .min(self.snow_unrestricted[color])
                .min(extra_rem[color]);
            let take = remaining.min(cap);
            snow_ordinary[color] = u32::try_from(take).ok()?;
            extra_rem[color] -= take;
            remaining -= take;
        }
        for color in [5, 0, 1, 2, 3, 4] {
            if remaining == 0 {
                break;
            }
            let res_spent = i64::from(allocation.creature_only[color]);
            let cap = res_spent
                .min(self.snow_creature_only[color])
                .min(extra_rem[color]);
            let take = remaining.min(cap);
            snow_restricted[color] = u32::try_from(take).ok()?;
            extra_rem[color] -= take;
            remaining -= take;
        }
        if remaining != 0 {
            return None;
        }
        Some((allocation, snow_ordinary, snow_restricted))
    }

    pub fn restricted_range(
        self,
        scope: SpendScope,
        color: usize,
        spent: i64,
    ) -> Option<(u32, u32)> {
        if spent < 0 {
            return None;
        }
        let ctx = scope.context();
        let (unrestricted, ceiling) = if ctx.requires_snow {
            (
                self.snow_unrestricted[color],
                if self.allows_tier(scope) {
                    self.snow_creature_only[color]
                } else {
                    0
                },
            )
        } else {
            (
                self.unrestricted(color),
                if self.allows_tier(scope) {
                    self.creature_only[color]
                } else {
                    0
                },
            )
        };
        let min = (spent - unrestricted).max(0);
        let max = spent.min(ceiling);
        if min > max {
            return None;
        }
        Some((u32::try_from(min).ok()?, u32::try_from(max).ok()?))
    }

    /// Leave the authoritative retirement of eligible lots to State.
    /// Default to spending eligible restricted units first, while explicit
    /// class counts preserve either spendable tier when the proof allows it.
    pub fn allocate(
        self,
        scope: SpendScope,
        spent: Pool,
        reserve: Pool,
        chosen: [Option<u32>; 6],
    ) -> Option<ScopedSpend> {
        let allowed = self.spendable(scope, reserve)?;
        let mut total = [0; 6];
        let mut creature_only = [0; 6];
        for color in 0..6 {
            let amount = spent[color];
            if amount < 0 || amount > allowed[color] {
                return None;
            }
            let (min, max) = self.restricted_range(scope, color, amount)?;
            let restricted = chosen[color].unwrap_or(max);
            if !(min..=max).contains(&restricted) {
                return None;
            }
            total[color] = u32::try_from(amount).ok()?;
            creature_only[color] = restricted;
        }
        Some(ScopedSpend {
            total,
            creature_only,
        })
    }
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;

    const GREEN: usize = 4;
    const GREEN_UNIT: ManaBundle = [0, 0, 0, 0, 1, 0];
    const GREEN_I64: Pool = [0, 0, 0, 0, 1, 0];
    const SIMIC: ManaBundle = [0, 1, 0, 0, 1, 0];

    #[test]
    fn closed_restricted_stock_distinguishes_creature_value_printed_x_and_own_commander() {
        use crate::game::artifacts::ManaSpendRestriction::*;
        let creature = SpendContext::spell([CardType::Creature], [], Zone::Hand, false)
            .with_spell_identity(false,false,true);
        assert!(!creature.with_prospective_cast(false,Some(3),false)
            .permits_restriction(&CreatureSpellManaValueAtLeastFourOrPrintedX));
        assert!(creature.with_prospective_cast(false,Some(4),false)
            .permits_restriction(&CreatureSpellManaValueAtLeastFourOrPrintedX));
        assert!(creature.with_prospective_cast(false,Some(1),true)
            .permits_restriction(&CreatureSpellManaValueAtLeastFourOrPrintedX));
        assert!(!creature.with_prospective_cast(true,Some(8),true)
            .permits_restriction(&CreatureSpellManaValueAtLeastFourOrPrintedX));
        let sorcery = SpendContext::spell([CardType::Sorcery],[],Zone::Hand,false)
            .with_spell_identity(false,false,true).with_prospective_cast(false,Some(7),true);
        assert!(!sorcery.permits_restriction(&CreatureSpellManaValueAtLeastFourOrPrintedX));
        assert!(sorcery.permits_restriction(&SpellTypesNone(vec![CardType::Creature])));
        assert!(!creature.permits_restriction(&OwnCommanderSpell));
        assert!(creature.with_own_commander(true).permits_restriction(&OwnCommanderSpell));
        assert!(!SpendContext::activated_ability([CardType::Creature]).with_own_commander(true)
            .permits_restriction(&OwnCommanderSpell));
        assert!(creature.with_all_creature_types(true)
            .permits_restriction(&SpellSubtypesAny(vec!["dragon".into()])));
    }

    #[test]
    fn restricted_spend_uses_frozen_cast_form_and_exact_ability_kind() {
        use crate::game::artifacts::ManaSpendRestriction::*;
        let source = SpendContext::activated_ability([CardType::Creature])
            .with_subtypes(["Eldrazi"]).with_activation_spend_facts(Some(&[]), false);
        let green = source.with_activation_spend_facts(Some(&[ManaColor::Green]), false);
        let spell = SpendContext::spell([CardType::Creature], [], Zone::Hand, false)
            .with_spell_identity(false, false, true);
        let facedown = spell.with_prospective_cast(true, Some(7), true);
        let x = spell.with_prospective_cast(false, Some(1), true);
        let five = spell.with_prospective_cast(false, Some(5), false);
        let four = spell.with_prospective_cast(false, Some(4), false);
        let equipment = SpendContext::spell([CardType::Artifact], [], Zone::Hand, false)
            .with_subtypes(["Equipment"]);
        let equip = SpendContext::activated_ability([CardType::Artifact])
            .with_activation_spend_facts(Some(&[]), true);
        assert!(facedown.permits_restriction(&FaceDownCastOrCreatureFaceUp));
        assert!(!facedown.permits_restriction(&SpellManaValueAtLeastFiveOrPrintedX));
        assert!(x.permits_restriction(&SpellManaValueAtLeastFiveOrPrintedX));
        assert!(five.permits_restriction(&SpellManaValueAtLeastFiveOrPrintedX));
        assert!(!four.permits_restriction(&SpellManaValueAtLeastFiveOrPrintedX));
        assert!(!spell.permits_restriction(&FaceDownCastOrCreatureFaceUp));
        assert!(SpendContext::for_turn_face_up(true).permits_restriction(&FaceDownCastOrCreatureFaceUp));
        assert!(!SpendContext::for_turn_face_up(false).permits_restriction(&FaceDownCastOrCreatureFaceUp));
        assert!(SpendContext::for_turn_face_up(false).permits_restriction(&FaceUpPermanent));
        assert!(!SpendContext::SPECIAL_ACTION.permits_restriction(&FaceUpPermanent));
        assert!(equipment.permits_restriction(&EquipmentSpellOrEquip));
        assert!(equip.permits_restriction(&EquipmentSpellOrEquip));
        assert!(!SpendContext::activated_ability([CardType::Artifact]).with_subtypes(["Equipment"])
            .permits_restriction(&EquipmentSpellOrEquip));
        assert!(source.permits_restriction(&ColorlessEldraziSpellOrAbility));
        assert!(!green.permits_restriction(&ColorlessEldraziSpellOrAbility));
        assert!(!spell.permits_restriction(&ColorlessEldraziSpellOrAbility));
        assert!(spell.with_subtypes(["Eldrazi"]).permits_restriction(&ColorlessEldraziSpellOrAbility));
    }

    #[test]
    fn bound_creature_spend_uses_chosen_subtype_and_the_correct_action_role() {
        use crate::game::artifacts::activation::ChosenCreatureTypeSpend as Rule;
        let actor_spell = SpendContext::spell([CardType::Creature], [], Zone::Hand, false)
            .with_spell_identity(false, false, true).with_subtypes(["Wizard"]);
        let kindred_spell = SpendContext::spell([CardType::Kindred, CardType::Instant], [], Zone::Hand, false)
            .with_spell_identity(false, false, true).with_subtypes(["Wizard"]);
        let cycling = SpendContext::activated_ability([CardType::Creature])
            .with_activation_zone(Zone::Hand).with_subtypes(["Wizard"]);
        let permanent = cycling.with_activation_zone(Zone::Battlefield);
        let bound = |rule| ManaSpendRestriction::BoundCreatureType { rule, subtype: Some("wizard".into()) };
        assert!(actor_spell.permits_restriction(&bound(Rule::CreatureSpellUncounterable)));
        assert!(!actor_spell.permits_restriction(&ManaSpendRestriction::ChosenCreatureType(Rule::CreatureSpell)));
        assert!(!kindred_spell.permits_restriction(&bound(Rule::CreatureSpell)));
        assert!(kindred_spell.permits_restriction(&bound(Rule::SpellOrAbility)));
        assert!(!cycling.permits_restriction(&bound(Rule::CreatureSpellOrAbility)));
        assert!(cycling.permits_restriction(&bound(Rule::SpellOrAbility)));
        assert!(permanent.permits_restriction(&bound(Rule::CreatureSpellOrAbility)));
        assert!(!actor_spell.permits_restriction(&ManaSpendRestriction::BoundCreatureType {
            rule: Rule::CreatureSpell, subtype: None,
        }));
        assert!(actor_spell.with_spell_identity(true, false, true)
            .permits_restriction(&ManaSpendRestriction::BoundCreatureType {
                rule: Rule::CreatureSpellOrLegendaryCreature, subtype: None,
            }));
    }

    #[test]
    fn spell_spend_authority_requires_the_exact_prospective_identity() {
        use crate::game::artifacts::ManaSpendRestriction::*;
        let front = SpendContext::spell([CardType::Creature], [ManaColor::Green],
            Zone::Hand, false).with_spell_identity(true, false, true);
        let grave = SpendContext::spell([CardType::Artifact], [],
            Zone::Graveyard, false).with_spell_identity(false, false, false);
        let exile = SpendContext::spell([CardType::Sorcery], [ManaColor::Blue, ManaColor::Red],
            Zone::Exile, false).with_spell_identity(false, false, true);
        let devoid = grave.with_spell_identity(false, true, false);
        let dragon = CreatureSpellSubtype("dragon".into());
        let changeling = front.with_all_creature_types(true);
        let typed_dragon = front.with_subtypes([
            "Angel", "Antelope", "Bear", "Cat", "Dog", "Elf", "Fish", "Goblin", "Dragon",
        ]);
        assert!(changeling.permits_restriction(&dragon));
        assert!(typed_dragon.permits_restriction(&dragon));
        assert!(!grave.with_subtypes(["Dragon"]).permits_restriction(&dragon));
        assert!(!front.with_subtypes(["Dragonfly"]).permits_restriction(&dragon));
        assert!(CreatureSpellSubtype("impossible".into()).validate().is_err());
        assert!(front.permits_restriction(&LegendarySpell));
        assert!(!grave.permits_restriction(&LegendarySpell));
        assert!(grave.permits_restriction(&ColorlessSpell));
        assert!(!grave.permits_restriction(&DevoidSpell));
        assert!(devoid.permits_restriction(&DevoidSpell));
        assert!(exile.permits_restriction(&MulticoloredSpell));
        assert!(!front.permits_restriction(&MulticoloredSpell));
        assert!(grave.permits_restriction(&SpellFromZone(Zone::Graveyard)));
        assert!(!exile.permits_restriction(&SpellFromZone(Zone::Graveyard)));
        assert!(!exile.permits_restriction(&SpellOwnedByAnother));
        assert!(grave.permits_restriction(&SpellOwnedByAnother));
        assert!(exile.permits_restriction(&SpellTypesNone(vec![CardType::Creature])));
        assert!(!front.permits_restriction(&ProhibitSpellFromHand));
        assert!(grave.permits_restriction(&ProhibitSpellFromHand));
        assert!(SpendContext::OTHER.permits_restriction(&ProhibitSpellFromHand));
        assert!(!SpendContext::OTHER.permits_restriction(&ColorlessSpell));
        assert!(!SpendContext::CREATURE_SPELL.permits_restriction(&SpellNotFromHand));
        let creature_activation = SpendContext::activated_ability([CardType::Creature]);
        let restricted = BattlefieldAbilityTypesAny(vec![CardType::Creature]);
        assert!(creature_activation.with_activation_zone(Zone::Battlefield)
            .permits_restriction(&restricted));
        assert!(!creature_activation.with_activation_zone(Zone::Graveyard)
            .permits_restriction(&restricted));
        assert!(!front.permits_restriction(&KickedSpellOnly));
        assert!(front.with_kicked(true).permits_restriction(&KickedSpellOnly));
        assert!(SpellFromZone(Zone::Hand).validate().is_err());
        assert!(SpellTypesNone(vec![]).validate().is_err());
    }

    #[test]
    fn same_color_mana_preserves_scope_snow_and_reserve_for_funding_steps() {
        let rule = ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::SpellSubtypesAny(vec!["dragon".into()]),
            ManaSpendRestriction::AbilitySubtypesAny(vec!["dragon".into()]),
        ]);
        let spell = SpendContext::spell([CardType::Creature], [], Zone::Hand, false);
        let ability = SpendContext::activated_ability([CardType::Creature]);
        for (context, legal) in [
            (spell.with_subtypes(["dragon"]), true),
            (spell.with_subtypes(["elf"]), false),
            (ability.with_subtypes(["dragon"]), true),
            (ability.with_subtypes(["elf"]), false),
            (SpendContext::RESOLUTION, false),
        ] {
            let scope = SpendScope::Context(context);
            let funds = Funds::ordinary(GREEN_I64).bind_scope(scope, [0; 6]).unwrap()
                .after_lots(None, [(GREEN_UNIT, Some(rule.clone()), true)]).unwrap();
            assert_eq!(funds.total()[GREEN], 2);
            assert_eq!(funds.spendable(scope, [0; 6]).unwrap()[GREEN], if legal { 2 } else { 1 });
            assert_eq!(funds.snow_spendable(scope, [0; 6]).unwrap()[GREEN], i64::from(legal));
            assert_eq!(funds.spendable(scope, GREEN_I64).unwrap()[GREEN], 1);
            let mut explicit = [None; 6];
            explicit[GREEN] = Some(1);
            assert_eq!(funds.allocate(scope, GREEN_I64, [0; 6], explicit).is_some(), legal);
        }
    }

    #[test]
    fn creature_only_output_is_not_the_seed_of_a_paid_mana_activation() {
        let funds = Funds::from_pool(GREEN_UNIT, GREEN_UNIT).unwrap();
        let demand = SolverDemand {
            fixed: GREEN_I64,
            generic: 0,
            reserve: [0; 6],
        };
        assert!(funds.satisfies(SpendScope::CreatureSpell, demand));
        assert!(!funds.satisfies(SpendScope::Other, demand));
        assert!(
            funds
                .after(Some(ManaColor::Green), [(SIMIC, None)])
                .is_none()
        );
        let funded = funds.after(None, [(GREEN_UNIT, None)]).unwrap();
        let filtered = funded
            .after(Some(ManaColor::Green), [(SIMIC, None)])
            .unwrap();
        assert_eq!(
            filtered.spendable(SpendScope::Other, [0; 6]),
            Some(SIMIC.map(i64::from))
        );
        assert!(filtered.has_restricted());
    }

    #[test]
    fn choose_exact_tier_preserves_the_other_mana_without_changing_total_spend() {
        let funds = Funds::from_pool([0, 0, 0, 0, 2, 0], GREEN_UNIT).unwrap();
        let auto = funds
            .allocate(SpendScope::CreatureSpell, GREEN_I64, GREEN_I64, [None; 6])
            .unwrap();
        assert_eq!(auto.creature_only, GREEN_UNIT);
        let mut manual = [None; 6];
        manual[GREEN] = Some(0);
        let paid = funds
            .allocate(SpendScope::CreatureSpell, GREEN_I64, GREEN_I64, manual)
            .unwrap();
        assert_eq!(paid.total, auto.total);
        assert_eq!(paid.creature_only, [0; 6]);
        manual[GREEN] = Some(1);
        assert!(
            funds
                .allocate(SpendScope::Other, GREEN_I64, GREEN_I64, manual)
                .is_none()
        );
    }

    #[test]
    fn spend_context_evaluates_type_color_origin_ability_and_snow_rules() {
        let red_graveyard_creature = SpendScope::Context(SpendContext::spell(
            [CardType::Creature],
            [ManaColor::Red],
            Zone::Graveyard,
            false,
        ));
        assert!(red_graveyard_creature.allows_restricted());
        assert!(red_graveyard_creature.permits_rule(ManaSpendRule::CreatureSpellOnly));
        assert!(
            red_graveyard_creature
                .permits_rule(ManaSpendRule::SpellTypesAny(card_type_bit(CardType::Creature)))
        );
        assert!(
            !red_graveyard_creature
                .permits_rule(ManaSpendRule::SpellTypesAny(card_type_bit(CardType::Instant)))
        );
        assert!(
            red_graveyard_creature
                .permits_rule(ManaSpendRule::SpellColorsAny(mana_color_bit(ManaColor::Red)))
        );
        assert!(
            !red_graveyard_creature
                .permits_rule(ManaSpendRule::SpellColorsAny(mana_color_bit(ManaColor::Blue)))
        );
        assert!(
            red_graveyard_creature
                .permits_rule(ManaSpendRule::CastFromZonesAny(zone_bit(Zone::Graveyard)))
        );
        assert!(
            !red_graveyard_creature
                .permits_rule(ManaSpendRule::CastFromZonesAny(zone_bit(Zone::Hand)))
        );
        assert!(!red_graveyard_creature.permits_rule(ManaSpendRule::ActivatedAbilityOnly));
        assert!(!red_graveyard_creature.permits_rule(ManaSpendRule::SnowOnly));

        let ability_scope = SpendScope::Context(SpendContext::OTHER);
        assert!(ability_scope.permits_rule(ManaSpendRule::ActivatedAbilityOnly));
        assert!(!ability_scope.permits_rule(ManaSpendRule::CreatureSpellOnly));
        assert!(!ability_scope.permits_rule(ManaSpendRule::SpellColorsAny(0xff)));
    }

    #[test]
    fn snow_and_creature_only_tiers_stay_exact_under_intersection() {
        let funds =
            Funds::from_pool_with_snow([0, 0, 0, 0, 2, 0], GREEN_UNIT, [0; 6], GREEN_UNIT).unwrap();
        let snow_creature = SpendScope::Context(SpendContext::spell(
            [CardType::Creature],
            [ManaColor::Green],
            Zone::Hand,
            true,
        ));
        let snow_sorcery = SpendScope::Context(SpendContext::spell(
            [CardType::Sorcery],
            [ManaColor::Green],
            Zone::Hand,
            true,
        ));
        assert_eq!(funds.spendable(snow_creature, [0; 6]), Some(GREEN_I64));
        assert_eq!(funds.spendable(snow_sorcery, [0; 6]), Some([0; 6]));
        assert_eq!(
            funds.restricted_range(snow_creature, GREEN, 1),
            Some((1, 1))
        );
        assert!(
            funds
                .spendable_for_rule(
                    snow_creature,
                    ManaSpendRule::SpellTypesAny(card_type_bit(CardType::Creature)),
                    [0; 6],
                )
                .is_some_and(|pool| pool == GREEN_I64)
        );
        assert_eq!(
            funds.spendable_for_rule(
                snow_creature,
                ManaSpendRule::SpellTypesAny(card_type_bit(CardType::Artifact)),
                [0; 6],
            ),
            Some([0; 6])
        );
        // Producing a non-snow unrestricted unit lets a paid mana input consume
        // the non-snow unit without destroying snow attribution.
        let with_non_snow = Funds::from_pool_with_snow(
            [0, 0, 0, 0, 2, 0],
            [0; 6],
            GREEN_UNIT,
            [0; 6],
        )
        .unwrap();
        let after = with_non_snow
            .after_lots(Some(ManaColor::Green), [(SIMIC, None, false)])
            .unwrap();
        assert_eq!(after.snow_total(), GREEN_I64);
    }

    #[test]
    fn spell_types_any_restriction_matches_geosurge_and_paintmage() {
        let geosurge =
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Artifact, CardType::Creature]);
        let paintmage =
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Instant, CardType::Sorcery]);

        let artifact = SpendScope::Context(SpendContext::spell(
            [CardType::Artifact],
            [],
            Zone::Hand,
            false,
        ));
        let creature = SpendScope::Context(SpendContext::spell(
            [CardType::Creature],
            [ManaColor::Red],
            Zone::Hand,
            false,
        ));
        let instant = SpendScope::Context(SpendContext::spell(
            [CardType::Instant],
            [ManaColor::Blue],
            Zone::Hand,
            false,
        ));
        let sorcery = SpendScope::Context(SpendContext::spell(
            [CardType::Sorcery],
            [ManaColor::Red],
            Zone::Hand,
            false,
        ));
        let enchantment = SpendScope::Context(SpendContext::spell(
            [CardType::Enchantment],
            [],
            Zone::Hand,
            false,
        ));
        let ability = SpendScope::Context(SpendContext::OTHER);

        assert!(artifact.permits_restriction(&geosurge));
        assert!(creature.permits_restriction(&geosurge));
        assert!(!instant.permits_restriction(&geosurge));
        assert!(!sorcery.permits_restriction(&geosurge));
        assert!(!enchantment.permits_restriction(&geosurge));
        assert!(!ability.permits_restriction(&geosurge));

        assert!(instant.permits_restriction(&paintmage));
        assert!(sorcery.permits_restriction(&paintmage));
        assert!(!artifact.permits_restriction(&paintmage));
        assert!(!creature.permits_restriction(&paintmage));
        assert!(!enchantment.permits_restriction(&paintmage));
        assert!(!ability.permits_restriction(&paintmage));

        assert_eq!(
            ManaSpendRule::try_from(geosurge),
            Ok(ManaSpendRule::SpellTypesAny(
                card_type_bit(CardType::Artifact) | card_type_bit(CardType::Creature)
            ))
        );
        assert_eq!(
            ManaSpendRule::try_from(paintmage),
            Ok(ManaSpendRule::SpellTypesAny(
                card_type_bit(CardType::Instant) | card_type_bit(CardType::Sorcery)
            ))
        );
    }

    #[test]
    fn any_of_and_new_leaf_restrictions_evaluate_safely() {
        let ability_or_creature = ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::CreatureSpellOnly,
            ManaSpendRestriction::AbilityAny,
        ]);
        let creature = SpendContext::spell([CardType::Creature], [], Zone::Hand, false);
        let instant = SpendContext::spell([CardType::Instant], [], Zone::Hand, false);
        let ability = SpendContext::OTHER;

        assert!(creature.permits_restriction(&ability_or_creature));
        assert!(ability.permits_restriction(&ability_or_creature));
        assert!(!instant.permits_restriction(&ability_or_creature));

        assert!(ability.permits_restriction(&ManaSpendRestriction::AbilityAny));
        assert!(!creature.permits_restriction(&ManaSpendRestriction::AbilityAny));

        assert!(!creature.permits_restriction(&ManaSpendRestriction::KickedSpellOnly));
        assert!(
            !creature.permits_restriction(&ManaSpendRestriction::SpellSubtypesAny(vec![
                "elf".to_string()
            ]))
        );

        let kicked_elf = creature.with_kicked(true).with_subtypes(["Elf", "Druid"]);
        let kicked_ability = ability.with_kicked(true).with_subtypes(["elf"]);
        assert!(kicked_elf.permits_restriction(&ManaSpendRestriction::KickedSpellOnly));
        assert!(!kicked_ability.permits_restriction(&ManaSpendRestriction::KickedSpellOnly));
        assert!(kicked_elf.permits_restriction(&ManaSpendRestriction::SpellSubtypesAny(vec![
            "elf".to_string()
        ])));
        assert!(!kicked_elf.permits_restriction(&ManaSpendRestriction::SpellSubtypesAny(vec![
            "goblin".to_string()
        ])));
        assert!(!kicked_ability.permits_restriction(&ManaSpendRestriction::SpellSubtypesAny(vec![
            "elf".to_string()
        ])));

        assert_eq!(
            ManaSpendRule::try_from(ManaSpendRestriction::AbilityAny),
            Ok(ManaSpendRule::ActivatedAbilityOnly)
        );
        assert!(ManaSpendRule::try_from(ManaSpendRestriction::KickedSpellOnly).is_err());
        assert!(
            ManaSpendRule::try_from(ManaSpendRestriction::SpellSubtypesAny(vec![
                "elf".to_string()
            ]))
            .is_err()
        );
        assert!(ManaSpendRule::try_from(ability_or_creature).is_err());
    }

    #[test]
    fn ability_types_any_and_artifact_union_evaluate_strictly() {
        let ability_artifact = ManaSpendRestriction::AbilityTypesAny(vec![CardType::Artifact]);
        let cargo_ship = ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Artifact]),
            ManaSpendRestriction::AbilityTypesAny(vec![CardType::Artifact]),
        ]);

        let artifact_spell = SpendContext::spell([CardType::Artifact], [], Zone::Hand, false);
        let creature_spell = SpendContext::spell([CardType::Creature], [], Zone::Hand, false);
        let artifact_ability = SpendContext::activated_ability([CardType::Artifact]);
        let artifact_creature_ability =
            SpendContext::activated_ability([CardType::Artifact, CardType::Creature]);
        let creature_ability = SpendContext::activated_ability([CardType::Creature]);
        let unknown_ability = SpendContext::OTHER;
        let resolution = SpendContext::RESOLUTION;

        // AbilityTypesAny([Artifact]) accepts only activated abilities of artifact sources.
        assert!(artifact_ability.permits_restriction(&ability_artifact));
        assert!(artifact_creature_ability.permits_restriction(&ability_artifact));
        assert!(!creature_ability.permits_restriction(&ability_artifact));
        assert!(!unknown_ability.permits_restriction(&ability_artifact));
        assert!(!artifact_spell.permits_restriction(&ability_artifact));
        assert!(!creature_spell.permits_restriction(&ability_artifact));
        assert!(!resolution.permits_restriction(&ability_artifact));

        // Cargo Ship / Oaken Siren union: artifact spell OR ability of an artifact.
        assert!(artifact_spell.permits_restriction(&cargo_ship));
        assert!(artifact_ability.permits_restriction(&cargo_ship));
        assert!(artifact_creature_ability.permits_restriction(&cargo_ship));
        assert!(!creature_spell.permits_restriction(&cargo_ship));
        assert!(!creature_ability.permits_restriction(&cargo_ship));
        assert!(!unknown_ability.permits_restriction(&cargo_ship));
        assert!(!resolution.permits_restriction(&cargo_ship));

        assert!(ManaSpendRule::try_from(ability_artifact).is_err());
        assert!(ManaSpendRule::try_from(cargo_ship).is_err());
    }

    #[test]
    fn planeswalker_subtype_mana_and_elemental_mana_have_distinct_spell_roles() {
        let restriction = ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::PlaneswalkerSpellSubtypesAny(vec!["chandra".into()]),
            ManaSpendRestriction::SpellSubtypesAny(vec!["elemental".into()]),
        ]);
        let spell = |types| SpendContext::spell([types], [], Zone::Hand, false);
        assert!(spell(CardType::Planeswalker).with_subtypes(["Chandra"]).permits_restriction(&restriction));
        assert!(!spell(CardType::Creature).with_subtypes(["Chandra"]).permits_restriction(&restriction));
        assert!(spell(CardType::Creature).with_subtypes(["Elemental"]).permits_restriction(&restriction));
        assert!(spell(CardType::Creature).with_all_creature_types(true).permits_restriction(&restriction));
        assert!(!SpendContext::activated_ability([CardType::Creature])
            .with_subtypes(["Elemental"]).permits_restriction(&restriction));
        let rider = ManaSpendRestriction::CreatureCastRider(
            crate::game::artifacts::activation::CreatureCastManaRider::TemporaryHaste);
        assert!(spell(CardType::Instant).permits_restriction(&rider));
        assert!(SpendContext::activated_ability([CardType::Artifact]).permits_restriction(&rider));
    }

    #[test]
    fn ability_subtypes_any_and_subtype_union_evaluate_strictly() {
        let ability_dragon = ManaSpendRestriction::AbilitySubtypesAny(vec!["dragon".to_string()]);
        let union = ManaSpendRestriction::AnyOf(vec![
            ability_dragon.clone(),
            ManaSpendRestriction::SpellSubtypesAny(vec!["dragon".to_string()]),
        ]);

        let dragon_spell = SpendContext::spell([CardType::Creature], [], Zone::Hand, false)
            .with_subtypes(["Dragon"]);
        let elf_spell = SpendContext::spell([CardType::Creature], [], Zone::Hand, false)
            .with_subtypes(["Elf"]);
        let dragon_ability =
            SpendContext::activated_ability([CardType::Creature]).with_subtypes(["Dragon"]);
        let elf_ability =
            SpendContext::activated_ability([CardType::Creature]).with_subtypes(["Elf"]);

        assert!(dragon_ability.permits_restriction(&ability_dragon));
        assert!(!elf_ability.permits_restriction(&ability_dragon));
        assert!(!dragon_spell.permits_restriction(&ability_dragon));

        assert!(dragon_spell.permits_restriction(&union));
        assert!(dragon_ability.permits_restriction(&union));
        assert!(!elf_spell.permits_restriction(&union));
        assert!(!elf_ability.permits_restriction(&union));
        assert!(!SpendContext::OTHER.permits_restriction(&union));
        assert!(ManaSpendRule::try_from(ability_dragon).is_err());
        assert!(ManaSpendRule::try_from(union).is_err());
    }

    #[test]
    fn noncast_mana_allows_special_actions_and_payments_but_never_casts() {
        let rule=ManaSpendRestriction::NoncastPayment;
        assert!(SpendContext::RESOLUTION.permits_restriction(&rule));
        assert!(SpendContext::SPECIAL_ACTION.permits_restriction(&rule));
        assert!(SpendContext::activated_ability([CardType::Artifact]).permits_restriction(&rule));
        assert!(!SpendContext::spell([CardType::Creature], [], Zone::Hand, false).permits_restriction(&rule));
        assert!(!SpendContext::spell([CardType::Instant], [], Zone::Graveyard, false).permits_restriction(&rule));
    }

    #[test]
    fn monocolored_spell_of_color_restriction_enforces_exact_single_color() {
        let unbound = ManaSpendRestriction::ChosenMonocoloredSpell;
        let red_only = ManaSpendRestriction::MonocoloredSpellOfColor(ManaColor::Red);

        let mono_red = SpendContext::spell(
            [CardType::Creature],
            [ManaColor::Red],
            Zone::Hand,
            false,
        );
        let mono_blue = SpendContext::spell(
            [CardType::Instant],
            [ManaColor::Blue],
            Zone::Hand,
            false,
        );
        let gruul = SpendContext::spell(
            [CardType::Creature],
            [ManaColor::Red, ManaColor::Green],
            Zone::Hand,
            false,
        );
        let colorless = SpendContext::spell([CardType::Artifact], [], Zone::Hand, false);
        let ability = SpendContext::activated_ability([CardType::Artifact]);

        assert!(mono_red.permits_restriction(&red_only));
        assert!(!mono_blue.permits_restriction(&red_only));
        assert!(!gruul.permits_restriction(&red_only));
        assert!(!colorless.permits_restriction(&red_only));
        assert!(!ability.permits_restriction(&red_only));
        assert!(!mono_red.permits_restriction(&unbound));
        assert!(ManaSpendRule::try_from(unbound).is_err());
        assert!(ManaSpendRule::try_from(red_only).is_err());
    }
}
