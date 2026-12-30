use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::definition;
use super::facts::CharacteristicRead;
use super::soulbond::live_soulbond_partner;
use super::forms::{
    CopyValues, EarlyFacts, FaceDownValues, NameStickerEdit, TextBoxSnapshot, TextTransferMode,
    early_facts,
};
use super::keyword_order::{KeywordEdit, StampedKeywordEdit, apply_keyword_edits, grant_keywords};
use super::predicates::{MatchContext, PredicateFacts};
use super::quantities::{base_values, public_condition_holds, quantity_stat_deltas};
use crate::game::artifacts::continuous::{EquipGrant, QualifiedContinuousModifier, RecipientBinding};
use crate::game::artifacts::protection::ProtectionQuality;
use crate::game::artifacts::quantity::QuantityModifier;
use crate::game::artifacts::{
    AbilityKind, CardDefinition, CardType, Catalog, ContinuousModifier, CounterKind, Keyword, ManaColor,
};
use crate::game::attachments::current_object_attachment;
use crate::game::combat::{BandQuality, declaration_rules::DeclarationRestriction};
use crate::game::state::{Card, ExileLinkLifetime, ObjectRef, State, Zone};
use crate::game::wire::{Error, ErrorCode};
use crate::stat_operations::{self, Stats};

/// Layer 6 keyword grants and layer 7c stat modifiers with fixed operands.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Modifier {
    pub power: i32,
    pub toughness: i32,
    #[serde(default)]
    pub keywords: Vec<Keyword>,
}

impl Modifier {
    pub fn is_valid(&self) -> bool {
        !self.is_empty() && keywords_unique(&self.keywords)
    }

    pub(crate) fn is_empty(&self) -> bool {
        !self.changes_stats() && self.keywords.is_empty()
    }

    pub(crate) fn requires_v4(&self) -> bool {
        self.keywords.contains(&Keyword::Shroud)
    }

    pub(crate) fn requires_v6(&self) -> bool {
        self.keywords.iter().copied().any(Keyword::requires_v6)
    }

    fn changes_stats(&self) -> bool {
        self.power != 0 || self.toughness != 0
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Duration {
    WhileSourcePresent,
    UntilEndOfTurn,
    UntilEndOfCombat,
    UntilNextUpkeep,
    UntilEndOfGame,
    UntilNextTurn,
    UntilEndOfNextTurn,
    UntilRecipientControllerUntap,
    UntilControlChange,
    ZoneObject,
    UntilUnattached,
    UntilSourceLeaves,
    UntilSourceBattlefieldExit,
    UntilSourceControlChanges,
    UntilSourceLeavesOrUntaps,
    UntilSourceControlChangesOrUntaps,
}

impl Duration {
    /// Whether the duration requires a source continuity snapshot.
    pub const fn source_bound(self) -> bool {
        matches!(
            self,
            Self::UntilSourceLeaves
                | Self::UntilSourceControlChanges
                | Self::UntilSourceLeavesOrUntaps
                | Self::UntilSourceControlChangesOrUntaps
        )
    }

    pub const fn requires_source_controller(self) -> bool {
        matches!(
            self,
            Self::UntilSourceControlChanges | Self::UntilSourceControlChangesOrUntaps
        )
    }

    pub const fn requires_tapped_source(self) -> bool {
        matches!(
            self,
            Self::UntilSourceLeavesOrUntaps | Self::UntilSourceControlChangesOrUntaps
        )
    }

    pub const fn expires_on_turn_end(self) -> bool {
        matches!(self, Self::UntilEndOfTurn)
    }

    pub const fn expires_on_combat_end(self) -> bool {
        matches!(self, Self::UntilEndOfCombat)
    }

    pub const fn expires_on_next_upkeep(self) -> bool {
        matches!(self, Self::UntilNextUpkeep)
    }

    pub const fn expires_on_next_turn(self) -> bool {
        matches!(self, Self::UntilNextTurn)
    }

    pub const fn expires_on_end_of_next_turn(self) -> bool {
        matches!(self, Self::UntilEndOfNextTurn)
    }

    pub const fn expires_on_recipient_untap(self) -> bool {
        matches!(self, Self::UntilRecipientControllerUntap)
    }

    pub const fn expires_on_control_change(self) -> bool {
        matches!(self, Self::UntilControlChange)
    }

    pub const fn expires_on_unattach(self) -> bool {
        matches!(self, Self::UntilUnattached)
    }

    pub const fn expires_on_source_departure(self) -> bool {
        matches!(
            self,
            Self::WhileSourcePresent
                | Self::UntilSourceLeaves
                | Self::UntilSourceBattlefieldExit
                | Self::UntilSourceControlChanges
                | Self::UntilSourceLeavesOrUntaps
                | Self::UntilSourceControlChangesOrUntaps
        )
    }

    pub const fn expires_on_source_untap(self) -> bool {
        matches!(
            self,
            Self::UntilSourceLeavesOrUntaps | Self::UntilSourceControlChangesOrUntaps
        )
    }

    pub const fn expires_on_source_control_change(self) -> bool {
        matches!(
            self,
            Self::UntilSourceControlChanges | Self::UntilSourceControlChangesOrUntaps
        )
    }

    pub const fn expires_on_zone_change(self) -> bool {
        matches!(self, Self::ZoneObject)
    }

    pub const fn lasts_until_end_of_game(self) -> bool {
        matches!(self, Self::UntilEndOfGame)
    }
}

/// Scope for Layer 7c `modify_by_linked_exile_stats`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedExileModifierScope {
    SelfCreatureStats,
    EquippedPower,
}

/// Recipient-local or shared quantity kinds for `modify_power_toughness_by_recipient_quantity`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RecipientQuantityKind {
    Colors,
    Counters,
    ManaSymbols,
    CreatureTypes,
    SharedCreatureTypes,
    OtherSameNameCreatures,
}

/// Typed operand for Layer 7c `modify_power_toughness_by_recipient_quantity`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RecipientQuantityOperand {
    pub kind: RecipientQuantityKind,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub counter: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_color: Option<ManaColor>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub maximum: Option<u32>,
    pub power_coeff: i32,
    pub toughness_coeff: i32,
}

impl RecipientQuantityOperand {
    pub fn validate(&self) -> Result<(), Error> {
        if self.power_coeff == 0 && self.toughness_coeff == 0 {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "recipient quantity modifier requires nonzero coefficients",
            ));
        }
        if self.maximum == Some(0) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "recipient quantity maximum must be positive",
            ));
        }
        match self.kind {
            RecipientQuantityKind::Counters => {
                if self
                    .counter
                    .as_deref()
                    .is_none_or(|name| name.trim().is_empty())
                    || self.mana_color.is_some()
                {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "counter recipient quantity requires a counter name only",
                    ));
                }
            }
            RecipientQuantityKind::ManaSymbols => {
                if self
                    .mana_color
                    .is_none_or(|color| color == ManaColor::Colorless)
                    || self.counter.is_some()
                {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "mana symbol recipient quantity requires an actual color only",
                    ));
                }
            }
            RecipientQuantityKind::Colors
            | RecipientQuantityKind::CreatureTypes
            | RecipientQuantityKind::SharedCreatureTypes
            | RecipientQuantityKind::OtherSameNameCreatures => {
                if self.counter.is_some() || self.mana_color.is_some() {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "unexpected counter or mana color for recipient quantity kind",
                    ));
                }
            }
        }
        Ok(())
    }
}

/// Typed representations of the 14 layer operations added to close native parity gaps.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum LayerOperation {
    CopyValues { values: CopyValues },
    FaceDown { values: FaceDownValues },
    AddOracleNames { digest: String, names: Vec<String> },
    AddRulesText { line: String },
    InsertNameSticker { edit: NameStickerEdit },
    SetCapturedTextBox { snapshot: TextBoxSnapshot },
    TransferText { mode: TextTransferMode, donor: ObjectRef },
    RemoveColorProtection { color: ManaColor },
    RemoveDefensiveKeywordFamilies,
    ModifyByLinkedExileStats { scope: LinkedExileModifierScope, source: ObjectRef },
    ModifyPowerToughnessByRecipientQuantity { operand: RecipientQuantityOperand },
    ModifyPowerToughnessIfNoAbilities { power: i32, toughness: i32 },
    SetLinkedExileCreatureStats { source: ObjectRef },
    SetLinkedExileCreatureSubtypes { source: ObjectRef },
}

impl LayerOperation {
    /// Rules layer number matching Python `_OPERATION_LAYERS`.
    pub const fn layer(&self) -> u8 {
        match self {
            Self::CopyValues { .. } | Self::FaceDown { .. } => 1,
            Self::AddOracleNames { .. }
            | Self::InsertNameSticker { .. }
            | Self::SetCapturedTextBox { .. }
            | Self::TransferText { .. } => 3,
            Self::SetLinkedExileCreatureSubtypes { .. } => 4,
            Self::AddRulesText { .. }
            | Self::RemoveColorProtection { .. }
            | Self::RemoveDefensiveKeywordFamilies => 6,
            Self::ModifyByLinkedExileStats { .. }
            | Self::ModifyPowerToughnessByRecipientQuantity { .. }
            | Self::ModifyPowerToughnessIfNoAbilities { .. }
            | Self::SetLinkedExileCreatureStats { .. } => 7,
        }
    }

    pub const fn op_name(&self) -> &'static str {
        match self {
            Self::CopyValues { .. } => "copy_values",
            Self::FaceDown { .. } => "face_down",
            Self::AddOracleNames { .. } => "add_oracle_names",
            Self::AddRulesText { .. } => "add_rules_text",
            Self::InsertNameSticker { .. } => "insert_name_sticker",
            Self::SetCapturedTextBox { .. } => "set_captured_text_box",
            Self::TransferText { .. } => "transfer_text",
            Self::RemoveColorProtection { .. } => "remove_color_protection",
            Self::RemoveDefensiveKeywordFamilies => "remove_defensive_keyword_families",
            Self::ModifyByLinkedExileStats { .. } => "modify_by_linked_exile_stats",
            Self::ModifyPowerToughnessByRecipientQuantity { .. } => {
                "modify_power_toughness_by_recipient_quantity"
            }
            Self::ModifyPowerToughnessIfNoAbilities { .. } => {
                "modify_power_toughness_if_no_abilities"
            }
            Self::SetLinkedExileCreatureStats { .. } => "set_linked_exile_creature_stats",
            Self::SetLinkedExileCreatureSubtypes { .. } => "set_linked_exile_creature_subtypes",
        }
    }

    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::CopyValues { values } => values.validate(),
            Self::FaceDown { values } => values.validate(),
            Self::AddOracleNames { digest, names } => {
                if digest.trim().is_empty() || names.iter().any(|name| name.trim().is_empty()) {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "add_oracle_names requires a non-empty digest and names",
                    ));
                }
                Ok(())
            }
            Self::AddRulesText { line } => {
                if line.trim().is_empty() {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "add_rules_text requires a non-empty rules line",
                    ));
                }
                Ok(())
            }
            Self::InsertNameSticker { edit } => edit.validate(),
            Self::RemoveColorProtection { color } => {
                if *color == ManaColor::Colorless {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "remove_color_protection requires an actual color",
                    ));
                }
                Ok(())
            }
            Self::ModifyPowerToughnessByRecipientQuantity { operand } => operand.validate(),
            Self::ModifyPowerToughnessIfNoAbilities { power, toughness } => {
                if *power == 0 && *toughness == 0 {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "modify_power_toughness_if_no_abilities requires a nonzero delta",
                    ));
                }
                Ok(())
            }
            Self::SetCapturedTextBox { .. }
            | Self::TransferText { .. }
            | Self::RemoveDefensiveKeywordFamilies
            | Self::ModifyByLinkedExileStats { .. }
            | Self::SetLinkedExileCreatureStats { .. }
            | Self::SetLinkedExileCreatureSubtypes { .. } => Ok(()),
        }
    }
}

/// Deterministic Layer 7c delta for recipient-local quantities.
/// Fails closed when external context (mana symbols, shared types, same-name peers) is absent.
pub fn evaluate_recipient_quantity_delta(
    card: &Card,
    colors: &[ManaColor],
    creature_subtypes: &[String],
    operand: &RecipientQuantityOperand,
) -> Result<(i32, i32), Error> {
    operand.validate()?;
    let raw_count: u64 = match operand.kind {
        RecipientQuantityKind::Colors => colors
            .iter()
            .filter(|color| **color != ManaColor::Colorless)
            .count() as u64,
        RecipientQuantityKind::Counters => {
            let name = operand.counter.as_deref().ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidArtifact,
                    "counter recipient quantity missing counter name",
                )
            })?;
            u64::from(*card.counters.get(name).unwrap_or(&0))
        }
        RecipientQuantityKind::CreatureTypes => creature_subtypes.len() as u64,
        RecipientQuantityKind::ManaSymbols
        | RecipientQuantityKind::SharedCreatureTypes
        | RecipientQuantityKind::OtherSameNameCreatures => {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "recipient quantity kind requires external mana-cost or peer-name context",
            ));
        }
    };
    let capped = operand
        .maximum
        .map_or(raw_count, |max| raw_count.min(u64::from(max)));
    let count = i32::try_from(capped).map_err(|_| stat_range_error())?;
    let dp = operand
        .power_coeff
        .checked_mul(count)
        .ok_or_else(stat_range_error)?;
    let dt = operand
        .toughness_coeff
        .checked_mul(count)
        .ok_or_else(stat_range_error)?;
    Ok((dp, dt))
}

/// Layer 7c `modify_power_toughness_if_no_abilities`.
/// Returns `Ok(false)` when the recipient has any ability (condition unmet),
/// `Ok(true)` when the delta was applied.
pub fn apply_modify_if_no_abilities(
    power_slot: &mut Option<i32>,
    toughness_slot: &mut Option<i32>,
    has_any_ability: bool,
    delta_power: i32,
    delta_toughness: i32,
) -> Result<bool, Error> {
    if has_any_ability {
        return Ok(false);
    }
    let (Some(power), Some(toughness)) = (*power_slot, *toughness_slot) else {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "modify_power_toughness_if_no_abilities requires creature stats",
        ));
    };
    *power_slot = Some(power.checked_add(delta_power).ok_or_else(stat_range_error)?);
    *toughness_slot = Some(
        toughness
            .checked_add(delta_toughness)
            .ok_or_else(stat_range_error)?,
    );
    Ok(true)
}

/// Resolve Layer 7b/7c linked-exile creature stats from live face-up exile links.
/// Fails closed if no live face-up creature card is linked to `source`.
pub fn resolve_linked_exile_stats(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    scope: LinkedExileModifierScope,
) -> Result<(i32, i32), Error> {
    let linked = state.linked_exile_return_targets(source, ExileLinkLifetime::LinkedSourceEffect);
    if linked.is_empty() {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "linked exile stat operation requires at least one live linked exiled object",
        ));
    }
    let mut total_power: i64 = 0;
    let mut total_toughness: i64 = 0;
    let mut saw_creature = false;
    for (subject, _) in linked {
        let card = state.object(subject)?;
        let printed = definition(catalog, card)?;
        if !printed.has_type(CardType::Creature) {
            continue;
        }
        let (Some(power), Some(toughness)) = (printed.power, printed.toughness) else {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "linked exiled creature lacks fixed printed power and toughness",
            ));
        };
        saw_creature = true;
        total_power = total_power
            .checked_add(i64::from(power))
            .ok_or_else(stat_range_error)?;
        total_toughness = match scope {
            LinkedExileModifierScope::SelfCreatureStats => total_toughness
                .checked_add(i64::from(toughness))
                .ok_or_else(stat_range_error)?,
            LinkedExileModifierScope::EquippedPower => total_toughness,
        };
    }
    if !saw_creature {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "linked exile stat operation found no linked exiled creature",
        ));
    }
    Ok((
        i32::try_from(total_power).map_err(|_| stat_range_error())?,
        i32::try_from(total_toughness).map_err(|_| stat_range_error())?,
    ))
}

/// Resolve Layer 4 `set_linked_exile_creature_subtypes` from live face-up exile links.
/// Fails closed when no live linked exiled object is present.
pub fn resolve_linked_exile_subtypes(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
) -> Result<Vec<String>, Error> {
    let linked = state.linked_exile_return_targets(source, ExileLinkLifetime::LinkedSourceEffect);
    if linked.is_empty() {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "linked exile subtype operation requires at least one live linked exiled object",
        ));
    }
    let mut subtypes = Vec::new();
    for (subject, _) in linked {
        let card = state.object(subject)?;
        let printed = definition(catalog, card)?;
        if !printed.has_type(CardType::Creature) {
            continue;
        }
        for subtype in &printed.subtypes {
            if !subtypes.contains(subtype) {
                subtypes.push(subtype.clone());
            }
        }
    }
    Ok(subtypes)
}

/// A resolution-created modifier retains its exact recipient (CR 611.2c).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TimedModifier {
    pub(super) target: ObjectRef,
    pub(super) duration: Duration,
    pub(super) applied_turn: u64,
    pub(super) modifier: Modifier,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) declaration_rule: Option<DeclarationRestriction>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) keyword_timestamp: Option<u64>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(super) keyword_loss: Vec<Keyword>,
}

impl TimedModifier {
    fn empty_at(target: ObjectRef, applied_turn: u64) -> Self {
        Self {
            target,
            duration: Duration::UntilEndOfTurn,
            applied_turn,
            modifier: Modifier {
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
            },
            declaration_rule: None,
            keyword_timestamp: None,
            keyword_loss: Vec::new(),
        }
    }
}

fn push_unique<T: PartialEq>(target: &mut Vec<T>, item: T) {
    if !target.contains(&item) {
        target.push(item);
    }
}

fn extend_unique<T: Copy + PartialEq>(target: &mut Vec<T>, items: &[T]) {
    for &item in items {
        push_unique(target, item);
    }
}

fn keywords_unique(keywords: &[Keyword]) -> bool {
    keywords
        .iter()
        .enumerate()
        .all(|(index, keyword)| !keywords[..index].contains(keyword))
}

fn duration_survived_cleanup(duration: Duration, applied_turn: u64, current_turn: u64) -> bool {
    ((duration.expires_on_turn_end() || duration.expires_on_combat_end())
        && applied_turn != current_turn)
        || ((duration.expires_on_end_of_next_turn()
            || duration.expires_on_next_turn()
            || duration.expires_on_next_upkeep())
            && current_turn > applied_turn.saturating_add(1))
}

fn validate_temporary_recipients<'a>(
    state: &'a State,
    recipients: &[ObjectRef],
) -> Result<Vec<&'a Card>, Error> {
    let mut seen = BTreeSet::new();
    let mut cards = Vec::with_capacity(recipients.len());
    for &target in recipients {
        if !seen.insert(target) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "temporary modifier recipient repeated",
            ));
        }
        cards.push(temporary_recipient(state, target)?);
    }
    Ok(cards)
}

#[derive(Clone, Copy)]
enum StaticEffect<'a> {
    Fixed(&'a ContinuousModifier),
    Qualified(&'a QualifiedContinuousModifier),
}

impl<'a> StaticEffect<'a> {
    fn base(self) -> &'a ContinuousModifier {
        match self {
            Self::Fixed(value) => value,
            Self::Qualified(value) => &value.base,
        }
    }
}

pub(super) struct StaticSources<'a> {
    catalog: &'a Catalog,
    sources: Vec<(&'a Card, StaticEffect<'a>)>,
    band_grants: Vec<(&'a Card, &'a RecipientBinding, &'a BandQuality)>,
    pub(super) equipment_grants: Vec<(&'a Card, &'a CardDefinition, &'a EquipGrant)>,
}

impl<'a> StaticSources<'a> {
    pub(super) fn collect(state: &'a State, catalog: &'a Catalog) -> Result<Self, Error> {
        let mut sources = Vec::new();
        let mut equipment_grants = Vec::new();
        let mut band_grants = Vec::new();
        for source in state
            .battlefield()
            .filter(|source| !source.phased_out && !source.face_down)
        {
            if catalog.schema_version() >= 6
                && !source.attachments.is_empty()
                && early_facts(state, catalog, source)?
                    .ability_loss_at
                    .is_some()
            {
                continue;
            }
            let owner = definition(catalog, source)?;
            for ability in &owner.abilities {
                match &ability.kind {
                    AbilityKind::Continuous { modifier } => {
                        sources.push((source, StaticEffect::Fixed(modifier)));
                    }
                    AbilityKind::QualifiedContinuous { modifier } => {
                        sources.push((source, StaticEffect::Qualified(modifier)));
                    }
                    AbilityKind::QualifiedContinuousGroup { modifiers } => {
                        sources.extend(
                            modifiers
                                .iter()
                                .map(|modifier| (source, StaticEffect::Qualified(modifier))),
                        );
                    }
                    AbilityKind::EquipGrant { grant } => equipment_grants.push((source, owner, grant)),
                    AbilityKind::BandsWithOther { recipients, quality } => {
                        band_grants.push((source, recipients, quality));
                    }
                    _ => {}
                }
            }
        }
        Ok(Self { catalog, sources, equipment_grants, band_grants })
    }
}

pub(super) struct ResultValues {
    pub(super) power: Option<i32>,
    pub(super) toughness: Option<i32>,
    pub(super) keywords: Vec<Keyword>,
    pub(super) protection: Vec<ProtectionQuality>,
    pub(super) hexproof_from: Vec<ManaColor>,
    pub(super) declaration_rules: Vec<DeclarationRestriction>,
    pub(super) band_qualities: Vec<BandQuality>,
}

impl ResultValues {
    pub(super) fn printed(printed: Option<&CardDefinition>) -> Self {
        Self {
            power: printed.and_then(|printed| printed.power),
            toughness: printed.and_then(|printed| printed.toughness),
            keywords: printed.map_or_else(Vec::new, |printed| printed.keywords.clone()),
            protection: Vec::new(),
            hexproof_from: Vec::new(),
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
        }
    }
}

struct AdditiveValues {
    stats: Stats,
    keywords: Vec<Keyword>,
    protection: Vec<ProtectionQuality>,
    hexproof_from: Vec<ManaColor>,
    declaration_rules: Vec<DeclarationRestriction>,
    band_qualities: Vec<BandQuality>,
}

impl AdditiveValues {
    fn adjust_stats(&mut self, opcode: u8, power: i64, toughness: i64) -> Result<(), Error> {
        if self.stats == (None, None) {
            return Ok(());
        }
        self.stats = stat_operations::apply([(opcode, power, toughness)], self.stats, true, None)
            .ok_or_else(stat_range_error)?;
        Ok(())
    }

    fn apply_stats(&mut self, modifier: &Modifier, opcode: u8) -> Result<(), Error> {
        self.adjust_stats(
            opcode,
            i64::from(modifier.power),
            i64::from(modifier.toughness),
        )
    }

    fn apply_protection(&mut self, qualities: &[ProtectionQuality]) {
        extend_unique(&mut self.protection, qualities);
    }

    fn apply_declaration_rule(&mut self, rule: &DeclarationRestriction) {
        if !self.declaration_rules.contains(rule) {
            self.declaration_rules.push(rule.clone());
        }
    }

    fn finish(self) -> Result<ResultValues, Error> {
        let narrow = |value: Option<i64>| {
            value
                .map(i32::try_from)
                .transpose()
                .map_err(|_| stat_range_error())
        };
        Ok(ResultValues {
            power: narrow(self.stats.0)?,
            toughness: narrow(self.stats.1)?,
            keywords: self.keywords,
            protection: self.protection,
            hexproof_from: self.hexproof_from,
            declaration_rules: self.declaration_rules,
            band_qualities: self.band_qualities,
        })
    }
}

fn stat_range_error() -> Error {
    Error::new(
        ErrorCode::InvalidState,
        "effective creature stats exceed supported range",
    )
}

fn turn_duration_error() -> Error {
    Error::new(
        ErrorCode::InvalidState,
        "turn-limited characteristic modifier survived cleanup",
    )
}

fn binding_matches(
    state: &State,
    catalog: &Catalog,
    source: &Card,
    recipient: &Card,
    binding: &RecipientBinding,
) -> Result<bool, Error> {
    Ok(match binding {
        RecipientBinding::Battlefield { .. }
        | RecipientBinding::BattlefieldOfChosenColor { .. } => true,
        RecipientBinding::AttachedObject { .. } => {
            current_object_attachment(state, source.reference())?
                .is_some_and(|link| link.recipient == recipient.reference())
        }
        RecipientBinding::SourceObject { .. } => source.reference() == recipient.reference(),
        RecipientBinding::SoulbondPair { .. } => {
            let read = CharacteristicRead::new(state, catalog);
            live_soulbond_partner(&read, source.reference())?.is_some_and(|partner| {
                recipient.reference() == source.reference() || recipient.reference() == partner
            })
        }
        RecipientBinding::SourceRingBearerObject { .. }
        | RecipientBinding::SourceControlledAuraRecipient { .. }
        | RecipientBinding::SourceBlockCounterpartObject { .. }
        | RecipientBinding::SourceCounterPlacementRecipient { .. }
        | RecipientBinding::SourceAttackHistoryRecipient { .. }
        | RecipientBinding::SourceNamedLandRecipient { .. } => {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "relationship-scoped continuous recipient requires a live relationship index",
            ));
        }
    })
}

/// Earlier facts establish membership, and layer 7a precedes additive stats.
pub(super) fn current_values(
    state: &State,
    card: &Card,
    early: &EarlyFacts<'_>,
    sources: &StaticSources<'_>,
) -> Result<ResultValues, Error> {
    let base = base_values(state, sources.catalog, card, early, card.controller)?;
    let opcode = stat_operations::operation_code("modify_power_toughness")
        .ok_or_else(|| Error::new(ErrorCode::InvalidState, "missing layer-seven operation"))?;
    let mut values = AdditiveValues {
        stats: (base.power.map(i64::from), base.toughness.map(i64::from)),
        keywords: base.keywords,
        protection: base.protection,
        hexproof_from: base.hexproof_from,
        declaration_rules: base.declaration_rules,
        band_qualities: base.band_qualities,
    };
    let counter_delta = i64::from(*card.counters.get("+1/+1").unwrap_or(&0))
        - i64::from(*card.counters.get("-1/-1").unwrap_or(&0));
    if counter_delta != 0 {
        values.adjust_stats(opcode, counter_delta, counter_delta)?;
    }
    let earlier = PredicateFacts::before_modifiers(card, early);
    let timed = || {
        state
            .continuous_effects
            .iter()
            .filter(|effect| effect.target == card.reference())
    };
    let mut keyword_edits = (early.ability_loss_at.is_some()
        || timed().any(|effect| !effect.keyword_loss.is_empty()))
    .then(Vec::new);
    for (name, &amount) in &card.counters {
        if amount == 0 {
            continue;
        }
        let Some(kind @ CounterKind::Keyword(keyword)) = CounterKind::for_name(name) else {
            continue;
        };
        // Old counter records derive their ordering from the occurrence's
        // timestamp. New placements carry their own authenticated stamp.
        let timestamp = state.counter_timestamp(card.reference(), kind)?.unwrap_or(card.timestamp);
        keyword_edits.get_or_insert_with(Vec::new).push(StampedKeywordEdit {
            timestamp,
            edit: KeywordEdit::GrantOne(keyword.keyword()),
        });
    }
    let last_hexproof_loss = timed()
        .filter(|effect| effect.keyword_loss.contains(&Keyword::Hexproof))
        .filter_map(|effect| effect.keyword_timestamp)
        .max();
    if let (Some(edits), Some(timestamp)) = (&mut keyword_edits, early.ability_loss_at) {
        edits.push(StampedKeywordEdit {
            timestamp,
            edit: KeywordEdit::RemoveAll,
        });
    }
    for &(source, active) in &sources.sources {
        let effect = active.base();
        if !binding_matches(state, sources.catalog, source, card, &effect.recipients)? {
            continue;
        }
        let timestamp = if matches!(effect.recipients, RecipientBinding::AttachedObject { .. }) {
            source.attachment_timestamp.unwrap_or(source.timestamp)
        } else {
            source.timestamp
        };
        let predicate = effect.recipients.predicate();
        if predicate.needs_completed_facts() {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "static modifier requires unavailable completed characteristic dependencies",
            ));
        }
        let context = MatchContext {
            controller: source.controller,
            source: Some(source.reference()),
        };
        if !earlier.matches(predicate, context) {
            continue;
        }
        if matches!(
            effect.recipients,
            RecipientBinding::BattlefieldOfChosenColor { .. }
        ) {
            let color = state.chosen_color(source.reference()).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "live chosen-color modifier requires its entry designation",
                )
            })?;
            if !earlier.has_color(color) {
                continue;
            }
        }
        if let StaticEffect::Qualified(qualified) = active {
            if let Some(condition) = &qualified.condition
                && !public_condition_holds(
                    state,
                    sources.catalog,
                    condition,
                    context,
                    Some(card.reference()),
                )?
            {
                continue;
            }
            if let Some(quantity) = &qualified.quantity
                && let Some((power, toughness)) =
                    quantity_stat_deltas(state, sources.catalog, quantity, context)?
            {
                values.adjust_stats(opcode, i64::from(power), i64::from(toughness))?;
            }
            if early.ability_loss_at.is_none_or(|loss| timestamp >= loss) {
                values.apply_protection(&qualified.protection);
                if last_hexproof_loss.is_none_or(|loss| timestamp > loss) {
                    extend_unique(&mut values.hexproof_from, &qualified.hexproof_from);
                }
            }
            for rule in &qualified.declaration_rules {
                values.apply_declaration_rule(rule);
            }
        }
        values.apply_stats(&effect.modifier, opcode)?;
        if let Some(edits) = &mut keyword_edits {
            if !effect.modifier.keywords.is_empty() {
                edits.push(StampedKeywordEdit {
                    timestamp,
                    edit: KeywordEdit::Grant(&effect.modifier.keywords),
                });
            }
        } else {
            grant_keywords(&mut values.keywords, &effect.modifier.keywords);
        }
    }
    for &(source, recipients, quality) in &sources.band_grants {
        let context = MatchContext {
            controller: source.controller,
            source: Some(source.reference()),
        };
        if early.ability_loss_at.is_none_or(|loss| source.timestamp >= loss)
            && earlier.matches(recipients.predicate(), context)
            && binding_matches(state, sources.catalog, source, card, recipients)?
        {
            if !values.band_qualities.contains(quality) {
                values.band_qualities.push(quality.clone());
            }
        }
    }
    for effect in timed() {
        if duration_survived_cleanup(effect.duration, effect.applied_turn, state.turn_sequence())
            && (effect.duration.expires_on_turn_end()
                || effect.duration.expires_on_end_of_next_turn())
        {
            return Err(turn_duration_error());
        }
        values.apply_stats(&effect.modifier, opcode)?;
        if let Some(edits) = &mut keyword_edits {
            if !effect.modifier.keywords.is_empty() || !effect.keyword_loss.is_empty() {
                let timestamp = effect
                    .keyword_timestamp
                    .ok_or_else(invalid_keyword_journal)?;
                let edit = if effect.keyword_loss.is_empty() {
                    KeywordEdit::Grant(&effect.modifier.keywords)
                } else {
                    KeywordEdit::Remove(&effect.keyword_loss)
                };
                edits.push(StampedKeywordEdit { timestamp, edit });
            }
        } else {
            grant_keywords(&mut values.keywords, &effect.modifier.keywords);
        }
        if let Some(rule) = &effect.declaration_rule {
            values.apply_declaration_rule(rule);
        }
    }
    if let Some(edits) = &mut keyword_edits {
        apply_keyword_edits(&mut values.keywords, edits);
    }
    values.finish()
}

pub fn add_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    modifier: Modifier,
) -> Result<(), Error> {
    add_until_end_of_turn_set(state, catalog, &[target], modifier)
}

/// Resolve a quantity-scaled stat delta at resolution time (CR 611.2c) and
/// install it on `recipients` until end of turn. Returns `Ok(false)` when the
/// quantity receiver is unavailable or the resolved modifier is empty.
pub fn add_quantity_until_end_of_turn_set(
    state: &mut State,
    catalog: &Catalog,
    recipients: &[ObjectRef],
    quantity: &QuantityModifier,
    keywords: Vec<Keyword>,
    context: MatchContext,
) -> Result<bool, Error> {
    let Some((power, toughness)) = quantity_stat_deltas(state, catalog, quantity, context)? else {
        return Ok(false);
    };
    let modifier = Modifier {
        power,
        toughness,
        keywords,
    };
    if modifier.is_empty() || recipients.is_empty() {
        return Ok(false);
    }
    add_until_end_of_turn_set(state, catalog, recipients, modifier)?;
    Ok(true)
}

/// Resolve a quantity-scaled stat delta at resolution time (CR 611.2c) and
/// install it on a single live target until end of turn.
pub fn add_quantity_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    quantity: &QuantityModifier,
    keywords: Vec<Keyword>,
    context: MatchContext,
) -> Result<bool, Error> {
    add_quantity_until_end_of_turn_set(state, catalog, &[target], quantity, keywords, context)
}

pub fn add_declaration_restriction_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    rule: DeclarationRestriction,
) -> Result<(), Error> {
    rule.validate(catalog.schema_version())?;
    let recipient = temporary_recipient(state, target)?;
    if !early_facts(state, catalog, recipient)?.has_type(CardType::Creature) {
        return Err(Error::new(
            ErrorCode::IllegalAction,
            "temporary declaration restriction requires a creature",
        ));
    }
    let applied_turn = state.turn_sequence();
    state.continuous_effects.push(TimedModifier {
        declaration_rule: Some(rule),
        ..TimedModifier::empty_at(target, applied_turn)
    });
    Ok(())
}

fn temporary_recipient(state: &State, target: ObjectRef) -> Result<&Card, Error> {
    state
        .card(target.id)
        .filter(|card| {
            card.reference() == target && card.zone == Zone::Battlefield && !card.phased_out
        })
        .ok_or_else(|| {
            Error::new(
                ErrorCode::IllegalAction,
                "temporary modifier needs a current battlefield incarnation",
            )
        })
}

/// Install a checked, already-selected group as one journal change.
pub fn add_until_end_of_turn_set(
    state: &mut State,
    catalog: &Catalog,
    recipients: &[ObjectRef],
    modifier: Modifier,
) -> Result<(), Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("layers.apply_temporary_set");
    if !modifier.is_valid() || (catalog.schema_version() < 6 && modifier.requires_v6()) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "invalid temporary characteristic modifier",
        ));
    }
    {
        let sources = StaticSources::collect(state, catalog)?;
        for card in validate_temporary_recipients(state, recipients)? {
            let early = early_facts(state, catalog, card)?;
            if modifier.changes_stats() {
                if !early.has_type(CardType::Creature) {
                    return Err(Error::new(
                        ErrorCode::IllegalAction,
                        "temporary P/T modifier requires a creature",
                    ));
                }
                let current = current_values(state, card, &early, &sources)?;
                current
                    .power
                    .and_then(|power| power.checked_add(modifier.power))
                    .ok_or_else(stat_range_error)?;
                current
                    .toughness
                    .and_then(|toughness| toughness.checked_add(modifier.toughness))
                    .ok_or_else(stat_range_error)?;
            }
        }
    }
    let applied_turn = state.turn_sequence();
    let keyword_timestamp =
        if catalog.schema_version() >= 6 && !modifier.keywords.is_empty() && !recipients.is_empty()
        {
            Some(state.next_timestamp()?)
        } else {
            None
        };
    state
        .continuous_effects
        .extend(recipients.iter().map(|&target| TimedModifier {
            target,
            duration: Duration::UntilEndOfTurn,
            applied_turn,
            modifier: modifier.clone(),
            declaration_rule: None,
            keyword_timestamp,
            keyword_loss: Vec::new(),
        }));
    Ok(())
}

/// The resolving operation supplies one checked, untargeted receiver set.
pub fn remove_keywords_until_end_of_turn_set(
    state: &mut State,
    catalog: &Catalog,
    recipients: &[ObjectRef],
    keywords: Vec<Keyword>,
) -> Result<(), Error> {
    if catalog.schema_version() < 6 || !valid_keyword_loss(&keywords) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "unsupported timed keyword removal",
        ));
    }
    for card in validate_temporary_recipients(state, recipients)? {
        early_facts(state, catalog, card)?;
    }
    if recipients.is_empty() {
        return Ok(());
    }
    let applied_turn = state.turn_sequence();
    let keyword_timestamp = Some(state.next_timestamp()?);
    state
        .continuous_effects
        .extend(recipients.iter().map(|&target| TimedModifier {
            keyword_timestamp,
            keyword_loss: keywords.clone(),
            ..TimedModifier::empty_at(target, applied_turn)
        }));
    Ok(())
}

fn valid_keyword_loss(keywords: &[Keyword]) -> bool {
    !keywords.is_empty() && keywords_unique(keywords)
}

fn invalid_keyword_journal() -> Error {
    Error::new(ErrorCode::InvalidState, "malformed timed keyword ordering")
}

/// Remove locked entries whose incarnation left play after its LKI was captured.
pub fn prune_stale_modifiers(state: &mut State) -> usize {
    let mut journal = std::mem::take(&mut state.continuous_effects);
    let initial = journal.len();
    journal.retain(|effect| {
        state
            .card(effect.target.id)
            .is_some_and(|card| card.reference() == effect.target && card.zone == Zone::Battlefield)
    });
    let pruned = initial - journal.len();
    state.continuous_effects = journal;
    pruned
}

/// Invoke at the scheduler's CR 514.2 cleanup mutation boundary.
pub fn expire_end_of_turn(state: &mut State) {
    state
        .continuous_effects
        .retain(|effect| !effect.duration.expires_on_turn_end());
}

/// Invoke at the end-of-combat boundary (CR 511.3).
pub fn expire_end_of_combat(state: &mut State) {
    state
        .continuous_effects
        .retain(|effect| !effect.duration.expires_on_combat_end());
}

/// Invoke when a new turn begins.
pub fn expire_on_turn_advance(state: &mut State) {
    let current_turn = state.turn_sequence();
    state.continuous_effects.retain(|effect| {
        if effect.duration.expires_on_next_turn() {
            effect.applied_turn == current_turn
        } else if effect.duration.expires_on_end_of_next_turn() {
            current_turn <= effect.applied_turn.saturating_add(1)
        } else {
            true
        }
    });
}

/// Invoke at the upkeep boundary for `UntilNextUpkeep` effects.
pub fn expire_on_upkeep(state: &mut State) {
    let current_turn = state.turn_sequence();
    state
        .continuous_effects
        .retain(|effect| !(effect.duration.expires_on_next_upkeep() && current_turn > effect.applied_turn));
}

pub fn validate_journal(state: &State, catalog: &Catalog) -> Result<(), Error> {
    let current_turn = state.turn_sequence();
    for effect in &state.continuous_effects {
        if effect.applied_turn > current_turn {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "continuous modifier applied_turn exceeds current turn sequence",
            ));
        }
        if duration_survived_cleanup(effect.duration, effect.applied_turn, current_turn) {
            return Err(turn_duration_error());
        }
        let ordered = !effect.keyword_loss.is_empty() || !effect.modifier.keywords.is_empty();
        if (catalog.schema_version() >= 6 && ordered) != effect.keyword_timestamp.is_some()
            || catalog.schema_version() < 6 && (!effect.keyword_loss.is_empty() || effect.modifier.requires_v6())
            || effect
                .keyword_timestamp
                .is_some_and(|time| time == 0 || time > state.timestamp())
        {
            return Err(invalid_keyword_journal());
        }
        let valid = match &effect.declaration_rule {
            Some(rule) => {
                effect.keyword_loss.is_empty()
                    && effect.modifier.is_empty()
                    && rule.validate(catalog.schema_version()).is_ok()
            }
            None if !effect.keyword_loss.is_empty() => {
                effect.modifier.is_empty() && valid_keyword_loss(&effect.keyword_loss)
            }
            None => effect.modifier.is_valid(),
        };
        if !valid || !state.recognized_incarnation(effect.target) {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "malformed continuous modifier or unknown object incarnation",
            ));
        }
    }
    Ok(())
}
