//! Immutable descriptors for currently admitted continuous characteristics.

use serde::{Deserialize, Serialize};

use super::entry::BasicLandType;
use super::object_predicate::{ControllerRelation, ObjectPredicate};
use super::protection::ProtectionQuality;
use super::quantity::{
    ConditionSubject, PublicCondition, QuantityModifier, QueryDomain, QueryReduction,
    is_creature_predicate,
};
use super::{AbilityId, CardType, Keyword, ManaColor};
use crate::game::combat::declaration_rules::DeclarationRestriction;
use crate::game::layers::{Modifier, RecipientSelector, StaticModifier};
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};

fn invalid(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidArtifact, detail)
}

fn unsupported(detail: &'static str) -> Error {
    Error::new(ErrorCode::UnsupportedCapability, detail)
}

fn validate_normalized_subtype(subtype: &str, detail: &'static str) -> Result<(), Error> {
    if subtype.trim().is_empty()
        || subtype != subtype.trim()
        || subtype != subtype.to_ascii_lowercase()
    {
        return Err(invalid(detail));
    }
    Ok(())
}

fn validate_actual_color(color: ManaColor, detail: &'static str) -> Result<(), Error> {
    if color == ManaColor::Colorless {
        return Err(invalid(detail));
    }
    Ok(())
}

fn validate_unique<T: PartialEq>(items: &[T], detail: &'static str) -> Result<(), Error> {
    for (index, item) in items.iter().enumerate() {
        if items[..index].contains(item) {
            return Err(invalid(detail));
        }
    }
    Ok(())
}

fn validate_unique_valid<T: PartialEq>(
    items: &[T],
    duplicate_detail: &'static str,
    mut check: impl FnMut(&T) -> Result<(), Error>,
) -> Result<(), Error> {
    for (index, item) in items.iter().enumerate() {
        check(item)?;
        if items[..index].contains(item) {
            return Err(invalid(duplicate_detail));
        }
    }
    Ok(())
}

fn validate_canonical_sorted_strings(items: &[String], detail: &'static str) -> Result<(), Error> {
    for (index, item) in items.iter().enumerate() {
        if item.trim().is_empty() || item != item.trim() {
            return Err(invalid(detail));
        }
        if index > 0 {
            let prev = items[index - 1].to_ascii_lowercase();
            let curr = item.to_ascii_lowercase();
            if curr <= prev {
                return Err(invalid(detail));
            }
        }
    }
    Ok(())
}

fn validate_leveler_range(minimum_level: u32, maximum_level: Option<u32>) -> Result<(), Error> {
    if minimum_level == 0 || maximum_level.is_some_and(|max| max < minimum_level) {
        return Err(invalid("invalid leveler band range"));
    }
    Ok(())
}

fn exact_battlefield_creature_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum RecipientBinding {
    Battlefield { predicate: ObjectPredicate },
    BattlefieldOfChosenColor { predicate: ObjectPredicate },
    BattlefieldOfChosenCreatureType { predicate: ObjectPredicate },
    AttachedObject { predicate: ObjectPredicate },
    EnchantedEquipmentBearer { predicate: ObjectPredicate },
    EnchantedPlayerCreatures { predicate: ObjectPredicate },
    EquippedCombatCounterpart { predicate: ObjectPredicate, subtypes: Vec<String> },
    SourceObject { predicate: ObjectPredicate },
    /// Characteristic-defining ability applying to the source object in all zones (e.g. Changeling).
    SourceAllZones { predicate: ObjectPredicate },
    SoulbondPair { predicate: ObjectPredicate },
    SourceRingBearerObject { predicate: ObjectPredicate },
    SourceControlledAuraRecipient { predicate: ObjectPredicate },
    SourceBlockCounterpartObject { predicate: ObjectPredicate },
    SourceCounterPlacementRecipient { predicate: ObjectPredicate },
    SourceAttackHistoryRecipient { predicate: ObjectPredicate },
    SourceNamedLandRecipient { predicate: ObjectPredicate },
}

/// Layer 4 additions affecting controlled permanents and spells as well
/// as owned cards outside the battlefield.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CrossZoneTypeAddition {
    ArtifactOnNonlandPermanents,
    ArtifactOnCreatures,
    AllCreatureTypes,
    ChosenCreatureType,
    ChosenTypeOnSliversOrNontokenCreatures,
    ChosenTypeOnBattlefieldCreatures,
}

/// An exact attachment's earlier type, color, ability, and base-stat edit.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum AttachedFormChange {
    CrossZoneType { addition: CrossZoneTypeAddition },
    CreatureForm {
        subtype: String,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        color: Option<ManaColor>,
        base_power: i32,
        base_toughness: i32,
    },
    AddCreatureSubtype {
        subtype: String,
    },
    AddColor {
        color: ManaColor,
    },
    SetColors {
        colors: Vec<ManaColor>,
    },
    AddCardType {
        card_type: CardType,
    },
    SetTreasureArtifact,
    SetCardTypes {
        card_types: Vec<CardType>,
    },
    RemoveAllAbilities,
    RemoveKeywords {
        keywords: Vec<Keyword>,
    },
    SetName { name: String },
    SetBaseToControllerLife,
    RemoveAllCreatureSubtypes,
    SetBaseToughness { base_toughness: i32 },
    SetBasePowerToughness {
        base_power: i32,
        base_toughness: i32,
    },
    AllCreatureTypes,
    AddBasicLandTypes {
        basic_types: Vec<BasicLandType>,
    },
    /// CR 305.7: replace all existing land subtypes with `basic_types` and strip rules text.
    SetBasicLandTypes {
        basic_types: Vec<BasicLandType>,
    },
    /// Remove the Creature card type (e.g. Theros God devotion condition).
    RemoveCreature,
    /// Replace creature subtypes while preserving non-creature subtypes (CR 205.1a).
    SetCreatureSubtypes {
        subtypes: Vec<String>,
    },
    /// Remove the listed creature subtypes while preserving non-creature subtypes.
    RemoveCreatureSubtypes {
        subtypes: Vec<String>,
    },
    /// Add a supertype (`legendary`, `snow`, `world`, or `basic`).
    AddSupertype {
        supertype: String,
    },
}

impl AttachedFormChange {
    pub fn requires_v6(&self) -> bool {
        true
    }

    pub fn adds_creature_type(&self) -> bool {
        match self {
            Self::CreatureForm { .. } => true,
            Self::AddCardType { card_type } => *card_type == CardType::Creature,
            Self::SetCardTypes { card_types } => card_types.contains(&CardType::Creature),
            _ => false,
        }
    }

    pub fn adds_basic_land_types(&self) -> bool {
        matches!(
            self,
            Self::AddBasicLandTypes { .. } | Self::SetBasicLandTypes { .. }
        )
    }

    /// True for Layer 4/5/6 edits that `layers/forms.rs` evaluates accurately on
    /// unconditional non-creature `RecipientBinding::AttachedObject` receivers.
    pub fn applies_to_non_creature_attached_object(&self) -> bool {
        matches!(
            self,
            Self::AddColor { .. }
                | Self::SetColors { .. }
                | Self::AddCardType { .. }
                | Self::SetCardTypes { .. }
                | Self::SetTreasureArtifact
                | Self::RemoveAllAbilities
                | Self::RemoveKeywords { .. }
                | Self::AddBasicLandTypes { .. }
                | Self::SetBasicLandTypes { .. }
                | Self::AddSupertype { .. }
        )
    }

    /// True for Layer 4/5/6 edits that `layers/forms.rs` evaluates accurately on
    /// unconditional global `RecipientBinding::Battlefield` modifiers.
    /// Keep byte-for-byte in sync with `layers/forms.rs::is_global_form_change`.
    pub fn is_global_form_change(&self) -> bool {
        matches!(
            self,
            Self::CrossZoneType { .. }
                | Self::AddCardType { .. }
                | Self::SetCardTypes { .. }
                | Self::AddColor { .. }
                | Self::SetColors { .. }
                | Self::AddCreatureSubtype { .. }
                | Self::AllCreatureTypes
                | Self::RemoveAllAbilities
                | Self::RemoveKeywords { .. }
                | Self::AddBasicLandTypes { .. }
                | Self::SetBasicLandTypes { .. }
                | Self::SetCreatureSubtypes { .. }
                | Self::RemoveCreatureSubtypes { .. }
                | Self::AddSupertype { .. }
                | Self::SetBaseToughness { .. }
        )
    }

    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::CreatureForm { subtype, color, .. } => {
                if let Some(c) = color {
                    validate_actual_color(*c, "invalid attached color setting")?;
                }
                validate_normalized_subtype(subtype, "invalid attached creature subtype")
            }
            Self::AddCreatureSubtype { subtype } => {
                validate_normalized_subtype(subtype, "invalid attached creature subtype")
            }
            Self::AddColor { color } => {
                validate_actual_color(*color, "invalid attached color addition")
            }
            Self::SetColors { colors } => validate_unique_valid(
                colors,
                "duplicate attached color setting",
                |color| validate_actual_color(*color, "invalid attached color setting"),
            ),
            Self::SetName { name } => {
                if name.is_empty() || name.trim() != name || name.chars().any(char::is_control) {
                    return Err(invalid("invalid attached name setting"));
                }
                Ok(())
            }
            Self::SetBaseToControllerLife | Self::RemoveAllCreatureSubtypes
            | Self::CrossZoneType { .. }
            | Self::AddCardType { .. }
            | Self::RemoveAllAbilities
            | Self::SetBasePowerToughness { .. }
            | Self::SetBaseToughness { .. }
            | Self::SetTreasureArtifact
            | Self::AllCreatureTypes
            | Self::RemoveCreature => Ok(()),
            Self::SetCardTypes { card_types } => {
                if card_types.is_empty() {
                    return Err(invalid("attached card type override cannot be empty"));
                }
                validate_unique(card_types, "duplicate attached card type override")
            }
            Self::RemoveKeywords { keywords } => {
                if keywords.is_empty() {
                    return Err(invalid("attached keyword removal cannot be empty"));
                }
                validate_unique(keywords, "duplicate attached keyword removal")
            }
            Self::AddBasicLandTypes { basic_types } => {
                if basic_types.is_empty() {
                    return Err(invalid(
                        "attached basic land type addition cannot be empty",
                    ));
                }
                validate_unique(
                    basic_types,
                    "duplicate attached basic land type addition",
                )
            }
            Self::SetBasicLandTypes { basic_types } => {
                super::land_type_override::validate_basic_land_type_set(basic_types)
            }
            Self::SetCreatureSubtypes { subtypes } => {
                if subtypes.is_empty() {
                    return Err(invalid("attached creature subtype override cannot be empty"));
                }
                validate_unique_valid(subtypes, "duplicate attached creature subtype", |s| {
                    validate_normalized_subtype(s, "invalid attached creature subtype")
                })
            }
            Self::RemoveCreatureSubtypes { subtypes } => {
                if subtypes.is_empty() {
                    return Err(invalid("attached creature subtype removal cannot be empty"));
                }
                validate_unique_valid(subtypes, "duplicate attached creature subtype", |s| {
                    validate_normalized_subtype(s, "invalid attached creature subtype")
                })
            }
            Self::AddSupertype { supertype } => {
                if matches!(
                    supertype.as_str(),
                    "legendary" | "snow" | "world" | "basic"
                ) {
                    Ok(())
                } else {
                    Err(invalid("invalid attached supertype"))
                }
            }
        }
    }
}

/// Layer-2 control-changing continuous descriptor (CR 613.1b).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ControlChange {
    /// The controller of the attached source permanent controls the attached object
    /// (`continuous.control.attached-source.v1`, e.g. Control Magic, Mind Control, Steal Artifact).
    AttachedSourceController {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        recipient_predicate: Option<ObjectPredicate>,
    },
}

impl ControlChange {
    pub const fn requires_v6(&self) -> bool {
        match self {
            Self::AttachedSourceController { .. } => true,
        }
    }

    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        if self.requires_v6() && schema_version < 6 {
            return Err(invalid("control-changing effect requires schema-v6"));
        }
        match self {
            Self::AttachedSourceController {
                recipient_predicate,
            } => {
                if let Some(predicate) = recipient_predicate {
                    predicate.validate()?;
                    if predicate.zones.as_slice() != [Zone::Battlefield] {
                        return Err(invalid(
                            "attached-source control recipient must target the battlefield",
                        ));
                    }
                    if predicate.needs_completed_facts() {
                        return Err(unsupported(
                            "attached-source control recipient cannot depend on completed characteristics",
                        ));
                    }
                }
                Ok(())
            }
        }
    }
}

/// Qualified hexproof target class (CR 702.11d).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum HexproofQuality {
    Color { color: ManaColor },
    CardType { card_type: CardType },
    Multicolored,
    Monocolored,
    Colorless,
}

impl HexproofQuality {
    pub fn validate(self) -> Result<(), Error> {
        match self {
            Self::Color { color } => {
                validate_actual_color(color, "color-qualified hexproof requires an actual color")
            }
            Self::CardType { .. } | Self::Multicolored | Self::Monocolored | Self::Colorless => {
                Ok(())
            }
        }
    }

    pub fn matches(self, subject: super::protection::ProtectionSubject<'_>) -> bool {
        super::protection::matches_hexproof_quality(self, subject)
    }
}

/// Non-protection ability granted by a continuous modifier (CR 613.1f).
/// Mana abilities granted to the exact lands chosen when a spell resolves.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TemporaryLandMana {
    TapAnyColor,
    SacrificeBlack,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum GrantedAbility {
    Keyword(Keyword),
    AssignCombatDamageAsUnblocked,
    Flash,
    HexproofFrom { quality: HexproofQuality },
    Toxic { value: u32 },
    WardGeneric { mana_cost: u32 },
    WardLife { life: u32 },
    WardSacrificePermanent,
    WardCollectEvidence { minimum: u16 },
    WardDiscardOrGeneric { generic: u16 },
    WardDiscardOne,
    WardDiscardRandom,
    WardSacrifice { scope: WardSacrificeScope },
    TreasureManaTap,
    ColorlessLandManaTap,
    ActivatedManaTap { colors: Vec<ManaColor> },
    TemporaryLandMana { grant: TemporaryLandMana },
    TemporaryActivated {
        grant: crate::game::events::EventId,
    },
    TapActivated { label: String },
    Triggered {
        ability_id: AbilityId,
        event: String,
        label: String,
        /// Embedded executable trigger definition for resolving-spell grants
        /// (CR 603.7 / 611.2 / 613.1f). Kept `None` for legacy/static-label grants.
        #[serde(default, skip_serializing_if = "Option::is_none")]
        body: Option<Box<super::AbilityDefinition>>,
    },
    CrewWithToughness,
    SagaReadAhead,
    /// "This creature crews Vehicles [and saddles Mounts] as though its power were N greater"
    /// (CR 702.122 / CR 702.171).
    CrewPowerBonus {
        amount: u32,
        #[serde(default)]
        saddle_mounts: bool,
    },
}

/// Closed qualities used by the printed fixed sacrifice Ward family.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum WardSacrificeScope {
    Creature,
    FoodArtifact,
    PositiveManaValue,
    ThreeNonlandPermanents,
}

impl WardSacrificeScope {
    pub(crate) const fn count(self) -> u16 {
        match self {
            Self::ThreeNonlandPermanents => 3,
            _ => 1,
        }
    }
}

impl GrantedAbility {
    pub(crate) fn is_ward(&self) -> bool {
        matches!(self, Self::WardGeneric { .. } | Self::WardLife { .. }
            | Self::WardCollectEvidence { .. } | Self::WardDiscardOrGeneric { .. }
            | Self::WardDiscardOne | Self::WardDiscardRandom | Self::WardSacrificePermanent | Self::WardSacrifice { .. })
    }

    pub fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::Keyword(_) | Self::Flash | Self::WardSacrificePermanent
                | Self::WardDiscardOne | Self::WardDiscardRandom | Self::WardSacrifice { .. } | Self::AssignCombatDamageAsUnblocked | Self::TreasureManaTap | Self::ColorlessLandManaTap => Ok(()),
            Self::HexproofFrom { quality } => quality.validate(),
            Self::Toxic { value } if *value > 0 => Ok(()),
            Self::Toxic { .. } => Err(invalid("toxic grant value must be positive")),
            Self::CrewWithToughness | Self::SagaReadAhead => Ok(()),
            Self::CrewPowerBonus { amount, .. } if *amount > 0 => Ok(()),
            Self::CrewPowerBonus { .. } => {
                Err(invalid("crew power bonus grant amount must be positive"))
            }
            Self::WardCollectEvidence { minimum: 1.. } | Self::WardDiscardOrGeneric { generic: 1.. } => Ok(()),
            Self::WardCollectEvidence { .. } | Self::WardDiscardOrGeneric { .. } =>
                Err(invalid("Ward payment must be positive")),
            Self::WardGeneric { mana_cost } if (1..=u32::from(u16::MAX)).contains(mana_cost) => Ok(()),
            Self::WardGeneric { .. } => Err(invalid("generic ward grant cost must be positive and bounded")),
            Self::WardLife { life } if (1..=i32::MAX as u32).contains(life) => Ok(()),
            Self::WardLife { .. } => Err(invalid("life ward grant payment must be positive and bounded")),
            Self::TemporaryLandMana { .. } => Ok(()),
            Self::TemporaryActivated { grant } if grant.0 > 0 => Ok(()),
            Self::TemporaryActivated { .. } => Err(invalid("temporary activation needs a grant event")),
            Self::ActivatedManaTap { colors } => {
                if colors.is_empty() {
                    return Err(invalid("granted mana ability must produce at least one color"));
                }
                validate_unique(colors, "duplicate color in granted mana ability")
            }
            Self::TapActivated { label } => {
                if label.trim().is_empty() || label != label.trim() {
                    return Err(invalid("granted tap ability requires a canonical label"));
                }
                Ok(())
            }
            Self::Triggered {
                ability_id,
                event,
                label,
                body,
            } => {
                if ability_id.trim().is_empty() || ability_id != ability_id.trim() {
                    return Err(invalid(
                        "granted triggered ability requires a canonical ability_id",
                    ));
                }
                if event.trim().is_empty() || event != event.trim() {
                    return Err(invalid(
                        "granted triggered ability requires a canonical event",
                    ));
                }
                if label.trim().is_empty() || label != label.trim() {
                    return Err(invalid(
                        "granted triggered ability requires a canonical label",
                    ));
                }
                if let Some(def) = body.as_deref() {
                    if def.id != *ability_id {
                        return Err(invalid(
                            "granted triggered ability body id must match ability_id",
                        ));
                    }
                    if !matches!(def.kind, super::AbilityKind::Triggered { .. }) {
                        return Err(invalid(
                            "granted triggered ability body must be a triggered ability",
                        ));
                    }
                    if def.instructions.is_empty() && def.modes.is_empty() {
                        return Err(invalid(
                            "granted triggered ability body must not be empty",
                        ));
                    }
                }
                Ok(())
            }
        }
    }
}

/// Recipient-local scaling factor for `continuous-recipient-quantity-anthem-v1`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum RecipientQuantityKind {
    AttachedAurasAndEquipment,
    AttachedAuras,
    AttachedEquipment,
    Colors,
    CreatureTypes,
    Counters { counter: String },
    ManaSymbols { color: ManaColor },
    SharedCreatureTypes { controller: ControllerRelation },
    LinkedExileStats { scope: crate::game::layers::LinkedExileModifierScope },
    OtherFlyingCreatures { controller: ControllerRelation },
    OtherSameNameCreatures { controller: ControllerRelation },
}

impl RecipientQuantityKind {
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::AttachedAurasAndEquipment | Self::AttachedAuras | Self::AttachedEquipment
            | Self::Colors | Self::CreatureTypes => Ok(()),
            Self::Counters { counter } => {
                validate_normalized_subtype(counter, "invalid recipient counter name")
            }
            Self::ManaSymbols { color } => {
                validate_actual_color(*color, "recipient mana symbol quantity requires an actual color")
            }
            Self::SharedCreatureTypes { controller } => {
                if matches!(controller, ControllerRelation::Any | ControllerRelation::ContextController) {
                    Ok(())
                } else {
                    Err(invalid("shared creature-type count requires any or source controller"))
                }
            }
            Self::LinkedExileStats { .. } => Ok(()),
            Self::OtherFlyingCreatures { controller } => {
                if matches!(controller, ControllerRelation::Any | ControllerRelation::ContextController) {
                    Ok(())
                } else {
                    Err(invalid("flying creature count requires any or source controller"))
                }
            }
            Self::OtherSameNameCreatures { controller } => {
                if *controller == ControllerRelation::ContextController {
                    Ok(())
                } else {
                    Err(invalid("same-name creature count requires source controller"))
                }
            }
        }
    }
}

/// Per-recipient stat scaling descriptor (e.g. "gets +1/+1 for each of its colors").
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RecipientQuantityModifier {
    pub kind: RecipientQuantityKind,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub maximum: Option<u32>,
    pub power_per: i32,
    pub toughness_per: i32,
}

impl RecipientQuantityModifier {
    pub fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        self.kind.validate()?;
        if self.power_per == 0 && self.toughness_per == 0 {
            return Err(invalid("recipient quantity modifier changes no stat"));
        }
        if self.maximum == Some(0) {
            return Err(invalid("recipient quantity maximum must be positive"));
        }
        if let RecipientQuantityKind::LinkedExileStats { scope } = self.kind {
            let equipped = scope == crate::game::layers::LinkedExileModifierScope::EquippedPower;
            if self.maximum.is_some() || self.power_per != 1 || self.toughness_per != i32::from(!equipped) {
                return Err(invalid("linked exile stat axes do not match the scope"));
            }
        }
        if matches!(self.kind, RecipientQuantityKind::OtherFlyingCreatures { .. })
            && (self.maximum.is_some() || (self.power_per, self.toughness_per) != (1, 1))
        {
            return Err(invalid("other flying creatures require uncapped +1/+1 scaling"));
        }
        if matches!(self.kind, RecipientQuantityKind::OtherSameNameCreatures { .. })
            && self.maximum.is_some()
        {
            return Err(invalid("same-name creature quantity cannot carry a maximum cap"));
        }
        Ok(())
    }

    /// Compute the capped, checked `(power_delta, toughness_delta)` for a resolved count.
    pub fn eval(&self, raw_count: u64) -> Result<(i32, i32), Error> {
        self.validate()?;
        let capped = self
            .maximum
            .map_or(raw_count, |max| raw_count.min(u64::from(max)));
        let count = i32::try_from(capped)
            .map_err(|_| Error::new(ErrorCode::InvalidState, "recipient quantity count overflow"))?;
        let dp = self
            .power_per
            .checked_mul(count)
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "recipient quantity power overflow"))?;
        let dt = self.toughness_per.checked_mul(count).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "recipient quantity toughness overflow",
            )
        })?;
        Ok((dp, dt))
    }
}

/// One CR 711 level-symbol striation with fixed base P/T and active abilities.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LevelerBand {
    pub minimum_level: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub maximum_level: Option<u32>,
    pub power: i32,
    pub toughness: i32,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub keywords: Vec<Keyword>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub semantic_keys: Vec<String>,
}

impl LevelerBand {
    pub fn permits(&self, level_count: u32) -> bool {
        level_count >= self.minimum_level
            && self.maximum_level.is_none_or(|max| level_count <= max)
    }

    pub fn applies_to(&self, level_count: u32) -> bool {
        self.permits(level_count)
    }

    pub fn validate(&self) -> Result<(), Error> {
        validate_leveler_range(self.minimum_level, self.maximum_level)?;
        if self.power < 0 || self.toughness < 0 {
            return Err(invalid("leveler band base stats must be nonnegative"));
        }
        validate_unique(&self.keywords, "duplicate keyword in leveler band")?;
        validate_canonical_sorted_strings(
            &self.semantic_keys,
            "leveler band semantic keys must be canonical, unique, and sorted",
        )
    }
}

/// Two nonoverlapping CR 711 level-symbol bands (finite lower range, open upper range).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LevelerBands {
    pub bands: [LevelerBand; 2],
}

impl LevelerBands {
    pub fn requires_v6(&self) -> bool {
        true
    }

    pub fn active_band(&self, level_count: u32) -> Option<&LevelerBand> {
        self.bands.iter().find(|band| band.permits(level_count))
    }

    pub fn eval_stats(&self, level_count: u32) -> Option<(i32, i32)> {
        self.active_band(level_count)
            .map(|band| (band.power, band.toughness))
    }

    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        if schema_version < 6 {
            return Err(invalid("leveler bands require schema-v6"));
        }
        let [lower, upper] = &self.bands;
        lower.validate()?;
        upper.validate()?;
        let Some(lower_max) = lower.maximum_level else {
            return Err(invalid("lower leveler band requires a finite maximum"));
        };
        if upper.maximum_level.is_some()
            || lower_max.checked_add(1) != Some(upper.minimum_level)
        {
            return Err(invalid(
                "leveler bands require one finite range followed by its contiguous open range",
            ));
        }
        if lower
            .semantic_keys
            .iter()
            .any(|key| upper.semantic_keys.contains(key))
        {
            return Err(invalid("leveler band semantic keys must be disjoint"));
        }
        Ok(())
    }
}

/// One CR 722.1 Station-symbol charge-counter threshold with optional base P/T, keywords,
/// and unlocked ability keys.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StationSymbol {
    pub minimum: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub power: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub toughness: Option<i32>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub keywords: Vec<Keyword>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub semantic_keys: Vec<String>,
}

impl StationSymbol {
    pub fn permits(&self, charge_count: u32) -> bool {
        charge_count >= self.minimum
    }

    pub fn applies_to(&self, charge_count: u32) -> bool {
        self.permits(charge_count)
    }

    pub fn base_power_toughness(&self) -> Option<(i32, i32)> {
        self.power.zip(self.toughness)
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.minimum == 0 {
            return Err(invalid("station symbol threshold must be positive"));
        }
        if self.power.is_some() != self.toughness.is_some() {
            return Err(invalid(
                "station symbol base stats require both power and toughness",
            ));
        }
        if self.power.is_some_and(|p| p < 0) || self.toughness.is_some_and(|t| t < 0) {
            return Err(invalid("station symbol base stats must be nonnegative"));
        }
        validate_unique(&self.keywords, "duplicate keyword in station symbol")?;
        validate_canonical_sorted_strings(
            &self.semantic_keys,
            "station symbol semantic keys must be canonical, unique, and sorted",
        )
    }
}

/// One or two strictly increasing CR 722.1 Station-symbol thresholds.
/// Active symbols are cumulative: every symbol with `minimum <= charge_count` applies.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StationSymbols {
    pub symbols: Vec<StationSymbol>,
}

impl StationSymbols {
    pub fn requires_v6(&self) -> bool {
        true
    }

    pub fn active_symbols(&self, charge_count: u32) -> impl Iterator<Item = &StationSymbol> {
        self.symbols
            .iter()
            .filter(move |symbol| symbol.permits(charge_count))
    }

    pub fn eval_stats(&self, charge_count: u32) -> Option<(i32, i32)> {
        self.active_symbols(charge_count)
            .filter_map(StationSymbol::base_power_toughness)
            .last()
    }

    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        if schema_version < 6 {
            return Err(invalid("station symbols require schema-v6"));
        }
        if self.symbols.is_empty() || self.symbols.len() > 2 {
            return Err(invalid("station symbols require one or two thresholds"));
        }
        for (index, symbol) in self.symbols.iter().enumerate() {
            symbol.validate()?;
            if index > 0 && symbol.minimum <= self.symbols[index - 1].minimum {
                return Err(invalid(
                    "station symbol thresholds must be strictly increasing",
                ));
            }
        }
        if self.symbols.len() == 2
            && self.symbols[0]
                .semantic_keys
                .iter()
                .any(|key| self.symbols[1].semantic_keys.contains(key))
        {
            return Err(invalid("station symbol semantic keys must be disjoint"));
        }
        Ok(())
    }
}

impl RecipientBinding {
    pub fn predicate(&self) -> &ObjectPredicate {
        match self {
            Self::Battlefield { predicate }
            | Self::BattlefieldOfChosenColor { predicate }
            | Self::BattlefieldOfChosenCreatureType { predicate }
            | Self::AttachedObject { predicate }
            | Self::EnchantedEquipmentBearer { predicate }
            | Self::EnchantedPlayerCreatures { predicate }
            | Self::EquippedCombatCounterpart { predicate, .. }
            | Self::SourceObject { predicate }
            | Self::SourceAllZones { predicate }
            | Self::SoulbondPair { predicate }
            | Self::SourceRingBearerObject { predicate }
            | Self::SourceControlledAuraRecipient { predicate }
            | Self::SourceBlockCounterpartObject { predicate }
            | Self::SourceCounterPlacementRecipient { predicate }
            | Self::SourceAttackHistoryRecipient { predicate }
            | Self::SourceNamedLandRecipient { predicate } => predicate,
        }
    }

    pub fn requires_v6(&self) -> bool {
        matches!(
            self,
            Self::BattlefieldOfChosenCreatureType { .. }
                | Self::EnchantedEquipmentBearer { .. }
                | Self::EnchantedPlayerCreatures { .. }
                | Self::EquippedCombatCounterpart { .. }
                | Self::SoulbondPair { .. }
                | Self::SourceAllZones { .. }
        ) || self.requires_relationship_index()
    }

    /// True when recipient membership depends on a live relationship index
    /// rather than characteristics alone.
    pub fn requires_relationship_index(&self) -> bool {
        matches!(
            self,
            Self::SourceRingBearerObject { .. }
                | Self::SourceControlledAuraRecipient { .. }
                | Self::SourceBlockCounterpartObject { .. }
                | Self::SourceCounterPlacementRecipient { .. }
                | Self::SourceAttackHistoryRecipient { .. }
                | Self::SourceNamedLandRecipient { .. }
        )
    }

    /// Structural fail-closed validation independent of catalog version.
    pub fn validate_structure(&self) -> Result<(), Error> {
        let predicate = self.predicate();
        predicate.validate()?;
        if self.requires_relationship_index() && predicate.zones.as_slice() != [Zone::Battlefield] {
            return Err(invalid(
                "relationship-scoped continuous recipient must target the battlefield",
            ));
        }
        match self {
            Self::EnchantedEquipmentBearer { predicate } => {
                if predicate != &exact_battlefield_creature_predicate() {
                    return Err(invalid("enchanted Equipment requires its exact creature recipient"));
                }
            }
            Self::EnchantedPlayerCreatures { predicate } => {
                let mut expected = exact_battlefield_creature_predicate();
                expected.legendary = predicate.legendary;
                if predicate != &expected || predicate.legendary == Some(true) {
                    return Err(invalid("enchanted player requires an exact creature recipient"));
                }
            }
            Self::EquippedCombatCounterpart { predicate, subtypes } => {
                if predicate != &exact_battlefield_creature_predicate() || subtypes.is_empty() {
                    return Err(invalid("combat counterpart requires equipment and creature subtypes"));
                }
                validate_canonical_sorted_strings(subtypes, "invalid combat counterpart types")?;
            }
            Self::SourceRingBearerObject { predicate }
            | Self::SourceBlockCounterpartObject { predicate } => {
                if !is_creature_predicate(predicate) {
                    return Err(invalid(
                        "creature relationship recipient must restrict to creatures",
                    ));
                }
            }
            Self::SourceNamedLandRecipient { predicate } => {
                if !predicate.types_all.contains(&CardType::Land)
                    && predicate.types_any.as_slice() != [CardType::Land]
                {
                    return Err(invalid("named land recipient must restrict to lands"));
                }
            }
            Self::SourceAllZones { predicate } => {
                if !predicate.zones.contains(&Zone::Battlefield) {
                    return Err(invalid(
                        "all-zone continuous recipient must include the battlefield",
                    ));
                }
            }
            Self::Battlefield { .. }
            | Self::BattlefieldOfChosenColor { .. }
            | Self::BattlefieldOfChosenCreatureType { .. }
            | Self::AttachedObject { .. }
            | Self::SourceObject { .. }
            | Self::SoulbondPair { .. }
            | Self::SourceControlledAuraRecipient { .. }
            | Self::SourceCounterPlacementRecipient { .. }
            | Self::SourceAttackHistoryRecipient { .. } => {}
        }
        Ok(())
    }

    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        if self.requires_v6() && schema_version < 6 {
            return Err(invalid("relationship-scoped recipient requires schema-v6"));
        }
        self.validate_structure()
    }

    pub fn applies_to_zone(&self, zone: Zone) -> bool {
        self.predicate().zones.contains(&zone)
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EquipGrant {
    pub recipients: ObjectPredicate,
    pub condition: PublicCondition,
    pub ability: AbilityId,
}

impl EquipGrant {
    pub fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        let controlled_artifacts = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        };
        let controlled_equipment = ObjectPredicate {
            subtypes_any: vec!["equipment".into()],
            ..controlled_artifacts.clone()
        };
        self.condition.validate()?;
        if schema_version < 6
            || self.ability.is_empty()
            || self.recipients != controlled_equipment
            || !matches!(
                &self.condition,
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity,
                    minimum,
                } if *minimum > 0
                    && quantity.domain == QueryDomain::Battlefield
                    && quantity.reduction == QueryReduction::Count
                    && quantity.predicate == controlled_artifacts
            )
        {
            return Err(invalid("unsupported current Equipment grant scope"));
        }
        Ok(())
    }

    pub const fn applies_to(&self, equipment_matches: bool, condition_met: bool) -> bool {
        equipment_matches && condition_met
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousModifier {
    pub recipients: RecipientBinding,
    pub modifier: Modifier,
}

impl ContinuousModifier {
    pub fn requires_v4(&self) -> bool {
        self.recipients.predicate().requires_v4() || self.modifier.requires_v4()
    }

    pub fn requires_v5(&self) -> bool {
        matches!(
            self.recipients,
            RecipientBinding::BattlefieldOfChosenColor { .. }
        ) || self.recipients.predicate().requires_v5()
    }

    pub fn requires_v6(&self) -> bool {
        self.modifier.requires_v6()
            || self.recipients.requires_v6()
            || self.recipients.predicate().needs_completed_facts()
    }

    pub fn validate(&self) -> Result<(), Error> {
        if let RecipientBinding::SoulbondPair { predicate } = &self.recipients {
            if predicate != &exact_battlefield_creature_predicate() {
                return Err(invalid(
                    "paired characteristic grant must address both exact creatures",
                ));
            }
        }
        if matches!(
            self.recipients,
            RecipientBinding::SourceObject { .. } | RecipientBinding::SourceAllZones { .. }
        ) {
            return Err(unsupported(
                "source recipient requires a qualified continuous modifier",
            ));
        }
        self.validate_inner(false, false, false, false, false)
    }

    fn validate_inner(
        &self,
        quantified: bool,
        protected: bool,
        restricted: bool,
        allow_all_zones: bool,
        allow_non_creature_receiver: bool,
    ) -> Result<(), Error> {
        self.recipients.validate_structure()?;
        let fixed_combat_counterpart_lifelink = matches!(&self.recipients,
            RecipientBinding::SourceBlockCounterpartObject { predicate }
                if *predicate == exact_battlefield_creature_predicate())
            && !quantified && !protected && !restricted && !allow_all_zones && !allow_non_creature_receiver
            && self.modifier == (Modifier { power: 0, toughness: 0, keywords: vec![Keyword::Lifelink],
                remove_keywords: vec![], granted_abilities: vec![], protection: vec![] });
        if self.recipients.requires_relationship_index() && !fixed_combat_counterpart_lifelink
            && !(restricted && matches!(self.recipients, RecipientBinding::SourceControlledAuraRecipient { .. }))
        {
            return Err(unsupported(
                "relationship-scoped continuous recipient requires a live relationship index",
            ));
        }
        let predicate = self.recipients.predicate();
        if matches!(self.recipients, RecipientBinding::EnchantedEquipmentBearer { .. })
            && (quantified || protected || restricted || allow_all_zones || allow_non_creature_receiver
                || !self.modifier.granted_abilities.is_empty() || !self.modifier.remove_keywords.is_empty()
                || self.modifier.keywords.len() != 1)
        {
            return Err(invalid("enchanted Equipment grant requires one fixed additive characteristic modifier"));
        }
        let fixed_stats = self.modifier.power != 0 || self.modifier.toughness != 0;
        let zone_ok = predicate.zones.as_slice() == [Zone::Battlefield]
            || (allow_all_zones && predicate.zones.contains(&Zone::Battlefield));
        if !(self.modifier.is_valid()
            || (quantified || protected || restricted) && self.modifier.is_empty())
            || !zone_ok
        {
            return Err(invalid("malformed modifier or continuous recipient zone"));
        }
        if predicate.needs_completed_facts()
            && !matches!(self.recipients, RecipientBinding::Battlefield { .. })
        {
            return Err(unsupported(
                "live continuous recipients cannot depend on completed characteristics",
            ));
        }
        if (fixed_stats || quantified || restricted)
            && !allow_all_zones
            && !allow_non_creature_receiver
            && !is_creature_predicate(predicate)
        {
            return Err(unsupported(
                "continuous stats and declaration rules require a creature receiver",
            ));
        }
        Ok(())
    }
}

/// Continuous source with an earlier-stage guard, checked additive count, or fixed protection.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QualifiedContinuousModifier {
    pub base: ContinuousModifier,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub condition: Option<PublicCondition>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub quantity: Option<QuantityModifier>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub exclude_recipient_from_quantity: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub recipient_quantity: Option<RecipientQuantityModifier>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub protection: Vec<ProtectionQuality>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub declaration_rules: Vec<DeclarationRestriction>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub form: Option<AttachedFormChange>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub form_changes: Vec<AttachedFormChange>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub hexproof_from: Vec<ManaColor>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub hexproof_from_qualities: Vec<HexproofQuality>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub granted_abilities: Vec<GrantedAbility>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub all_creature_types: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub leveler_bands: Option<LevelerBands>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub station_symbols: Option<StationSymbols>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub control_change: Option<ControlChange>,
}

impl QualifiedContinuousModifier {
    pub fn read_ahead_saga_predicate() -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            subtypes_any: vec!["saga".into()], ..Default::default()
        }
    }

    pub(crate) fn is_case_solved_creature_anthem(&self) -> bool {
        let mut remaining = self.clone();
        remaining.condition = None;
        self.condition == Some(PublicCondition::SourceCaseSolved)
            && !remaining.has_qualifier()
            && matches!(&self.base.recipients, RecipientBinding::Battlefield { predicate }
                if *predicate == ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    controller: super::ControllerRelation::ContextController,
                    ..Default::default()
                })
            && (self.base.modifier.power != 0 || self.base.modifier.toughness != 0)
            && self.base.modifier == Modifier {
                power: self.base.modifier.power, toughness: self.base.modifier.toughness,
                ..Modifier::default()
            }
    }

    pub(crate) fn cross_zone_addition(&self) -> Option<CrossZoneTypeAddition> {
        match self.form_changes.as_slice() {
            [AttachedFormChange::CrossZoneType { addition }] => Some(*addition),
            _ => None,
        }
    }

    /// A source-local Layer 5 color setting can read the stable count of
    /// cards in its controller's graveyard without recursing through layers.
    pub(crate) fn source_graveyard_color_floor(&self) -> Option<i32> {
        use super::quantity::{ConditionSubject, QueryDomain, QueryReduction, ZoneScope};
        let Some(PublicCondition::QuantityAtLeast { subject: ConditionSubject::Source,
            quantity, minimum }) = &self.condition else { return None };
        let recipient = ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() };
        let query = ObjectPredicate { zones: vec![Zone::Graveyard], token: Some(false), ..Default::default() };
        (matches!(&self.base.recipients, RecipientBinding::SourceObject { predicate }
            if predicate == &recipient)
            && matches!(self.form_changes.as_slice(), [AttachedFormChange::SetColors { .. }])
            && self.form.is_none() && self.quantity.is_none() && self.recipient_quantity.is_none()
            && quantity.domain == (QueryDomain::Graveyard { scope: ZoneScope::Controller })
            && quantity.predicate == query && quantity.reduction == QueryReduction::Count
            && *minimum > 0).then_some(*minimum)
    }

    pub fn has_qualifier(&self) -> bool {
        self.condition.is_some()
            || self.quantity.is_some()
            || self.recipient_quantity.is_some()
            || !self.protection.is_empty()
            || !self.declaration_rules.is_empty()
            || self.form.is_some()
            || !self.form_changes.is_empty()
            || !self.hexproof_from.is_empty()
            || !self.hexproof_from_qualities.is_empty()
            || !self.granted_abilities.is_empty()
            || self.all_creature_types
            || self.leveler_bands.is_some()
            || self.station_symbols.is_some()
            || self.control_change.is_some()
    }

    pub fn requires_v4(&self) -> bool {
        self.base.requires_v4()
            || !self.protection.is_empty()
            || self
                .condition
                .as_ref()
                .is_some_and(PublicCondition::requires_v4)
            || self
                .quantity
                .as_ref()
                .is_some_and(|quantity| quantity.quantity.requires_v4())
    }

    pub fn requires_v5(&self) -> bool {
        self.base.requires_v5()
            || !self.declaration_rules.is_empty()
            || self
                .condition
                .as_ref()
                .is_some_and(PublicCondition::requires_v5)
            || self
                .quantity
                .as_ref()
                .is_some_and(|modifier| modifier.quantity.requires_v5())
    }

    pub fn requires_v6(&self) -> bool {
        self.base.requires_v6()
            || self.exclude_recipient_from_quantity
            || self.recipient_quantity.is_some()
            || self
                .protection
                .iter()
                .any(ProtectionQuality::requires_v6)
            || self.form.is_some()
            || !self.form_changes.is_empty()
            || !self.hexproof_from.is_empty()
            || !self.hexproof_from_qualities.is_empty()
            || !self.granted_abilities.is_empty()
            || self.all_creature_types
            || self.leveler_bands.is_some()
            || self.station_symbols.is_some()
            || self
                .control_change
                .as_ref()
                .is_some_and(ControlChange::requires_v6)
            || self
                .condition
                .as_ref()
                .is_some_and(PublicCondition::requires_v6)
            || self
                .quantity
                .as_ref()
                .is_some_and(|modifier| modifier.quantity.requires_v6())
    }

    pub fn applies_to(&self, condition_met: bool, recipient_matches: bool) -> bool {
        recipient_matches && (self.condition.is_none() || condition_met)
    }

    pub fn eval_quantity_delta(
        &self,
        raw_count: i32,
        exclude_recipient: bool,
    ) -> Result<(i32, i32), Error> {
        let Some(quantity) = &self.quantity else {
            return Ok((0, 0));
        };
        let adjusted = if exclude_recipient && self.exclude_recipient_from_quantity {
            raw_count.saturating_sub(1).max(0)
        } else {
            raw_count
        };
        quantity.eval(adjusted)
    }

    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        self.validate_with_group_policy(schema_version, false)
    }

    /// Validate a modifier that appears as a member of an
    /// `AbilityKind::QualifiedContinuousGroup`.
    ///
    /// Callers must pass `allow_unqualified = true` only when the member is part
    /// of a multi-member group that `layers/` evaluates alongside its siblings.
    /// Standalone unqualified modifiers remain rejected by [`Self::validate`].
    pub fn validate_in_group(
        &self,
        schema_version: u16,
        allow_unqualified: bool,
    ) -> Result<(), Error> {
        self.validate_with_group_policy(schema_version, allow_unqualified)
    }

    /// Validate all members of an `AbilityKind::QualifiedContinuousGroup`.
    ///
    /// Permits unqualified base members when `modifiers.len() >= 2` and either
    /// at least one sibling carries a qualifier or `schema_version >= 6` (for
    /// multi-member plain continuous groups such as Scion of Draco).
    pub fn validate_group(modifiers: &[Self], schema_version: u16) -> Result<(), Error> {
        if modifiers.iter().any(|m| m.protection.iter().any(|quality|
            matches!(quality, ProtectionQuality::SourceEntryColor | ProtectionQuality::SourceEntryPlayer)))
        {
            return Err(invalid("entry designation requires an independent protection grant"));
        }
        let allow_unqualified = modifiers.len() >= 2
            && (schema_version >= 6 || modifiers.iter().any(Self::has_qualifier));
        for modifier in modifiers {
            if modifier.protection.iter().any(ProtectionQuality::is_attachment_exception) {
                return Err(invalid("protection exception must be a standalone Aura grant"));
            }
            modifier.validate_in_group(schema_version, allow_unqualified)?;
        }
        Ok(())
    }

    fn validate_with_group_policy(
        &self,
        schema_version: u16,
        allow_unqualified: bool,
    ) -> Result<(), Error> {
        if self.protection.as_slice() == [ProtectionQuality::SourceEntryColor] {
            let mut remaining = self.clone();
            remaining.protection.clear();
            if schema_version < 6 || remaining.has_qualifier() || self.exclude_recipient_from_quantity
                || !self.base.modifier.is_empty()
                || !matches!(&self.base.recipients, RecipientBinding::SourceObject {predicate}
                    if *predicate == (ObjectPredicate { zones:vec![Zone::Battlefield], ..Default::default() }))
            {
                return Err(invalid("entry color protection requires an unmodified source"));
            }
            return self.base.validate_inner(false, true, false, false, false);
        }
        if matches!(self.base.recipients, RecipientBinding::SoulbondPair { .. }) {
            let has_disallowed_qualifier = self.condition.is_some()
                || self.quantity.is_some()
                || self.exclude_recipient_from_quantity
                || self.recipient_quantity.is_some()
                || !self.declaration_rules.is_empty()
                || self.form.is_some()
                || !self.form_changes.is_empty()
                || !self.hexproof_from.is_empty()
                || !self.hexproof_from_qualities.is_empty()
                || self.all_creature_types
                || self.leveler_bands.is_some()
                || self.station_symbols.is_some()
                || self.control_change.is_some();
            if has_disallowed_qualifier {
                return Err(unsupported(
                    "paired modifiers admit only fixed stats, keywords, protection, and granted abilities",
                ));
            }
        }
        let enchanted = matches!(self.base.recipients, RecipientBinding::EnchantedPlayerCreatures { .. });
        let attached = matches!(&self.base.recipients, RecipientBinding::AttachedObject { predicate }
            if predicate == &exact_battlefield_creature_predicate());
        for change in self.form.iter().chain(&self.form_changes) {
            if matches!(change, AttachedFormChange::SetName { .. } | AttachedFormChange::SetBaseToControllerLife)
                && (!attached || self.condition.is_some() || self.quantity.is_some() || self.recipient_quantity.is_some())
            {
                return Err(invalid("attachment setting requires an unconditional creature binding"));
            }
            if matches!(change, AttachedFormChange::RemoveAllCreatureSubtypes) && !enchanted {
                return Err(invalid("creature type removal requires enchanted player binding"));
            }
        }
        if enchanted && (!self.form_changes.is_empty() || self.form.is_some())
            && (self.condition.is_some() || self.quantity.is_some() || self.recipient_quantity.is_some()
                || self.form.is_some() || self.base.recipients.predicate().legendary != Some(false)
                || !matches!(self.form_changes.as_slice(), [
                    AttachedFormChange::RemoveAllCreatureSubtypes,
                    AttachedFormChange::SetBasePowerToughness { .. }
                ]))
        {
            return Err(invalid("unsupported enchanted player form"));
        }
        if !allow_unqualified && !self.has_qualifier() {
            return Err(invalid("qualified modifier has no qualifier"));
        }
        if self.recipient_quantity.as_ref().is_some_and(|quantity| {
            matches!(quantity.kind, RecipientQuantityKind::AttachedAurasAndEquipment
                | RecipientQuantityKind::AttachedAuras | RecipientQuantityKind::AttachedEquipment)
                && (!matches!(&self.base.recipients, RecipientBinding::AttachedObject { .. })
                    || quantity.maximum.is_some())
        }) {
            return Err(invalid("attachment count requires an uncapped attached recipient"));
        }
        if self.exclude_recipient_from_quantity && self.quantity.is_none() {
            return Err(invalid(
                "exclude_recipient_from_quantity requires a quantity modifier",
            ));
        }
        if self.granted_abilities.contains(&GrantedAbility::SagaReadAhead) {
            let mut rest = self.clone();
            rest.granted_abilities.clear();
            if schema_version != 6 || rest.has_qualifier() || self.exclude_recipient_from_quantity
                || !self.base.modifier.is_empty() || self.granted_abilities != [GrantedAbility::SagaReadAhead]
                || self.base.recipients != (RecipientBinding::Battlefield {
                    predicate: Self::read_ahead_saga_predicate(),
                })
            {
                return Err(invalid("read ahead grant requires its exact controlled Saga cohort"));
            }
            return self.base.validate_inner(false, true, false, false, true);
        }
        if self.granted_abilities.contains(&GrantedAbility::CrewWithToughness)
            && (!matches!(&self.base.recipients, RecipientBinding::SourceObject { predicate }
                    if *predicate == exact_battlefield_creature_predicate())
                || self.condition.is_some() || !self.base.modifier.is_empty()
                || self.granted_abilities.len() != 1)
        {
            return Err(invalid("crew toughness requires an unconditional self grant"));
        }
        if let RecipientBinding::SourceControlledAuraRecipient { predicate } = &self.base.recipients {
            let mut expected = exact_battlefield_creature_predicate();
            expected.controller = ControllerRelation::ContextController;
            expected.exclude_source = true;
            let mut rest = self.clone();
            rest.form_changes.clear();
            if predicate != &expected || rest.has_qualifier()
                || self.base.modifier != (Modifier { keywords: vec![Keyword::Flying], ..Default::default() })
                || self.form_changes != [AttachedFormChange::SetBasePowerToughness { base_power: 4, base_toughness: 4 }]
            {
                return Err(unsupported("controlled Aura setting requires an exact other-creature binding"));
            }
        }
        if let Some(RecipientQuantityModifier { kind: RecipientQuantityKind::LinkedExileStats { scope }, .. }) =
            &self.recipient_quantity
        {
            use crate::game::layers::LinkedExileModifierScope;
            let mut rest = self.clone();
            rest.recipient_quantity = None;
            let valid = match scope {
                LinkedExileModifierScope::SelfCreatureStats =>
                    matches!(self.base.recipients, RecipientBinding::SourceObject { .. }) && self.base.modifier.is_empty(),
                LinkedExileModifierScope::EquippedPower =>
                    matches!(self.base.recipients, RecipientBinding::AttachedObject { .. })
                        && self.base.modifier == (Modifier { keywords: vec![Keyword::Menace], ..Default::default() }),
            };
            if !valid || rest.has_qualifier() || self.base.recipients.predicate() != &exact_battlefield_creature_predicate() {
                return Err(invalid("linked stat bonus requires the exact creature recipient"));
            }
        }
        if self.quantity.is_some() && self.recipient_quantity.is_some() {
            return Err(invalid(
                "qualified modifier cannot combine global and recipient-local quantities",
            ));
        }
        if self.form.iter().chain(self.form_changes.iter())
            .any(|f| matches!(f, AttachedFormChange::CrossZoneType { .. }))
        {
            let mut rest = self.clone();
            rest.form_changes.clear();
            let expected = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                ..Default::default()
            };
            if self.cross_zone_addition().is_none() || rest.has_qualifier()
                || !self.base.modifier.is_empty()
                || !matches!(&self.base.recipients, RecipientBinding::Battlefield { predicate }
                    if predicate == &expected)
            {
                return Err(invalid("cross-zone addition requires a single controller-scoped form"));
            }
        }
        let allow_all_zones = self.all_creature_types;
        if self.granted_abilities.contains(&GrantedAbility::ColorlessLandManaTap)
            && (!matches!(self.base.recipients, RecipientBinding::AttachedObject { .. })
                || !self.base.modifier.is_empty() || self.condition.is_some() || self.form.is_some()
                || self.form_changes != [
                    AttachedFormChange::SetCardTypes { card_types: vec![CardType::Land] },
                    AttachedFormChange::SetColors { colors: vec![] },
                    AttachedFormChange::RemoveAllAbilities,
                ]
                || self.granted_abilities != [GrantedAbility::ColorlessLandManaTap])
        {
            return Err(invalid("colorless land grant requires its exact attached form"));
        }
        if self.form.iter().chain(self.form_changes.iter())
            .any(|f| matches!(f, AttachedFormChange::SetTreasureArtifact))
            || self.granted_abilities.contains(&GrantedAbility::TreasureManaTap)
        {
            if !matches!(self.base.recipients, RecipientBinding::AttachedObject { .. })
                || !self.base.modifier.is_empty() || self.condition.is_some() || self.form.is_some()
                || self.form_changes != [AttachedFormChange::SetTreasureArtifact, AttachedFormChange::RemoveAllAbilities]
                || self.granted_abilities != [GrantedAbility::TreasureManaTap]
            {
                return Err(invalid("Treasure replacement requires its exact attached mana ability"));
            }
        }
        let has_basic_land_type_addition = self
            .form
            .as_ref()
            .is_some_and(AttachedFormChange::adds_basic_land_types)
            || self
                .form_changes
                .iter()
                .any(AttachedFormChange::adds_basic_land_types);
        let has_creature_only_payload = self.base.modifier.power != 0
            || self.base.modifier.toughness != 0
            || self.quantity.is_some()
            || self.recipient_quantity.is_some()
            || !self.declaration_rules.is_empty();
        // `layers/forms.rs` evaluates every `form`/`form_changes` entry unconditionally
        // on `RecipientBinding::AttachedObject`, ignoring `condition`/`quantity`.
        let has_attached_non_creature_form = matches!(
            self.base.recipients,
            RecipientBinding::AttachedObject { .. }
        ) && self.condition.is_none()
            && !has_creature_only_payload
            && (self.form.is_some() || !self.form_changes.is_empty())
            && self
                .form
                .iter()
                .chain(self.form_changes.iter())
                .all(AttachedFormChange::applies_to_non_creature_attached_object);
        // `layers/forms.rs` evaluates unconditional global `RecipientBinding::Battlefield`
        // modifiers whose non-empty `form_changes` all satisfy `is_global_form_change`,
        // using `PredicateFacts::before_modifiers` (so completed-fact predicates stay out).
        if self.form.iter().chain(&self.form_changes).any(|change|
            matches!(change, AttachedFormChange::SetBaseToughness { .. }))
        {
            let mut rest = self.clone();
            rest.form_changes.clear();
            let mut expected = exact_battlefield_creature_predicate();
            expected.controller = ControllerRelation::Opponent;
            if schema_version != 6 || rest.has_qualifier() || !self.base.modifier.is_empty()
                || !matches!(&self.base.recipients, RecipientBinding::Battlefield { predicate } if *predicate == expected)
                || self.form_changes != [AttachedFormChange::SetBaseToughness { base_toughness: 1 }]
            {
                return Err(invalid("one-sided base toughness requires the exact opposing-creature setting"));
            }
        }
        let has_global_non_creature_form = matches!(
            self.base.recipients,
            RecipientBinding::Battlefield { .. }
        ) && self.condition.is_none()
            && !has_creature_only_payload
            && self.form.is_none()
            && !self.form_changes.is_empty()
            && !self.base.recipients.predicate().needs_completed_facts()
            && self
                .form_changes
                .iter()
                .all(AttachedFormChange::is_global_form_change);
        let has_attached_non_creature_grant = matches!(
            self.base.recipients,
            RecipientBinding::AttachedObject { .. }
        ) && !has_creature_only_payload
            && self.form.is_none()
            && self.form_changes.is_empty()
            && (!self.base.modifier.keywords.is_empty() || !self.granted_abilities.is_empty());
        let has_attached_control_change = matches!(
            self.control_change,
            Some(ControlChange::AttachedSourceController { .. })
        ) && matches!(
            self.base.recipients,
            RecipientBinding::AttachedObject { .. }
        ) && !has_creature_only_payload
            && self.form.is_none()
            && self.form_changes.is_empty();
        let has_station_symbols = self.station_symbols.is_some()
            && matches!(self.base.recipients, RecipientBinding::SourceObject { .. })
            && self.condition.is_none()
            && !has_creature_only_payload
            && self.form.is_none()
            && self.form_changes.is_empty();
        let allow_non_creature_receiver = schema_version >= 6
            && (self
                .form
                .as_ref()
                .is_some_and(AttachedFormChange::adds_creature_type)
                || self
                    .form_changes
                    .iter()
                    .any(AttachedFormChange::adds_creature_type)
                || (has_basic_land_type_addition && !has_creature_only_payload)
                || has_attached_non_creature_form
                || has_attached_non_creature_grant
                || has_attached_control_change
                || has_station_symbols
                || has_global_non_creature_form
                || self.source_graveyard_color_floor().is_some());
        self.base.validate_inner(
            self.quantity.is_some() || self.recipient_quantity.is_some(),
            !self.protection.is_empty()
                || !self.hexproof_from.is_empty()
                || !self.hexproof_from_qualities.is_empty()
                || !self.granted_abilities.is_empty(),
            !self.declaration_rules.is_empty()
                || self.form.is_some()
                || !self.form_changes.is_empty()
                || self.all_creature_types
                || self.leveler_bands.is_some()
                || self.station_symbols.is_some()
                || self.control_change.is_some(),
            allow_all_zones,
            allow_non_creature_receiver,
        )?;
        if self.requires_v6() && schema_version < 6 {
            return Err(invalid("qualified effect requires schema-v6"));
        }
        if let Some(control_change) = &self.control_change {
            if !matches!(
                self.base.recipients,
                RecipientBinding::AttachedObject { .. }
            ) {
                return Err(invalid(
                    "attached-source control change requires an attached-object binding",
                ));
            }
            if self.condition.is_some()
                || self.quantity.is_some()
                || self.recipient_quantity.is_some()
            {
                return Err(invalid(
                    "attached-source control change requires an unconditional attachment",
                ));
            }
            control_change.validate(schema_version)?;
        }
        if self.all_creature_types
            && !matches!(
                self.base.recipients,
                RecipientBinding::SourceObject { .. } | RecipientBinding::SourceAllZones { .. }
            )
        {
            return Err(invalid(
                "all-creature-types CDA must target its source object",
            ));
        }
        if let Some(bands) = &self.leveler_bands {
            if !matches!(self.base.recipients, RecipientBinding::SourceObject { .. })
                || self.condition.is_some()
                || self.quantity.is_some()
                || self.recipient_quantity.is_some()
            {
                return Err(invalid(
                    "leveler bands require an unconditional source-object binding",
                ));
            }
            bands.validate(schema_version)?;
        }
        if let Some(station_symbols) = &self.station_symbols {
            if !matches!(self.base.recipients, RecipientBinding::SourceObject { .. })
                || self.condition.is_some()
                || self.quantity.is_some()
                || self.recipient_quantity.is_some()
            {
                return Err(invalid(
                    "station symbols require an unconditional source-object binding",
                ));
            }
            station_symbols.validate(schema_version)?;
        }
        if let Some(form) = &self.form {
            if !matches!(
                self.base.recipients,
                RecipientBinding::AttachedObject { .. }
            ) || self.condition.is_some()
                || self.quantity.is_some()
                || !self.form_changes.is_empty()
            {
                return Err(invalid(
                    "earlier form needs an unconditional exact attachment",
                ));
            }
            form.validate()?;
        }
        validate_unique_valid(
            &self.form_changes,
            "duplicate continuous form change",
            AttachedFormChange::validate,
        )?;
        validate_unique_valid(
            &self.hexproof_from,
            "invalid color-qualified hexproof grant",
            |color| validate_actual_color(*color, "invalid color-qualified hexproof grant"),
        )?;
        validate_unique_valid(
            &self.hexproof_from_qualities,
            "duplicate hexproof qualification",
            |quality| quality.validate(),
        )?;
        for (index, item) in self.granted_abilities.iter().enumerate() {
            item.validate()?;
            if !matches!(
                item,
                GrantedAbility::WardGeneric { .. }
                    | GrantedAbility::WardLife { .. }
                    | GrantedAbility::WardCollectEvidence { .. }
                    | GrantedAbility::WardDiscardOrGeneric { .. }
                    | GrantedAbility::WardDiscardOne | GrantedAbility::WardDiscardRandom
                | GrantedAbility::WardSacrifice { .. }
                | GrantedAbility::WardSacrificePermanent
            ) && self.granted_abilities[..index].contains(item)
            {
                return Err(invalid("duplicate granted ability"));
            }
        }
        if let Some(condition) = &self.condition {
            if condition == &PublicCondition::SourceCaseSolved {
                if schema_version != 6 || !self.is_case_solved_creature_anthem() {
                    return Err(invalid("solved Case condition requires its exact controlled creature anthem"));
                }
            } else {
                condition.validate()?;
            }
        }
        if let Some(quantity) = &self.quantity {
            quantity.validate()?;
        }
        if let Some(recipient_quantity) = &self.recipient_quantity {
            if matches!(recipient_quantity.kind, RecipientQuantityKind::OtherFlyingCreatures { .. }) {
                let mut rest = self.clone();
                rest.recipient_quantity = None;
                if rest.has_qualifier()
                    || !self.base.modifier.is_empty()
                    || !matches!(&self.base.recipients, RecipientBinding::SourceObject { predicate }
                        if *predicate == exact_battlefield_creature_predicate())
                {
                    return Err(invalid("other flying creature scaling must be a pure source bonus"));
                }
            }
            recipient_quantity.validate()?;
        }
        if self.protection.as_slice() == [ProtectionQuality::SourceEntryPlayer] {
            let mut other = self.clone();
            other.protection.clear();
            if schema_version < 6 || other.has_qualifier() || !other.base.modifier.is_empty()
                || !matches!(&self.base.recipients, RecipientBinding::SourceObject { predicate }
                    if *predicate == exact_battlefield_creature_predicate())
            {
                return Err(invalid("chosen player protection requires its own creature"));
            }
        } else if let [exception] = self.protection.as_slice()
            && exception.is_attachment_exception()
        {
            let mut other = self.clone();
            other.protection.clear();
            if !matches!(exception, ProtectionQuality::AttachedSourceChosenColor
                | ProtectionQuality::AttachedSourceChosenColorRetainExisting)
            {
                // The fixed protection grant may also give a P/T bonus.
                other.base.modifier.power = 0;
                other.base.modifier.toughness = 0;
            }
            if schema_version < 6 || other.has_qualifier() || !other.base.modifier.is_empty()
                || matches!(exception, ProtectionQuality::AttachedSourceFixedColor(ManaColor::Colorless))
                || !matches!(&self.base.recipients, RecipientBinding::AttachedObject { predicate }
                    if *predicate == exact_battlefield_creature_predicate())
            {
                return Err(invalid("protection exception requires only the enchanted creature"));
            }
        } else {
            validate_protection_grants(&self.protection)?;
        }
        validate_unique_valid(
            &self.declaration_rules,
            "duplicate continuous declaration restriction",
            |rule| rule.validate(schema_version),
        )?;
        Ok(())
    }
}

fn validate_protection_grants(qualities: &[ProtectionQuality]) -> Result<(), Error> {
    validate_unique_valid(qualities, "duplicate protection quality", |quality| {
        quality.validate()
    })
}

/// Called only after verification of the original V1 wire and digest.
impl From<StaticModifier> for ContinuousModifier {
    fn from(legacy: StaticModifier) -> Self {
        let (controller, exclude_source) = match legacy.selector {
            RecipientSelector::ControlledCreatures => {
                (ControllerRelation::ContextController, false)
            }
            RecipientSelector::OtherControlledCreatures => {
                (ControllerRelation::ContextController, true)
            }
            RecipientSelector::AllCreatures => (ControllerRelation::Any, false),
        };
        Self {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    controller,
                    exclude_source,
                    ..exact_battlefield_creature_predicate()
                },
            },
            modifier: legacy.modifier,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::quantity::QueryQuantity;

    fn base_source_modifier(all_zones: bool) -> ContinuousModifier {
        let predicate = if all_zones {
            ObjectPredicate {
                zones: vec![
                    Zone::Library,
                    Zone::Hand,
                    Zone::Battlefield,
                    Zone::Graveyard,
                    Zone::Exile,
                    Zone::Stack,
                    Zone::Command,
                ],
                ..ObjectPredicate::default()
            }
        } else {
            exact_battlefield_creature_predicate()
        };
        ContinuousModifier {
            recipients: if all_zones {
                RecipientBinding::SourceAllZones { predicate }
            } else {
                RecipientBinding::SourceObject { predicate }
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        }
    }

    fn empty_qualified(base: ContinuousModifier) -> QualifiedContinuousModifier {
        QualifiedContinuousModifier {
            base,
            condition: None,
            quantity: None,
            exclude_recipient_from_quantity: false,
            recipient_quantity: None,
            protection: Vec::new(),
            declaration_rules: Vec::new(),
            form: None,
            form_changes: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            granted_abilities: Vec::new(),
            all_creature_types: false,
            leveler_bands: None,
            station_symbols: None,
            control_change: None,
        }
    }

    #[test]
    fn changeling_all_zones_validates_on_v6_only() {
        let mut q = empty_qualified(base_source_modifier(true));
        q.all_creature_types = true;
        assert!(q.requires_v6());
        assert!(q.validate(6).is_ok());
        assert!(q.validate(5).is_err());

        let json = serde_json::to_string(&q).expect("serialize changeling");
        let roundtrip: QualifiedContinuousModifier =
            serde_json::from_str(&json).expect("deserialize changeling");
        assert_eq!(roundtrip, q);
    }

    #[test]
    fn leveler_bands_enforce_contiguous_ranges_and_disjoint_keys() {
        let bands = LevelerBands {
            bands: [
                LevelerBand {
                    minimum_level: 1,
                    maximum_level: Some(3),
                    power: 2,
                    toughness: 2,
                    keywords: vec![Keyword::Flying],
                    semantic_keys: vec!["k:a".into()],
                },
                LevelerBand {
                    minimum_level: 4,
                    maximum_level: None,
                    power: 5,
                    toughness: 5,
                    keywords: vec![Keyword::Flying, Keyword::Trample],
                    semantic_keys: vec!["k:b".into()],
                },
            ],
        };
        assert!(bands.active_band(0).is_none());
        assert_eq!(bands.active_band(1).map(|b| b.power), Some(2));
        assert_eq!(bands.active_band(4).map(|b| b.power), Some(5));
        assert!(bands.validate(6).is_ok());
        assert!(bands.validate(5).is_err());

        let mut overlapping = bands.clone();
        overlapping.bands[1].semantic_keys = vec!["k:a".into()];
        assert!(overlapping.validate(6).is_err());

        let mut gap = bands;
        gap.bands[1].minimum_level = 5;
        assert!(gap.validate(6).is_err());
    }

    #[test]
    fn recipient_quantity_and_granted_abilities_validate_and_roundtrip() {
        let mut q = empty_qualified(ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: exact_battlefield_creature_predicate(),
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        });
        q.recipient_quantity = Some(RecipientQuantityModifier {
            kind: RecipientQuantityKind::Counters {
                counter: "+1/+1".into(),
            },
            maximum: Some(5),
            power_per: 1,
            toughness_per: 1,
        });
        q.granted_abilities = vec![
            GrantedAbility::WardGeneric { mana_cost: 2 },
            GrantedAbility::Toxic { value: 1 },
            GrantedAbility::ActivatedManaTap {
                colors: vec![ManaColor::Green],
            },
        ];
        q.hexproof_from_qualities = vec![
            HexproofQuality::Multicolored,
            HexproofQuality::CardType {
                card_type: CardType::Artifact,
            },
        ];
        assert!(q.requires_v6());
        assert!(q.validate(6).is_ok());

        let bad_hex = HexproofQuality::Color {
            color: ManaColor::Colorless,
        };
        assert!(bad_hex.validate().is_err());

        let json = serde_json::to_string(&q).expect("serialize qualified modifier");
        let back: QualifiedContinuousModifier =
            serde_json::from_str(&json).expect("deserialize qualified modifier");
        assert_eq!(back, q);
    }

    #[test]
    fn attached_form_changes_validate_strictly() {
        assert!(AttachedFormChange::AddColor { color: ManaColor::Red }.validate().is_ok());
        assert!(AttachedFormChange::AddColor { color: ManaColor::Colorless }.validate().is_err());
        assert!(AttachedFormChange::SetColors { colors: vec![] }.validate().is_ok());
        assert!(
            AttachedFormChange::SetColors {
                colors: vec![ManaColor::Blue, ManaColor::Blue]
            }
            .validate()
            .is_err()
        );
        assert!(AttachedFormChange::SetCardTypes { card_types: vec![] }.validate().is_err());
        assert!(
            AttachedFormChange::RemoveKeywords {
                keywords: vec![Keyword::Flying]
            }
            .validate()
            .is_ok()
        );
        assert!(AttachedFormChange::RemoveAllAbilities.validate().is_ok());
        assert!(
            AttachedFormChange::SetBasePowerToughness {
                base_power: 1,
                base_toughness: 1
            }
            .validate()
            .is_ok()
        );
        assert!(AttachedFormChange::AllCreatureTypes.validate().is_ok());
    }

    #[test]
    fn equip_grant_requires_v6_and_controlled_artifact_count() {
        let controlled_artifacts = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        };
        let grant = EquipGrant {
            recipients: ObjectPredicate {
                subtypes_any: vec!["equipment".into()],
                ..controlled_artifacts.clone()
            },
            condition: PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: controlled_artifacts,
                    reduction: QueryReduction::Count,
                },
                minimum: 3,
            },
            ability: "puresteel:equip0".into(),
        };
        assert!(grant.requires_v6());
        assert!(grant.validate(6).is_ok());
        assert!(grant.validate(5).is_err());
        assert!(grant.applies_to(true, true));
        assert!(!grant.applies_to(true, false));

        let mut v6_prot = empty_qualified(ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: exact_battlefield_creature_predicate(),
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        });
        v6_prot.protection = vec![ProtectionQuality::Artifact];
        assert!(v6_prot.requires_v6());
        assert!(v6_prot.validate(5).is_err());
        assert!(v6_prot.validate(6).is_ok());

        let rqm = RecipientQuantityModifier {
            kind: RecipientQuantityKind::Colors,
            maximum: Some(3),
            power_per: 1,
            toughness_per: 2,
        };
        assert_eq!(rqm.eval(5).unwrap(), (3, 6));
    }

    #[test]
    fn granted_triggered_validates_and_round_trips_serde() {
        let valid = GrantedAbility::Triggered {
            ability_id: "trigger:front:n2:granted".into(),
            event: "damage.dealt.self".into(),
            label: "Whenever this creature deals combat damage to a player, draw a card.".into(),
            body: None,
        };
        assert!(valid.requires_v6());
        assert!(valid.validate().is_ok());

        let embedded_def = super::super::AbilityDefinition {
            id: "trigger:front:n2:granted".into(),
            kind: super::super::AbilityKind::Triggered {
                event: super::super::TriggerEvent::SelfEnteredBattlefield,
            },
            targets: Vec::new(),
            instructions: vec![super::super::Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let valid_with_body = GrantedAbility::Triggered {
            ability_id: "trigger:front:n2:granted".into(),
            event: "damage.dealt.self".into(),
            label: "Whenever this creature deals combat damage to a player, draw a card.".into(),
            body: Some(Box::new(embedded_def.clone())),
        };
        assert!(valid_with_body.validate().is_ok());
        let body_json = serde_json::to_string(&valid_with_body).expect("serialize body");
        assert!(body_json.contains("\"body\""));
        let body_back: GrantedAbility =
            serde_json::from_str(&body_json).expect("deserialize body");
        assert_eq!(body_back, valid_with_body);

        let mut wrong_id = embedded_def.clone();
        wrong_id.id = "trigger:front:other".into();
        assert!(
            GrantedAbility::Triggered {
                ability_id: "trigger:front:n2:granted".into(),
                event: "damage.dealt.self".into(),
                label: "Draw a card.".into(),
                body: Some(Box::new(wrong_id)),
            }
            .validate()
            .is_err()
        );
        let mut wrong_kind = embedded_def.clone();
        wrong_kind.kind = super::super::AbilityKind::Spell;
        assert!(
            GrantedAbility::Triggered {
                ability_id: "trigger:front:n2:granted".into(),
                event: "damage.dealt.self".into(),
                label: "Draw a card.".into(),
                body: Some(Box::new(wrong_kind)),
            }
            .validate()
            .is_err()
        );
        let mut empty_body = embedded_def;
        empty_body.instructions.clear();
        assert!(
            GrantedAbility::Triggered {
                ability_id: "trigger:front:n2:granted".into(),
                event: "damage.dealt.self".into(),
                label: "Draw a card.".into(),
                body: Some(Box::new(empty_body)),
            }
            .validate()
            .is_err()
        );

        let json = serde_json::to_string(&valid).expect("serialize granted triggered ability");
        let back: GrantedAbility =
            serde_json::from_str(&json).expect("deserialize granted triggered ability");
        assert_eq!(back, valid);

        assert!(
            GrantedAbility::CrewPowerBonus {
                amount: 2,
                saddle_mounts: false,
            }
            .validate()
            .is_ok()
        );
        assert!(
            GrantedAbility::CrewPowerBonus {
                amount: 0,
                saddle_mounts: true,
            }
            .validate()
            .is_err()
        );
        let crew_bonus = GrantedAbility::CrewPowerBonus {
            amount: 2,
            saddle_mounts: true,
        };
        let crew_json = serde_json::to_string(&crew_bonus).expect("serialize crew power bonus");
        let crew_back: GrantedAbility =
            serde_json::from_str(&crew_json).expect("deserialize crew power bonus");
        assert_eq!(crew_back, crew_bonus);
        let crew_v1_back: GrantedAbility =
            serde_json::from_str(r#"{"kind":"crew_power_bonus","amount":2}"#)
                .expect("deserialize crew power bonus without saddle_mounts");
        assert_eq!(
            crew_v1_back,
            GrantedAbility::CrewPowerBonus {
                amount: 2,
                saddle_mounts: false,
            }
        );

        for invalid_case in [
            GrantedAbility::Triggered {
                ability_id: " ".into(),
                event: "damage.dealt.self".into(),
                label: "Draw a card.".into(),
                body: None,
            },
            GrantedAbility::Triggered {
                ability_id: " trigger:front:n2:granted".into(),
                event: "damage.dealt.self".into(),
                label: "Draw a card.".into(),
                body: None,
            },
            GrantedAbility::Triggered {
                ability_id: "trigger:front:n2:granted".into(),
                event: "".into(),
                label: "Draw a card.".into(),
                body: None,
            },
            GrantedAbility::Triggered {
                ability_id: "trigger:front:n2:granted".into(),
                event: "damage.dealt.self ".into(),
                label: "Draw a card.".into(),
                body: None,
            },
            GrantedAbility::Triggered {
                ability_id: "trigger:front:n2:granted".into(),
                event: "damage.dealt.self".into(),
                label: "  Draw a card.".into(),
                body: None,
            },
        ] {
            assert!(invalid_case.validate().is_err());
        }
    }

    #[test]
    fn non_creature_receiver_allowed_on_v6_only_when_form_adds_creature_type() {
        let artifact_predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        };
        let attached_artifact = ContinuousModifier {
            recipients: RecipientBinding::AttachedObject {
                predicate: artifact_predicate.clone(),
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 1,
                toughness: 1,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        };

        // AddCardType(Creature) in form_changes unlocks stats/declaration rules on v6 only.
        let mut add_creature = empty_qualified(attached_artifact.clone());
        add_creature.form_changes = vec![
            AttachedFormChange::AddCardType {
                card_type: CardType::Creature,
            },
            AttachedFormChange::SetBasePowerToughness {
                base_power: 5,
                base_toughness: 5,
            },
        ];
        assert!(add_creature.validate(6).is_ok());
        assert!(add_creature.validate(5).is_err());

        // SetCardTypes containing Creature also qualifies.
        let mut set_creature = empty_qualified(attached_artifact.clone());
        set_creature.form_changes = vec![AttachedFormChange::SetCardTypes {
            card_types: vec![CardType::Artifact, CardType::Creature],
        }];
        assert!(set_creature.validate(6).is_ok());

        // CreatureForm via `form` also qualifies.
        let mut creature_form = empty_qualified(attached_artifact.clone());
        creature_form.form = Some(AttachedFormChange::CreatureForm {
            subtype: "insect".into(),
            color: Some(ManaColor::Green),
            base_power: 1,
            base_toughness: 1,
        });
        assert!(creature_form.validate(6).is_ok());

        // Non-creature form changes that do NOT add CardType::Creature remain rejected.
        let mut add_color = empty_qualified(attached_artifact);
        add_color.form_changes = vec![AttachedFormChange::AddColor {
            color: ManaColor::Red,
        }];
        let err = add_color
            .validate(6)
            .expect_err("non-creature modifier without Creature type must fail");
        assert_eq!(
            err.detail,
            "continuous stats and declaration rules require a creature receiver"
        );

        // Standalone unqualified ContinuousModifier remains rejected.
        let unqualified = empty_qualified(ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: exact_battlefield_creature_predicate(),
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 1,
                toughness: 1,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        });
        let err = unqualified
            .validate(6)
            .expect_err("standalone unqualified modifier must fail");
        assert_eq!(err.detail, "qualified modifier has no qualifier");
    }

    #[test]
    fn add_basic_land_types_validates_and_relaxes_non_creature_receiver_strictly() {
        assert!(
            AttachedFormChange::AddBasicLandTypes {
                basic_types: vec![BasicLandType::Island],
            }
            .validate()
            .is_ok()
        );
        assert!(
            AttachedFormChange::AddBasicLandTypes {
                basic_types: Vec::new(),
            }
            .validate()
            .is_err()
        );
        assert!(
            AttachedFormChange::AddBasicLandTypes {
                basic_types: vec![BasicLandType::Forest, BasicLandType::Forest],
            }
            .validate()
            .is_err()
        );

        let land_predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Land],
            ..ObjectPredicate::default()
        };
        let mut land_mod = empty_qualified(ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: land_predicate,
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        });
        land_mod.form_changes = vec![AttachedFormChange::AddBasicLandTypes {
            basic_types: vec![BasicLandType::Island],
        }];
        assert!(land_mod.requires_v6());
        assert!(land_mod.validate(6).is_ok());
        assert!(land_mod.validate(5).is_err());

        // Combining AddBasicLandTypes with creature-only payload on a non-creature receiver must still fail.
        let mut land_with_stats = land_mod.clone();
        land_with_stats.base.modifier.power = 1;
        assert!(land_with_stats.validate(6).is_err());

        let mut land_with_decl = land_mod;
        land_with_decl.declaration_rules = vec![DeclarationRestriction::CantBlock];
        assert!(land_with_decl.validate(6).is_err());
    }

    #[test]
    fn attached_non_creature_form_changes_validate_only_unconditional_without_creature_payload() {
        let non_creature_permanent = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Artifact, CardType::Creature, CardType::Planeswalker],
            ..ObjectPredicate::default()
        };
        let attached_base = ContinuousModifier {
            recipients: RecipientBinding::AttachedObject {
                predicate: non_creature_permanent.clone(),
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        };

        // Tamiyo's Compleation / Stop Cold / Flood the Engine shape:
        // unconditional AttachedObject + RemoveAllAbilities with no creature payload.
        for change in [
            AttachedFormChange::RemoveAllAbilities,
            AttachedFormChange::RemoveKeywords {
                keywords: vec![Keyword::Flying],
            },
            AttachedFormChange::AddColor {
                color: ManaColor::Blue,
            },
            AttachedFormChange::SetColors { colors: Vec::new() },
            AttachedFormChange::AddCardType {
                card_type: CardType::Artifact,
            },
            AttachedFormChange::SetCardTypes {
                card_types: vec![CardType::Enchantment],
            },
        ] {
            let mut q = empty_qualified(attached_base.clone());
            q.form_changes = vec![change];
            assert!(q.validate(6).is_ok());
            assert!(q.validate(5).is_err());
        }

        // Creature-only payload remains rejected.
        let mut with_stats = empty_qualified(attached_base.clone());
        with_stats.base.modifier.power = 1;
        with_stats.form_changes = vec![AttachedFormChange::RemoveAllAbilities];
        assert_eq!(
            with_stats.validate(6).unwrap_err().detail,
            "continuous stats and declaration rules require a creature receiver"
        );

        let mut with_decl = empty_qualified(attached_base.clone());
        with_decl.declaration_rules = vec![DeclarationRestriction::CantBlock];
        with_decl.form_changes = vec![AttachedFormChange::RemoveAllAbilities];
        assert_eq!(
            with_decl.validate(6).unwrap_err().detail,
            "continuous stats and declaration rules require a creature receiver"
        );

        // Conditional AttachedObject form changes remain rejected because layers/forms.rs ignores condition.
        let mut with_condition = empty_qualified(attached_base.clone());
        with_condition.condition = Some(PublicCondition::ObjectMatches {
            subject: ConditionSubject::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
        });
        with_condition.form_changes = vec![AttachedFormChange::RemoveAllAbilities];
        assert_eq!(
            with_condition.validate(6).unwrap_err().detail,
            "continuous stats and declaration rules require a creature receiver"
        );

        // SetBasePowerToughness, AddCreatureSubtype, AllCreatureTypes remain rejected without Creature type.
        for change in [
            AttachedFormChange::SetBasePowerToughness {
                base_power: 1,
                base_toughness: 1,
            },
            AttachedFormChange::AddCreatureSubtype {
                subtype: "zombie".into(),
            },
            AttachedFormChange::AllCreatureTypes,
        ] {
            let mut q = empty_qualified(attached_base.clone());
            q.form_changes = vec![change];
            assert_eq!(
                q.validate(6).unwrap_err().detail,
                "continuous stats and declaration rules require a creature receiver"
            );
        }

        // Unconditional global Battlefield form changes are evaluated by layers/forms.rs on v6+.
        let mut global_remove = empty_qualified(ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: non_creature_permanent,
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        });
        global_remove.form_changes = vec![AttachedFormChange::RemoveAllAbilities];
        assert!(global_remove.validate(6).is_ok());
        assert!(global_remove.validate(5).is_err());
    }

    #[test]
    fn global_battlefield_form_changes_validate_only_unconditional_global_edits() {
        let non_creature_permanent = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Artifact, CardType::Enchantment, CardType::Land],
            ..ObjectPredicate::default()
        };
        let global_base = ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: non_creature_permanent.clone(),
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        };

        for change in [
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
            AttachedFormChange::AddBasicLandTypes {
                basic_types: vec![BasicLandType::Island],
            },
        ] {
            assert!(change.is_global_form_change());
            let mut q = empty_qualified(global_base.clone());
            q.form_changes = vec![change];
            assert!(q.validate(6).is_ok());
            assert!(q.validate(5).is_err());
        }

        // Non-global form variants remain excluded from is_global_form_change.
        let creature_form = AttachedFormChange::CreatureForm {
            subtype: "insect".into(),
            color: Some(ManaColor::Green),
            base_power: 1,
            base_toughness: 1,
        };
        assert!(!creature_form.is_global_form_change());
        let set_pt = AttachedFormChange::SetBasePowerToughness {
            base_power: 1,
            base_toughness: 1,
        };
        assert!(!set_pt.is_global_form_change());
        let mut with_set_pt = empty_qualified(global_base.clone());
        with_set_pt.form_changes = vec![set_pt];
        assert_eq!(
            with_set_pt.validate(6).unwrap_err().detail,
            "continuous stats and declaration rules require a creature receiver"
        );

        // Conditional, quantified, and creature-payload modifiers remain rejected.
        let mut with_condition = empty_qualified(global_base.clone());
        with_condition.condition = Some(PublicCondition::ObjectMatches {
            subject: ConditionSubject::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
        });
        with_condition.form_changes = vec![AttachedFormChange::RemoveAllAbilities];
        assert_eq!(
            with_condition.validate(6).unwrap_err().detail,
            "continuous stats and declaration rules require a creature receiver"
        );

        let mut with_stats = empty_qualified(global_base.clone());
        with_stats.base.modifier.power = 1;
        with_stats.form_changes = vec![AttachedFormChange::RemoveAllAbilities];
        assert_eq!(
            with_stats.validate(6).unwrap_err().detail,
            "continuous stats and declaration rules require a creature receiver"
        );

        let mut with_decl = empty_qualified(global_base.clone());
        with_decl.declaration_rules = vec![DeclarationRestriction::CantBlock];
        with_decl.form_changes = vec![AttachedFormChange::RemoveAllAbilities];
        assert_eq!(
            with_decl.validate(6).unwrap_err().detail,
            "continuous stats and declaration rules require a creature receiver"
        );

        let mut with_quantity = empty_qualified(global_base.clone());
        with_quantity.quantity = Some(QuantityModifier {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: exact_battlefield_creature_predicate(),
                reduction: QueryReduction::Count,
            },
            power_per: 1,
            toughness_per: 1,
        });
        with_quantity.form_changes = vec![AttachedFormChange::RemoveAllAbilities];
        assert_eq!(
            with_quantity.validate(6).unwrap_err().detail,
            "continuous stats and declaration rules require a creature receiver"
        );

        let mut with_recipient_quantity = empty_qualified(global_base);
        with_recipient_quantity.recipient_quantity = Some(RecipientQuantityModifier {
            kind: RecipientQuantityKind::Colors,
            maximum: None,
            power_per: 1,
            toughness_per: 1,
        });
        with_recipient_quantity.form_changes = vec![AttachedFormChange::RemoveAllAbilities];
        assert_eq!(
            with_recipient_quantity.validate(6).unwrap_err().detail,
            "continuous stats and declaration rules require a creature receiver"
        );

        // Non-Battlefield global-ish binding remains rejected.
        let mut chosen_color = empty_qualified(ContinuousModifier {
            recipients: RecipientBinding::BattlefieldOfChosenColor {
                predicate: non_creature_permanent.clone(),
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        });
        chosen_color.form_changes = vec![AttachedFormChange::RemoveAllAbilities];
        assert_eq!(
            chosen_color.validate(6).unwrap_err().detail,
            "continuous stats and declaration rules require a creature receiver"
        );

        // Global form changes cannot depend on completed facts (layers/forms.rs uses before_modifiers).
        let mut completed_global = empty_qualified(ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    keywords_all: vec![Keyword::Flying],
                    ..non_creature_permanent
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
        });
        completed_global.form_changes = vec![AttachedFormChange::RemoveAllAbilities];
        assert_eq!(
            completed_global.validate(6).unwrap_err().detail,
            "continuous stats and declaration rules require a creature receiver"
        );
    }

    #[test]
    fn completed_facts_predicates_allowed_only_on_battlefield_and_v6() {
        use crate::game::artifacts::object_predicate::PowerBound;

        let base_creature = exact_battlefield_creature_predicate();
        let predicates = [
            ObjectPredicate {
                power: Some(PowerBound::AtLeast(4)),
                ..base_creature.clone()
            },
            ObjectPredicate {
                keywords_all: vec![Keyword::Flying],
                ..base_creature.clone()
            },
            ObjectPredicate {
                keywords_none: vec![Keyword::Flying],
                ..base_creature.clone()
            },
        ];

        for predicate in predicates {
            assert!(predicate.needs_completed_facts());

            // Battlefield binding passes validation and requires schema-v6.
            let cm = ContinuousModifier {
                recipients: RecipientBinding::Battlefield {
                    predicate: predicate.clone(),
                },
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 2,
                    toughness: 0,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            };
            assert!(cm.validate().is_ok());
            assert!(cm.requires_v6());

            let mut q = empty_qualified(cm);
            q.declaration_rules = vec![DeclarationRestriction::CantBlock];
            assert!(q.validate(6).is_ok());
            assert!(q.validate(5).is_err());

            // Non-Battlefield bindings with completed-fact predicates stay rejected.
            for binding in [
                RecipientBinding::BattlefieldOfChosenColor {
                    predicate: predicate.clone(),
                },
                RecipientBinding::BattlefieldOfChosenCreatureType {
                    predicate: predicate.clone(),
                },
                RecipientBinding::AttachedObject {
                    predicate: predicate.clone(),
                },
            ] {
                let rejected = ContinuousModifier {
                    recipients: binding,
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: 2,
                        toughness: 0,
                        keywords: Vec::new(),
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                };
                assert_eq!(
                    rejected.validate().unwrap_err().detail,
                    "live continuous recipients cannot depend on completed characteristics"
                );
            }

            let mut source_rejected = empty_qualified(ContinuousModifier {
                recipients: RecipientBinding::SourceObject { predicate },
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 1,
                    toughness: 1,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            });
            source_rejected.protection = vec![ProtectionQuality::Artifact];
            assert_eq!(
                source_rejected.validate(6).unwrap_err().detail,
                "live continuous recipients cannot depend on completed characteristics"
            );
        }
    }

    #[test]
    fn validate_group_allows_unqualified_base_only_with_qualified_sibling() {
        let base = empty_qualified(ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: exact_battlefield_creature_predicate(),
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 1,
                toughness: 1,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        });
        let mut bound_rule = empty_qualified(ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: exact_battlefield_creature_predicate(),
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        });
        bound_rule.declaration_rules = vec![DeclarationRestriction::CantBlock];

        // Standalone validate() and singleton/pre-v6 all-unqualified validate_group() remain rejected.
        assert_eq!(
            base.validate(6).unwrap_err().detail,
            "qualified modifier has no qualifier"
        );
        assert_eq!(
            QualifiedContinuousModifier::validate_group(std::slice::from_ref(&base), 6)
                .unwrap_err()
                .detail,
            "qualified modifier has no qualifier"
        );
        assert_eq!(
            QualifiedContinuousModifier::validate_group(&[base.clone(), base.clone()], 5)
                .unwrap_err()
                .detail,
            "qualified modifier has no qualifier"
        );
        // Under v6, multi-member plain continuous groups (e.g. Scion of Draco) are allowed.
        assert!(
            QualifiedContinuousModifier::validate_group(&[base.clone(), base.clone()], 6).is_ok()
        );

        // Multi-member group pairing unqualified base with qualified sibling passes.
        assert!(
            QualifiedContinuousModifier::validate_group(&[base.clone(), bound_rule], 6).is_ok()
        );
        assert!(base.validate_in_group(6, true).is_ok());

        // Empty unqualified modifier remains rejected even inside a group.
        let empty = empty_qualified(ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: exact_battlefield_creature_predicate(),
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        });
        assert!(empty.validate_in_group(6, true).is_err());
    }

    #[test]
    fn control_change_attached_source_validates_v6_only_and_roundtrips() {
        let bare = ControlChange::AttachedSourceController {
            recipient_predicate: None,
        };
        assert!(bare.requires_v6());
        assert!(bare.validate(6).is_ok());
        assert!(bare.validate(5).is_err());

        let json = serde_json::to_string(&bare).expect("serialize control change");
        assert_eq!(json, r#"{"kind":"attached_source_controller"}"#);
        let back: ControlChange = serde_json::from_str(&json).expect("deserialize control change");
        assert_eq!(back, bare);

        assert!(
            serde_json::from_str::<ControlChange>(
                r#"{"kind":"attached_source_controller","extra":true}"#
            )
            .is_err()
        );

        let with_creature = ControlChange::AttachedSourceController {
            recipient_predicate: Some(exact_battlefield_creature_predicate()),
        };
        assert!(with_creature.validate(6).is_ok());
        assert!(with_creature.validate(5).is_err());

        let wrong_zone = ControlChange::AttachedSourceController {
            recipient_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            }),
        };
        assert_eq!(
            wrong_zone.validate(6).unwrap_err().detail,
            "attached-source control recipient must target the battlefield"
        );

        let completed_facts = ControlChange::AttachedSourceController {
            recipient_predicate: Some(ObjectPredicate {
                keywords_all: vec![Keyword::Flying],
                ..exact_battlefield_creature_predicate()
            }),
        };
        assert_eq!(
            completed_facts.validate(6).unwrap_err().detail,
            "attached-source control recipient cannot depend on completed characteristics"
        );
    }

    #[test]
    fn qualified_modifier_with_control_change_validates_and_roundtrips() {
        let artifact_predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        };
        let attached_artifact = ContinuousModifier {
            recipients: RecipientBinding::AttachedObject {
                predicate: artifact_predicate,
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        };
        let mut q = empty_qualified(attached_artifact);
        q.control_change = Some(ControlChange::AttachedSourceController {
            recipient_predicate: None,
        });
        assert!(q.has_qualifier());
        assert!(q.requires_v6());
        assert!(q.validate(6).is_ok());
        assert!(q.validate(5).is_err());

        let json = serde_json::to_string(&q).expect("serialize qualified control change");
        let back: QualifiedContinuousModifier =
            serde_json::from_str(&json).expect("deserialize qualified control change");
        assert_eq!(back, q);

        // Absent control_change is omitted from serialized JSON.
        let mut plain = q.clone();
        plain.control_change = None;
        plain.all_creature_types = true;
        let plain_json = serde_json::to_string(&plain).expect("serialize without control_change");
        assert!(!plain_json.contains("control_change"));

        // Non-AttachedObject binding is rejected.
        let mut bad_binding = q.clone();
        bad_binding.base.recipients = RecipientBinding::Battlefield {
            predicate: exact_battlefield_creature_predicate(),
        };
        assert_eq!(
            bad_binding.validate(6).unwrap_err().detail,
            "attached-source control change requires an attached-object binding"
        );

        // Conditional control_change is rejected.
        let mut with_condition = q;
        with_condition.condition = Some(PublicCondition::ObjectMatches {
            subject: ConditionSubject::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
        });
        assert_eq!(
            with_condition.validate(6).unwrap_err().detail,
            "attached-source control change requires an unconditional attachment"
        );
    }

    #[test]
    fn remove_creature_validates_and_roundtrips_serde() {
        let change = AttachedFormChange::RemoveCreature;
        assert!(change.requires_v6());
        assert!(!change.adds_creature_type());
        assert!(!change.adds_basic_land_types());
        assert!(!change.applies_to_non_creature_attached_object());
        assert!(!change.is_global_form_change());
        assert!(change.validate().is_ok());

        let json = serde_json::to_string(&change).expect("serialize remove_creature");
        assert_eq!(json, r#"{"kind":"remove_creature"}"#);
        let back: AttachedFormChange =
            serde_json::from_str(&json).expect("deserialize remove_creature");
        assert_eq!(back, change);
    }

    #[test]
    fn station_symbols_validate_cumulative_ranges_and_unlock_only() {
        // Two-symbol Spacecraft (e.g. Synthesizer Labship shape):
        // threshold 2 unlocks an ability; threshold 9 adds base P/T and keywords with empty semantic_keys.
        let symbols = StationSymbols {
            symbols: vec![
                StationSymbol {
                    minimum: 2,
                    power: None,
                    toughness: None,
                    keywords: Vec::new(),
                    semantic_keys: vec!["k:combat_animate".into()],
                },
                StationSymbol {
                    minimum: 9,
                    power: Some(4),
                    toughness: Some(4),
                    keywords: vec![Keyword::Flying, Keyword::Vigilance],
                    semantic_keys: Vec::new(),
                },
            ],
        };
        assert!(symbols.requires_v6());
        assert!(symbols.validate(6).is_ok());
        assert!(symbols.validate(5).is_err());

        assert_eq!(symbols.active_symbols(1).count(), 0);
        assert_eq!(symbols.eval_stats(1), None);
        assert_eq!(symbols.active_symbols(2).count(), 1);
        assert_eq!(symbols.eval_stats(2), None);
        assert_eq!(symbols.active_symbols(9).count(), 2);
        assert_eq!(symbols.eval_stats(9), Some((4, 4)));

        // Non-creature SourceObject (Artifact Spacecraft) validates on v6 only.
        let artifact_source = ContinuousModifier {
            recipients: RecipientBinding::SourceObject {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Artifact],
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
        };
        let mut q = empty_qualified(artifact_source);
        q.station_symbols = Some(symbols.clone());
        assert!(q.has_qualifier());
        assert!(q.requires_v6());
        assert!(q.validate(6).is_ok());
        assert!(q.validate(5).is_err());

        let json = serde_json::to_string(&q).expect("serialize station symbols");
        let back: QualifiedContinuousModifier =
            serde_json::from_str(&json).expect("deserialize station symbols");
        assert_eq!(back, q);

        // Absent station_symbols is omitted from serialized JSON.
        let mut plain = q.clone();
        plain.station_symbols = None;
        plain.all_creature_types = true;
        assert!(!serde_json::to_string(&plain)
            .expect("serialize without station_symbols")
            .contains("station_symbols"));

        // Invalid shapes fail closed.
        let empty = StationSymbols {
            symbols: Vec::new(),
        };
        assert!(empty.validate(6).is_err());

        let unpaired_pt = StationSymbols {
            symbols: vec![StationSymbol {
                minimum: 3,
                power: Some(2),
                toughness: None,
                keywords: Vec::new(),
                semantic_keys: Vec::new(),
            }],
        };
        assert!(unpaired_pt.validate(6).is_err());

        let non_increasing = StationSymbols {
            symbols: vec![
                StationSymbol {
                    minimum: 4,
                    power: None,
                    toughness: None,
                    keywords: Vec::new(),
                    semantic_keys: Vec::new(),
                },
                StationSymbol {
                    minimum: 4,
                    power: Some(3),
                    toughness: Some(3),
                    keywords: Vec::new(),
                    semantic_keys: Vec::new(),
                },
            ],
        };
        assert!(non_increasing.validate(6).is_err());

        let mut overlapping = symbols;
        overlapping.symbols[1].semantic_keys = vec!["k:combat_animate".into()];
        assert!(overlapping.validate(6).is_err());

        // Non-SourceObject binding is rejected.
        let mut bad_binding = q;
        bad_binding.base.recipients = RecipientBinding::Battlefield {
            predicate: exact_battlefield_creature_predicate(),
        };
        assert_eq!(
            bad_binding.validate(6).unwrap_err().detail,
            "station symbols require an unconditional source-object binding"
        );
    }

    #[test]
    fn p35_soulbond_paired_grant_allows_protection_and_granted_abilities_not_form() {
        let base = ContinuousModifier {
            recipients: RecipientBinding::SoulbondPair {
                predicate: exact_battlefield_creature_predicate(),
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        };

        // Allowed: protection fragment on SoulbondPair.
        let mut with_prot = empty_qualified(base.clone());
        with_prot.protection.push(ProtectionQuality::Artifact);
        assert!(with_prot.validate(6).is_ok());

        // Allowed: granted ability on SoulbondPair (Galvanic Alchemist / Deadeye Navigator shape).
        let mut with_grant = empty_qualified(base.clone());
        with_grant.granted_abilities.push(GrantedAbility::Flash);
        assert!(with_grant.validate(6).is_ok());

        // Rejected: form change on SoulbondPair must stay fail-closed.
        let mut with_form = empty_qualified(base);
        with_form.form = Some(AttachedFormChange::AllCreatureTypes);
        assert!(with_form.validate(6).is_err());
    }
}
