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
    AttachedObject { predicate: ObjectPredicate },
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

/// An exact attachment's earlier type, color, ability, and base-stat edit.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum AttachedFormChange {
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
    SetCardTypes {
        card_types: Vec<CardType>,
    },
    RemoveAllAbilities,
    RemoveKeywords {
        keywords: Vec<Keyword>,
    },
    SetBasePowerToughness {
        base_power: i32,
        base_toughness: i32,
    },
    AllCreatureTypes,
    AddBasicLandTypes {
        basic_types: Vec<BasicLandType>,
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
        matches!(self, Self::AddBasicLandTypes { .. })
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
            Self::AddCardType { .. }
            | Self::RemoveAllAbilities
            | Self::SetBasePowerToughness { .. }
            | Self::AllCreatureTypes => Ok(()),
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
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum GrantedAbility {
    Keyword(Keyword),
    Flash,
    Toxic { value: u32 },
    WardGeneric { mana_cost: u32 },
    WardLife { life: u32 },
    WardSacrificePermanent,
    ActivatedManaTap { colors: Vec<ManaColor> },
    TapActivated { label: String },
    Triggered {
        ability_id: AbilityId,
        event: String,
        label: String,
    },
}

impl GrantedAbility {
    pub fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::Keyword(_) | Self::Flash | Self::WardSacrificePermanent => Ok(()),
            Self::Toxic { value } if *value > 0 => Ok(()),
            Self::Toxic { .. } => Err(invalid("toxic grant value must be positive")),
            Self::WardGeneric { mana_cost } if *mana_cost > 0 => Ok(()),
            Self::WardGeneric { .. } => Err(invalid("generic ward grant cost must be positive")),
            Self::WardLife { life } if *life > 0 => Ok(()),
            Self::WardLife { .. } => Err(invalid("life ward grant payment must be positive")),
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
                Ok(())
            }
        }
    }
}

/// Recipient-local scaling factor for `continuous-recipient-quantity-anthem-v1`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum RecipientQuantityKind {
    Colors,
    CreatureTypes,
    Counters { counter: String },
    ManaSymbols { color: ManaColor },
    SharedCreatureTypes { controller: ControllerRelation },
    OtherSameNameCreatures { controller: ControllerRelation },
}

impl RecipientQuantityKind {
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::Colors | Self::CreatureTypes => Ok(()),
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

impl RecipientBinding {
    pub fn predicate(&self) -> &ObjectPredicate {
        match self {
            Self::Battlefield { predicate }
            | Self::BattlefieldOfChosenColor { predicate }
            | Self::AttachedObject { predicate }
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
        matches!(self, Self::SoulbondPair { .. } | Self::SourceAllZones { .. })
            || self.requires_relationship_index()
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
        self.modifier.requires_v6() || self.recipients.requires_v6()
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
        if self.recipients.requires_relationship_index() {
            return Err(unsupported(
                "relationship-scoped continuous recipient requires a live relationship index",
            ));
        }
        let predicate = self.recipients.predicate();
        let fixed_stats = self.modifier.power != 0 || self.modifier.toughness != 0;
        let zone_ok = predicate.zones.as_slice() == [Zone::Battlefield]
            || (allow_all_zones && predicate.zones.contains(&Zone::Battlefield));
        if !(self.modifier.is_valid()
            || (quantified || protected || restricted) && self.modifier.is_empty())
            || !zone_ok
        {
            return Err(invalid("malformed modifier or continuous recipient zone"));
        }
        if predicate.needs_completed_facts() {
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
}

impl QualifiedContinuousModifier {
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
        if matches!(self.base.recipients, RecipientBinding::SoulbondPair { .. }) {
            return Err(unsupported(
                "paired modifiers admit only fixed stats and keyword grants",
            ));
        }
        if !self.has_qualifier() {
            return Err(invalid("qualified modifier has no qualifier"));
        }
        if self.exclude_recipient_from_quantity && self.quantity.is_none() {
            return Err(invalid(
                "exclude_recipient_from_quantity requires a quantity modifier",
            ));
        }
        if self.quantity.is_some() && self.recipient_quantity.is_some() {
            return Err(invalid(
                "qualified modifier cannot combine global and recipient-local quantities",
            ));
        }
        let allow_all_zones = self.all_creature_types;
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
        let allow_non_creature_receiver = schema_version >= 6
            && (self
                .form
                .as_ref()
                .is_some_and(AttachedFormChange::adds_creature_type)
                || self
                    .form_changes
                    .iter()
                    .any(AttachedFormChange::adds_creature_type)
                || (has_basic_land_type_addition && !has_creature_only_payload));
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
                || self.leveler_bands.is_some(),
            allow_all_zones,
            allow_non_creature_receiver,
        )?;
        if self.requires_v6() && schema_version < 6 {
            return Err(invalid("qualified effect requires schema-v6"));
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
                    | GrantedAbility::WardSacrificePermanent
            ) && self.granted_abilities[..index].contains(item)
            {
                return Err(invalid("duplicate granted ability"));
            }
        }
        if let Some(condition) = &self.condition {
            condition.validate()?;
        }
        if let Some(quantity) = &self.quantity {
            quantity.validate()?;
        }
        if let Some(recipient_quantity) = &self.recipient_quantity {
            recipient_quantity.validate()?;
        }
        validate_protection_grants(&self.protection)?;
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
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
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
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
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
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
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
        };
        assert!(valid.requires_v6());
        assert!(valid.validate().is_ok());

        let json = serde_json::to_string(&valid).expect("serialize granted triggered ability");
        let back: GrantedAbility =
            serde_json::from_str(&json).expect("deserialize granted triggered ability");
        assert_eq!(back, valid);

        for invalid_case in [
            GrantedAbility::Triggered {
                ability_id: " ".into(),
                event: "damage.dealt.self".into(),
                label: "Draw a card.".into(),
            },
            GrantedAbility::Triggered {
                ability_id: " trigger:front:n2:granted".into(),
                event: "damage.dealt.self".into(),
                label: "Draw a card.".into(),
            },
            GrantedAbility::Triggered {
                ability_id: "trigger:front:n2:granted".into(),
                event: "".into(),
                label: "Draw a card.".into(),
            },
            GrantedAbility::Triggered {
                ability_id: "trigger:front:n2:granted".into(),
                event: "damage.dealt.self ".into(),
                label: "Draw a card.".into(),
            },
            GrantedAbility::Triggered {
                ability_id: "trigger:front:n2:granted".into(),
                event: "damage.dealt.self".into(),
                label: "  Draw a card.".into(),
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
                power: 1,
                toughness: 1,
                keywords: Vec::new(),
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
                power: 1,
                toughness: 1,
                keywords: Vec::new(),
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
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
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
}
