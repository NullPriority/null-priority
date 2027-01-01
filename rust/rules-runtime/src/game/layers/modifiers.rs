use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::definition;
use super::facts::{CharacteristicFacts, CharacteristicRead};
use super::soulbond::live_soulbond_partner;
use super::forms::{
    CopyValues, EarlyFacts, FaceDownValues, NameStickerEdit, TextBoxSnapshot, TextTransferMode,
    early_facts, is_non_creature_subtype,
};
use super::keyword_order::{KeywordEdit, StampedKeywordEdit, apply_keyword_edits, grant_keywords};
use super::predicates::{MatchContext, PredicateFacts, matches_with_state};
use super::quantities::{
    base_values, public_condition_holds, quantity_stat_deltas_excluding_recipient,
};
use crate::game::artifacts::continuous::{
    EquipGrant, GrantedAbility, HexproofQuality, QualifiedContinuousModifier, RecipientBinding,
    RecipientQuantityKind as ContinuousRecipientQuantityKind, RecipientQuantityModifier,
};
use crate::game::artifacts::protection::ProtectionQuality;
use crate::game::artifacts::quantity::QuantityModifier;
use crate::game::artifacts::entry::BasicLandType;
use crate::game::artifacts::{
    AbilityKind, CardDefinition, CardType, Catalog, ContinuousModifier, ControllerRelation,
    CounterKind, Keyword, ManaColor,
};
use crate::game::attachments::current_object_attachment;
use crate::game::combat::{BandQuality, declaration_rules::DeclarationRestriction};
use crate::game::events::counter_name;
use crate::game::state::{Card, EmblemObject, ExileLinkLifetime, ObjectId, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};
use crate::stat_operations::{self, Stats};

/// Layer 6 keyword grants/removals and layer 7c stat modifiers with fixed operands.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Modifier {
    pub power: i32,
    pub toughness: i32,
    #[serde(default)]
    pub keywords: Vec<Keyword>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub remove_keywords: Vec<Keyword>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub protection: Vec<crate::game::artifacts::protection::ProtectionQuality>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub granted_abilities: Vec<crate::game::artifacts::continuous::GrantedAbility>,
}

impl Modifier {
    pub fn is_valid(&self) -> bool {
        !self.is_empty()
            && keywords_unique(&self.keywords)
            && keywords_unique(&self.remove_keywords)
            && protection_unique_valid(&self.protection)
            && granted_abilities_unique_valid(&self.granted_abilities)
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "modifier must not be empty",
            ));
        }
        if !keywords_unique(&self.keywords) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "duplicate keyword in modifier",
            ));
        }
        if !keywords_unique(&self.remove_keywords) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "duplicate removed keyword in modifier",
            ));
        }
        for (index, quality) in self.protection.iter().enumerate() {
            quality.validate()?;
            if self.protection[..index].contains(quality) {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "duplicate protection quality in modifier",
                ));
            }
        }
        for (index, ability) in self.granted_abilities.iter().enumerate() {
            ability.validate()?;
            if !matches!(
                ability,
                GrantedAbility::WardGeneric { .. }
                    | GrantedAbility::WardLife { .. }
                    | GrantedAbility::WardCollectEvidence { .. }
                | GrantedAbility::WardDiscardOrGeneric { .. }
                | GrantedAbility::WardDiscardOne | GrantedAbility::WardDiscardRandom
                | GrantedAbility::WardSacrifice { .. }
                | GrantedAbility::WardSacrificePermanent
            ) && self.granted_abilities[..index].contains(ability)
            {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "duplicate granted ability in modifier",
                ));
            }
        }
        Ok(())
    }

    pub fn is_empty(&self) -> bool {
        !self.changes_stats()
            && self.keywords.is_empty()
            && self.remove_keywords.is_empty()
            && self.protection.is_empty()
            && self.granted_abilities.is_empty()
    }

    pub(crate) fn requires_v4(&self) -> bool {
        self.keywords.contains(&Keyword::Shroud)
    }

    pub(crate) fn requires_v6(&self) -> bool {
        !self.remove_keywords.is_empty()
            || !self.granted_abilities.is_empty()
            || self.keywords.iter().copied().any(Keyword::requires_v6)
            || self
                .protection
                .iter()
                .any(crate::game::artifacts::protection::ProtectionQuality::requires_v6)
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
    UntilControllerNextTurn { controller: SeatId, turns_begun: u64 },
    /// A fixed dungeon effect shares the controller clock, with its own
    /// exact change so it cannot restore as an unrestricted stat modifier.
    DungeonRoomUntilControllerNextTurn {
        controller: SeatId,
        turns_begun: u64,
        change: crate::game::artifacts::instruction::NextTurnCreatureChange,
    },
    /// Expires on the specified player's next actual turn, including extra turns.
    UntilPlayersNextTurn { player: SeatId, turns_begun: u64 },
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
    /// A resolution-created effect with its original, continuously tapped source.
    UntilBoundSourceUntaps { source: ObjectRef, snapshot: super::SourceContinuitySnapshot },
    /// CR 702.62a. The same spell or its first permanent retains haste
    /// for the original controller's uninterrupted control tenure.
    UntilSuspendControlChanges { receipt: crate::game::events::EventId, controller: SeatId },
    /// A basic land setting with a locked source and optional phase continuity.
    UntilBoundLandSourceLeaves {
        source: ObjectRef,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        phase_epoch: Option<u64>,
    },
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

/// Exact CR 613.1 / CR 613.4 continuous-effect layer and sublayer ordering.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LayerStep {
    Copy,
    FaceDown,
    Control,
    Text,
    Type,
    Color,
    Ability,
    PowerToughnessCda,
    PowerToughnessSet,
    PowerToughnessModify,
    PowerToughnessSwitch,
}

impl LayerStep {
    /// Rules layer number (`1`..=`7`).
    pub const fn layer(self) -> u8 {
        match self {
            Self::Copy | Self::FaceDown => 1,
            Self::Control => 2,
            Self::Text => 3,
            Self::Type => 4,
            Self::Color => 5,
            Self::Ability => 6,
            Self::PowerToughnessCda
            | Self::PowerToughnessSet
            | Self::PowerToughnessModify
            | Self::PowerToughnessSwitch => 7,
        }
    }
}

/// CR 613.8 / 613.8b: Deterministically order effects within a single layer or
/// sublayer respecting dependency edges, breaking dependency loops strictly in
/// timestamp order (with original-index tie breaking).
///
/// `depends_on(a, b)` returns `true` iff applying `b` before `a` changes what
/// `a` applies to or does (CR 613.8a).
pub fn order_layer_effects<T>(
    items: &mut [T],
    timestamp: impl Fn(&T) -> u64,
    depends_on: impl Fn(&T, &T) -> bool,
) {
    let n = items.len();
    if n <= 1 {
        return;
    }
    let stamps: Vec<u64> = items.iter().map(&timestamp).collect();
    let mut edges = vec![vec![false; n]; n];
    for i in 0..n {
        for j in 0..n {
            if i != j && depends_on(&items[i], &items[j]) {
                edges[i][j] = true;
            }
        }
    }
    let mut remaining = vec![true; n];
    let mut order = Vec::with_capacity(n);
    while order.len() < n {
        let best_independent = (0..n)
            .filter(|&i| {
                remaining[i] && (0..n).all(|j| !remaining[j] || i == j || !edges[i][j])
            })
            .min_by_key(|&i| (stamps[i], i));
        let next = if let Some(idx) = best_independent {
            idx
        } else {
            // CR 613.8b: Only break nodes actually participating in a dependency loop;
            // non-loop nodes waiting on the loop continue to wait until it resolves.
            let in_cycle = |start: usize| -> bool {
                let mut visited = vec![false; n];
                let mut stack = Vec::new();
                for j in 0..n {
                    if remaining[j] && edges[start][j] {
                        stack.push(j);
                    }
                }
                while let Some(node) = stack.pop() {
                    if node == start {
                        return true;
                    }
                    if !remaining[node] || visited[node] {
                        continue;
                    }
                    visited[node] = true;
                    for j in 0..n {
                        if remaining[j] && edges[node][j] && !visited[j] {
                            stack.push(j);
                        }
                    }
                }
                false
            };
            (0..n)
                .filter(|&i| remaining[i] && in_cycle(i))
                .min_by_key(|&i| (stamps[i], i))
                .unwrap_or_else(|| {
                    (0..n)
                        .filter(|&i| remaining[i])
                        .min_by_key(|&i| (stamps[i], i))
                        .expect("at least one remaining layer effect")
                })
        };
        remaining[next] = false;
        order.push(next);
    }

    // Apply the computed permutation in place using cycle swaps.
    let mut pos: Vec<usize> = (0..n).collect();
    let mut where_is: Vec<usize> = (0..n).collect();
    for (dst, wanted) in order.into_iter().enumerate() {
        let src = where_is[wanted];
        if src != dst {
            items.swap(dst, src);
            let moved_out = pos[dst];
            pos.swap(dst, src);
            where_is[wanted] = dst;
            where_is[moved_out] = src;
        }
    }
}

/// Apply Layer 7 sublayers strictly in CR 613.4 order:
/// 7a (base/CDA) -> 7b (set) -> 7c (counters + additive modifiers) -> 7d (switch).
pub fn evaluate_layer7_stats(
    base: (i64, i64),
    sets: &[(i64, i64)],
    modifies: &[(i64, i64)],
    switch_count: usize,
) -> Result<(i32, i32), Error> {
    let mut stats = (Some(base.0), Some(base.1));
    let set_op = stat_operations::operation_code("set_power_toughness")
        .ok_or_else(|| Error::new(ErrorCode::InvalidState, "missing layer-7b operation"))?;
    let mod_op = stat_operations::operation_code("modify_power_toughness")
        .ok_or_else(|| Error::new(ErrorCode::InvalidState, "missing layer-7c operation"))?;
    let switch_op = stat_operations::operation_code("switch_power_toughness")
        .ok_or_else(|| Error::new(ErrorCode::InvalidState, "missing layer-7d operation"))?;
    for &(power, toughness) in sets {
        stats = stat_operations::apply([(set_op, power, toughness)], stats, true, None)
            .ok_or_else(stat_range_error)?;
    }
    for &(power, toughness) in modifies {
        stats = stat_operations::apply([(mod_op, power, toughness)], stats, true, None)
            .ok_or_else(stat_range_error)?;
    }
    if switch_count % 2 == 1 {
        stats = stat_operations::apply([(switch_op, 0, 0)], stats, true, None)
            .ok_or_else(stat_range_error)?;
    }
    let (Some(power), Some(toughness)) = stats else {
        return Err(stat_range_error());
    };
    Ok((
        i32::try_from(power).map_err(|_| stat_range_error())?,
        i32::try_from(toughness).map_err(|_| stat_range_error())?,
    ))
}

impl LayerOperation {
    /// Exact CR 613.1 / 613.4 sublayer step for this operation.
    pub const fn layer_step(&self) -> LayerStep {
        match self {
            Self::CopyValues { .. } => LayerStep::Copy,
            Self::FaceDown { .. } => LayerStep::FaceDown,
            Self::AddOracleNames { .. }
            | Self::InsertNameSticker { .. }
            | Self::SetCapturedTextBox { .. }
            | Self::TransferText { .. } => LayerStep::Text,
            Self::SetLinkedExileCreatureSubtypes { .. } => LayerStep::Type,
            Self::AddRulesText { .. }
            | Self::RemoveColorProtection { .. }
            | Self::RemoveDefensiveKeywordFamilies => LayerStep::Ability,
            Self::SetLinkedExileCreatureStats { .. } => LayerStep::PowerToughnessSet,
            Self::ModifyByLinkedExileStats { .. }
            | Self::ModifyPowerToughnessByRecipientQuantity { .. }
            | Self::ModifyPowerToughnessIfNoAbilities { .. } => LayerStep::PowerToughnessModify,
        }
    }

    /// Rules layer number matching Python `_OPERATION_LAYERS`.
    pub const fn layer(&self) -> u8 {
        self.layer_step().layer()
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

/// Deterministic Layer 7c delta for recipient-local quantities only.
/// This state-free helper evaluates `Colors`, `Counters`, and `CreatureTypes`
/// from the supplied recipient facts and fails closed on kinds that require
/// external context (`ManaSymbols`, `SharedCreatureTypes`, `OtherSameNameCreatures`).
/// Live layer projection evaluates all six kinds via `recipient_quantity_stat_deltas`.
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
                "recipient quantity kind requires external state/catalog context (use recipient_quantity_stat_deltas)",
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) base_toughness_timestamp: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) suppressed_damage_rule: Option<(String, crate::game::events::EventId)>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(super) keyword_loss: Vec<Keyword>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(super) added_card_types: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(super) added_subtypes: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) replaced_creature_type: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) creature_subtype_set: Option<crate::game::artifacts::instruction::CreatureSubtypeSet>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) replaced_basic_land_type: Option<BasicLandType>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) base_power: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) base_toughness: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) set_colors: Option<Vec<ManaColor>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) add_color: Option<ManaColor>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub(super) retain_types: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub(super) retain_creature_subtypes: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub(super) remove_all_abilities: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub(super) switch_pt: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) copy_values: Option<CopyValues>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) copy_timestamp: Option<u64>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub(super) grants_enchant_creature: bool,
}

impl TimedModifier {
    fn next_turn_change(
        target: ObjectRef, applied_turn: u64, duration: Duration,
        change: crate::game::artifacts::instruction::NextTurnCreatureChange,
    ) -> Self {
        use crate::game::artifacts::instruction::NextTurnCreatureChange;
        let mut result = Self::empty_at(target, applied_turn);
        result.duration = duration;
        match change {
            NextTurnCreatureChange::PowerPenaltyFour => result.modifier.power = -4,
            NextTurnCreatureChange::CantAttack =>
                result.declaration_rule = Some(DeclarationRestriction::CantAttack),
        }
        result
    }

    fn is_next_turn_creature_change(&self) -> bool {
        use crate::game::artifacts::instruction::NextTurnCreatureChange;
        [NextTurnCreatureChange::PowerPenaltyFour, NextTurnCreatureChange::CantAttack]
            .into_iter().any(|change| {
                *self == Self::next_turn_change(self.target, self.applied_turn, self.duration, change)
            })
    }

    pub(crate) fn overrides_copiable_values_on(&self, object: ObjectRef) -> bool {
        self.target == object && self.copy_values.is_some()
    }

    fn throne_hexproof(target: ObjectRef, applied_turn: u64, duration: Duration, timestamp: u64) -> Self {
        let mut effect = Self::empty_at(target, applied_turn);
        effect.duration = duration;
        effect.modifier.keywords = vec![Keyword::Hexproof];
        effect.keyword_timestamp = Some(timestamp);
        effect
    }

    fn is_plain_next_turn_modifier(&self) -> bool {
        let mut expected = Self::empty_at(self.target, self.applied_turn);
        expected.duration = self.duration;
        expected.modifier = self.modifier.clone();
        expected.keyword_timestamp = self.keyword_timestamp;
        expected.keyword_loss = self.keyword_loss.clone();
        (self.modifier.is_valid() || (self.modifier.is_empty() && !self.keyword_loss.is_empty()))
            && self.modifier.granted_abilities.is_empty()
            && self.modifier.protection.is_empty() && self.modifier.remove_keywords.is_empty()
            && *self == expected
    }

    fn empty_at(target: ObjectRef, applied_turn: u64) -> Self {
        Self {
            target,
            duration: Duration::UntilEndOfTurn,
            applied_turn,
            modifier: Modifier {
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
            declaration_rule: None,
            keyword_timestamp: None,
            base_toughness_timestamp: None,
            suppressed_damage_rule: None,
            keyword_loss: Vec::new(),
            added_card_types: Vec::new(),
            added_subtypes: Vec::new(),
            replaced_creature_type: None,
            creature_subtype_set: None,
            replaced_basic_land_type: None,
            base_power: None,
            base_toughness: None,
            set_colors: None,
            add_color: None,
            retain_types: false,
            retain_creature_subtypes: false,
            remove_all_abilities: false,
            switch_pt: false,
            copy_values: None,
            copy_timestamp: None,
            grants_enchant_creature: false,
        }
    }

    pub(crate) fn grants_trigger_body_to(&self, target: ObjectRef) -> bool {
        self.target == target
            && self.modifier.granted_abilities.iter().any(|ability| {
                matches!(
                    ability,
                    GrantedAbility::Triggered {
                        body: Some(_),
                        ..
                    }
                )
            })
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

pub(crate) fn keywords_unique(keywords: &[Keyword]) -> bool {
    keywords
        .iter()
        .enumerate()
        .all(|(index, keyword)| !keywords[..index].contains(keyword))
}

pub(crate) fn protection_unique_valid(qualities: &[ProtectionQuality]) -> bool {
    qualities.iter().enumerate().all(|(index, quality)| {
        quality.validate().is_ok() && !qualities[..index].contains(quality)
    })
}

pub(crate) fn granted_abilities_unique_valid(abilities: &[GrantedAbility]) -> bool {
    abilities.iter().enumerate().all(|(index, ability)| {
        ability.validate().is_ok()
            && (matches!(
                ability,
                GrantedAbility::WardGeneric { .. }
                    | GrantedAbility::WardLife { .. }
                    | GrantedAbility::WardCollectEvidence { .. }
                | GrantedAbility::WardDiscardOrGeneric { .. }
                | GrantedAbility::WardDiscardOne | GrantedAbility::WardDiscardRandom
                | GrantedAbility::WardSacrifice { .. }
                | GrantedAbility::WardSacrificePermanent
            ) || !abilities[..index].contains(ability))
    })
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

#[derive(Clone, Copy)]
pub(super) enum StaticSourceRef<'a> {
    Card(&'a Card),
    Emblem(&'a EmblemObject),
}

impl<'a> StaticSourceRef<'a> {
    #[allow(dead_code)]
    pub(super) fn object_id(self) -> ObjectId {
        match self {
            Self::Card(card) => card.id,
            Self::Emblem(emblem) => emblem.id,
        }
    }

    pub(super) fn reference(self) -> ObjectRef {
        match self {
            Self::Card(card) => card.reference(),
            Self::Emblem(emblem) => ObjectRef {
                id: emblem.id,
                incarnation: 0,
            },
        }
    }

    pub(super) fn controller(self) -> SeatId {
        match self {
            // CR 109.5: A card in a graveyard has no controller, so "you" refers to its owner.
            Self::Card(card) if card.zone == Zone::Graveyard => card.owner,
            Self::Card(card) => card.controller,
            Self::Emblem(emblem) => emblem.controller,
        }
    }

    pub(super) fn timestamp(self) -> u64 {
        match self {
            Self::Card(card) => card.timestamp,
            Self::Emblem(emblem) => emblem.timestamp,
        }
    }

    pub(super) fn attachment_timestamp(self) -> Option<u64> {
        match self {
            Self::Card(card) => card.attachment_timestamp,
            Self::Emblem(_) => None,
        }
    }

    pub(super) fn as_card(self) -> Option<&'a Card> {
        match self {
            Self::Card(card) => Some(card),
            Self::Emblem(_) => None,
        }
    }
}

#[derive(Clone)]
pub(super) struct StaticSources<'a> {
    catalog: &'a Catalog,
    sources: Vec<(StaticSourceRef<'a>, StaticEffect<'a>)>,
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
                && (!source.attachments.is_empty() || state.continuous_effects.iter().any(|effect|
                    effect.target == source.reference()
                        && (effect.remove_all_abilities || effect.replaced_basic_land_type.is_some())))
                && early_facts(state, catalog, source)?
                    .ability_loss_at
                    .is_some()
            {
                continue;
            }
            let owner = definition(catalog, source)?;
            for ability in owner.live_programs(source) {
                if !leveler_ability_active(source, owner, &ability.id)
                    || !station_ability_active(source, owner, &ability.id)
                    || !component_ability_active(state, source, owner, &ability.id)
                {
                    continue;
                }
                match &ability.kind {
                    AbilityKind::Continuous { modifier } => {
                        sources.push((StaticSourceRef::Card(source), StaticEffect::Fixed(modifier)));
                    }
                    AbilityKind::QualifiedContinuous { modifier } => {
                        sources.push((
                            StaticSourceRef::Card(source),
                            StaticEffect::Qualified(modifier),
                        ));
                    }
                    AbilityKind::QualifiedContinuousGroup { modifiers } => {
                        sources.extend(modifiers.iter().map(|modifier| {
                            (
                                StaticSourceRef::Card(source),
                                StaticEffect::Qualified(modifier),
                            )
                        }));
                    }
                    AbilityKind::EquipGrant { grant } => equipment_grants.push((source, owner, grant)),
                    AbilityKind::BandsWithOther { recipients, quality } => {
                        band_grants.push((source, recipients, quality));
                    }
                    _ => {}
                }
            }
        }
        // CR 113.6b / CR 109.5: Graveyard-active static continuous grants apply only
        // while the source card is in a player's graveyard. Battlefield ability-loss
        // effects do not suppress them, and "you" binds to the card's owner.
        for player in state.players() {
            for &id in state.objects_in(player.id, Zone::Graveyard) {
                let Some(source) = state.card(id) else {
                    continue;
                };
                if source.face_down {
                    continue;
                }
                let owner = definition(catalog, source)?;
                for ability in owner.live_programs(source) {
                    if let AbilityKind::GraveyardContinuous { modifier } = &ability.kind {
                        sources.push((
                            StaticSourceRef::Card(source),
                            StaticEffect::Qualified(modifier),
                        ));
                    }
                }
            }
        }
        // CR 114: Command-zone emblems are never phased out, face down, or
        // suppressed by ability-loss effects.
        for emblem in &state.emblems {
            let emblem_def = catalog.emblem(&emblem.emblem_id).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    format!(
                        "live emblem has an unknown emblem definition: {}",
                        emblem.emblem_id
                    ),
                )
            })?;
            for ability in &emblem_def.abilities {
                if !emblem.ability_ids.is_empty()
                    && !emblem.ability_ids.iter().any(|id| id == &ability.id)
                {
                    continue;
                }
                match &ability.kind {
                    AbilityKind::Continuous { modifier } => {
                        sources.push((
                            StaticSourceRef::Emblem(emblem),
                            StaticEffect::Fixed(modifier),
                        ));
                    }
                    AbilityKind::QualifiedContinuous { modifier } => {
                        sources.push((
                            StaticSourceRef::Emblem(emblem),
                            StaticEffect::Qualified(modifier),
                        ));
                    }
                    AbilityKind::QualifiedContinuousGroup { modifiers } => {
                        sources.extend(modifiers.iter().map(|modifier| {
                            (
                                StaticSourceRef::Emblem(emblem),
                                StaticEffect::Qualified(modifier),
                            )
                        }));
                    }
                    _ => {}
                }
            }
        }
        Ok(Self { catalog, sources, equipment_grants, band_grants })
    }
}

/// Returns `false` when `ability_id` is listed in a `LevelerBand::semantic_keys`
/// on `owner` whose band is not currently active for `card`'s level counters.
pub(crate) fn leveler_ability_active(
    card: &Card,
    owner: &CardDefinition,
    ability_id: &str,
) -> bool {
    let level_count = || {
        card.counters
            .get(counter_name(CounterKind::Level))
            .copied()
            .unwrap_or(0)
    };
    let check_modifier = |modifier: &QualifiedContinuousModifier| -> Option<bool> {
        let bands = modifier.leveler_bands.as_ref()?;
        if !bands
            .bands
            .iter()
            .any(|band| band.semantic_keys.iter().any(|key| key == ability_id))
        {
            return None;
        }
        Some(
            bands
                .active_band(level_count())
                .is_some_and(|band| band.semantic_keys.iter().any(|key| key == ability_id)),
        )
    };
    for ability in owner.live_programs(card) {
        let decision = match &ability.kind {
            AbilityKind::QualifiedContinuous { modifier } => check_modifier(modifier),
            AbilityKind::QualifiedContinuousGroup { modifiers } => {
                modifiers.iter().find_map(check_modifier)
            }
            _ => None,
        };
        if let Some(active) = decision {
            return active;
        }
    }
    true
}

/// Returns `false` when `ability_id` is listed in a `StationSymbol::semantic_keys`
/// on `owner` whose threshold is not currently active for `card`'s charge counters.
pub(crate) fn station_ability_active(
    card: &Card,
    owner: &CardDefinition,
    ability_id: &str,
) -> bool {
    let charge_count = || {
        card.counters
            .get(counter_name(CounterKind::Charge))
            .copied()
            .unwrap_or(0)
    };
    let check_modifier = |modifier: &QualifiedContinuousModifier| -> Option<bool> {
        let station_symbols = modifier.station_symbols.as_ref()?;
        if !station_symbols
            .symbols
            .iter()
            .any(|symbol| symbol.semantic_keys.iter().any(|key| key == ability_id))
        {
            return None;
        }
        let charges = charge_count();
        Some(
            station_symbols
                .active_symbols(charges)
                .any(|symbol| symbol.semantic_keys.iter().any(|key| key == ability_id)),
        )
    };
    for ability in owner.live_programs(card) {
        let decision = match &ability.kind {
            AbilityKind::QualifiedContinuous { modifier } => check_modifier(modifier),
            AbilityKind::QualifiedContinuousGroup { modifiers } => {
                modifiers.iter().find_map(check_modifier)
            }
            _ => None,
        };
        if let Some(active) = decision {
            return active;
        }
    }
    true
}

/// Source-local component scopes are checked when an ability is available,
/// never when an already announced ability resolves.
pub(crate) fn component_ability_active(
    state: &State,
    card: &Card,
    owner: &CardDefinition,
    ability_id: &str,
) -> bool {
    if state.continuous_effects.iter().any(|effect| effect.target == card.reference()
        && effect.applied_turn == state.turn_sequence()
        && effect.suppressed_damage_rule.as_ref().is_some_and(|(id, _)| id == ability_id))
    {
        return false;
    }

    if !class_level_ability_active(card, owner, ability_id) {
        return false;
    }
    let max_speed = owner.abilities.iter().any(|parent| {
        matches!(&parent.kind, AbilityKind::MaxSpeedScope { child_ability_id }
            if child_ability_id == ability_id)
    });
    if !max_speed {
        return true;
    }
    let player = if card.zone == Zone::Battlefield { card.controller } else { card.owner };
    state.player(player).is_ok_and(|player| player.in_game && player.speed == Some(4))
}

/// Returns `false` when `ability_id` is listed in an [`AbilityKind::ClassLevelScope`]
/// on `owner` whose `minimum_level` exceeds `card`'s current Class level
/// (CR 716.2; uninitialized `class_level` defaults to level 1).
pub(crate) fn class_level_ability_active(
    card: &Card,
    owner: &CardDefinition,
    ability_id: &str,
) -> bool {
    let required = owner
        .live_programs(card)
        .iter()
        .filter_map(|ability| match &ability.kind {
            AbilityKind::ClassLevelScope {
                minimum_level,
                child_ability_ids,
            } if child_ability_ids.iter().any(|id| id == ability_id) => Some(*minimum_level),
            _ => None,
        })
        .max();
    match required {
        None | Some(0..=1) => true,
        Some(min_level) => card.permanent_statuses().class_level.unwrap_or(1) >= min_level,
    }
}

pub(super) struct ResultValues {
    pub(super) power: Option<i32>,
    pub(super) toughness: Option<i32>,
    pub(super) keywords: Vec<Keyword>,
    pub(super) protection: Vec<ProtectionQuality>,
    pub(super) hexproof_from: Vec<ManaColor>,
    pub(super) hexproof_from_qualities: Vec<HexproofQuality>,
    pub(super) granted_abilities: Vec<GrantedAbility>,
    pub(super) toxic_value: u32,
    pub(super) declaration_rules: Vec<DeclarationRestriction>,
    pub(super) band_qualities: Vec<BandQuality>,
}

impl ResultValues {
    pub(super) fn printed(printed: Option<&CardDefinition>, card: &Card) -> Self {
        let secondary = printed.and_then(|definition| definition.live_secondary_face(card));
        let keywords = secondary.map_or_else(
            || printed.map_or_else(Vec::new, |definition| definition.keywords.clone()),
            |face| face.keywords.clone(),
        );
        let toxic_value = count_toxic_keywords(&keywords);
        Self {
            power: secondary.map_or_else(|| printed.and_then(|definition| definition.power), |face| face.power),
            toughness: secondary.map_or_else(|| printed.and_then(|definition| definition.toughness), |face| face.toughness),
            keywords,
            protection: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            granted_abilities: Vec::new(),
            toxic_value,
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
        }
    }
}

fn count_toxic_keywords(keywords: &[Keyword]) -> u32 {
    u32::try_from(
        keywords
            .iter()
            .filter(|&&keyword| keyword == Keyword::Toxic)
            .count(),
    )
    .unwrap_or(u32::MAX)
}

struct AdditiveValues {
    attachment_protection_exception: Option<(ObjectRef, bool)>,
    stats: Stats,
    keywords: Vec<Keyword>,
    protection: Vec<ProtectionQuality>,
    hexproof_from: Vec<ManaColor>,
    hexproof_from_qualities: Vec<HexproofQuality>,
    granted_abilities: Vec<GrantedAbility>,
    ward_grants: Vec<(u64, GrantedAbility)>,
    granted_toxic: u32,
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

    fn apply_grant(&mut self, ability: &GrantedAbility, timestamp: u64) {
        if let GrantedAbility::Toxic { value } = ability {
            self.granted_toxic = self.granted_toxic.saturating_add(*value);
        }
        if let GrantedAbility::HexproofFrom { quality } = ability {
            push_unique(&mut self.hexproof_from_qualities, *quality);
            if let HexproofQuality::Color { color } = quality {
                push_unique(&mut self.hexproof_from, *color);
            }
            return;
        }
        if ability.is_ward() {
            self.ward_grants.push((timestamp, ability.clone()));
        } else {
            push_unique(&mut self.granted_abilities, ability.clone());
        }
    }

    fn apply_protection(&mut self, qualities: &[ProtectionQuality]) {
        for quality in qualities {
            if !self.protection.contains(quality) {
                self.protection.push(quality.clone());
            }
        }
    }

    fn apply_declaration_rule(&mut self, rule: &DeclarationRestriction) {
        // Repeated requirements each contribute to the CR 509.1c maximum.
        // Additional block capacity effects are also cumulative (CR 509.1a).
        if matches!(rule, DeclarationRestriction::BoundBlockPair { required: true, .. }
            | DeclarationRestriction::BoundAttackPlayer { .. }
            | DeclarationRestriction::AdditionalBlockCapacity { .. })
            || !self.declaration_rules.contains(rule)
        {
            self.declaration_rules.push(rule.clone());
        }
    }

    fn finish(self) -> Result<ResultValues, Error> {
        let (power, toughness) = narrow_stats(self.stats)?;
        let toxic_value = if !self.keywords.contains(&Keyword::Toxic) {
            0
        } else if self.granted_toxic > 0 {
            self.granted_toxic
        } else {
            count_toxic_keywords(&self.keywords)
        };
        Ok(ResultValues {
            power,
            toughness,
            keywords: self.keywords,
            protection: self.protection,
            hexproof_from: self.hexproof_from,
            hexproof_from_qualities: self.hexproof_from_qualities,
            granted_abilities: self.granted_abilities,
            toxic_value,
            declaration_rules: self.declaration_rules,
            band_qualities: self.band_qualities,
        })
    }
}

fn granted_ability_keyword(ability: &GrantedAbility) -> Option<Keyword> {
    match ability {
        GrantedAbility::Keyword(keyword) => Some(*keyword),
        GrantedAbility::Flash => Some(Keyword::Flash),
        GrantedAbility::Toxic { .. } => Some(Keyword::Toxic),
        GrantedAbility::WardGeneric { .. }
        | GrantedAbility::WardLife { .. }
        | GrantedAbility::WardCollectEvidence { .. }
                | GrantedAbility::WardDiscardOrGeneric { .. }
                | GrantedAbility::WardDiscardOne | GrantedAbility::WardDiscardRandom
                | GrantedAbility::WardSacrifice { .. }
                | GrantedAbility::WardSacrificePermanent => Some(Keyword::Ward),
        GrantedAbility::TreasureManaTap
        | GrantedAbility::ColorlessLandManaTap
        | GrantedAbility::ActivatedManaTap { .. }
        | GrantedAbility::TemporaryLandMana { .. }
        | GrantedAbility::TemporaryActivated { .. }
        | GrantedAbility::TapActivated { .. }
        | GrantedAbility::Triggered { .. }
        | GrantedAbility::CrewWithToughness
        | GrantedAbility::SagaReadAhead
        | GrantedAbility::CrewPowerBonus { .. }
        | GrantedAbility::HexproofFrom { .. }
        | GrantedAbility::AssignCombatDamageAsUnblocked => None,
    }
}

fn recipient_quantity_stat_deltas(
    state: &State,
    sources: &StaticSources<'_>,
    card: &Card,
    early: &EarlyFacts<'_>,
    modifier: &RecipientQuantityModifier,
    context: MatchContext,
) -> Result<(i32, i32), Error> {
    let catalog = sources.catalog;
    let raw_count: u64 = match &modifier.kind {
        ContinuousRecipientQuantityKind::LinkedExileStats { scope } => {
            let source = context.source.ok_or_else(|| Error::new(ErrorCode::InvalidState, "missing linked source"))?;
            if state.linked_exile_return_targets_checked(source, ExileLinkLifetime::LinkedSourceEffect)?
                .iter().all(|(object, _)| state.object(*object).ok().and_then(|card| catalog.card(&card.definition))
                    .is_none_or(|definition| !definition.has_type(CardType::Creature)))
            {
                return Ok((0, 0));
            }
            return resolve_linked_exile_stats(state, catalog, source, *scope);
        }
        kind @ (ContinuousRecipientQuantityKind::AttachedAurasAndEquipment
            | ContinuousRecipientQuantityKind::AttachedAuras
            | ContinuousRecipientQuantityKind::AttachedEquipment) => {
            let mut count = 0u64;
            for &reference in &card.attachments {
                let Some(link) = current_object_attachment(state, reference)? else {
                    continue;
                };
                if link.recipient != card.reference() {
                    return Err(Error::new(ErrorCode::InvalidState,
                        "attachment endpoint does not match quantity recipient"));
                }
                let attachment = state.object(reference)?;
                let facts = early_facts(state, catalog, attachment)?;
                let subtype = |subtype: &str| facts.subtypes.iter().any(|name|
                    name.eq_ignore_ascii_case(subtype));
                let matches = match kind {
                    ContinuousRecipientQuantityKind::AttachedAuras =>
                        facts.has_type(CardType::Enchantment) && subtype("aura"),
                    ContinuousRecipientQuantityKind::AttachedEquipment =>
                        facts.has_type(CardType::Artifact) && subtype("equipment"),
                    _ => (facts.has_type(CardType::Enchantment) || facts.has_type(CardType::Artifact))
                        && (subtype("aura") || subtype("equipment")),
                };
                if matches {
                    count = count.checked_add(1).ok_or_else(stat_range_error)?;
                }
            }
            count
        }
        ContinuousRecipientQuantityKind::Colors => {
            let mut seen = [false; 5];
            for &color in early.colors.iter() {
                if color != ManaColor::Colorless {
                    seen[color.index()] = true;
                }
            }
            seen.into_iter().filter(|present| *present).count() as u64
        }
        ContinuousRecipientQuantityKind::CreatureTypes => {
            let can_have_creature_types =
                early.has_type(CardType::Creature) || early.has_type(CardType::Kindred);
            if !can_have_creature_types {
                0
            } else if early.all_creature_types {
                crate::game::effects::CREATURE_SUBTYPES.len() as u64
            } else {
                let mut distinct = BTreeSet::new();
                for subtype in early.subtypes.iter() {
                    if !is_non_creature_subtype(subtype) {
                        distinct.insert(subtype.to_ascii_lowercase());
                    }
                }
                distinct.len() as u64
            }
        }
        ContinuousRecipientQuantityKind::Counters { counter } => {
            u64::from(card.counters.get(counter).copied().unwrap_or(0))
        }
        ContinuousRecipientQuantityKind::ManaSymbols { color } => {
            if *color == ManaColor::Colorless {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "recipient mana symbol quantity requires an actual color",
                ));
            }
            early
                .printed
                .and_then(|def| def.mana_cost)
                .map_or(0, |cost| u64::from(cost.colored[color.index()]))
        }
        ContinuousRecipientQuantityKind::SharedCreatureTypes { controller } => {
            let card_is_typed =
                early.has_type(CardType::Creature) || early.has_type(CardType::Kindred);
            let card_all = card_is_typed && early.all_creature_types;
            let card_subtypes: BTreeSet<String> = if card_is_typed && !card_all {
                early
                    .subtypes
                    .iter()
                    .filter(|s| !is_non_creature_subtype(s))
                    .map(|s| s.to_ascii_lowercase())
                    .collect()
            } else {
                BTreeSet::new()
            };
            if !card_all && card_subtypes.is_empty() {
                0
            } else {
                let mut count = 0u64;
                for other in state
                    .battlefield()
                    .filter(|other| !other.phased_out && other.reference() != card.reference())
                {
                    let controller_ok = match controller {
                        ControllerRelation::Any => true,
                        ControllerRelation::ContextController => {
                            other.controller == context.controller
                        }
                        ControllerRelation::Opponent => other.controller != context.controller,
                    };
                    if !controller_ok {
                        continue;
                    }
                    let other_early = early_facts(state, catalog, other)?;
                    if !other_early.has_type(CardType::Creature) {
                        continue;
                    }
                    let other_all = other_early.all_creature_types;
                    let shares = if card_all {
                        other_all
                            || other_early
                                .subtypes
                                .iter()
                                .any(|s| !is_non_creature_subtype(s))
                    } else if other_all {
                        true
                    } else {
                        other_early.subtypes.iter().any(|s| {
                            !is_non_creature_subtype(s)
                                && card_subtypes.contains(&s.to_ascii_lowercase())
                        })
                    };
                    if shares {
                        count = count.checked_add(1).ok_or_else(stat_range_error)?;
                    }
                }
                count
            }
        }
        ContinuousRecipientQuantityKind::OtherFlyingCreatures { controller } => {
            // Build a bounded keyword projection. Excluding all purely additive
            // effects prevents pairs of flying-count sources reading each other.
            // Leveler and station bands also supply keywords outside base.modifier.
            let mut keyword_sources = StaticSources {
                catalog,
                sources: Vec::new(),
                band_grants: Vec::new(),
                equipment_grants: Vec::new(),
            };
            for &(source, active) in &sources.sources {
                let band = matches!(active, StaticEffect::Qualified(q)
                    if q.leveler_bands.is_some() || q.station_symbols.is_some());
                let base = &active.base().modifier;
                let changes_flying = base.keywords.contains(&Keyword::Flying)
                    || base.remove_keywords.contains(&Keyword::Flying)
                    || base.granted_abilities.contains(&GrantedAbility::Keyword(Keyword::Flying))
                    || matches!(active, StaticEffect::Qualified(q)
                        if q.granted_abilities.contains(&GrantedAbility::Keyword(Keyword::Flying)));
                if !band && !changes_flying {
                    continue;
                }
                // A grant dependent on completed characteristics or a public
                // aggregate may read this bonus back. Stable object predicates
                // read only the earlier battlefield projection.
                if active.base().recipients.predicate().needs_completed_facts()
                    || matches!(active, StaticEffect::Qualified(q)
                        if !matches!(&q.condition, None | Some(
                            crate::game::artifacts::quantity::PublicCondition::ObjectMatches { .. }
                        )) || q.recipient_quantity.is_some())
                {
                    return Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "flying count requires independent keyword sources",
                    ));
                }
                keyword_sources.sources.push((source, active));
            }
            let mut count = 0u64;
            for other in state.battlefield() {
                if other.phased_out || other.reference() == card.reference()
                    || !controller.matches(context.controller, other.controller)
                {
                    continue;
                }
                let facts = early_facts(state, catalog, other)?;
                if facts.has_type(CardType::Creature)
                    && current_values(state, other, &facts, &keyword_sources)?
                        .keywords.contains(&Keyword::Flying)
                {
                    count = count.checked_add(1).ok_or_else(stat_range_error)?;
                }
            }
            count
        }
        ContinuousRecipientQuantityKind::OtherSameNameCreatures { controller } => {
            let name = early.name();
            if name.is_empty() {
                0
            } else {
                let mut count = 0u64;
                for other in state
                    .battlefield()
                    .filter(|other| !other.phased_out && other.reference() != card.reference())
                {
                    let controller_ok = match controller {
                        ControllerRelation::Any => true,
                        ControllerRelation::ContextController => {
                            other.controller == context.controller
                        }
                        ControllerRelation::Opponent => other.controller != context.controller,
                    };
                    if !controller_ok {
                        continue;
                    }
                    let other_early = early_facts(state, catalog, other)?;
                    if other_early.has_type(CardType::Creature) && other_early.name() == name {
                        count = count.checked_add(1).ok_or_else(stat_range_error)?;
                    }
                }
                count
            }
        }
    };
    let capped = modifier
        .maximum
        .map_or(raw_count, |max| raw_count.min(u64::from(max)));
    let count = i32::try_from(capped).map_err(|_| stat_range_error())?;
    let dp = modifier
        .power_per
        .checked_mul(count)
        .ok_or_else(stat_range_error)?;
    let dt = modifier
        .toughness_per
        .checked_mul(count)
        .ok_or_else(stat_range_error)?;
    Ok((dp, dt))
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
        | RecipientBinding::BattlefieldOfChosenColor { .. }
        | RecipientBinding::BattlefieldOfChosenCreatureType { .. } => true,
        RecipientBinding::AttachedObject { .. } => {
            current_object_attachment(state, source.reference())?
                .is_some_and(|link| link.recipient == recipient.reference())
        }
        RecipientBinding::SourceObject { .. }
        | RecipientBinding::SourceAllZones { .. } => source.reference() == recipient.reference(),
        RecipientBinding::SoulbondPair { .. } => {
            let read = CharacteristicRead::new(state, catalog);
            live_soulbond_partner(&read, source.reference())?.is_some_and(|partner| {
                recipient.reference() == source.reference() || recipient.reference() == partner
            })
        }
        RecipientBinding::SourceControlledAuraRecipient { .. } => {
            if recipient.zone != Zone::Battlefield || recipient.phased_out {
                return Ok(false);
            }
            let mut matched = false;
            for &aura_ref in &recipient.attachments {
                let Some(link) = current_object_attachment(state, aura_ref)? else {
                    continue;
                };
                if link.recipient != recipient.reference() {
                    return Err(Error::new(
                        ErrorCode::InvalidState,
                        "Aura attachment endpoint does not match recipient",
                    ));
                }
                let aura = state.object(aura_ref)?;
                if aura.controller != source.controller {
                    continue;
                }
                let aura_early = early_facts(state, catalog, aura)?;
                if aura_early.has_type(CardType::Enchantment)
                    && aura_early
                        .subtypes
                        .iter()
                        .any(|subtype| subtype.eq_ignore_ascii_case("aura"))
                {
                    matched = true;
                    break;
                }
            }
            matched
        }
        RecipientBinding::EnchantedEquipmentBearer { .. } => {
            super::enchanted_equipment::bearer(state, catalog, source)?
                .is_some_and(|(bearer, _)| bearer == recipient.reference())
        }
        RecipientBinding::EnchantedPlayerCreatures { .. } => {
            matches!(source.attached_to, Some(crate::game::state::AttachmentTarget::Player(seat))
                if seat == recipient.controller && state.player(seat)?.in_game
                    && state.player(seat)?.attachments().contains(&source.reference()))
        }
        RecipientBinding::EquippedCombatCounterpart { subtypes, .. } => {
            let host = recipient.reference();
            if !current_object_attachment(state, source.reference())?.is_some_and(|link| link.recipient == host) {
                return Ok(false);
            }
            for block in state.combat.effective_blocks() {
                if !state.combat.is_attacking(block.attacker) { continue; }
                let other = if host == block.attacker { block.blocker }
                    else if host == block.blocker { block.attacker } else { continue };
                let Ok(card) = state.object(other) else { continue };
                if card.phased_out || card.zone != Zone::Battlefield { continue; }
                let facts = early_facts(state, catalog, card)?;
                if facts.has_type(CardType::Creature)
                    && subtypes.iter().any(|s| facts.matches_creature_type(s, true))
                {
                    return Ok(true);
                }
            }
            false
        }
        RecipientBinding::SourceBlockCounterpartObject { .. } => {
            let source_ref = source.reference();
            let recipient_ref = recipient.reference();
            if source_ref == recipient_ref
                || source.zone != Zone::Battlefield
                || recipient.zone != Zone::Battlefield
                || source.phased_out
                || recipient.phased_out
            {
                return Ok(false);
            }
            state.combat.effective_blocks().into_iter().any(|block| {
                state.combat.is_attacking(block.attacker)
                    && ((block.attacker == source_ref && block.blocker == recipient_ref)
                        || (block.blocker == source_ref && block.attacker == recipient_ref))
            })
        }
        RecipientBinding::SourceRingBearerObject { .. } => {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "ring-bearer continuous recipient requires a live Ring-bearer index",
            ));
        }
        RecipientBinding::SourceCounterPlacementRecipient { .. } => {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "counter-placement continuous recipient requires a live counter-placement index",
            ));
        }
        RecipientBinding::SourceAttackHistoryRecipient { .. } => {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "attack-history continuous recipient requires a live per-creature attack-history index",
            ));
        }
        RecipientBinding::SourceNamedLandRecipient { .. } => {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "named-land continuous recipient requires a live chosen-name index",
            ));
        }
    })
}

fn narrow_stats(stats: Stats) -> Result<(Option<i32>, Option<i32>), Error> {
    let narrow = |value: Option<i64>| {
        value
            .map(i32::try_from)
            .transpose()
            .map_err(|_| stat_range_error())
    };
    Ok((narrow(stats.0)?, narrow(stats.1)?))
}

fn static_effect_modifies_keywords(active: StaticEffect<'_>) -> bool {
    if !active.base().modifier.keywords.is_empty()
        || !active.base().modifier.remove_keywords.is_empty()
        || active
            .base()
            .modifier
            .granted_abilities
            .iter()
            .any(|granted| granted_ability_keyword(granted).is_some())
    {
        return true;
    }
    matches!(
        active,
        StaticEffect::Qualified(qualified)
            if qualified
                .granted_abilities
                .iter()
                .any(|granted| granted_ability_keyword(granted).is_some())
    )
}

fn snapshot_keywords(
    base_keywords: &[Keyword],
    edits: Option<&[StampedKeywordEdit<'_>]>,
) -> Vec<Keyword> {
    let mut keywords = base_keywords.to_vec();
    if let Some(edits) = edits {
        let mut ordered = edits.to_vec();
        apply_keyword_edits(&mut keywords, &mut ordered);
    }
    keywords
}

struct DeferredStatic<'a> {
    source: StaticSourceRef<'a>,
    active: StaticEffect<'a>,
    timestamp: u64,
    modifies_keywords: bool,
    applied: bool,
    condition_ok: Option<bool>,
}

#[allow(clippy::too_many_arguments)]
fn apply_matched_static_effect<'e, 'k>(
    state: &State,
    card: &Card,
    early: &EarlyFacts<'_>,
    sources: &StaticSources<'_>,
    source: StaticSourceRef<'e>,
    active: StaticEffect<'e>,
    timestamp: u64,
    opcode: u8,
    last_hexproof_loss: Option<u64>,
    values: &mut AdditiveValues,
    keyword_edits: &mut Option<Vec<StampedKeywordEdit<'k>>>,
) -> Result<bool, Error>
where
    'e: 'k,
{
    let effect = active.base();
    let context = MatchContext {
        controller: source.controller(),
        source: Some(source.reference()),
    };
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
            return Ok(false);
        }
        if let Some(quantity) = &qualified.quantity {
            let excluded = qualified
                .exclude_recipient_from_quantity
                .then_some(card.reference());
            if let Some((power, toughness)) = quantity_stat_deltas_excluding_recipient(
                state,
                sources.catalog,
                quantity,
                context,
                excluded,
            )? {
                values.adjust_stats(opcode, i64::from(power), i64::from(toughness))?;
            }
        }
        if let Some(recipient_quantity) = &qualified.recipient_quantity {
            let (power, toughness) = recipient_quantity_stat_deltas(
                state,
                sources,
                card,
                early,
                recipient_quantity,
                context,
            )?;
            values.adjust_stats(opcode, i64::from(power), i64::from(toughness))?;
        }
        if early.ability_loss_at.is_none_or(|loss| timestamp >= loss) {
            if qualified.protection.as_slice() == [ProtectionQuality::SourceEntryPlayer] {
                if let Some(seat) = state.chosen_player(source.reference()) {
                    values.apply_protection(&[ProtectionQuality::FromPlayer(seat)]);
                }
                return Ok(true);
            }
            if qualified.protection.as_slice() == [ProtectionQuality::SourceEntryColor] {
                if let Some(color) = state.chosen_color(source.reference()) {
                    values.apply_protection(&[ProtectionQuality::Color(color)]);
                }
                // Validation admits this binding only as a standalone grant.
                return Ok(true);
            }
            // Keep grants independent through materialization. Only an ongoing
            // attachment check for this granting incarnation omits its grant.
            if let [quality] = qualified.protection.as_slice()
                && quality.is_attachment_exception()
            {
                let exempt = values.attachment_protection_exception.is_some_and(
                    |(attachment, is_aura_or_equipment)| {
                        attachment == source.reference()
                            || (*quality == ProtectionQuality::AttachedSourceChosenColorRetainExisting
                                && is_aura_or_equipment
                                && state.object(attachment).is_ok_and(|prior| {
                                    prior.controller == source.controller()
                                        && source.as_card().is_some_and(|grant| grant.attached_to.is_some()
                                            && prior.attached_to == grant.attached_to)
                                        && prior.attachment_timestamp.zip(source.attachment_timestamp())
                                            .is_some_and(|(earlier, grant)| earlier < grant)
                                }))
                    },
                );
                if !exempt {
                    let resolved = match quality {
                        ProtectionQuality::AttachedSourceChosenColor
                        | ProtectionQuality::AttachedSourceChosenColorRetainExisting =>
                            state.chosen_color(source.reference()).map(ProtectionQuality::Color),
                        ProtectionQuality::AttachedSourceFixedColor(color) => Some(ProtectionQuality::Color(*color)),
                        ProtectionQuality::AttachedSourceEnchantment => Some(ProtectionQuality::Enchantment),
                        _ => unreachable!("checked Aura protection exception"),
                    };
                    if let Some(resolved) = resolved {
                        values.apply_protection(&[resolved]);
                    }
                }
            } else {
                values.apply_protection(&qualified.protection);
            }
            if last_hexproof_loss.is_none_or(|loss| timestamp > loss) {
                extend_unique(&mut values.hexproof_from, &qualified.hexproof_from);
                extend_unique(
                    &mut values.hexproof_from_qualities,
                    &qualified.hexproof_from_qualities,
                );
                for quality in &qualified.hexproof_from_qualities {
                    if let HexproofQuality::Color { color } = quality {
                        push_unique(&mut values.hexproof_from, *color);
                    }
                }
            }
            for granted in &qualified.granted_abilities {
                values.apply_grant(granted, timestamp);
            }
        }
        for granted in &qualified.granted_abilities {
            if let Some(keyword) = granted_ability_keyword(granted) {
                if let Some(edits) = keyword_edits {
                    edits.push(StampedKeywordEdit {
                        timestamp,
                        edit: KeywordEdit::GrantOne(keyword),
                    });
                } else {
                    grant_keywords(&mut values.keywords, &[keyword]);
                }
            }
        }
        for rule in &qualified.declaration_rules {
            values.apply_declaration_rule(rule);
        }
    }
    values.apply_stats(&effect.modifier, opcode)?;
    if !effect.modifier.protection.is_empty()
        && early.ability_loss_at.is_none_or(|loss| timestamp >= loss)
    {
        values.apply_protection(&effect.modifier.protection);
    }
    if !effect.modifier.granted_abilities.is_empty()
        && early.ability_loss_at.is_none_or(|loss| timestamp >= loss)
    {
        for granted in &effect.modifier.granted_abilities {
            values.apply_grant(granted, timestamp);
        }
    }
    for granted in &effect.modifier.granted_abilities {
        if let Some(keyword) = granted_ability_keyword(granted) {
            if let Some(edits) = keyword_edits {
                edits.push(StampedKeywordEdit {
                    timestamp,
                    edit: KeywordEdit::GrantOne(keyword),
                });
            } else {
                grant_keywords(&mut values.keywords, &[keyword]);
            }
        }
    }
    if let Some(edits) = keyword_edits {
        if !effect.modifier.remove_keywords.is_empty() {
            edits.push(StampedKeywordEdit {
                timestamp,
                edit: KeywordEdit::Remove(&effect.modifier.remove_keywords),
            });
        }
        if !effect.modifier.keywords.is_empty() {
            edits.push(StampedKeywordEdit {
                timestamp,
                edit: KeywordEdit::Grant(&effect.modifier.keywords),
            });
        }
    } else {
        grant_keywords(&mut values.keywords, &effect.modifier.keywords);
    }
    Ok(true)
}

#[allow(clippy::too_many_arguments)]
fn evaluate_deferred_battlefield_statics<'e, 'k>(
    state: &State,
    card: &Card,
    early: &EarlyFacts<'_>,
    sources: &StaticSources<'_>,
    deferred: &mut [DeferredStatic<'e>],
    opcode: u8,
    last_hexproof_loss: Option<u64>,
    values: &mut AdditiveValues,
    keyword_edits: &mut Option<Vec<StampedKeywordEdit<'k>>>,
) -> Result<(), Error>
where
    'e: 'k,
{
    let mut snapshot = CharacteristicFacts {
        reference: card.reference(),
        zone: card.zone,
        controller: card.controller,
        name: early.name().to_owned(),
        legendary: early.legendary,
        basic: early.basic,
        snow: early.snow,
        world: early.world,
        types: early.types.to_vec(),
        subtypes: early.subtypes.to_vec(),
        all_creature_types: early.all_creature_types,
        colors: early.colors.to_vec(),
        mana_value: Some(early.mana_value()),
        power: None,
        toughness: None,
        keywords: Vec::new(),
        protection: Vec::new(),
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        toxic_value: 0,
        declaration_rules: Vec::new(),
        band_qualities: Vec::new(),
    };

    // Each iteration transitions at least one entry from unapplied to applied,
    // bounding runtime strictly to deferred.len() + 1 passes.
    loop {
        let (power, toughness) = narrow_stats(values.stats)?;
        snapshot.power = power;
        snapshot.toughness = toughness;
        snapshot.keywords = snapshot_keywords(&values.keywords, keyword_edits.as_deref());

        // CR 613.1: Evaluate Layer 6 (keyword-modifying) deferred effects strictly
        // before Layer 7 stat/declaration deferred effects so granted keywords feed
        // downstream keyword predicates without spurious cycle failures.
        let mut applied_layer6 = false;
        for entry in deferred.iter_mut() {
            if entry.applied || !entry.modifies_keywords || entry.condition_ok == Some(false) {
                continue;
            }
            let context = MatchContext {
                controller: entry.source.controller(),
                source: Some(entry.source.reference()),
            };
            if !matches_with_state(
                state,
                sources.catalog,
                card,
                &snapshot,
                entry.active.base().recipients.predicate(),
                context,
            ) {
                continue;
            }
            if apply_matched_static_effect(
                state,
                card,
                early,
                sources,
                entry.source,
                entry.active,
                entry.timestamp,
                opcode,
                last_hexproof_loss,
                values,
                keyword_edits,
            )? {
                entry.applied = true;
                applied_layer6 = true;
            } else {
                entry.condition_ok = Some(false);
            }
        }
        if applied_layer6 {
            continue;
        }

        let mut applied_layer7 = false;
        for entry in deferred.iter_mut() {
            if entry.applied || entry.modifies_keywords || entry.condition_ok == Some(false) {
                continue;
            }
            let context = MatchContext {
                controller: entry.source.controller(),
                source: Some(entry.source.reference()),
            };
            if !matches_with_state(
                state,
                sources.catalog,
                card,
                &snapshot,
                entry.active.base().recipients.predicate(),
                context,
            ) {
                continue;
            }
            if apply_matched_static_effect(
                state,
                card,
                early,
                sources,
                entry.source,
                entry.active,
                entry.timestamp,
                opcode,
                last_hexproof_loss,
                values,
                keyword_edits,
            )? {
                entry.applied = true;
                applied_layer7 = true;
            } else {
                entry.condition_ok = Some(false);
            }
        }
        if !applied_layer7 {
            break;
        }
    }

    // Verify the converged assignment is a true fixed point; any entry whose
    // completed-characteristic predicate flipped after application is a genuine
    // self-invalidating or cross-layer dependency cycle and must fail closed.
    let (power, toughness) = narrow_stats(values.stats)?;
    snapshot.power = power;
    snapshot.toughness = toughness;
    snapshot.keywords = snapshot_keywords(&values.keywords, keyword_edits.as_deref());
    for entry in deferred.iter() {
        if entry.condition_ok == Some(false) {
            continue;
        }
        let context = MatchContext {
            controller: entry.source.controller(),
            source: Some(entry.source.reference()),
        };
        let still_matches = matches_with_state(
            state,
            sources.catalog,
            card,
            &snapshot,
            entry.active.base().recipients.predicate(),
            context,
        );
        if entry.applied != still_matches {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "continuous effect completed-characteristic predicate formed a dependency cycle",
            ));
        }
    }
    Ok(())
}

/// Earlier facts establish membership, and layer 7a precedes additive stats.
pub(super) fn current_values(
    state: &State,
    card: &Card,
    early: &EarlyFacts<'_>,
    sources: &StaticSources<'_>,
) -> Result<ResultValues, Error> {
    current_values_for_attachment(state, card, early, sources, None)
}

pub(super) fn current_values_for_attachment(
    state: &State,
    card: &Card,
    early: &EarlyFacts<'_>,
    sources: &StaticSources<'_>,
    attachment_protection_exception: Option<(ObjectRef, bool)>,
) -> Result<ResultValues, Error> {
    current_values_with_base_power(state, card, early, sources, attachment_protection_exception)
        .map(|(values, _)| values)
}

/// The base power is the Layer 7b result, before additive effects and switches.
pub(super) fn current_values_with_base_power(
    state: &State,
    card: &Card,
    early: &EarlyFacts<'_>,
    sources: &StaticSources<'_>,
    attachment_protection_exception: Option<(ObjectRef, bool)>,
) -> Result<(ResultValues, Option<i64>), Error> {
    let base = base_values(state, sources.catalog, card, early, card.controller)?;
    let opcode = stat_operations::operation_code("modify_power_toughness")
        .ok_or_else(|| Error::new(ErrorCode::InvalidState, "missing layer-seven operation"))?;
    let mut values = AdditiveValues {
        attachment_protection_exception,
        stats: (base.power.map(i64::from), base.toughness.map(i64::from)),
        keywords: base.keywords,
        protection: base.protection,
        hexproof_from: base.hexproof_from,
        hexproof_from_qualities: base.hexproof_from_qualities,
        granted_abilities: base.granted_abilities,
        ward_grants: Vec::new(),
        granted_toxic: 0,
        declaration_rules: base.declaration_rules,
        band_qualities: base.band_qualities,
    };
    if card.face_down && early.ability_loss_at.is_none()
        && state.face_down_form(card.reference()).is_some_and(|form| form.grants_ward_two())
    {
        values.apply_grant(&GrantedAbility::WardGeneric { mana_cost: 2 }, card.timestamp);
    }
    let earlier = PredicateFacts::before_modifiers(card, early);
    let timed = || {
        state.continuous_effects.iter().filter(|effect| {
            effect.target == card.reference() && tapped_source_still_active(state, effect.duration)
                && suspend_control_continues(state, effect)
        })
    };
    // CR 613.1a / 707.2: Layer 1a copiable-value overrides apply strictly before
    // Layers 4-7d, ordered by timestamp with insertion-index tie breaking.
    let mut copy_effects: Vec<(u64, usize, &TimedModifier, &CopyValues)> = state
        .continuous_effects
        .iter()
        .enumerate()
        .filter(|(_, effect)| effect.target == card.reference())
        .filter_map(|(idx, effect)| {
            effect
                .copy_values
                .as_ref()
                .map(|copy| (effect.copy_timestamp.unwrap_or(0), idx, effect, copy))
        })
        .collect();
    let mut is_creature = early.has_type(CardType::Creature);
    if !copy_effects.is_empty() {
        copy_effects.sort_by_key(|&(timestamp, idx, _, _)| (timestamp, idx));
        for (_, _, effect, copy) in copy_effects {
            if duration_survived_cleanup(effect.duration, effect.applied_turn, state.turn_sequence())
                && (effect.duration.expires_on_turn_end()
                    || effect.duration.expires_on_end_of_next_turn())
            {
                return Err(turn_duration_error());
            }
            if let Some(card_types) = &copy.card_types {
                is_creature = card_types.contains(&CardType::Creature);
                if !is_creature && copy.power.is_none() && copy.toughness.is_none() {
                    values.stats = (None, None);
                }
            }
            if let Some(power) = copy.power {
                values.stats.0 = power.map(i64::from);
            }
            if let Some(toughness) = copy.toughness {
                values.stats.1 = toughness.map(i64::from);
            }
            if let Some(keywords) = &copy.keywords {
                values.keywords = keywords.clone();
            }
        }
    }
    let mut keyword_edits = (early.ability_loss_at.is_some()
        || !early.removed_keywords.is_empty()
        || timed().any(|effect| !effect.keyword_loss.is_empty())
        || sources
            .sources
            .iter()
            .any(|(_, active)| !active.base().modifier.remove_keywords.is_empty()))
    .then(Vec::new);
    if let Some(edits) = &mut keyword_edits {
        for &(timestamp, keywords) in &early.removed_keywords {
            edits.push(StampedKeywordEdit {
                timestamp,
                edit: KeywordEdit::Remove(keywords),
            });
        }
    }
    if super::conditional_flash::holds(state, sources.catalog, card, early)? {
        if let Some(edits) = &mut keyword_edits {
            edits.push(StampedKeywordEdit {
                timestamp: card.timestamp,
                edit: KeywordEdit::GrantOne(Keyword::Flash),
            });
        } else {
            grant_keywords(&mut values.keywords, &[Keyword::Flash]);
        }
    }
    let mut later_base_toughness_at = None;
    // CR 711: Leveler bands set Layer 7b base P/T (before counters and Layer 7c)
    // and grant Layer 6 keywords when the active level-counter striation matches.
    for &(source, active) in &sources.sources {
        let StaticEffect::Qualified(qualified) = active else {
            continue;
        };
        let Some(bands) = &qualified.leveler_bands else {
            continue;
        };
        if source.as_card().is_none() || source.reference() != card.reference() {
            continue;
        }
        if early
            .ability_loss_at
            .is_some_and(|loss| source.timestamp() < loss)
        {
            continue;
        }
        let level_count = card
            .counters
            .get(counter_name(CounterKind::Level))
            .copied()
            .unwrap_or(0);
        if let Some(band) = bands.active_band(level_count) {
            if is_creature && early.base_override.is_none() {
                values.stats = (Some(i64::from(band.power)), Some(i64::from(band.toughness)));
                later_base_toughness_at = Some(source.timestamp());
            }
            if !band.keywords.is_empty() {
                if let Some(edits) = &mut keyword_edits {
                    edits.push(StampedKeywordEdit {
                        timestamp: source.timestamp(),
                        edit: KeywordEdit::Grant(&band.keywords),
                    });
                } else {
                    grant_keywords(&mut values.keywords, &band.keywords);
                }
            }
        }
    }
    // CR 722.1: Station symbols are cumulative thresholds on charge counters.
    // The highest active symbol with base P/T sets Layer 7b stats (before counters
    // and Layer 7c), and every active symbol grants its Layer 6 keywords.
    for &(source, active) in &sources.sources {
        let StaticEffect::Qualified(qualified) = active else {
            continue;
        };
        let Some(station_symbols) = &qualified.station_symbols else {
            continue;
        };
        if source.as_card().is_none() || source.reference() != card.reference() {
            continue;
        }
        if early
            .ability_loss_at
            .is_some_and(|loss| source.timestamp() < loss)
        {
            continue;
        }
        let charge_count = card
            .counters
            .get(counter_name(CounterKind::Charge))
            .copied()
            .unwrap_or(0);
        if let Some((power, toughness)) = station_symbols.eval_stats(charge_count) {
            if is_creature && early.base_override.is_none() {
                values.stats = (Some(i64::from(power)), Some(i64::from(toughness)));
                later_base_toughness_at = Some(source.timestamp());
            }
        }
        for symbol in station_symbols.active_symbols(charge_count) {
            if !symbol.keywords.is_empty() {
                if let Some(edits) = &mut keyword_edits {
                    edits.push(StampedKeywordEdit {
                        timestamp: source.timestamp(),
                        edit: KeywordEdit::Grant(&symbol.keywords),
                    });
                } else {
                    grant_keywords(&mut values.keywords, &symbol.keywords);
                }
            }
        }
    }
    let toughness_override_at = if is_creature
        && let Some((timestamp, toughness)) = early.base_toughness_override
        && later_base_toughness_at.is_none_or(|prior| prior <= timestamp)
    {
        values.stats.1 = Some(i64::from(toughness));
        Some(timestamp)
    } else {
        None
    };
    // CR 613.4b: Resolution-time Layer 7b base P/T overrides apply before
    // counters and Layer 7c modifiers. Single-axis overrides preserve the other
    // characteristic (CR 701.12g: Tree of Perdition/Redemption, Evra).
    for effect in timed() {
        if effect.base_power.is_some() || effect.base_toughness.is_some() {
            if duration_survived_cleanup(effect.duration, effect.applied_turn, state.turn_sequence())
                && (effect.duration.expires_on_turn_end()
                    || effect.duration.expires_on_end_of_next_turn())
            {
                return Err(turn_duration_error());
            }
            if is_creature {
                if let Some(base_power) = effect.base_power {
                    values.stats.0 = Some(i64::from(base_power));
                }
                if let Some(base_toughness) = effect.base_toughness
                    && toughness_override_at.is_none_or(|timestamp|
                        effect.base_toughness_timestamp.or(effect.keyword_timestamp).unwrap_or(card.timestamp) >= timestamp)
                {
                    values.stats.1 = Some(i64::from(base_toughness));
                }
            }
        }
    }
    let base_power = values.stats.0;
    let counter_delta = i64::from(*card.counters.get("+1/+1").unwrap_or(&0))
        + 2 * i64::from(*card.counters.get("+2/+2").unwrap_or(&0))
        - i64::from(*card.counters.get("-1/-1").unwrap_or(&0));
    if counter_delta != 0 {
        values.adjust_stats(opcode, counter_delta, counter_delta)?;
    }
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
    let mut deferred = Vec::new();
    for &(source, active) in &sources.sources {
        let effect = active.base();
        let matches_binding = match source.as_card() {
            Some(source_card) => {
                binding_matches(state, sources.catalog, source_card, card, &effect.recipients)?
            }
            None => matches!(
                effect.recipients,
                RecipientBinding::Battlefield { .. }
                    | RecipientBinding::BattlefieldOfChosenColor { .. }
                    | RecipientBinding::BattlefieldOfChosenCreatureType { .. }
            ),
        };
        if !matches_binding {
            continue;
        }
        let timestamp = if matches!(effect.recipients, RecipientBinding::EnchantedEquipmentBearer { .. }) {
            let Some(source_card) = source.as_card() else { continue };
            let Some((_, timestamp)) = super::enchanted_equipment::bearer(state, sources.catalog, source_card)? else {
                continue;
            };
            timestamp
        } else if matches!(effect.recipients, RecipientBinding::AttachedObject { .. }
            | RecipientBinding::EnchantedPlayerCreatures { .. }
            | RecipientBinding::EquippedCombatCounterpart { .. }) {
            source.attachment_timestamp().unwrap_or(source.timestamp())
        } else {
            source.timestamp()
        };
        let predicate = effect.recipients.predicate();
        if predicate.needs_completed_facts() {
            if matches!(effect.recipients, RecipientBinding::Battlefield { .. }) {
                deferred.push(DeferredStatic {
                    source,
                    active,
                    timestamp,
                    modifies_keywords: static_effect_modifies_keywords(active),
                    applied: false,
                    condition_ok: None,
                });
                continue;
            }
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "static modifier requires unavailable completed characteristic dependencies",
            ));
        }
        let context = MatchContext {
            controller: source.controller(),
            source: Some(source.reference()),
        };
        if !earlier.matches_static_recipient(predicate, context, source.as_card().map(|card| card.owner)) {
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
        if matches!(
            effect.recipients,
            RecipientBinding::BattlefieldOfChosenCreatureType { .. }
        ) {
            let creature_type = state
                .chosen_creature_type(source.reference())
                .ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidState,
                        "live chosen-creature-type modifier requires its entry designation",
                    )
                })?;
            if !earlier.has_subtype(creature_type) {
                continue;
            }
        }
        apply_matched_static_effect(
            state,
            card,
            early,
            sources,
            source,
            active,
            timestamp,
            opcode,
            last_hexproof_loss,
            &mut values,
            &mut keyword_edits,
        )?;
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
    let mut switch_count = 0usize;
    for effect in timed() {
        if duration_survived_cleanup(effect.duration, effect.applied_turn, state.turn_sequence())
            && (effect.duration.expires_on_turn_end()
                || effect.duration.expires_on_end_of_next_turn())
        {
            return Err(turn_duration_error());
        }
        if effect.switch_pt {
            switch_count += 1;
        }
        values.apply_stats(&effect.modifier, opcode)?;
        if !effect.modifier.protection.is_empty()
            && early.ability_loss_at.is_none_or(|loss| {
                effect
                    .keyword_timestamp
                    .is_some_and(|timestamp| timestamp >= loss)
            })
        {
            values.apply_protection(&effect.modifier.protection);
        }
        if !effect.modifier.granted_abilities.is_empty()
            && early.ability_loss_at.is_none_or(|loss| {
                effect
                    .keyword_timestamp
                    .is_some_and(|timestamp| timestamp >= loss)
            })
        {
            let timestamp = effect.keyword_timestamp.unwrap_or_default();
            for granted in &effect.modifier.granted_abilities {
                if !matches!(granted, GrantedAbility::HexproofFrom { .. })
                    || last_hexproof_loss.is_none_or(|loss| timestamp > loss)
                {
                    values.apply_grant(granted, timestamp);
                }
            }
        }
        if !effect.modifier.granted_abilities.is_empty() {
            if let Some(edits) = &mut keyword_edits {
                let timestamp = effect
                    .keyword_timestamp
                    .ok_or_else(invalid_keyword_journal)?;
                for granted in &effect.modifier.granted_abilities {
                    if let Some(keyword) = granted_ability_keyword(granted) {
                        edits.push(StampedKeywordEdit {
                            timestamp,
                            edit: KeywordEdit::GrantOne(keyword),
                        });
                    }
                }
            } else {
                for granted in &effect.modifier.granted_abilities {
                    if let Some(keyword) = granted_ability_keyword(granted) {
                        grant_keywords(&mut values.keywords, &[keyword]);
                    }
                }
            }
        }
        if let Some(edits) = &mut keyword_edits {
            if !effect.modifier.keywords.is_empty() || !effect.keyword_loss.is_empty() {
                let timestamp = effect
                    .keyword_timestamp
                    .ok_or_else(invalid_keyword_journal)?;
                if !effect.keyword_loss.is_empty() {
                    edits.push(StampedKeywordEdit {
                        timestamp,
                        edit: KeywordEdit::Remove(&effect.keyword_loss),
                    });
                }
                if !effect.modifier.keywords.is_empty() {
                    edits.push(StampedKeywordEdit {
                        timestamp,
                        edit: KeywordEdit::Grant(&effect.modifier.keywords),
                    });
                }
            }
        } else {
            grant_keywords(&mut values.keywords, &effect.modifier.keywords);
        }
        if let Some(rule) = &effect.declaration_rule {
            values.apply_declaration_rule(rule);
        }
    }
    if !deferred.is_empty() {
        evaluate_deferred_battlefield_statics(
            state,
            card,
            early,
            sources,
            &mut deferred,
            opcode,
            last_hexproof_loss,
            &mut values,
            &mut keyword_edits,
        )?;
    }
    let ward_loss = keyword_edits.as_ref().and_then(|edits| {
        edits.iter().filter_map(|edit| match edit.edit {
            KeywordEdit::Remove(keywords) if keywords.contains(&Keyword::Ward) => Some(edit.timestamp),
            KeywordEdit::RemoveAll | KeywordEdit::RemoveDefensiveFamilies => Some(edit.timestamp),
            _ => None,
        }).max()
    });
    if let Some(edits) = &mut keyword_edits {
        apply_keyword_edits(&mut values.keywords, edits);
    }
    // Each surviving Ward grant triggers independently (CR 702.21b).
    values.granted_abilities.extend(values.ward_grants.drain(..)
        .filter(|(timestamp, _)| ward_loss.is_none_or(|loss| *timestamp > loss))
        .map(|(_, ability)| ability));
    // CR 613.4d: Layer 7d switches power and toughness after all 7a/7b/7c
    // effects, counters, and additive modifiers.
    if switch_count % 2 == 1 {
        if let (Some(_), Some(_)) = values.stats {
            let switch_op = stat_operations::operation_code("switch_power_toughness")
                .ok_or_else(|| Error::new(ErrorCode::InvalidState, "missing layer-7d operation"))?;
            values.stats = stat_operations::apply([(switch_op, 0, 0)], values.stats, true, None)
                .ok_or_else(stat_range_error)?;
        }
    }
    Ok((values.finish()?, base_power))
}

pub fn add_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    modifier: Modifier,
) -> Result<(), Error> {
    add_until_end_of_turn_set(state, catalog, &[target], modifier)
}

/// Install zone-object-scoped keywords (e.g. Riot haste without a haste counter)
/// on a current battlefield incarnation using `Duration::ZoneObject`.
pub(crate) fn add_zone_object_keywords(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    keywords: Vec<Keyword>,
) -> Result<(), Error> {
    let modifier = Modifier {
        power: 0,
        toughness: 0,
        keywords,
        remove_keywords: Vec::new(),
        protection: Vec::new(),
        granted_abilities: Vec::new(),
    };
    if !modifier.is_valid() || (catalog.schema_version() < 6 && modifier.requires_v6()) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "invalid zone-object keyword modifier",
        ));
    }
    let recipient = temporary_recipient(state, target)?;
    early_facts(state, catalog, recipient)?;
    let applied_turn = state.turn_sequence();
    let keyword_timestamp = if catalog.schema_version() >= 6 {
        Some(state.next_timestamp()?)
    } else {
        None
    };
    state.continuous_effects.push(TimedModifier {
        suppressed_damage_rule: None,
        target,
        duration: Duration::ZoneObject,
        applied_turn,
        modifier,
        base_toughness_timestamp: None,
        declaration_rule: None,
        keyword_timestamp,
        keyword_loss: Vec::new(),
        added_card_types: Vec::new(),
        added_subtypes: Vec::new(),
        replaced_creature_type: None,
        creature_subtype_set: None,
        replaced_basic_land_type: None,
        base_power: None,
        base_toughness: None,
        set_colors: None,
        add_color: None,
        retain_types: false,
        retain_creature_subtypes: false,
        remove_all_abilities: false,
        switch_pt: false,
        copy_values: None,
        copy_timestamp: None,
        grants_enchant_creature: false,
    });
    Ok(())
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
    let Some((power, toughness)) = super::quantity_stat_deltas(state, catalog, quantity, context)? else {
        return Ok(false);
    };
    let modifier = Modifier {
        power,
        toughness,
        keywords,
        remove_keywords: Vec::new(),
        protection: Vec::new(),
        granted_abilities: Vec::new(),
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

pub(crate) fn grant_throne_hexproof(
    state: &mut State, catalog: &Catalog, target: ObjectRef, player: SeatId,
) -> Result<(), Error> {
    let source = state.player(player)?;
    if catalog.schema_version() != 6 || !source.in_game {
        return Err(Error::new(ErrorCode::InvalidState, "Throne hexproof requires its live room controller"));
    }
    let duration = Duration::UntilPlayersNextTurn { player, turns_begun: source.turns_begun };
    temporary_recipient(state, target)?;
    let timestamp = state.next_timestamp()?;
    state.continuous_effects.push(TimedModifier::throne_hexproof(target, state.turn_sequence(), duration, timestamp));
    Ok(())
}

pub(crate) fn add_until_controller_next_turn(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    controller: SeatId,
    change: crate::game::artifacts::instruction::NextTurnCreatureChange,
) -> Result<(), Error> {
    let player = state.player(controller)?;
    if catalog.schema_version() < 6 || !player.in_game {
        return Err(Error::new(ErrorCode::InvalidState, "next-turn change needs its live controller"));
    }
    let duration = Duration::DungeonRoomUntilControllerNextTurn {
        controller,
        turns_begun: player.turns_begun,
        change,
    };
    let recipient = temporary_recipient(state, target)?;
    if !early_facts(state, catalog, recipient)?.has_type(CardType::Creature) {
        return Err(Error::new(ErrorCode::IllegalAction, "next-turn change requires a creature"));
    }
    let effect = TimedModifier::next_turn_change(target, state.turn_sequence(), duration, change);
    state.continuous_effects.push(effect);
    Ok(())
}

pub fn add_declaration_restriction_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    rule: DeclarationRestriction,
) -> Result<(), Error> {
    if catalog.schema_version() != 6 || !matches!(
        rule,
        DeclarationRestriction::BoundBlockPair { .. } | DeclarationRestriction::BoundAttackPlayer { .. }
    ) {
        rule.validate(catalog.schema_version())?;
    }
    if let DeclarationRestriction::BoundAttackPlayer { defender } = rule {
        state.player(defender)?;
    }
    let recipient = temporary_recipient(state, target)?;
    if !matches!(rule, DeclarationRestriction::AdditionalBlockCapacity { .. }
        | DeclarationRestriction::UnlimitedBlockCapacity)
        && !early_facts(state, catalog, recipient)?.has_type(CardType::Creature)
    {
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

/// Install layer-4 added card types on a live battlefield permanent until end of turn.
pub fn add_card_types_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    types: Vec<CardType>,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 || !valid_added_card_types(&types) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "unsupported timed card type addition",
        ));
    }
    let recipient = temporary_recipient(state, target)?;
    early_facts(state, catalog, recipient)?;
    let applied_turn = state.turn_sequence();
    state.continuous_effects.push(TimedModifier {
        added_card_types: types,
        retain_types: true,
        ..TimedModifier::empty_at(target, applied_turn)
    });
    Ok(true)
}

/// CR 701.66a: Install a persistent `Duration::ZoneObject` animation turning a
/// live battlefield land into a 0/0 creature with haste while retaining its land
/// identity and types. Expires automatically when the incarnation leaves play.
pub fn add_land_creature_animation_persistent(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "earthbend persistent animation requires schema version 6+",
        ));
    }
    let recipient = temporary_recipient(state, target)?;
    early_facts(state, catalog, recipient)?;
    let applied_turn = state.turn_sequence();
    let keyword_timestamp = Some(state.next_timestamp()?);
    state.continuous_effects.push(TimedModifier {
        duration: Duration::ZoneObject,
        modifier: Modifier {
            power: 0,
            toughness: 0,
            keywords: vec![Keyword::Haste],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
            granted_abilities: Vec::new(),
        },
        keyword_timestamp,
        added_card_types: vec![CardType::Creature],
        base_power: Some(0),
        base_toughness: Some(0),
        retain_types: true,
        ..TimedModifier::empty_at(target, applied_turn)
    });
    Ok(true)
}

/// Returns `true` when `target` carries a live `Duration::ZoneObject` dynamic
/// `enchant creature` grant installed by an animate-to-Aura effect (e.g. Rageform).
pub(crate) fn has_granted_enchant_creature(state: &State, target: ObjectRef) -> bool {
    state.continuous_effects.iter().any(|effect| {
        effect.target == target
            && effect.duration == Duration::ZoneObject
            && effect.grants_enchant_creature
    })
}

/// CR 303.4 / CR 611.2b: Install a persistent `Duration::ZoneObject` effect
/// turning a live battlefield permanent into an Aura with `enchant creature`.
/// Expires automatically when the incarnation leaves the battlefield.
pub fn become_aura_enchant_creature_persistent(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "persistent become-Aura with enchant creature requires schema version 6+",
        ));
    }
    let recipient = temporary_recipient(state, target)?;
    early_facts(state, catalog, recipient)?;
    if state.continuous_effects.iter().any(|effect| {
        effect.target == target
            && effect.duration == Duration::ZoneObject
            && effect.grants_enchant_creature
            && effect
                .added_subtypes
                .iter()
                .any(|existing| existing.eq_ignore_ascii_case("aura"))
    }) {
        return Ok(false);
    }
    let applied_turn = state.turn_sequence();
    state.continuous_effects.push(TimedModifier {
        duration: Duration::ZoneObject,
        added_subtypes: vec!["aura".to_string()],
        grants_enchant_creature: true,
        ..TimedModifier::empty_at(target, applied_turn)
    });
    Ok(true)
}

/// Install a persistent Layer 4 creature subtype addition (e.g. CR 701.44 amass)
/// on a live battlefield incarnation using `Duration::ZoneObject`.
/// Does not expire at end of turn; cleared when the permanent leaves play.
pub fn add_creature_subtype_persistent(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    subtype: String,
) -> Result<bool, Error> {
    let added_subtypes = vec![subtype];
    if catalog.schema_version() < 6 || !valid_added_subtypes(&added_subtypes) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "unsupported persistent creature subtype addition",
        ));
    }
    let recipient = temporary_recipient(state, target)?;
    early_facts(state, catalog, recipient)?;
    if state.continuous_effects.iter().any(|effect| {
        effect.target == target
            && effect.duration == Duration::ZoneObject
            && effect
                .added_subtypes
                .iter()
                .any(|existing| existing.eq_ignore_ascii_case(&added_subtypes[0]))
    }) {
        return Ok(true);
    }
    let applied_turn = state.turn_sequence();
    state.continuous_effects.push(TimedModifier {
        duration: Duration::ZoneObject,
        added_subtypes,
        ..TimedModifier::empty_at(target, applied_turn)
    });
    Ok(true)
}

/// Install an additive Layer 4 creature subtype change and optional Layer 6/7c
/// modifier on a live battlefield incarnation until end of turn.
pub(crate) fn add_subtypes_and_modifier_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    added_subtypes: Vec<String>,
    modifier: Option<Modifier>,
) -> Result<(), Error> {
    if catalog.schema_version() < 6 || !valid_added_subtypes(&added_subtypes) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "unsupported timed creature subtype addition",
        ));
    }
    let mut modifier = modifier.unwrap_or(Modifier {
        power: 0,
        toughness: 0,
        keywords: Vec::new(),
        remove_keywords: Vec::new(),
        protection: Vec::new(),
        granted_abilities: Vec::new(),
    });
    if !modifier.is_empty() && !modifier.is_valid() {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "invalid temporary modifier for subtype addition",
        ));
    }
    if modifier.changes_stats() {
        let sources = StaticSources::collect(state, catalog)?;
        let recipient = temporary_recipient(state, target)?;
        let early = early_facts(state, catalog, recipient)?;
        if !early.has_type(CardType::Creature) {
            return Err(Error::new(
                ErrorCode::IllegalAction,
                "temporary P/T modifier requires a creature",
            ));
        }
        let current = current_values(state, recipient, &early, &sources)?;
        current
            .power
            .and_then(|power| power.checked_add(modifier.power))
            .ok_or_else(stat_range_error)?;
        current
            .toughness
            .and_then(|toughness| toughness.checked_add(modifier.toughness))
            .ok_or_else(stat_range_error)?;
    } else {
        let recipient = temporary_recipient(state, target)?;
        early_facts(state, catalog, recipient)?;
    }
    let applied_turn = state.turn_sequence();
    let keyword_loss = std::mem::take(&mut modifier.remove_keywords);
    let keyword_timestamp = if !modifier.keywords.is_empty()
        || !keyword_loss.is_empty()
        || !modifier.protection.is_empty()
        || !modifier.granted_abilities.is_empty()
    {
        Some(state.next_timestamp()?)
    } else {
        None
    };
    state.continuous_effects.push(TimedModifier {
        duration: Duration::UntilEndOfTurn,
        modifier,
        keyword_timestamp,
        keyword_loss,
        added_subtypes,
        ..TimedModifier::empty_at(target, applied_turn)
    });
    Ok(())
}

/// Install Layer 1a copiable-value overrides (CR 707.2) on live battlefield
/// recipients for `duration`. Returns `Ok(false)` if `recipients` is empty.
pub fn add_copy_values_for_duration(
    state: &mut State,
    catalog: &Catalog,
    recipients: &[ObjectRef],
    values: CopyValues,
    duration: Duration,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "unsupported timed copy values override",
        ));
    }
    values.validate()?;
    for card in validate_temporary_recipients(state, recipients)? {
        early_facts(state, catalog, card)?;
    }
    if recipients.is_empty() {
        return Ok(false);
    }
    let applied_turn = state.turn_sequence();
    let copy_timestamp = Some(state.next_timestamp()?);
    state
        .continuous_effects
        .extend(recipients.iter().map(|&target| TimedModifier {
            duration,
            copy_values: Some(values.clone()),
            copy_timestamp,
            ..TimedModifier::empty_at(target, applied_turn)
        }));
    Ok(true)
}

/// Install a Layer 7d power/toughness switch (CR 613.4d) on live battlefield
/// recipients for `duration`. Returns `Ok(false)` if `recipients` is empty.
pub fn add_switch_pt_for_duration(
    state: &mut State,
    catalog: &Catalog,
    recipients: &[ObjectRef],
    duration: Duration,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "unsupported timed switch P/T override",
        ));
    }
    validate_temporary_recipients(state, recipients)?;
    if recipients.is_empty() {
        return Ok(false);
    }
    let applied_turn = state.turn_sequence();
    state
        .continuous_effects
        .extend(recipients.iter().map(|&target| TimedModifier {
            switch_pt: true,
            duration,
            ..TimedModifier::empty_at(target, applied_turn)
        }));
    Ok(true)
}

/// Read only the controller's hand size and lock the currently controlled creature cohort.
pub(crate) fn set_controller_creature_bases_to_hand_size(
    state: &mut State,
    catalog: &Catalog,
    controller: crate::game::state::SeatId,
) -> Result<bool, Error> {
    let size = i32::try_from(state.objects_in(controller, Zone::Hand).len())
        .map_err(|_| Error::new(ErrorCode::InvalidState, "hand size exceeds creature base stat range"))?;
    let recipients = super::select_battlefield(state, catalog, &crate::game::artifacts::ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
        controller: crate::game::artifacts::ControllerRelation::ContextController,
        ..Default::default()
    }, MatchContext { controller, source: None })?;
    let mut changed = false;
    for object in recipients {
        changed |= set_base_pt_until_end_of_turn(state, catalog, object, size, size)?;
    }
    Ok(changed)
}

fn base_toughness_stamp(
    state: &mut State,
    catalog: &Catalog,
    sets_toughness: bool,
) -> Result<Option<u64>, Error> {
    use crate::game::artifacts::continuous::AttachedFormChange;
    let sets_one_side = |modifier: &QualifiedContinuousModifier| modifier.form_changes.iter()
        .any(|form| matches!(form, AttachedFormChange::SetBaseToughness { .. }));
    if sets_toughness && catalog.cards().any(|card| card.abilities.iter().any(|ability| {
        match &ability.kind {
            AbilityKind::QualifiedContinuous { modifier } => sets_one_side(modifier),
            AbilityKind::QualifiedContinuousGroup { modifiers } => modifiers.iter().any(sets_one_side),
            _ => false,
        }
    })) {
        Ok(Some(state.next_timestamp()?))
    } else {
        Ok(None)
    }
}

/// Install a Layer 7b base power and toughness override on a live battlefield
/// permanent until end of turn (CR 613.4b).
pub fn set_base_pt_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    base_power: i32,
    base_toughness: i32,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "unsupported timed base P/T override",
        ));
    }
    let recipient = temporary_recipient(state, target)?;
    early_facts(state, catalog, recipient)?;
    let applied_turn = state.turn_sequence();
    let base_toughness_timestamp = base_toughness_stamp(state, catalog, true)?;
    state.continuous_effects.push(TimedModifier {
        base_toughness_timestamp,
        duration: Duration::UntilEndOfTurn,
        base_power: Some(base_power),
        base_toughness: Some(base_toughness),
        ..TimedModifier::empty_at(target, applied_turn)
    });
    Ok(true)
}

/// Install a persistent Layer 7b base power and toughness override on a live
/// battlefield incarnation using `Duration::ZoneObject` (CR 613.4b).
/// Used for tokens created with dynamic P/T (e.g. X/X tokens); cleared when
/// the incarnation leaves the battlefield via `prune_stale_modifiers`.
pub fn set_base_pt_persistent(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    base_power: i32,
    base_toughness: i32,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "unsupported persistent base P/T override",
        ));
    }
    let recipient = temporary_recipient(state, target)?;
    early_facts(state, catalog, recipient)?;
    let applied_turn = state.turn_sequence();
    let base_toughness_timestamp = base_toughness_stamp(state, catalog, true)?;
    state.continuous_effects.push(TimedModifier {
        base_toughness_timestamp,
        duration: Duration::ZoneObject,
        base_power: Some(base_power),
        base_toughness: Some(base_toughness),
        ..TimedModifier::empty_at(target, applied_turn)
    });
    Ok(true)
}

/// Install a persistent `Duration::ZoneObject` Layer 7b base power OR base
/// toughness override on a live battlefield permanent (CR 613.4b / CR 701.12g).
/// Used by life-and-characteristic exchanges such as Tree of Perdition,
/// Tree of Redemption, and Evra, Halcyon Witness.
pub fn set_base_characteristic_persistent(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    base_power: Option<i32>,
    base_toughness: Option<i32>,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "unsupported persistent base characteristic override",
        ));
    }
    if base_power.is_some() == base_toughness.is_some() {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "persistent base characteristic override requires exactly one of base_power or base_toughness",
        ));
    }
    let recipient = temporary_recipient(state, target)?;
    early_facts(state, catalog, recipient)?;
    let applied_turn = state.turn_sequence();
    let base_toughness_timestamp = base_toughness_stamp(state, catalog, base_toughness.is_some())?;
    state.continuous_effects.push(TimedModifier {
        base_toughness_timestamp,
        duration: Duration::ZoneObject,
        base_power,
        base_toughness,
        ..TimedModifier::empty_at(target, applied_turn)
    });
    Ok(true)
}

pub(crate) fn install_reanimated_form(
    state: &mut State, catalog: &Catalog, object: ObjectRef,
    form: crate::game::artifacts::instruction::ReanimatedForm,
) -> Result<(), Error> {
    use crate::game::artifacts::instruction::ReanimatedForm;
    if form == ReanimatedForm::FlyingSpiritCreature {
        set_source_characteristics_for_duration(state, catalog, object, Some(1), Some(1),
            Some(vec![CardType::Creature]), None, Some(vec![form.subtype().into()]),
            vec![Keyword::Flying], true, true, false, Duration::ZoneObject)?;
    } else if form == ReanimatedForm::BlackZombie {
        let timestamp = state.next_timestamp()?;
        state.continuous_effects.push(TimedModifier {
            duration: Duration::ZoneObject,
            added_subtypes: vec![form.subtype().into()],
            add_color: Some(ManaColor::Black),
            keyword_timestamp: Some(timestamp),
            ..TimedModifier::empty_at(object, state.turn_sequence())
        });
    } else {
        add_creature_subtype_persistent(state, catalog, object, form.subtype().into())?;
    }
    Ok(())
}

/// Install a combined Layer 4/5/6/7b animation/characteristic override on a
/// live battlefield permanent for `Duration::UntilEndOfTurn` or `Duration::ZoneObject`.
#[allow(clippy::too_many_arguments)]
pub fn set_source_characteristics_for_duration(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    base_power: Option<i32>,
    base_toughness: Option<i32>,
    card_types: Option<Vec<CardType>>,
    colors: Option<Vec<ManaColor>>,
    subtypes: Option<Vec<String>>,
    keywords: Vec<Keyword>,
    retain_types: bool,
    retain_creature_subtypes: bool,
    remove_all_abilities: bool,
    duration: Duration,
) -> Result<bool, Error> {
    set_source_characteristics_with_protection(
        state, catalog, target, None, base_power, base_toughness, card_types, colors, subtypes,
        keywords, retain_types, retain_creature_subtypes, remove_all_abilities, duration,
    )
}

pub(crate) fn set_source_characteristics_with_protection(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    protection_color: Option<ManaColor>,
    base_power: Option<i32>,
    base_toughness: Option<i32>,
    card_types: Option<Vec<CardType>>,
    colors: Option<Vec<ManaColor>>,
    subtypes: Option<Vec<String>>,
    keywords: Vec<Keyword>,
    retain_types: bool,
    retain_creature_subtypes: bool,
    remove_all_abilities: bool,
    duration: Duration,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "unsupported timed source characteristic override",
        ));
    }
    if !matches!(duration, Duration::UntilEndOfTurn | Duration::ZoneObject
            | Duration::UntilControllerNextTurn { .. })
        && !matches!(duration, Duration::UntilPlayersNextTurn { player, turns_begun }
            if state.player(player).is_ok_and(|p| p.turns_begun == turns_begun)
                && base_power == Some(1) && base_toughness == Some(1)
                && card_types.is_none() && colors.is_none() && subtypes.is_none()
                && keywords.is_empty() && !remove_all_abilities && !retain_types
                && !retain_creature_subtypes)
    {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "unsupported duration for source characteristic override",
        ));
    }
    let zero_power_only = base_power == Some(0) && base_toughness.is_none()
        && duration == Duration::UntilEndOfTurn && card_types.is_none()
        && colors.is_none() && subtypes.is_none() && keywords.is_empty()
        && !retain_types && !retain_creature_subtypes && !remove_all_abilities;
    if base_power.is_some() != base_toughness.is_some() && !zero_power_only {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "base_power and base_toughness must both be set or both be None",
        ));
    }
    if card_types
        .as_ref()
        .is_some_and(|types| !valid_added_card_types(types))
    {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "invalid card_types in source characteristic override",
        ));
    }
    if colors.as_ref().is_some_and(|cols| {
        cols.contains(&ManaColor::Colorless)
            || cols
                .iter()
                .enumerate()
                .any(|(i, c)| cols[..i].contains(c))
    }) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "invalid colors in source characteristic override",
        ));
    }
    if subtypes
        .as_ref()
        .is_some_and(|subs| !subs.is_empty() && !valid_added_subtypes(subs))
    {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "invalid subtypes in source characteristic override",
        ));
    }
    if protection_color.is_some_and(|color| color == ManaColor::Colorless)
        || protection_color.is_some() && duration != Duration::ZoneObject
    {
        return Err(Error::new(ErrorCode::InvalidArtifact, "invalid persistent protection animation"));
    }
    if !keywords_unique(&keywords) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "duplicate keywords in source characteristic override",
        ));
    }
    let recipient = temporary_recipient(state, target)?;
    early_facts(state, catalog, recipient)?;
    let applied_turn = state.turn_sequence();
    let keyword_timestamp = if !keywords.is_empty() || remove_all_abilities || colors.is_some() || protection_color.is_some() {
        Some(state.next_timestamp()?)
    } else {
        None
    };
    let base_toughness_timestamp = base_toughness_stamp(state, catalog, base_toughness.is_some())?;
    state.continuous_effects.push(TimedModifier {
        base_toughness_timestamp,
        duration,
        modifier: Modifier {
            power: 0,
            toughness: 0,
            keywords,
            remove_keywords: Vec::new(),
            protection: protection_color.into_iter().map(ProtectionQuality::Color).collect(),
            granted_abilities: Vec::new(),
        },
        keyword_timestamp,
        added_card_types: card_types.unwrap_or_default(),
        added_subtypes: subtypes.unwrap_or_default(),
        replaced_creature_type: None,
        creature_subtype_set: None,
        replaced_basic_land_type: None,
        base_power,
        base_toughness,
        set_colors: colors,
        retain_types,
        retain_creature_subtypes,
        remove_all_abilities,
        ..TimedModifier::empty_at(target, applied_turn)
    });
    Ok(true)
}

/// Install a combined Layer 4/5/6/7b animation/characteristic override on a
/// live battlefield permanent until end of turn.
#[allow(clippy::too_many_arguments)]
pub fn set_source_characteristics_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    base_power: Option<i32>,
    base_toughness: Option<i32>,
    card_types: Option<Vec<CardType>>,
    colors: Option<Vec<ManaColor>>,
    subtypes: Option<Vec<String>>,
    keywords: Vec<Keyword>,
    retain_types: bool,
    retain_creature_subtypes: bool,
    remove_all_abilities: bool,
) -> Result<bool, Error> {
    set_source_characteristics_for_duration(
        state,
        catalog,
        target,
        base_power,
        base_toughness,
        card_types,
        colors,
        subtypes,
        keywords,
        retain_types,
        retain_creature_subtypes,
        remove_all_abilities,
        Duration::UntilEndOfTurn,
    )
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
    add_fixed_modifier_set(state, catalog, recipients, modifier, Duration::UntilEndOfTurn)
}

pub(crate) fn add_while_source_tapped(
    state: &mut State,
    catalog: &Catalog,
    source: ObjectRef,
    target: ObjectRef,
    modifier: Modifier,
) -> Result<bool, Error> {
    add_while_source_tapped_set(state, catalog, source, &[target], modifier)
}

pub(crate) fn add_while_source_tapped_set(
    state: &mut State,
    catalog: &Catalog,
    source: ObjectRef,
    recipients: &[ObjectRef],
    modifier: Modifier,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 || !modifier.is_valid() || !modifier.remove_keywords.is_empty()
        || !modifier.granted_abilities.is_empty() || !modifier.protection.is_empty()
    {
        return Err(Error::new(ErrorCode::InvalidArtifact, "invalid tapped-source modifier"));
    }
    if !state.object(source).is_ok_and(|card| {
        card.zone == Zone::Battlefield && !card.phased_out && card.tapped
    }) {
        return Ok(false);
    }
    let snapshot = state.start_source_continuity(source)?.snapshot();
    add_fixed_modifier_set(
        state, catalog, recipients, modifier, Duration::UntilBoundSourceUntaps { source, snapshot },
    )?;
    Ok(!recipients.is_empty())
}

pub(crate) fn add_modifier_through_next_turn(
    state: &mut State,
    catalog: &Catalog,
    recipients: &[ObjectRef],
    controller: SeatId,
    modifier: Modifier,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 || !modifier.is_valid()
        || !modifier.protection.is_empty() || !modifier.granted_abilities.is_empty()
    {
        return Err(Error::new(ErrorCode::InvalidArtifact, "invalid next-turn fixed modifier"));
    }
    if recipients.is_empty() {
        return Ok(false);
    }
    let player = state.player(controller)?;
    let duration = Duration::UntilControllerNextTurn { controller, turns_begun: player.turns_begun };
    add_fixed_modifier_set(state, catalog, recipients, modifier, duration)?;
    Ok(true)
}

fn add_fixed_modifier_set(
    state: &mut State,
    catalog: &Catalog,
    recipients: &[ObjectRef],
    modifier: Modifier,
    duration: Duration,
) -> Result<(), Error> {
    apply_fixed_modifier_set(state, catalog, recipients, modifier, duration, false)
}

/// A Citizen typeline can occur on a noncreature Kindred permanent. The
/// stat change still attaches to that object for this turn if it becomes a creature.
pub(crate) fn apply_citizen_bonus_until_end_of_turn(
    state: &mut State, catalog: &Catalog, recipients: &[ObjectRef],
) -> Result<(), Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(ErrorCode::InvalidArtifact, "Citizen modifier requires schema 6"));
    }
    apply_fixed_modifier_set(state, catalog, recipients, Modifier {
        power: 1, toughness: 1, keywords: vec![Keyword::Vigilance], ..Modifier::default()
    }, Duration::UntilEndOfTurn, true)
}

fn apply_fixed_modifier_set(
    state: &mut State, catalog: &Catalog, recipients: &[ObjectRef],
    modifier: Modifier, duration: Duration, can_modify_noncreature: bool,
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
                    if can_modify_noncreature {
                        continue;
                    }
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
    let mut modifier = modifier;
    let keyword_loss = std::mem::take(&mut modifier.remove_keywords);
    let applied_turn = state.turn_sequence();
    let keyword_timestamp = if catalog.schema_version() >= 6
        && (!modifier.keywords.is_empty()
            || !keyword_loss.is_empty()
            || !modifier.protection.is_empty()
            || !modifier.granted_abilities.is_empty())
        && !recipients.is_empty()
    {
        Some(state.next_timestamp()?)
    } else {
        None
    };
    state
        .continuous_effects
        .extend(recipients.iter().map(|&target| TimedModifier {
            suppressed_damage_rule: None,
            base_toughness_timestamp: None,
            target,
            duration,
            applied_turn,
            modifier: modifier.clone(),
            declaration_rule: None,
            keyword_timestamp,
            keyword_loss: keyword_loss.clone(),
            added_card_types: Vec::new(),
            added_subtypes: Vec::new(),
            replaced_creature_type: None,
            creature_subtype_set: None,
            replaced_basic_land_type: None,
            base_power: None,
            base_toughness: None,
            set_colors: None,
            add_color: None,
            retain_types: false,
            retain_creature_subtypes: false,
            remove_all_abilities: false,
            switch_pt: false,
            copy_values: None,
            copy_timestamp: None,
            grants_enchant_creature: false,
        }));
    Ok(())
}

/// Snapshot a creature cohort and commit one timestamp for its Layer 4 and 7c changes.
pub(crate) fn add_creature_subtype_set_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    recipients: &[ObjectRef],
    set: crate::game::artifacts::instruction::CreatureSubtypeSet,
    delta: Option<[i32; 2]>,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 || delta == Some([0, 0]) {
        return Err(Error::new(ErrorCode::InvalidArtifact, "invalid creature subtype set"));
    }
    if recipients.is_empty() {
        return Ok(false);
    }
    let [power, toughness] = delta.unwrap_or_default();
    let read = CharacteristicRead::new(state, catalog);
    for card in validate_temporary_recipients(state, recipients)? {
        let facts = read.current(card.reference())?
            .filter(|facts| facts.has_type(CardType::Creature))
            .ok_or_else(|| Error::new(ErrorCode::IllegalAction, "subtype set recipient is not a live creature"))?;
        if facts.power.and_then(|value| value.checked_add(power)).is_none()
            || facts.toughness.and_then(|value| value.checked_add(toughness)).is_none()
        {
            return Err(stat_range_error());
        }
    }
    let modifier = Modifier { power, toughness, ..Default::default() };
    let timestamp = Some(state.next_timestamp()?);
    let turn = state.turn_sequence();
    state.continuous_effects.extend(recipients.iter().map(|&target| TimedModifier {
        keyword_timestamp: timestamp, creature_subtype_set: Some(set), modifier: modifier.clone(),
        ..TimedModifier::empty_at(target, turn)
    }));
    Ok(true)
}

/// Install a Layer 4 basic-land-type replacement (CR 305.7) on live battlefield
/// recipients until end of turn.
pub fn set_basic_land_type_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    recipients: &[ObjectRef],
    basic_land_type: BasicLandType,
) -> Result<bool, Error> {
    set_basic_land_type_for_duration(state,catalog,recipients,basic_land_type,Duration::UntilEndOfTurn)
}

pub(crate) fn set_basic_land_type_while_bound(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    source: ObjectRef,
    basic: BasicLandType,
    requires_presence: bool,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(ErrorCode::InvalidArtifact, "source-bound basic land setting requires V6"));
    }
    if !state.object(source).is_ok_and(|card| card.zone == Zone::Battlefield
        && (!requires_presence || !card.phased_out))
    {
        return Ok(false);
    }
    let recipients = [target];
    validate_temporary_recipients(state, &recipients)?;
    let phase_epoch = if requires_presence {
        Some(state.start_source_continuity(source)?.phase_epoch)
    } else {
        None
    };
    let timestamp = Some(state.next_timestamp()?);
    let turn = state.turn_sequence();
    state.continuous_effects.push(TimedModifier {
        duration: Duration::UntilBoundLandSourceLeaves { source, phase_epoch },
        keyword_timestamp: timestamp,
        replaced_basic_land_type: Some(basic),
        ..TimedModifier::empty_at(target, turn)
    });
    Ok(true)
}

pub(crate) fn expire_bound_land_source(state: &mut State, object: ObjectRef, phased_out: bool) {
    state.continuous_effects.retain(|effect| {
        !matches!(effect.duration, Duration::UntilBoundLandSourceLeaves { source, phase_epoch }
            if source == object && (!phased_out || phase_epoch.is_some()))
    });
}

fn bound_land_source_active(state: &State, duration: Duration) -> bool {
    let Duration::UntilBoundLandSourceLeaves { source, phase_epoch } = duration else { return true; };
    state.object(source).is_ok_and(|card| card.zone == Zone::Battlefield
        && phase_epoch.is_none_or(|epoch| !card.phased_out
            && card.source_continuity.is_some_and(|history| history.phase_epoch == epoch)))
}

pub(crate) fn set_basic_land_type_for_duration(
    state:&mut State, catalog:&Catalog, recipients:&[ObjectRef], basic_land_type:BasicLandType,
    duration:Duration,
) -> Result<bool,Error> {
    if catalog.schema_version() < 6 || !matches!(duration,
        Duration::UntilEndOfTurn | Duration::ZoneObject | Duration::UntilRecipientControllerUntap)
    {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "unsupported timed basic land type replacement",
        ));
    }
    validate_temporary_recipients(state, recipients)?;
    if recipients.is_empty() {
        return Ok(false);
    }
    let applied_turn = state.turn_sequence();
    let timestamp = state.next_timestamp()?;
    state
        .continuous_effects
        .extend(recipients.iter().map(|&target| TimedModifier {
            duration,
            keyword_timestamp: Some(timestamp),
            replaced_basic_land_type: Some(basic_land_type),
            ..TimedModifier::empty_at(target, applied_turn)
        }));
    Ok(true)
}

/// Install a Layer 4 creature-subtype replacement (CR 205.1a / 205.3m) on live
/// battlefield recipients until end of turn. Clears `all_creature_types` and
/// prior creature subtypes while preserving non-creature subtypes.
pub fn set_creature_type_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    recipients: &[ObjectRef],
    creature_type: String,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 || !valid_replaced_creature_type(&creature_type) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "unsupported timed creature subtype replacement",
        ));
    }
    validate_temporary_recipients(state, recipients)?;
    if recipients.is_empty() {
        return Ok(false);
    }
    let applied_turn = state.turn_sequence();
    let keyword_timestamp = if recipients.iter().any(|target| {
        state.continuous_effects.iter().any(|effect| effect.target == *target && effect.creature_subtype_set.is_some())
    }) {
        Some(state.next_timestamp()?)
    } else {
        None
    };
    state
        .continuous_effects
        .extend(recipients.iter().map(|&target| TimedModifier {
            duration: Duration::UntilEndOfTurn,
            replaced_creature_type: Some(creature_type.clone()),
            keyword_timestamp,
            ..TimedModifier::empty_at(target, applied_turn)
        }));
    Ok(true)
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

fn valid_added_card_types(types: &[CardType]) -> bool {
    !types.is_empty()
        && types
            .iter()
            .enumerate()
            .all(|(index, card_type)| !types[..index].contains(card_type))
}

fn valid_replaced_creature_type(subtype: &str) -> bool {
    !subtype.is_empty()
        && subtype.trim() == subtype
        && subtype.chars().count() <= 256
        && !subtype.chars().any(char::is_control)
        && subtype == subtype.to_ascii_lowercase()
}

fn valid_added_subtypes(subtypes: &[String]) -> bool {
    !subtypes.is_empty()
        && subtypes.iter().enumerate().all(|(index, subtype)| {
            !subtype.is_empty()
                && subtype.trim() == subtype
                && !subtypes[..index]
                    .iter()
                    .any(|prior| prior.eq_ignore_ascii_case(subtype))
        })
}

fn invalid_keyword_journal() -> Error {
    Error::new(ErrorCode::InvalidState, "malformed timed keyword ordering")
}

fn is_zone_object_color(effect: &TimedModifier) -> bool {
    effect.duration == Duration::ZoneObject && is_color_only_replacement(effect)
}

fn is_color_only_replacement(effect: &TimedModifier) -> bool {
    effect.add_color.is_none()
        && effect.set_colors.as_ref().is_some_and(|colors| {
            colors.len() <= 1 && !colors.contains(&ManaColor::Colorless)
        })
        && effect.keyword_timestamp.is_some()
        && effect.modifier.is_empty()
        && effect.added_card_types.is_empty() && effect.added_subtypes.is_empty()
        && effect.replaced_basic_land_type.is_none() && effect.replaced_creature_type.is_none()
        && effect.base_power.is_none() && effect.base_toughness.is_none()
        && !effect.retain_types && !effect.retain_creature_subtypes && !effect.remove_all_abilities
        && !effect.switch_pt && effect.copy_values.is_none() && effect.copy_timestamp.is_none()
        && effect.declaration_rule.is_none() && !effect.grants_enchant_creature && effect.keyword_loss.is_empty()
}

fn is_active_stack_spell(state: &State, object: ObjectRef) -> bool {
    state.object(object).is_ok_and(|card| card.zone == Zone::Stack)
        && crate::game::scheduler::stack(state).iter().any(|entry| {
            entry.object.kind == crate::game::scheduler::StackKind::Spell
                && entry.object.source == Some(object)
        })
}

pub(crate) fn add_permanent_color_until_end_of_turn(
    state:&mut State, catalog:&Catalog, target:ObjectRef, color:ManaColor,
) -> Result<(),Error> {
    if catalog.schema_version() < 6 || color == ManaColor::Colorless {
        return Err(Error::new(ErrorCode::InvalidArtifact,"color addition needs a chromatic color"));
    }
    temporary_recipient(state,target)?;
    let keyword_timestamp=Some(state.next_timestamp()?);
    let turn=state.turn_sequence();
    state.continuous_effects.push(TimedModifier {
        keyword_timestamp, add_color:Some(color), ..TimedModifier::empty_at(target,turn)
    });
    Ok(())
}

pub(crate) fn set_stack_spell_color(
    state: &mut State,
    catalog: &Catalog,
    source: ObjectRef,
    colors: Vec<ManaColor>,
) -> Result<(), Error> {
    if catalog.schema_version() < 6 || colors.len() > 1 || colors.contains(&ManaColor::Colorless)
        || !is_active_stack_spell(state, source)
    {
        return Err(Error::new(ErrorCode::InvalidState, "invalid color setting for active stack spell"));
    }
    let timestamp = state.next_timestamp()?;
    let applied_turn = state.turn_sequence();
    state.continuous_effects.push(TimedModifier {
        duration: Duration::ZoneObject,
        keyword_timestamp: Some(timestamp),
        set_colors: Some(colors),
        ..TimedModifier::empty_at(source, applied_turn)
    });
    Ok(())
}

pub(crate) fn stack_spell_color(state: &State, source: ObjectRef) -> Option<&[ManaColor]> {
    state.continuous_effects.iter()
        .filter(|effect| effect.target == source && is_zone_object_color(effect))
        .max_by_key(|effect| effect.keyword_timestamp)
        .and_then(|effect| effect.set_colors.as_deref())
}

pub(crate) fn is_current_resolving_spell(state: &State, source: ObjectRef) -> bool {
    crate::game::scheduler::stack(state).last().is_some_and(|entry| {
        entry.object.kind == crate::game::scheduler::StackKind::Spell && entry.object.source == Some(source)
    })
}

/// CR 400.7a: the existing Layer 5 effect keeps its timestamp as its exact
/// spell becomes a permanent. Copies of the spell do not copy this effect.
pub(crate) fn carry_stack_spell_color(state: &mut State, source: ObjectRef, arrival: ObjectRef) {
    if source.id != arrival.id || source.incarnation.checked_add(1) != Some(arrival.incarnation)
        || !is_current_resolving_spell(state, source)
        || !state.object(arrival).is_ok_and(|card| card.zone == Zone::Battlefield)
    {
        return;
    }
    for effect in &mut state.continuous_effects {
        if effect.target == source && is_zone_object_color(effect) {
            effect.target = arrival;
        }
    }
}

fn suspend_control_continues(state: &State, effect: &TimedModifier) -> bool {
    let Duration::UntilSuspendControlChanges { controller, .. } = effect.duration else {
        return true;
    };
    state.object(effect.target).is_ok_and(|card| {
        card.controller == controller && state.player(controller).is_ok_and(|seat| seat.in_game)
            && match card.zone {
            Zone::Stack => crate::game::scheduler::stack(state).iter().any(|entry| {
                entry.object.kind == crate::game::scheduler::StackKind::Spell
                    && entry.object.source == Some(effect.target) && entry.object.controller == controller
            }),
            Zone::Battlefield => card.source_continuity.is_some_and(|history| history.control_epoch == 0),
            _ => false,
        }
    })
}

fn suspend_haste_modifier(
    target: ObjectRef,
    turn: u64,
    timestamp: u64,
    receipt: crate::game::events::EventId,
    controller: SeatId,
) -> TimedModifier {
    let mut modifier = TimedModifier::empty_at(target, turn);
    modifier.duration = Duration::UntilSuspendControlChanges { receipt, controller };
    modifier.keyword_timestamp = Some(timestamp);
    modifier.modifier.keywords = vec![Keyword::Haste];
    modifier
}

pub(crate) fn install_suspend_creature_haste(
    state: &mut State,
    catalog: &Catalog,
    receipt: crate::game::events::EventId,
) -> Result<(), Error> {
    let Some((_, spell, controller)) =
        crate::game::scheduler::child_cast::suspend_creature_cast(state, catalog, receipt)?
    else { return Ok(()); };
    if !is_current_resolving_spell(state, spell) || !state.object(spell).is_ok_and(|card| {
        card.zone == Zone::Stack && card.controller == controller
    }) || state.continuous_effects.iter().any(|effect| effect.target == spell
        && matches!(effect.duration, Duration::UntilSuspendControlChanges { .. }))
    {
        return Err(Error::new(ErrorCode::InvalidState, "Suspend haste lost its newly cast spell"));
    }
    let timestamp = state.next_timestamp()?;
    let modifier = suspend_haste_modifier(spell, state.turn_sequence(), timestamp, receipt, controller);
    state.continuous_effects.push(modifier);
    Ok(())
}

pub(super) fn suspended_spell_has_haste(state: &State, spell: ObjectRef) -> bool {
    state.continuous_effects.iter().any(|effect| effect.target == spell
        && matches!(effect.duration, Duration::UntilSuspendControlChanges { .. })
        && suspend_control_continues(state, effect))
}

pub(crate) fn carry_suspend_haste(
    state: &mut State,
    spell: ObjectRef,
    arrival: ObjectRef,
    controller: SeatId,
) -> Result<(), Error> {
    if spell.id != arrival.id || spell.incarnation.checked_add(1) != Some(arrival.incarnation)
        || !is_current_resolving_spell(state, spell)
        || !state.object(arrival).is_ok_and(|card| card.zone == Zone::Battlefield && card.controller == controller)
    {
        return Ok(());
    }
    let Some(index) = state.continuous_effects.iter().position(|effect| effect.target == spell
        && matches!(effect.duration, Duration::UntilSuspendControlChanges { controller: caster, .. } if caster == controller))
    else { return Ok(()); };
    // A different controller at arrival ends the duration. A genuine transfer
    // starts a fresh object clock without resetting the grant's timestamp.
    let history = state.start_source_continuity(arrival)?;
    if history.control_epoch != 0 {
        return Err(Error::new(ErrorCode::InvalidState, "Suspend haste arrival already changed controller"));
    }
    state.continuous_effects[index].target = arrival;
    Ok(())
}

fn valid_suspended_haste(
    state: &State, catalog: &Catalog, effect: &TimedModifier,
    proof: crate::game::events::EventId, controller: SeatId,
) -> Result<bool, Error> {
    use crate::game::events::{EventKind, event_time, events_after};
    let Some((cast, spell, caster)) = crate::game::scheduler::child_cast::suspend_creature_cast(state, catalog, proof)?
    else { return Ok(false); };
    let Some(timestamp) = effect.keyword_timestamp else { return Ok(false); };
    if caster != controller || timestamp == 0 || timestamp > state.timestamp()
        || !event_time(state, proof).is_some_and(|time| time.turn_sequence == effect.applied_turn)
        || *effect != suspend_haste_modifier(effect.target, effect.applied_turn, timestamp, proof, controller)
    {
        return Ok(false);
    }
    if effect.target == spell {
        return Ok(suspend_control_continues(state, effect));
    }
    let arrival = effect.target;
    if arrival.id != spell.id || spell.incarnation.checked_add(1) != Some(arrival.incarnation)
        || !state.object(arrival).is_ok_and(|card| card.zone == Zone::Battlefield && card.source_continuity.is_some())
    {
        return Ok(false);
    }
    Ok(events_after(state, proof).iter().any(|row| row.cause == Some(cast) && matches!(&row.kind,
        EventKind::ZoneChanged { origin: Zone::Stack, from: Some(from), destination: Zone::Battlefield,
            to: Some(to), entry: Some(facts), .. }
            if *from == spell && *to == arrival && facts.reference == arrival && facts.controller == controller)))
}

fn tapped_source_still_active(state: &State, duration: Duration) -> bool {
    let Duration::UntilBoundSourceUntaps { source, snapshot } = duration else {
        return true;
    };
    state.object(source).is_ok_and(|card| {
        card.zone == Zone::Battlefield && !card.phased_out && card.tapped
            && card.source_continuity.is_some_and(|history| history.tap_continues(snapshot))
    })
}

pub(crate) fn expire_tapped_source_modifiers(state: &mut State, source: ObjectRef) {
    state.continuous_effects.retain(|effect| {
        !matches!(effect.duration, Duration::UntilBoundSourceUntaps { source: bound, .. }
            if bound == source)
    });
}

/// Remove locked entries whose incarnation left play after its LKI was captured.
pub fn prune_stale_modifiers(state: &mut State) -> usize {
    let mut journal = std::mem::take(&mut state.continuous_effects);
    let initial = journal.len();
    journal.retain(|effect| {
        (state.object(effect.target).is_ok_and(|card| card.zone == Zone::Battlefield)
            && tapped_source_still_active(state, effect.duration)
            && bound_land_source_active(state, effect.duration))
            || ((is_zone_object_color(effect) || matches!(effect.duration, Duration::UntilSuspendControlChanges { .. }))
                && is_active_stack_spell(state, effect.target))
    });
    let pruned = initial - journal.len();
    state.continuous_effects = journal;
    pruned
}

/// Effects worded until the recipient controller's next untap step end
/// on the actual step of its current controller, even when it cannot untap.
pub(crate) fn expire_on_recipient_controller_untap(state: &mut State, controller: SeatId) {
    let mut effects = std::mem::take(&mut state.continuous_effects);
    effects.retain(|effect| {
        !effect.duration.expires_on_recipient_untap()
            || state.object(effect.target).is_ok_and(|card| card.zone == Zone::Battlefield
                && card.controller != controller)
    });
    state.continuous_effects = effects;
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

pub(crate) fn has_dungeon_turn_change(state: &State, owner: SeatId) -> bool {
    state.continuous_effects.iter().any(|effect| {
        (effect.is_next_turn_creature_change() || effect.is_plain_next_turn_modifier())
            && matches!(effect.duration, Duration::UntilControllerNextTurn { controller, .. }
                | Duration::DungeonRoomUntilControllerNextTurn { controller, .. } if controller == owner)
    })
}

pub(crate) fn expire_dungeon_turn_changes(state: &mut State, owner: SeatId) {
    state.continuous_effects.retain(|effect| {
        !(effect.is_next_turn_creature_change() || effect.is_plain_next_turn_modifier())
            || !matches!(effect.duration, Duration::UntilControllerNextTurn { controller, .. }
                | Duration::DungeonRoomUntilControllerNextTurn { controller, .. } if controller == owner)
    });
}

/// Invoke when a new turn begins.
pub fn expire_on_turn_advance(state: &mut State) {
    let current_turn = state.turn_sequence();
    let active = state.active_player();
    state.continuous_effects.retain(|effect| {
        if let Duration::UntilControllerNextTurn { controller, .. }
            | Duration::DungeonRoomUntilControllerNextTurn { controller, .. } = effect.duration
        {
            controller != active || current_turn == effect.applied_turn
        } else if let Duration::UntilPlayersNextTurn { player, .. } = effect.duration {
            player != active
        } else if effect.duration.expires_on_next_turn() {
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

fn valid_controller_turn_change_window(state: &State, effect: &TimedModifier, controller: SeatId) -> bool {
    state.object(effect.target).is_ok_and(|card| card.zone == Zone::Battlefield)
        && !crate::game::events::journal(state).iter().any(|row| matches!(
            &row.kind,
            crate::game::events::EventKind::Scheduler(
                crate::game::scheduler::SchedulerEvent::DepartedTurnVisited {
                    owner, turn, skipped: None, ..
                }
            ) if *owner == controller && *turn >= effect.applied_turn
        ))
}

fn is_bound_damage_rule_suspension(
    state: &State, catalog: &Catalog, source: ObjectRef, id: &str, announcement: crate::game::events::EventId,
) -> bool {
    use crate::game::events::{EventKind, event_at, event_time};
    use crate::game::scheduler::SchedulerEvent;
    let Some(row) = event_at(state, announcement) else { return false; };
    let EventKind::Scheduler(SchedulerEvent::StackAdded { disclosure: Some(ref frame), .. }) = row.kind
    else { return false; };
    frame.source == source
        && event_time(state, announcement).is_some_and(|time| time.turn_sequence == state.turn_sequence())
        && frame.program.ability.as_deref().and_then(|activation| catalog.ability(activation))
            .is_some_and(|activation| matches!(&activation.kind, AbilityKind::Activated { .. })
                && matches!(activation.instructions.as_slice(),
                    [crate::game::artifacts::Operation::SuppressSourceSelfPrevention { ability }] if ability == id))
        && catalog.ability(id).is_some_and(|ability|
            matches!(&ability.kind, AbilityKind::DamageRule { rule } if rule.is_unconditional_self_prevention()))
}

pub(crate) fn suppress_source_damage_rule(
    state: &mut State, catalog: &Catalog, source: ObjectRef, id: String,
    announcement: crate::game::events::EventId,
) -> Result<bool, Error> {
    if catalog.schema_version() != 6 || !is_bound_damage_rule_suspension(state, catalog, source, &id, announcement) {
        return Err(Error::new(ErrorCode::InvalidState, "damage-rule suspension lost its source proof"));
    }
    let mut effect = TimedModifier::empty_at(source, state.turn_sequence());
    effect.suppressed_damage_rule = Some((id, announcement));
    state.continuous_effects.push(effect);
    Ok(true)
}

pub fn validate_journal(state: &State, catalog: &Catalog) -> Result<(), Error> {
    let current_turn = state.turn_sequence();
    let mut suspended_haste = BTreeSet::new();
    for effect in &state.continuous_effects {
        if let Duration::UntilSuspendControlChanges { receipt, controller } = effect.duration {
            if catalog.schema_version() != 6 || !suspended_haste.insert(receipt)
                || !valid_suspended_haste(state, catalog, effect, receipt, controller)?
            {
                return Err(Error::new(ErrorCode::InvalidState, "invalid suspended-cast haste journal"));
            }
            continue;
        }
        if let Some((id, announced)) = &effect.suppressed_damage_rule {
            let mut expected = TimedModifier::empty_at(effect.target, current_turn);
            expected.suppressed_damage_rule = Some((id.clone(), *announced));
            if catalog.schema_version() != 6 || *effect != expected
                || !is_bound_damage_rule_suspension(state, catalog, effect.target, id, *announced)
                || !crate::game::events::event_at(state, *announced).is_some_and(|event| {
                    use crate::game::events::EventKind;
                    use crate::game::scheduler::SchedulerEvent;
                    let EventKind::Scheduler(SchedulerEvent::StackAdded { stack, .. }) = event.kind
                    else { return false; };
                    crate::game::events::events_after(state, *announced).iter().any(|row|
                        matches!(row.kind, EventKind::Scheduler(SchedulerEvent::StackResolved { stack: done })
                            if done == stack))
                })
            {
                return Err(Error::new(ErrorCode::InvalidState, "invalid damage-rule suspension journal"));
            }
            if !state.recognized_incarnation(effect.target) {
                return Err(Error::new(ErrorCode::InvalidState, "damage-rule suspension has no source incarnation"));
            }
            continue;
        }
        if effect.applied_turn > current_turn {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "continuous modifier applied_turn exceeds current turn sequence",
            ));
        }
        if duration_survived_cleanup(effect.duration, effect.applied_turn, current_turn) {
            return Err(turn_duration_error());
        }
        if effect.switch_pt {
            let mut expected = TimedModifier::empty_at(effect.target, effect.applied_turn);
            expected.switch_pt = true;
            if catalog.schema_version() < 6 || *effect != expected
                || !state.object(effect.target).is_ok_and(|card| card.zone == Zone::Battlefield)
            {
                return Err(Error::new(ErrorCode::InvalidState, "invalid timed power/toughness switch"));
            }
            continue;
        }
        if state.object(effect.target).is_ok_and(|card| card.zone == Zone::Stack)
            && (catalog.schema_version() < 6 || !is_zone_object_color(effect)
                || !is_active_stack_spell(state, effect.target))
        {
            return Err(Error::new(ErrorCode::InvalidState, "invalid color journal on a stack object"));
        }
        if matches!(effect.duration, Duration::UntilBoundLandSourceLeaves { .. })
            && (!bound_land_source_active(state, effect.duration)
                || effect.replaced_basic_land_type.is_none()
                || !effect.added_card_types.is_empty() || effect.set_colors.is_some()
                || effect.remove_all_abilities || effect.replaced_creature_type.is_some()
                || effect.creature_subtype_set.is_some() || effect.declaration_rule.is_some()
                || effect.add_color.is_some() || effect.switch_pt || effect.grants_enchant_creature)
        {
            return Err(Error::new(ErrorCode::InvalidState, "invalid source-bound land setting journal"));
        }
        if let Duration::UntilBoundSourceUntaps { source, snapshot } = effect.duration {
            if catalog.schema_version() < 6
                || !tapped_source_still_active(state, effect.duration)
                || !state.object(source).is_ok_and(|card| card.source_continuity.is_some_and(
                    |history| snapshot.control_epoch <= history.control_epoch,
                ))
                || !effect.added_card_types.is_empty() || !effect.added_subtypes.is_empty()
                || effect.replaced_basic_land_type.is_some() || effect.replaced_creature_type.is_some()
                || effect.base_power.is_some() || effect.base_toughness.is_some() || effect.set_colors.is_some()
                || effect.retain_types || effect.retain_creature_subtypes || effect.remove_all_abilities
                || effect.switch_pt || effect.copy_values.is_some() || effect.declaration_rule.is_some()
                || effect.grants_enchant_creature || !effect.keyword_loss.is_empty()
                || !effect.modifier.remove_keywords.is_empty() || !effect.modifier.granted_abilities.is_empty()
                || !effect.modifier.protection.is_empty()
            {
                return Err(Error::new(ErrorCode::InvalidState, "invalid tapped-source modifier journal"));
            }
        }
        if let Duration::DungeonRoomUntilControllerNextTurn { controller, turns_begun, change } = effect.duration {
            if catalog.schema_version() != 6
                || !state.player(controller).is_ok_and(|player| player.turns_begun == turns_begun)
                || *effect != TimedModifier::next_turn_change(effect.target, effect.applied_turn, effect.duration, change)
                || !valid_controller_turn_change_window(state, effect, controller)
            {
                return Err(turn_duration_error());
            }
        }
        if let Duration::UntilControllerNextTurn { controller, turns_begun } = effect.duration {
            if catalog.schema_version() != 6
                || !state.player(controller).is_ok_and(|player| player.turns_begun == turns_begun)
            {
                return Err(turn_duration_error());
            }
            if effect.is_next_turn_creature_change() || effect.is_plain_next_turn_modifier() {
                if !valid_controller_turn_change_window(state, effect, controller) {
                    return Err(turn_duration_error());
                }
            } else if effect.added_card_types != [CardType::Artifact, CardType::Creature]
                || !effect.retain_types || !effect.retain_creature_subtypes || effect.remove_all_abilities
                || effect.base_power.is_none_or(|value| value < 0)
                || effect.base_toughness != effect.base_power || effect.set_colors.is_some()
                || !effect.added_subtypes.is_empty() || !effect.modifier.is_empty()
                || effect.declaration_rule.is_some() || effect.copy_values.is_some()
                || effect.switch_pt || !effect.keyword_loss.is_empty()
                || effect.replaced_basic_land_type.is_some() || effect.replaced_creature_type.is_some()
            {
                return Err(turn_duration_error());
            }
        }
        if let Duration::UntilPlayersNextTurn { player, turns_begun } = effect.duration {
            let throne_hexproof = effect.keyword_timestamp.is_some_and(|timestamp| {
                *effect == TimedModifier::throne_hexproof(effect.target, effect.applied_turn, effect.duration, timestamp)
                    && state.object(effect.target).is_ok_and(|card| card.zone == Zone::Battlefield)
            });
            if catalog.schema_version() < 6
                || !state.player(player).is_ok_and(|p| p.turns_begun == turns_begun)
                || (!throne_hexproof && (effect.base_power != Some(1) || effect.base_toughness != Some(1)
                || !effect.added_card_types.is_empty() || !effect.added_subtypes.is_empty()
                || !effect.modifier.is_empty() || effect.remove_all_abilities
                || effect.set_colors.is_some() || effect.retain_types || effect.retain_creature_subtypes
                || effect.replaced_basic_land_type.is_some() || effect.replaced_creature_type.is_some()
                || effect.declaration_rule.is_some() || effect.switch_pt || effect.copy_values.is_some()
                || !effect.keyword_loss.is_empty()))
            {
                return Err(Error::new(ErrorCode::InvalidState, "invalid next-turn characteristic modifier"));
            }
        }
        if effect.set_colors.as_ref().is_some_and(|colors| {
            colors.iter().enumerate().any(|(i, color)| {
                *color == ManaColor::Colorless || colors[..i].contains(color)
            })
        }) {
            return Err(Error::new(ErrorCode::InvalidState, "invalid timed color replacement"));
        }
        let ordered = effect.remove_all_abilities || effect.creature_subtype_set.is_some()
            || effect.add_color.is_some()
            || (effect.replaced_creature_type.is_some() && effect.keyword_timestamp.is_some())
            || (effect.keyword_timestamp.is_some()
                && (effect.set_colors.is_some() || effect.replaced_basic_land_type.is_some()))
            || !effect.keyword_loss.is_empty()
            || !effect.modifier.keywords.is_empty()
            || !effect.modifier.remove_keywords.is_empty()
            || !effect.modifier.protection.is_empty()
            || !effect.modifier.granted_abilities.is_empty();
        if (catalog.schema_version() >= 6 && ordered) != effect.keyword_timestamp.is_some()
            || catalog.schema_version() < 6 && (!effect.keyword_loss.is_empty() || effect.modifier.requires_v6())
            || effect
                .keyword_timestamp
                .is_some_and(|time| time == 0 || time > state.timestamp())
        {
            return Err(invalid_keyword_journal());
        }
        if effect.base_toughness_timestamp.is_some_and(|timestamp|
            catalog.schema_version() < 6 || effect.base_toughness.is_none()
                || timestamp == 0 || timestamp > state.timestamp())
        {
            return Err(Error::new(ErrorCode::InvalidState, "malformed timed base toughness ordering"));
        }
        if effect.copy_values.is_some() {
            if catalog.schema_version() < 6
                || effect
                    .copy_timestamp
                    .is_none_or(|time| time == 0 || time > state.timestamp())
            {
                return Err(Error::new(
                    ErrorCode::InvalidState,
                    "malformed timed copy ordering",
                ));
            }
        } else if effect.copy_timestamp.is_some() {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "unexpected copy_timestamp without copy_values",
            ));
        }
        if effect.grants_enchant_creature
            && !(catalog.schema_version() >= 6
                && effect.duration == Duration::ZoneObject
                && effect.added_card_types.is_empty()
                && effect
                    .added_subtypes
                    .iter()
                    .any(|s| s.eq_ignore_ascii_case("aura"))
                && valid_added_subtypes(&effect.added_subtypes)
                && effect.replaced_creature_type.is_none()
                && effect.replaced_basic_land_type.is_none()
                && effect.keyword_loss.is_empty()
                && effect.base_power.is_none()
                && effect.base_toughness.is_none()
                && effect.copy_values.is_none()
                && effect.declaration_rule.is_none()
                && effect.modifier.is_empty())
        {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "malformed continuous modifier or unknown object incarnation",
            ));
        }
        if let Some(color) = effect.add_color {
            let mut exact = TimedModifier::empty_at(effect.target,effect.applied_turn);
            exact.add_color = Some(color);
            exact.keyword_timestamp = effect.keyword_timestamp;
            // The simultaneous black Zombie reanimation journals one exact layer effect.
            if effect.duration == Duration::ZoneObject && color == ManaColor::Black {
                exact.duration = Duration::ZoneObject;
                exact.added_subtypes = vec!["zombie".into()];
            }
            if catalog.schema_version() < 6 || color == ManaColor::Colorless || exact != *effect
                || !state.object(effect.target).is_ok_and(|card| card.zone == Zone::Battlefield)
            {
                return Err(Error::new(ErrorCode::InvalidState,"invalid timed color addition"));
            }
            continue;
        }
        if let Some(set) = effect.creature_subtype_set {
            let mut exact = TimedModifier::empty_at(effect.target, effect.applied_turn);
            exact.creature_subtype_set = Some(set);
            exact.keyword_timestamp = effect.keyword_timestamp;
            exact.modifier.power = effect.modifier.power;
            exact.modifier.toughness = effect.modifier.toughness;
            if catalog.schema_version() < 6 || exact != *effect
                || !state.object(effect.target).is_ok_and(|card| card.zone == Zone::Battlefield)
            {
                return Err(Error::new(ErrorCode::InvalidState, "invalid timed creature subtype set"));
            }
            continue;
        }
        let valid = match &effect.declaration_rule {
            Some(rule) => {
                effect.keyword_loss.is_empty()
                    && effect.added_card_types.is_empty()
                    && effect.added_subtypes.is_empty()
                    && effect.base_power.is_none()
                    && effect.base_toughness.is_none()
                    && effect.copy_values.is_none()
                    && effect.modifier.is_empty()
                    && match rule {
                        DeclarationRestriction::BoundBlockPair { .. } => {
                            catalog.schema_version() == 6 && effect.duration == Duration::UntilEndOfTurn
                        }
                        DeclarationRestriction::BoundAttackPlayer { defender } => {
                            catalog.schema_version() == 6 && effect.duration == Duration::UntilEndOfTurn
                                && state.player(*defender).is_ok()
                        }
                        _ => rule.validate(catalog.schema_version()).is_ok(),
                    }
            }
            None if effect.copy_values.is_some() => {
                catalog.schema_version() >= 6
                    && effect.added_card_types.is_empty()
                    && effect.added_subtypes.is_empty()
                    && effect.base_power.is_none()
                    && effect.base_toughness.is_none()
                    && effect.modifier.is_empty()
                    && effect
                        .copy_values
                        .as_ref()
                        .is_some_and(|values| values.validate().is_ok())
            }
            None if !effect.keyword_loss.is_empty() => {
                effect.added_card_types.is_empty()
                    && (effect.added_subtypes.is_empty()
                        || (effect.duration == Duration::UntilEndOfTurn
                            && valid_added_subtypes(&effect.added_subtypes)))
                    && effect.base_power.is_none()
                    && effect.base_toughness.is_none()
                    && (effect.modifier.is_empty() || effect.modifier.is_valid())
                    && valid_keyword_loss(&effect.keyword_loss)
            }
            None if !effect.added_card_types.is_empty() => {
                let subtypes_valid = effect.added_subtypes.is_empty()
                    || (matches!(effect.duration, Duration::UntilEndOfTurn | Duration::ZoneObject)
                        && valid_added_subtypes(&effect.added_subtypes));
                let base_pt_valid = (effect.base_power.is_none() && effect.base_toughness.is_none())
                    || (matches!(effect.duration, Duration::UntilEndOfTurn | Duration::ZoneObject
                            | Duration::UntilControllerNextTurn { .. })
                        && effect.base_power.is_some()
                        && effect.base_toughness.is_some());
                catalog.schema_version() >= 6
                    && matches!(
                        effect.duration,
                        Duration::UntilEndOfTurn
                            | Duration::ZoneObject
                            | Duration::UntilControllerNextTurn { .. }
                            | Duration::UntilSourceLeaves
                            | Duration::UntilSourceBattlefieldExit
                            | Duration::UntilRecipientControllerUntap
                    )
                    && subtypes_valid
                    && base_pt_valid
                    && (effect.modifier.is_empty() || effect.modifier.is_valid())
                    && valid_added_card_types(&effect.added_card_types)
            }
            None if effect.replaced_basic_land_type.is_some() => {
                catalog.schema_version() >= 6
                    && matches!(effect.duration,Duration::UntilEndOfTurn | Duration::ZoneObject
                        | Duration::UntilRecipientControllerUntap | Duration::UntilBoundLandSourceLeaves { .. })
                    && effect.added_card_types.is_empty()
                    && effect.added_subtypes.is_empty()
                    && effect.replaced_creature_type.is_none()
                    && effect.keyword_loss.is_empty()
                    && effect.base_power.is_none()
                    && effect.base_toughness.is_none()
                    && effect.copy_values.is_none()
                    && effect.modifier.is_empty()
            }
            None if effect.replaced_creature_type.is_some() => {
                catalog.schema_version() >= 6
                    && effect.duration == Duration::UntilEndOfTurn
                    && effect.added_card_types.is_empty()
                    && effect.added_subtypes.is_empty()
                    && effect.keyword_loss.is_empty()
                    && effect.base_power.is_none()
                    && effect.base_toughness.is_none()
                    && effect.copy_values.is_none()
                    && effect.modifier.is_empty()
                    && effect
                        .replaced_creature_type
                        .as_deref()
                        .is_some_and(valid_replaced_creature_type)
            }
            None if !effect.added_subtypes.is_empty() => {
                catalog.schema_version() >= 6
                    && effect.base_power.is_none()
                    && effect.base_toughness.is_none()
                    && valid_added_subtypes(&effect.added_subtypes)
                    && ((effect.duration == Duration::ZoneObject && effect.modifier.is_empty())
                        || (effect.duration == Duration::UntilEndOfTurn
                            && (effect.modifier.is_empty() || effect.modifier.is_valid())))
            }
            None if effect.duration == Duration::UntilEndOfTurn
                && effect.base_power == Some(0) && effect.base_toughness.is_none() =>
            {
                catalog.schema_version() >= 6 && effect.modifier.is_empty()
                    && effect.set_colors.is_none() && !effect.remove_all_abilities
                    && !effect.retain_types && !effect.retain_creature_subtypes
                    && !effect.switch_pt && !effect.grants_enchant_creature
            }
            None if effect.duration == Duration::UntilEndOfTurn && is_color_only_replacement(effect) => {
                catalog.schema_version() >= 6
                    && state.object(effect.target).is_ok_and(|card| card.zone == Zone::Battlefield)
            }
            None if is_zone_object_color(effect) => {
                catalog.schema_version() >= 6
                    && (state.object(effect.target).is_ok_and(|card| card.zone == Zone::Battlefield)
                        || is_active_stack_spell(state, effect.target))
            }
            None if effect.base_power.is_some() || effect.base_toughness.is_some() => {
                catalog.schema_version() >= 6
                    && effect.modifier.is_empty()
                    && ((effect.duration == Duration::UntilEndOfTurn
                        && effect.base_power.is_some()
                        && effect.base_toughness.is_some())
                        || matches!(effect.duration, Duration::ZoneObject | Duration::UntilPlayersNextTurn { .. }))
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn layer_steps_follow_cr613_order_and_layer7_sublayers_execute_in_sequence() {
        let mut steps = [
            LayerStep::PowerToughnessSwitch,
            LayerStep::Ability,
            LayerStep::Copy,
            LayerStep::PowerToughnessModify,
            LayerStep::Color,
            LayerStep::FaceDown,
            LayerStep::Type,
            LayerStep::PowerToughnessSet,
            LayerStep::Text,
            LayerStep::PowerToughnessCda,
            LayerStep::Control,
        ];
        steps.sort();
        assert_eq!(
            steps,
            [
                LayerStep::Copy,
                LayerStep::FaceDown,
                LayerStep::Control,
                LayerStep::Text,
                LayerStep::Type,
                LayerStep::Color,
                LayerStep::Ability,
                LayerStep::PowerToughnessCda,
                LayerStep::PowerToughnessSet,
                LayerStep::PowerToughnessModify,
                LayerStep::PowerToughnessSwitch,
            ]
        );
        // Base 1/1 -> set 2/4 (7b) -> +3/+0 & -1/-1 (7c) = 4/3 -> switch (7d) = 3/4.
        assert_eq!(
            evaluate_layer7_stats((1, 1), &[(2, 4)], &[(3, 0), (-1, -1)], 1).unwrap(),
            (3, 4)
        );
        // Two switches cancel out.
        assert_eq!(
            evaluate_layer7_stats((1, 1), &[(2, 4)], &[(3, 0)], 2).unwrap(),
            (5, 4)
        );
    }

    #[test]
    fn dependency_ordering_respects_chains_timestamps_and_cycles() {
        // Chain: A(t=1) depends on B(t=2) depends on C(t=3) => [C, B, A].
        let mut chain = [('A', 1u64), ('B', 2), ('C', 3)];
        order_layer_effects(
            &mut chain,
            |item| item.1,
            |a, b| (a.0 == 'A' && b.0 == 'B') || (a.0 == 'B' && b.0 == 'C'),
        );
        assert_eq!(
            chain.iter().map(|x| x.0).collect::<Vec<_>>(),
            vec!['C', 'B', 'A']
        );

        // Cycle A(t=2) <-> B(t=1), plus C(t=0) waiting on A => cycle breaks by timestamp
        // (B then A) while C still waits until the loop resolves => [B, A, C].
        let mut cyclic = [('C', 0u64), ('A', 2), ('B', 1)];
        order_layer_effects(
            &mut cyclic,
            |item| item.1,
            |a, b| {
                (a.0 == 'A' && b.0 == 'B')
                    || (a.0 == 'B' && b.0 == 'A')
                    || (a.0 == 'C' && b.0 == 'A')
            },
        );
        assert_eq!(
            cyclic.iter().map(|x| x.0).collect::<Vec<_>>(),
            vec!['B', 'A', 'C']
        );

        // Equal timestamps break ties stably by original order.
        let mut tied = [('X', 5u64), ('Y', 5), ('Z', 5)];
        order_layer_effects(&mut tied, |item| item.1, |_, _| false);
        assert_eq!(
            tied.iter().map(|x| x.0).collect::<Vec<_>>(),
            vec!['X', 'Y', 'Z']
        );
    }

    fn test_provenance() -> crate::game::artifacts::CardProvenance {
        crate::game::artifacts::CardProvenance {
            oracle_source_hash: "a".repeat(64),
            rulings_source_hash: "b".repeat(64),
            card_program_fingerprint: "c".repeat(64),
            commander_legal: true,
        }
    }

    fn test_card_def(id: &str, name: &str, card_type: CardType) -> CardDefinition {
        let is_land = card_type == CardType::Land;
        let abilities = if is_land {
            vec![crate::game::artifacts::fixture_ability(
                format!("{id}:fixture:mana"),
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
            )]
        } else {
            vec![crate::game::artifacts::AbilityDefinition {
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
            }]
        };
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![card_type],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: Vec::new(),
            power: (card_type == CardType::Creature).then_some(2),
            toughness: (card_type == CardType::Creature).then_some(2),
            keywords: Vec::new(),
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: (!is_land).then_some(crate::game::artifacts::ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities,
            source: test_provenance(),
            saga_final_chapter: None,
        }
    }

    fn test_state_and_catalog() -> (State, Catalog) {
        use crate::game::artifacts::attachment::{AuraEnchant, creature_predicate};
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::state::{GameConfig, SeatId};

        let creature = test_card_def(
            "91000000-0000-0000-0000-000000000001",
            "Test Creature",
            CardType::Creature,
        );
        let mut aura = test_card_def(
            "91000000-0000-0000-0000-000000000002",
            "Test Aura",
            CardType::Enchantment,
        );
        aura.subtypes = vec!["aura".into()];
        let enchant = AuraEnchant {
            ability: format!("{}:static:front:n1", aura.id),
            predicate: Some(creature_predicate(ControllerRelation::Any, true)),
            player: None,
        };
        aura.abilities[0].targets = vec![enchant.target_requirement()];
        aura.aura_enchant = Some(enchant);
        let mut equipment = test_card_def(
            "91000000-0000-0000-0000-000000000003",
            "Test Equipment",
            CardType::Artifact,
        );
        equipment.subtypes = vec!["equipment".into()];
        let catalog = fixture_catalog_v6(vec![creature, aura, equipment]).unwrap();
        let state = State::empty(
            "modifiers-audit-test".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();
        (state, catalog)
    }

    fn insert_bf(state: &mut State, def_id: &str, seat: crate::game::state::SeatId) -> ObjectRef {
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
    fn timed_creature_changes_follow_the_ability_controller_not_the_target() {
        use crate::game::artifacts::instruction::NextTurnCreatureChange;
        use crate::game::layers::current_characteristics;
        let (mut state, catalog) = test_state_and_catalog();
        let controller = SeatId(0);
        let other = SeatId(1);
        let target = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", other);
        let noncreature = insert_bf(&mut state, "91000000-0000-0000-0000-000000000003", other);
        for change in [NextTurnCreatureChange::PowerPenaltyFour, NextTurnCreatureChange::CantAttack] {
            assert!(add_until_controller_next_turn(
                &mut state, &catalog, noncreature, controller, change,
            ).is_err());
            add_until_controller_next_turn(&mut state, &catalog, target, controller, change).unwrap();
        }
        assert_eq!(state.continuous_effects.len(), 2);
        let wire = serde_json::to_vec(&state.continuous_effects).unwrap();
        state.continuous_effects[0].modifier.toughness = -1;
        assert!(validate_journal(&state, &catalog).is_err());
        state.continuous_effects = serde_json::from_slice(&wire).unwrap();
        state.continuous_effects[1].declaration_rule = Some(DeclarationRestriction::CantBlock);
        assert!(validate_journal(&state, &catalog).is_err());
        state.continuous_effects = serde_json::from_slice(&wire).unwrap();
        validate_journal(&state, &catalog).unwrap();
        // A skipped turn has no begin_player_turn. Cleanup and intervening
        // extra turns of a different player do not consume either effect.
        state.change_control(target, controller).unwrap();
        for active in [other, other, controller] {
            expire_end_of_turn(&mut state);
            state.scheduler.turn.number += 1;
            state.scheduler.turn.active = active;
            state.begin_player_turn(active).unwrap();
            let expired = active == controller;
            if expired {
                assert!(validate_journal(&state, &catalog).is_err());
            }
            expire_on_turn_advance(&mut state);
            validate_journal(&state, &catalog).unwrap();
            let facts = current_characteristics(&state, &catalog, target).unwrap().unwrap();
            assert_eq!(facts.power, Some(if expired { 2 } else { -2 }));
            assert_eq!(facts.toughness, Some(2));
            assert_eq!(facts.declaration_rules.contains(&DeclarationRestriction::CantAttack), !expired);
        }
        assert!(state.continuous_effects.is_empty());
    }

    #[test]
    fn throne_hexproof_round_trips_and_ends_at_the_room_controllers_next_turn() {
        let (mut state, catalog) = test_state_and_catalog();
        let controller = SeatId(0);
        let other = SeatId(1);
        let recipient = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", other);
        grant_throne_hexproof(&mut state, &catalog, recipient, controller).unwrap();
        let wire = serde_json::to_vec(&state.continuous_effects).unwrap();
        state.continuous_effects[0].modifier.keywords = vec![Keyword::Flying];
        assert!(validate_journal(&state, &catalog).is_err());
        state.continuous_effects = serde_json::from_slice(&wire).unwrap();
        validate_journal(&state, &catalog).unwrap();
        for active in [other, controller] {
            state.scheduler.turn.number += 1;
            state.scheduler.turn.active = active;
            state.begin_player_turn(active).unwrap();
            expire_on_turn_advance(&mut state);
            validate_journal(&state, &catalog).unwrap();
            let facts = crate::game::layers::current_characteristics(&state, &catalog, recipient).unwrap().unwrap();
            assert_eq!(facts.has_keyword(Keyword::Hexproof), active != controller);
        }
    }

    #[test]
    fn timed_creature_change_never_rebinds_after_zone_change() {
        use crate::game::artifacts::instruction::NextTurnCreatureChange;
        let (mut state, catalog) = test_state_and_catalog();
        let owner = SeatId(1);
        let target = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", owner);
        add_until_controller_next_turn(
            &mut state, &catalog, target, SeatId(0), NextTurnCreatureChange::CantAttack,
        ).unwrap();
        let departed = state.move_object(target, Zone::Graveyard, None).unwrap();
        let returned = state.move_object(departed, Zone::Battlefield, Some(owner)).unwrap();
        assert_ne!(target, returned);
        assert_eq!(prune_stale_modifiers(&mut state), 1);
        let facts = crate::game::layers::current_characteristics(&state, &catalog, returned)
            .unwrap().unwrap();
        assert!(!facts.declaration_rules.contains(&DeclarationRestriction::CantAttack));
    }

    #[test]
    fn binding_matches_source_controlled_aura_recipient_checks_live_owner_type_and_link() {
        use crate::game::artifacts::ObjectPredicate;
        use crate::game::state::{AttachmentTarget, SeatId};

        let (mut state, catalog) = test_state_and_catalog();
        let seat_a = SeatId(0);
        let seat_b = SeatId(1);
        let source = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_a);
        let recipient = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_a);
        let other = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_a);
        let aura = insert_bf(&mut state, "91000000-0000-0000-0000-000000000002", seat_a);
        let equip = insert_bf(&mut state, "91000000-0000-0000-0000-000000000003", seat_a);
        let binding = RecipientBinding::SourceControlledAuraRecipient {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        };

        // No attachment does not match.
        assert!(
            !binding_matches(
                &state,
                &catalog,
                state.object(source).unwrap(),
                state.object(recipient).unwrap(),
                &binding,
            )
            .unwrap()
        );

        // Equipment (non-Aura) does not match.
        state.attach_to_object(equip, recipient).unwrap();
        assert!(
            !binding_matches(
                &state,
                &catalog,
                state.object(source).unwrap(),
                state.object(recipient).unwrap(),
                &binding,
            )
            .unwrap()
        );

        // Source-controlled Aura matches.
        state.attach_to_object(aura, recipient).unwrap();
        assert!(
            binding_matches(
                &state,
                &catalog,
                state.object(source).unwrap(),
                state.object(recipient).unwrap(),
                &binding,
            )
            .unwrap()
        );

        // Opponent-controlled Aura does not match.
        state.change_control(aura, seat_b).unwrap();
        assert!(
            !binding_matches(
                &state,
                &catalog,
                state.object(source).unwrap(),
                state.object(recipient).unwrap(),
                &binding,
            )
            .unwrap()
        );

        // Phased-out source-controlled Aura does not match.
        state.change_control(aura, seat_a).unwrap();
        state.object_mut(aura).unwrap().phased_out = true;
        assert!(
            !binding_matches(
                &state,
                &catalog,
                state.object(source).unwrap(),
                state.object(recipient).unwrap(),
                &binding,
            )
            .unwrap()
        );

        // Corrupt reciprocal attachment link fails closed with InvalidState.
        state.object_mut(aura).unwrap().phased_out = false;
        state.object_mut(other).unwrap().attachments.insert(aura);
        state.object_mut(aura).unwrap().attached_to = Some(AttachmentTarget::Object(other));
        let err = binding_matches(
            &state,
            &catalog,
            state.object(source).unwrap(),
            state.object(recipient).unwrap(),
            &binding,
        )
        .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidState);
    }

    #[test]
    fn aura_granted_equipment_static_distinguishes_layer_six_loss_from_layer_seven_stats() {
        use crate::game::artifacts::{AuraEnchant, ObjectPredicate, fixture_ability, fixture_catalog_v6};

        let (mut state, _) = test_state_and_catalog();
        let seat = SeatId(0);
        let wearer = test_card_def("92000000-0000-0000-0000-000000000011", "Wearer", CardType::Creature);
        let mut equipment = test_card_def("92000000-0000-0000-0000-000000000012", "Equipment", CardType::Artifact);
        equipment.subtypes = vec!["equipment".into()];
        let mut aura = test_card_def("92000000-0000-0000-0000-000000000013", "Aura", CardType::Enchantment);
        aura.subtypes = vec!["aura".into()];
        let enchant = AuraEnchant {
            ability: format!("{}:static:front:n1", aura.id),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield], exclude_source: true, ..Default::default()
            }),
            player: None,
        };
        aura.abilities[0].targets = vec![enchant.target_requirement()];
        aura.aura_enchant = Some(enchant);
        aura.abilities.push(fixture_ability(format!("{}:static:front:n4", aura.id),
            AbilityKind::Continuous { modifier: ContinuousModifier {
                recipients: RecipientBinding::EnchantedEquipmentBearer { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
                }},
                modifier: Modifier {
                    power: 1, toughness: 1, keywords: vec![Keyword::Trample], ..Default::default()
                },
            }}, vec![], vec![],
        ));
        let catalog = fixture_catalog_v6(vec![wearer.clone(), equipment.clone(), aura.clone()]).unwrap();
        let wearer = insert_bf(&mut state, &wearer.id, seat);
        let equipment = insert_bf(&mut state, &equipment.id, seat);
        let aura = insert_bf(&mut state, &aura.id, seat);
        state.attach_to_object(equipment, wearer).unwrap();
        state.attach_to_object(aura, equipment).unwrap();

        let facts = |state: &State| {
            let current = crate::game::layers::current_characteristics(state, &catalog, wearer)
                .unwrap().unwrap();
            (current.power, current.toughness, current.has_keyword(Keyword::Trample))
        };
        let lose_abilities = |state: &mut State, object| {
            assert!(set_source_characteristics_for_duration(
                state, &catalog, object, None, None, None, None, None, vec![],
                false, false, true, Duration::UntilEndOfTurn,
            ).unwrap());
        };
        assert_eq!(facts(&state), (Some(3), Some(3), true));
        lose_abilities(&mut state, wearer);
        assert_eq!(facts(&state), (Some(3), Some(3), false));
        expire_end_of_turn(&mut state);
        assert_eq!(facts(&state), (Some(3), Some(3), true));
        lose_abilities(&mut state, equipment);
        assert_eq!(facts(&state), (Some(2), Some(2), false));
        // A later attachment of the Aura grants the Equipment its static again.
        state.detach(aura).unwrap();
        state.attach_to_object(aura, equipment).unwrap();
        assert_eq!(facts(&state), (Some(3), Some(3), true));
    }

    #[test]
    fn equipment_combat_scope_requires_the_wearers_actual_counterpart() {
        use crate::game::artifacts::{ObjectPredicate,fixture_catalog_v6};
        use crate::game::state::SeatId;
        let (mut state, _) = test_state_and_catalog();
        let (seat_a, seat_b) = (SeatId(0), SeatId(1));
        let mut goblin = test_card_def("91000000-0000-0000-0000-000000000011", "Opponent", CardType::Creature);
        goblin.subtypes = vec!["goblin".into()];
        let wearer = test_card_def("91000000-0000-0000-0000-000000000012", "Host", CardType::Creature);
        let mut tool = test_card_def("91000000-0000-0000-0000-000000000013", "Tool", CardType::Artifact);
        tool.subtypes = vec!["equipment".into()];
        let catalog = fixture_catalog_v6(vec![goblin.clone(),wearer.clone(),tool.clone()]).unwrap();
        let attacker = insert_bf(&mut state, &wearer.id, seat_a);
        let blocker = insert_bf(&mut state, &goblin.id, seat_b);
        let source = insert_bf(&mut state, &tool.id, seat_a);
        state.attach_to_object(source, attacker).unwrap();
        let binding = RecipientBinding::EquippedCombatCounterpart {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
            },
            subtypes: vec!["goblin".into(), "orc".into()],
        };
        let applies = |state: &State| binding_matches(state,&catalog,state.object(source).unwrap(),
            state.object(attacker).unwrap(),&binding).unwrap();
        assert!(!applies(&state));
        state.combat = serde_json::from_value(serde_json::json!({
            "attacking_player": seat_a,
            "attackers_declared": true,
            "had_attackers": true,
            "blockers_declared": [seat_b],
            "attacks": [{
                "assignment": { "attacker": attacker, "defender": seat_b },
                "was_blocked": true
            }],
            "blocks": [{
                "assignment": { "blocker": blocker, "attacker": attacker },
                "controller": seat_b
            }],
            "ordinary_second_damage": [],
            "damage": null
        }))
        .unwrap();

        assert!(applies(&state));
        state.detach(source).unwrap();
        assert!(!applies(&state));
    }

    #[test]
    fn binding_matches_source_block_counterpart_is_bidirectional_and_excludes_detached() {
        use crate::game::artifacts::ObjectPredicate;
        use crate::game::state::SeatId;

        let (mut state, catalog) = test_state_and_catalog();
        let seat_a = SeatId(0);
        let seat_b = SeatId(1);
        let attacker = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_a);
        let blocker = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_b);
        let bystander = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_b);
        let binding = RecipientBinding::SourceBlockCounterpartObject {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        };

        state.combat = serde_json::from_value(serde_json::json!({
            "attacking_player": seat_a,
            "attackers_declared": true,
            "had_attackers": true,
            "blockers_declared": [seat_b],
            "attacks": [{
                "assignment": { "attacker": attacker, "defender": seat_b },
                "was_blocked": true
            }],
            "blocks": [{
                "assignment": { "blocker": blocker, "attacker": attacker },
                "controller": seat_b
            }],
            "ordinary_second_damage": [],
            "damage": null
        }))
        .unwrap();

        assert!(
            binding_matches(
                &state,
                &catalog,
                state.object(attacker).unwrap(),
                state.object(blocker).unwrap(),
                &binding,
            )
            .unwrap()
        );
        assert!(
            binding_matches(
                &state,
                &catalog,
                state.object(blocker).unwrap(),
                state.object(attacker).unwrap(),
                &binding,
            )
            .unwrap()
        );
        assert!(
            !binding_matches(
                &state,
                &catalog,
                state.object(attacker).unwrap(),
                state.object(attacker).unwrap(),
                &binding,
            )
            .unwrap()
        );
        assert!(
            !binding_matches(
                &state,
                &catalog,
                state.object(attacker).unwrap(),
                state.object(bystander).unwrap(),
                &binding,
            )
            .unwrap()
        );

        // Removing the attacker from combat detaches the block row.
        state.combat = serde_json::from_value(serde_json::json!({
            "attacking_player": seat_a,
            "attackers_declared": true,
            "had_attackers": true,
            "blockers_declared": [seat_b],
            "attacks": [],
            "blocks": [{
                "assignment": { "blocker": blocker, "attacker": attacker },
                "controller": seat_b
            }],
            "ordinary_second_damage": [],
            "damage": null
        }))
        .unwrap();
        assert!(
            !binding_matches(
                &state,
                &catalog,
                state.object(blocker).unwrap(),
                state.object(attacker).unwrap(),
                &binding,
            )
            .unwrap()
        );
    }

    #[test]
    fn unbacked_relationship_bindings_fail_closed_with_unsupported_capability() {
        use crate::game::artifacts::ObjectPredicate;
        use crate::game::state::SeatId;

        let (mut state, catalog) = test_state_and_catalog();
        let seat_a = SeatId(0);
        let source = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_a);
        let recipient = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_a);
        let creature_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let land_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Land],
            ..ObjectPredicate::default()
        };
        for binding in [
            RecipientBinding::SourceRingBearerObject {
                predicate: creature_pred.clone(),
            },
            RecipientBinding::SourceCounterPlacementRecipient {
                predicate: creature_pred.clone(),
            },
            RecipientBinding::SourceAttackHistoryRecipient {
                predicate: creature_pred,
            },
            RecipientBinding::SourceNamedLandRecipient {
                predicate: land_pred,
            },
        ] {
            let err = binding_matches(
                &state,
                &catalog,
                state.object(source).unwrap(),
                state.object(recipient).unwrap(),
                &binding,
            )
            .unwrap_err();
            assert_eq!(err.code, ErrorCode::UnsupportedCapability);
        }
    }

    #[test]
    fn unsupported_capability_quantity_and_predicate_paths_fail_closed() {
        use crate::game::artifacts::ObjectPredicate;
        use crate::game::state::SeatId;

        let (mut state, catalog) = test_state_and_catalog();
        let seat_a = SeatId(0);
        let creature = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_a);
        state.add_counters(creature, "+1/+1", 2).unwrap();
        let card = state.object(creature).unwrap();

        // State-free helper evaluates recipient-local kinds.
        let color_delta = evaluate_recipient_quantity_delta(
            card,
            &[ManaColor::White, ManaColor::Colorless, ManaColor::Blue],
            &[],
            &RecipientQuantityOperand {
                kind: RecipientQuantityKind::Colors,
                counter: None,
                mana_color: None,
                maximum: None,
                power_coeff: 1,
                toughness_coeff: 1,
            },
        )
        .unwrap();
        assert_eq!(color_delta, (2, 2));

        let counter_delta = evaluate_recipient_quantity_delta(
            card,
            &[],
            &[],
            &RecipientQuantityOperand {
                kind: RecipientQuantityKind::Counters,
                counter: Some("+1/+1".into()),
                mana_color: None,
                maximum: None,
                power_coeff: 1,
                toughness_coeff: 0,
            },
        )
        .unwrap();
        assert_eq!(counter_delta, (2, 0));

        let subtype_delta = evaluate_recipient_quantity_delta(
            card,
            &[],
            &["elf".into(), "warrior".into()],
            &RecipientQuantityOperand {
                kind: RecipientQuantityKind::CreatureTypes,
                counter: None,
                mana_color: None,
                maximum: None,
                power_coeff: 0,
                toughness_coeff: 1,
            },
        )
        .unwrap();
        assert_eq!(subtype_delta, (0, 2));

        // State-free helper rejects external-context kinds with UnsupportedCapability.
        for operand in [
            RecipientQuantityOperand {
                kind: RecipientQuantityKind::ManaSymbols,
                counter: None,
                mana_color: Some(ManaColor::White),
                maximum: None,
                power_coeff: 1,
                toughness_coeff: 1,
            },
            RecipientQuantityOperand {
                kind: RecipientQuantityKind::SharedCreatureTypes,
                counter: None,
                mana_color: None,
                maximum: None,
                power_coeff: 1,
                toughness_coeff: 1,
            },
            RecipientQuantityOperand {
                kind: RecipientQuantityKind::OtherSameNameCreatures,
                counter: None,
                mana_color: None,
                maximum: None,
                power_coeff: 1,
                toughness_coeff: 1,
            },
        ] {
            let err = evaluate_recipient_quantity_delta(card, &[], &[], &operand).unwrap_err();
            assert_eq!(err.code, ErrorCode::UnsupportedCapability);
        }

        // The Layer 4 flag represents exactly the pinned CR 205.3m vocabulary.
        let mut early = early_facts(&state, &catalog, card).unwrap();
        early.all_creature_types = true;
        let bonus = recipient_quantity_stat_deltas(
            &state,
            &StaticSources::collect(&state, &catalog).unwrap(),
            card,
            &early,
            &RecipientQuantityModifier {
                kind: ContinuousRecipientQuantityKind::CreatureTypes,
                maximum: None,
                power_per: 1,
                toughness_per: 1,
            },
            MatchContext {
                controller: seat_a,
                source: Some(creature),
            },
        )
        .unwrap();
        assert_eq!(bonus, (367, 367));

        // Battlefield static modifier predicate requiring completed facts evaluates cleanly.
        let early = early_facts(&state, &catalog, card).unwrap();
        let completed_mod = ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    keywords_all: vec![Keyword::Flying],
                    ..ObjectPredicate::default()
                },
            },
            modifier: Modifier {
                power: 1,
                toughness: 1,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        };
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![(StaticSourceRef::Card(card), StaticEffect::Fixed(&completed_mod))],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let result = current_values(&state, card, &early, &sources).unwrap();
        assert_eq!((result.power, result.toughness), (Some(4), Some(4)));

        // Non-Battlefield binding requiring completed facts still fails closed.
        let non_battlefield_completed = ContinuousModifier {
            recipients: RecipientBinding::SourceObject {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    keywords_all: vec![Keyword::Flying],
                    ..ObjectPredicate::default()
                },
            },
            modifier: Modifier {
                power: 1,
                toughness: 1,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        };
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![(
                StaticSourceRef::Card(card),
                StaticEffect::Fixed(&non_battlefield_completed),
            )],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let err = current_values(&state, card, &early, &sources).err().unwrap();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);
    }

    #[test]
    fn other_flying_sources_exclude_self_and_track_grants_and_losses() {
        use crate::game::artifacts::ObjectPredicate;
        let (mut state, catalog) = test_state_and_catalog();
        let id = "91000000-0000-0000-0000-000000000001";
        let source = insert_bf(&mut state, id, SeatId(0));
        let ally = insert_bf(&mut state, id, SeatId(0));
        let opponent = insert_bf(&mut state, id, SeatId(1));
        let read = |state: &State, controller| {
            let modifier: QualifiedContinuousModifier = serde_json::from_value(serde_json::json!({
                "base": ContinuousModifier {
                    recipients: RecipientBinding::SourceObject {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                    },
                    modifier: Modifier::default(),
                },
                "recipient_quantity": RecipientQuantityModifier {
                    kind: ContinuousRecipientQuantityKind::OtherFlyingCreatures { controller },
                    maximum: None,
                    power_per: 1,
                    toughness_per: 1,
                },
            })).unwrap();
            modifier.validate(6).unwrap();
            assert!(modifier.validate(5).is_err());
            let card = state.object(source).unwrap();
            let early = early_facts(state, &catalog, card).unwrap();
            let sources = StaticSources {
                catalog: &catalog,
                sources: [source, ally].into_iter().map(|object| (
                    StaticSourceRef::Card(state.object(object).unwrap()),
                    StaticEffect::Qualified(&modifier),
                )).collect(),
                band_grants: Vec::new(),
                equipment_grants: Vec::new(),
            };
            let values = current_values(state, card, &early, &sources).unwrap();
            (values.power, values.toughness)
        };
        assert_eq!(read(&state, ControllerRelation::Any), (Some(2), Some(2)));
        add_until_end_of_turn_set(
            &mut state, &catalog, &[source, ally, opponent],
            Modifier { keywords: vec![Keyword::Flying], ..Modifier::default() },
        ).unwrap();
        assert_eq!(read(&state, ControllerRelation::Any), (Some(4), Some(4)));
        assert_eq!(read(&state, ControllerRelation::ContextController), (Some(3), Some(3)));
        remove_keywords_until_end_of_turn_set(&mut state, &catalog, &[ally], vec![Keyword::Flying]).unwrap();
        assert_eq!(read(&state, ControllerRelation::ContextController), (Some(2), Some(2)));
        assert_eq!(read(&state, ControllerRelation::Any), (Some(3), Some(3)));
    }

    #[test]
    fn completed_predicate_gravitational_shift_tracks_flying_grants_and_losses() {
        use crate::game::artifacts::ObjectPredicate;
        use crate::game::state::SeatId;

        let (mut state, catalog) = test_state_and_catalog();
        let seat_a = SeatId(0);
        let creature = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_a);
        let shift_src = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_a);
        let grant_src = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_a);

        let with_flying = ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    keywords_all: vec![Keyword::Flying],
                    ..ObjectPredicate::default()
                },
            },
            modifier: Modifier {
                power: 2,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        };
        let without_flying = ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    keywords_none: vec![Keyword::Flying],
                    ..ObjectPredicate::default()
                },
            },
            modifier: Modifier {
                power: -2,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        };
        let grant_flying = ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            },
            modifier: Modifier {
                power: 0,
                toughness: 0,
                keywords: vec![Keyword::Flying],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        };

        // Without flying: -2/-0 applies (2/2 -> 0/2).
        let card = state.object(creature).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![
                (
                    StaticSourceRef::Card(state.object(shift_src).unwrap()),
                    StaticEffect::Fixed(&with_flying),
                ),
                (
                    StaticSourceRef::Card(state.object(shift_src).unwrap()),
                    StaticEffect::Fixed(&without_flying),
                ),
            ],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let res = current_values(&state, card, &early, &sources).unwrap();
        assert_eq!((res.power, res.toughness), (Some(0), Some(2)));

        // Static flying grant: +2/+0 applies (2/2 -> 4/2).
        let sources_with_grant = StaticSources {
            catalog: &catalog,
            sources: vec![
                (
                    StaticSourceRef::Card(state.object(shift_src).unwrap()),
                    StaticEffect::Fixed(&with_flying),
                ),
                (
                    StaticSourceRef::Card(state.object(shift_src).unwrap()),
                    StaticEffect::Fixed(&without_flying),
                ),
                (
                    StaticSourceRef::Card(state.object(grant_src).unwrap()),
                    StaticEffect::Fixed(&grant_flying),
                ),
            ],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let res = current_values(&state, card, &early, &sources_with_grant).unwrap();
        assert_eq!((res.power, res.toughness), (Some(4), Some(2)));
        assert!(res.keywords.contains(&Keyword::Flying));

        // Timed flying grant without static flying: +2/+0 applies (2/2 -> 4/2).
        add_until_end_of_turn(
            &mut state,
            &catalog,
            creature,
            Modifier {
                power: 0,
                toughness: 0,
                keywords: vec![Keyword::Flying],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        )
        .unwrap();
        let card = state.object(creature).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![
                (
                    StaticSourceRef::Card(state.object(shift_src).unwrap()),
                    StaticEffect::Fixed(&with_flying),
                ),
                (
                    StaticSourceRef::Card(state.object(shift_src).unwrap()),
                    StaticEffect::Fixed(&without_flying),
                ),
            ],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let res = current_values(&state, card, &early, &sources).unwrap();
        assert_eq!((res.power, res.toughness), (Some(4), Some(2)));

        // Newer timed flying loss overrides earlier static flying grant: -2/-0 applies (2/2 -> 0/2).
        remove_keywords_until_end_of_turn_set(&mut state, &catalog, &[creature], vec![Keyword::Flying])
            .unwrap();
        let card = state.object(creature).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources_with_grant = StaticSources {
            catalog: &catalog,
            sources: vec![
                (
                    StaticSourceRef::Card(state.object(shift_src).unwrap()),
                    StaticEffect::Fixed(&with_flying),
                ),
                (
                    StaticSourceRef::Card(state.object(shift_src).unwrap()),
                    StaticEffect::Fixed(&without_flying),
                ),
                (
                    StaticSourceRef::Card(state.object(grant_src).unwrap()),
                    StaticEffect::Fixed(&grant_flying),
                ),
            ],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let res = current_values(&state, card, &early, &sources_with_grant).unwrap();
        assert_eq!((res.power, res.toughness), (Some(0), Some(2)));
        assert!(!res.keywords.contains(&Keyword::Flying));
    }

    #[test]
    fn completed_predicate_skrelvs_hive_grants_lifelink_conditionally_on_toxic() {
        use crate::game::artifacts::quantity::PublicCondition;
        use crate::game::artifacts::ObjectPredicate;
        use crate::game::state::SeatId;

        let (mut state, catalog) = test_state_and_catalog();
        let seat_a = SeatId(0);
        let seat_b = SeatId(1);
        let creature = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_a);
        let hive_src = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_a);
        let toxic_src = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_a);

        let hive = QualifiedContinuousModifier {
            control_change: None,
            base: ContinuousModifier {
                recipients: RecipientBinding::Battlefield {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        keywords_all: vec![Keyword::Toxic],
                        ..ObjectPredicate::default()
                    },
                },
                modifier: Modifier {
                    power: 0,
                    toughness: 0,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                    granted_abilities: Vec::new(),
                },
            },
            condition: Some(PublicCondition::OpponentPoisonAtLeast { minimum: 3 }),
            quantity: None,
            exclude_recipient_from_quantity: false,
            recipient_quantity: None,
            protection: Vec::new(),
            declaration_rules: Vec::new(),
            form: None,
            form_changes: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            granted_abilities: vec![GrantedAbility::Keyword(Keyword::Lifelink)],
            all_creature_types: false,
            leveler_bands: None,
            station_symbols: None,
        };
        let grant_toxic = ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            },
            modifier: Modifier {
                power: 0,
                toughness: 0,
                keywords: vec![Keyword::Toxic],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        };

        // Poison < 3 with toxic: no lifelink.
        let card = state.object(creature).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![
                (
                    StaticSourceRef::Card(state.object(hive_src).unwrap()),
                    StaticEffect::Qualified(&hive),
                ),
                (
                    StaticSourceRef::Card(state.object(toxic_src).unwrap()),
                    StaticEffect::Fixed(&grant_toxic),
                ),
            ],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let res = current_values(&state, card, &early, &sources).unwrap();
        assert!(res.keywords.contains(&Keyword::Toxic));
        assert!(!res.keywords.contains(&Keyword::Lifelink));

        // Poison >= 3 without toxic: no lifelink.
        state.player_mut(seat_b).unwrap().poison = 3;
        let card = state.object(creature).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources_no_toxic = StaticSources {
            catalog: &catalog,
            sources: vec![(
                StaticSourceRef::Card(state.object(hive_src).unwrap()),
                StaticEffect::Qualified(&hive),
            )],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let res = current_values(&state, card, &early, &sources_no_toxic).unwrap();
        assert!(!res.keywords.contains(&Keyword::Lifelink));

        // Poison >= 3 with toxic: grants lifelink.
        let sources_with_toxic = StaticSources {
            catalog: &catalog,
            sources: vec![
                (
                    StaticSourceRef::Card(state.object(hive_src).unwrap()),
                    StaticEffect::Qualified(&hive),
                ),
                (
                    StaticSourceRef::Card(state.object(toxic_src).unwrap()),
                    StaticEffect::Fixed(&grant_toxic),
                ),
            ],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let res = current_values(&state, card, &early, &sources_with_toxic).unwrap();
        assert!(res.keywords.contains(&Keyword::Toxic));
        assert!(res.keywords.contains(&Keyword::Lifelink));
    }

    #[test]
    fn completed_predicate_power_bounds_and_layer_order_converge_cleanly() {
        use crate::game::artifacts::{ObjectPredicate, PowerBound};
        use crate::game::state::SeatId;

        let (mut state, catalog) = test_state_and_catalog();
        let seat_a = SeatId(0);
        let creature = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_a);
        let src = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_a);

        // Challenger Troll-style: creatures with power >= 4 gain BlockCap { maximum: 1 }.
        let troll = QualifiedContinuousModifier {
            control_change: None,
            base: ContinuousModifier {
                recipients: RecipientBinding::Battlefield {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        power: Some(PowerBound::AtLeast(4)),
                        ..ObjectPredicate::default()
                    },
                },
                modifier: Modifier {
                    power: 0,
                    toughness: 0,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                    granted_abilities: Vec::new(),
                },
            },
            condition: None,
            quantity: None,
            exclude_recipient_from_quantity: false,
            recipient_quantity: None,
            protection: Vec::new(),
            declaration_rules: vec![DeclarationRestriction::BlockCap { maximum: 1 }],
            form: None,
            form_changes: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            granted_abilities: Vec::new(),
            all_creature_types: false,
            leveler_bands: None,
            station_symbols: None,
        };
        // Monotonic power-bound buff (Flopsie-style): power >= 4 gets +1/+1.
        let power_buff = ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    power: Some(PowerBound::AtLeast(4)),
                    ..ObjectPredicate::default()
                },
            },
            modifier: Modifier {
                power: 1,
                toughness: 1,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        };

        // At 3/3 (2/2 + one +1/+1 counter): neither applies.
        state.add_counters(creature, "+1/+1", 1).unwrap();
        let card = state.object(creature).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![
                (
                    StaticSourceRef::Card(state.object(src).unwrap()),
                    StaticEffect::Qualified(&troll),
                ),
                (
                    StaticSourceRef::Card(state.object(src).unwrap()),
                    StaticEffect::Fixed(&power_buff),
                ),
            ],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let res = current_values(&state, card, &early, &sources).unwrap();
        assert_eq!((res.power, res.toughness), (Some(3), Some(3)));
        assert!(res.declaration_rules.is_empty());

        // At 4/4 (2/2 + two +1/+1 counters): both apply cleanly (fixed point 5/5 + BlockCap).
        state.add_counters(creature, "+1/+1", 1).unwrap();
        let card = state.object(creature).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![
                (
                    StaticSourceRef::Card(state.object(src).unwrap()),
                    StaticEffect::Qualified(&troll),
                ),
                (
                    StaticSourceRef::Card(state.object(src).unwrap()),
                    StaticEffect::Fixed(&power_buff),
                ),
            ],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let res = current_values(&state, card, &early, &sources).unwrap();
        assert_eq!((res.power, res.toughness), (Some(5), Some(5)));
        assert_eq!(
            res.declaration_rules,
            vec![DeclarationRestriction::BlockCap { maximum: 1 }]
        );

        // Layer 6 before Layer 7: power >= 4 grants Flying, feeding Gravitational Shift.
        let power_flying = ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    power: Some(PowerBound::AtLeast(4)),
                    ..ObjectPredicate::default()
                },
            },
            modifier: Modifier {
                power: 0,
                toughness: 0,
                keywords: vec![Keyword::Flying],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        };
        let with_flying = ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    keywords_all: vec![Keyword::Flying],
                    ..ObjectPredicate::default()
                },
            },
            modifier: Modifier {
                power: 2,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        };
        let without_flying = ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    keywords_none: vec![Keyword::Flying],
                    ..ObjectPredicate::default()
                },
            },
            modifier: Modifier {
                power: -2,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        };
        let sources_cross = StaticSources {
            catalog: &catalog,
            sources: vec![
                (
                    StaticSourceRef::Card(state.object(src).unwrap()),
                    StaticEffect::Fixed(&with_flying),
                ),
                (
                    StaticSourceRef::Card(state.object(src).unwrap()),
                    StaticEffect::Fixed(&without_flying),
                ),
                (
                    StaticSourceRef::Card(state.object(src).unwrap()),
                    StaticEffect::Fixed(&power_flying),
                ),
            ],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let res = current_values(&state, card, &early, &sources_cross).unwrap();
        assert_eq!((res.power, res.toughness), (Some(6), Some(4)));
        assert!(res.keywords.contains(&Keyword::Flying));

        // Chained Layer 7 -> Layer 6: Flying => +2/+0 => power 4 => Trample.
        let (mut state2, catalog2) = test_state_and_catalog();
        let c2 = insert_bf(&mut state2, "91000000-0000-0000-0000-000000000001", seat_a);
        let s2 = insert_bf(&mut state2, "91000000-0000-0000-0000-000000000001", seat_a);
        add_until_end_of_turn(
            &mut state2,
            &catalog2,
            c2,
            Modifier {
                power: 0,
                toughness: 0,
                keywords: vec![Keyword::Flying],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        )
        .unwrap();
        let power_trample = ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    power: Some(PowerBound::AtLeast(4)),
                    ..ObjectPredicate::default()
                },
            },
            modifier: Modifier {
                power: 0,
                toughness: 0,
                keywords: vec![Keyword::Trample],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        };
        let card2 = state2.object(c2).unwrap();
        let early2 = early_facts(&state2, &catalog2, card2).unwrap();
        let sources2 = StaticSources {
            catalog: &catalog2,
            sources: vec![
                (
                    StaticSourceRef::Card(state2.object(s2).unwrap()),
                    StaticEffect::Fixed(&power_trample),
                ),
                (
                    StaticSourceRef::Card(state2.object(s2).unwrap()),
                    StaticEffect::Fixed(&with_flying),
                ),
            ],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let res2 = current_values(&state2, card2, &early2, &sources2).unwrap();
        assert_eq!((res2.power, res2.toughness), (Some(4), Some(2)));
        assert!(res2.keywords.contains(&Keyword::Flying));
        assert!(res2.keywords.contains(&Keyword::Trample));
    }

    #[test]
    fn completed_predicate_dependency_cycles_fail_closed() {
        use crate::game::artifacts::{ObjectPredicate, PowerBound};
        use crate::game::state::SeatId;

        let (mut state, catalog) = test_state_and_catalog();
        let seat_a = SeatId(0);
        let creature = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_a);
        let src = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", seat_a);
        let card = state.object(creature).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();

        // Self-invalidating keyword cycle: creatures without flying have flying.
        let kw_cycle = ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    keywords_none: vec![Keyword::Flying],
                    ..ObjectPredicate::default()
                },
            },
            modifier: Modifier {
                power: 0,
                toughness: 0,
                keywords: vec![Keyword::Flying],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        };
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![(
                StaticSourceRef::Card(state.object(src).unwrap()),
                StaticEffect::Fixed(&kw_cycle),
            )],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let err = current_values(&state, card, &early, &sources).err().unwrap();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);

        // Self-invalidating power cycle: creatures with power <= 3 get +2/+2 (2/2 -> 4/4).
        let pt_cycle = ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    power: Some(PowerBound::AtMost(3)),
                    ..ObjectPredicate::default()
                },
            },
            modifier: Modifier {
                power: 2,
                toughness: 2,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        };
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![(
                StaticSourceRef::Card(state.object(src).unwrap()),
                StaticEffect::Fixed(&pt_cycle),
            )],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let err = current_values(&state, card, &early, &sources).err().unwrap();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);

        // Cross-layer feedback cycle: power <= 3 grants flying + flying gives +2/+0 (2/2 -> 4/2).
        let low_power_flying = ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    power: Some(PowerBound::AtMost(3)),
                    ..ObjectPredicate::default()
                },
            },
            modifier: Modifier {
                power: 0,
                toughness: 0,
                keywords: vec![Keyword::Flying],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        };
        let flying_pump = ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    keywords_all: vec![Keyword::Flying],
                    ..ObjectPredicate::default()
                },
            },
            modifier: Modifier {
                power: 2,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
        };
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![
                (
                    StaticSourceRef::Card(state.object(src).unwrap()),
                    StaticEffect::Fixed(&low_power_flying),
                ),
                (
                    StaticSourceRef::Card(state.object(src).unwrap()),
                    StaticEffect::Fixed(&flying_pump),
                ),
            ],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let err = current_values(&state, card, &early, &sources).err().unwrap();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);
    }

    #[test]
    fn animation_expires_on_ability_controllers_next_turn_only() {
        let (mut state, catalog) = test_state_and_catalog();
        let owner = SeatId(1);
        let controller = SeatId(0);
        let artifact = insert_bf(&mut state, "91000000-0000-0000-0000-000000000003", owner);
        let duration = Duration::UntilControllerNextTurn {
            controller,
            turns_begun: state.player(controller).unwrap().turns_begun,
        };
        set_source_characteristics_for_duration(
            &mut state, &catalog, artifact, Some(3), Some(3),
            Some(vec![CardType::Artifact, CardType::Creature]), None, None, vec![],
            true, true, false, duration,
        ).unwrap();
        let wire = serde_json::to_value(&state.continuous_effects).unwrap();
        state.continuous_effects = serde_json::from_value(wire).unwrap();
        expire_end_of_turn(&mut state);
        for active in [owner, owner, controller] {
            state.scheduler.turn.number += 1;
            state.scheduler.turn.active = active;
            state.begin_player_turn(active).unwrap();
            if active == controller {
                assert!(validate_journal(&state, &catalog).is_err());
            }
            expire_on_turn_advance(&mut state);
            validate_journal(&state, &catalog).unwrap();
            assert_eq!(state.continuous_effects.is_empty(), active == controller);
        }
    }

    #[test]
    fn add_subtypes_and_modifier_until_end_of_turn_applies_layers_and_expires() {
        use crate::game::state::SeatId;

        let (mut state, catalog) = test_state_and_catalog();
        let creature = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", SeatId(0));

        add_subtypes_and_modifier_until_end_of_turn(
            &mut state,
            &catalog,
            creature,
            vec!["avatar".into()],
            Some(Modifier {
                power: 1,
                toughness: 1,
                keywords: vec![Keyword::Flying],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            }),
        )
        .unwrap();
        validate_journal(&state, &catalog).unwrap();

        let card = state.object(creature).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        assert!(early.subtypes.iter().any(|s| s == "avatar"));
        let sources = StaticSources::collect(&state, &catalog).unwrap();
        let values = current_values(&state, card, &early, &sources).unwrap();
        assert_eq!((values.power, values.toughness), (Some(3), Some(3)));
        assert!(values.keywords.contains(&Keyword::Flying));

        expire_end_of_turn(&mut state);
        assert!(state.continuous_effects.is_empty());
        let card_after = state.object(creature).unwrap();
        let early_after = early_facts(&state, &catalog, card_after).unwrap();
        assert!(!early_after.subtypes.iter().any(|s| s == "avatar"));
        let sources_after = StaticSources::collect(&state, &catalog).unwrap();
        let values_after = current_values(&state, card_after, &early_after, &sources_after).unwrap();
        assert_eq!((values_after.power, values_after.toughness), (Some(2), Some(2)));
        assert!(!values_after.keywords.contains(&Keyword::Flying));

        // Journal accepts UntilEndOfTurn subtypes with empty modifier, rejects ZoneObject with modifier.
        add_subtypes_and_modifier_until_end_of_turn(
            &mut state,
            &catalog,
            creature,
            vec!["ally".into()],
            None,
        )
        .unwrap();
        validate_journal(&state, &catalog).unwrap();
        state.continuous_effects[0].duration = Duration::ZoneObject;
        state.continuous_effects[0].modifier = Modifier {
            power: 1,
            toughness: 0,
            keywords: Vec::new(),
            remove_keywords: Vec::new(),
            protection: Vec::new(),
            granted_abilities: Vec::new(),
        };
        assert!(validate_journal(&state, &catalog).is_err());
    }

    #[test]
    fn modifier_granted_abilities_serde_roundtrip_and_skip_empty() {
        let stat_only = Modifier {
            power: 2,
            toughness: 1,
            ..Modifier::default()
        };
        let stat_json = serde_json::to_value(&stat_only).unwrap();
        assert!(stat_json.get("granted_abilities").is_none());
        let decoded_stat: Modifier = serde_json::from_value(stat_json).unwrap();
        assert_eq!(decoded_stat, stat_only);

        let legacy_json = serde_json::json!({
            "power": 0,
            "toughness": 0,
            "keywords": ["flying"]
        });
        let legacy: Modifier = serde_json::from_value(legacy_json).unwrap();
        assert!(legacy.granted_abilities.is_empty());
        assert_eq!(legacy.keywords, vec![Keyword::Flying]);

        let with_grants = Modifier {
            power: 0,
            toughness: 0,
            keywords: Vec::new(),
            remove_keywords: Vec::new(),
            protection: Vec::new(),
            granted_abilities: vec![
                GrantedAbility::Triggered {
                    ability_id: "card:granted:n1".into(),
                    event: "enters_battlefield".into(),
                    label: "Draw a card.".into(),
                    body: None,
                },
                GrantedAbility::TapActivated {
                    label: "{T}: Draw a card.".into(),
                },
                GrantedAbility::ActivatedManaTap {
                    colors: vec![ManaColor::Green],
                },
            ],
        };
        let json = serde_json::to_string(&with_grants).unwrap();
        assert!(json.contains("\"granted_abilities\""));
        let roundtrip: Modifier = serde_json::from_str(&json).unwrap();
        assert_eq!(roundtrip, with_grants);
    }

    #[test]
    fn modifier_granted_abilities_is_empty_requires_v6_and_validation() {
        let empty = Modifier::default();
        assert!(empty.is_empty());
        assert!(!empty.is_valid());
        assert!(!empty.requires_v6());
        assert!(empty.validate().is_err());

        let triggered = GrantedAbility::Triggered {
            ability_id: "card:granted:n1".into(),
            event: "attacks".into(),
            label: "Scry 1.".into(),
            body: None,
        };
        let grant_only = Modifier {
            granted_abilities: vec![triggered.clone()],
            ..Modifier::default()
        };
        assert!(!grant_only.is_empty());
        assert!(grant_only.is_valid());
        assert!(grant_only.requires_v6());
        assert!(grant_only.validate().is_ok());

        let invalid_label = Modifier {
            granted_abilities: vec![GrantedAbility::TapActivated { label: " ".into() }],
            ..Modifier::default()
        };
        assert!(!invalid_label.is_valid());
        assert!(invalid_label.validate().is_err());

        let invalid_trigger = Modifier {
            granted_abilities: vec![GrantedAbility::Triggered {
                ability_id: " untrimmed ".into(),
                event: "attacks".into(),
                label: "Draw.".into(),
                body: None,
            }],
            ..Modifier::default()
        };
        assert!(!invalid_trigger.is_valid());
        assert!(invalid_trigger.validate().is_err());

        let duplicate_trigger = Modifier {
            granted_abilities: vec![triggered.clone(), triggered],
            ..Modifier::default()
        };
        assert!(!duplicate_trigger.is_valid());
        assert!(duplicate_trigger.validate().is_err());

        let stacked_wards = Modifier {
            granted_abilities: vec![
                GrantedAbility::WardGeneric { mana_cost: 2 },
                GrantedAbility::WardGeneric { mana_cost: 2 },
            ],
            ..Modifier::default()
        };
        assert!(stacked_wards.is_valid());
        assert!(stacked_wards.requires_v6());
        assert!(stacked_wards.validate().is_ok());
    }

    #[test]
    fn modifier_granted_abilities_journal_validation_and_projection() {
        use crate::game::state::SeatId;

        let (mut state, catalog) = test_state_and_catalog();
        let creature = insert_bf(&mut state, "91000000-0000-0000-0000-000000000001", SeatId(0));
        let granted = GrantedAbility::Triggered {
            ability_id: "card:granted:n1".into(),
            event: "attacks".into(),
            label: "Scry 1.".into(),
            body: None,
        };
        add_until_end_of_turn(
            &mut state,
            &catalog,
            creature,
            Modifier {
                granted_abilities: vec![granted.clone()],
                ..Modifier::default()
            },
        )
        .unwrap();
        assert!(state.continuous_effects[0].keyword_timestamp.is_some());
        validate_journal(&state, &catalog).unwrap();

        let card = state.object(creature).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources::collect(&state, &catalog).unwrap();
        let values = current_values(&state, card, &early, &sources).unwrap();
        assert_eq!(values.granted_abilities, vec![granted]);

        state.continuous_effects[0].keyword_timestamp = None;
        assert!(validate_journal(&state, &catalog).is_err());
    }

    #[test]
    fn station_symbols_apply_cumulative_thresholds_and_unlock_abilities() {
        use crate::game::artifacts::continuous::{StationSymbol, StationSymbols};
        use crate::game::artifacts::{ObjectPredicate, fixture_catalog_v6};
        use crate::game::state::{GameConfig, SeatId};

        let mut labship = test_card_def(
            "91000000-0000-0000-0000-000000000099",
            "Synthesizer Labship",
            CardType::Creature,
        );
        labship.abilities = vec![
            crate::game::artifacts::AbilityDefinition {
                id: format!("{}:fixture:spell", labship.id),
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
            crate::game::artifacts::AbilityDefinition {
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                id: format!("{}:station:symbols", labship.id),
                kind: AbilityKind::QualifiedContinuous {
                modifier: QualifiedContinuousModifier {
                    control_change: None,
                    base: ContinuousModifier {
                        recipients: RecipientBinding::SourceObject {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                ..ObjectPredicate::default()
                            },
                        },
                        modifier: Modifier::default(),
                    },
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
                    station_symbols: Some(StationSymbols {
                        symbols: vec![
                            StationSymbol {
                                minimum: 2,
                                power: None,
                                toughness: None,
                                keywords: Vec::new(),
                                semantic_keys: vec!["labship:unlock:2".into()],
                            },
                            StationSymbol {
                                minimum: 9,
                                power: Some(4),
                                toughness: Some(4),
                                keywords: vec![Keyword::Flying],
                                semantic_keys: vec!["labship:unlock:9".into()],
                            },
                        ],
                    }),
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        }];
        let catalog = fixture_catalog_v6(vec![labship.clone()]).unwrap();
        let mut state = State::empty(
            "station-symbols-test".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();
        let obj = insert_bf(&mut state, &labship.id, SeatId(0));

        // 0 charge counters: neither threshold active, base 2/2, no Flying.
        let card = state.object(obj).unwrap();
        assert!(!station_ability_active(card, &labship, "labship:unlock:2"));
        assert!(!station_ability_active(card, &labship, "labship:unlock:9"));
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources::collect(&state, &catalog).unwrap();
        let values = current_values(&state, card, &early, &sources).unwrap();
        assert_eq!((values.power, values.toughness), (Some(2), Some(2)));
        assert!(!values.keywords.contains(&Keyword::Flying));

        // 2 charge counters: unlock-only threshold active, stats/keywords unchanged.
        state.add_counters(obj, counter_name(CounterKind::Charge), 2).unwrap();
        let card = state.object(obj).unwrap();
        assert!(station_ability_active(card, &labship, "labship:unlock:2"));
        assert!(!station_ability_active(card, &labship, "labship:unlock:9"));
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources::collect(&state, &catalog).unwrap();
        let values = current_values(&state, card, &early, &sources).unwrap();
        assert_eq!((values.power, values.toughness), (Some(2), Some(2)));
        assert!(!values.keywords.contains(&Keyword::Flying));

        // 9 charge counters: both thresholds active cumulatively, base 4/4 + Flying.
        state.add_counters(obj, counter_name(CounterKind::Charge), 7).unwrap();
        let card = state.object(obj).unwrap();
        assert!(station_ability_active(card, &labship, "labship:unlock:2"));
        assert!(station_ability_active(card, &labship, "labship:unlock:9"));
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources::collect(&state, &catalog).unwrap();
        let values = current_values(&state, card, &early, &sources).unwrap();
        assert_eq!((values.power, values.toughness), (Some(4), Some(4)));
        assert!(values.keywords.contains(&Keyword::Flying));
    }

    #[test]
    fn class_level_scope_gates_abilities_cumulatively() {
        use crate::game::artifacts::{ObjectPredicate, fixture_catalog_v6};
        use crate::game::state::{GameConfig, SeatId};

        let mut class_def = test_card_def(
            "92000000-0000-0000-0000-000000000099",
            "Fixture Class",
            CardType::Enchantment,
        );
        class_def.subtypes = vec!["class".into()];
        let l2_id = format!("{}:static:l2", class_def.id);
        let l3_id = format!("{}:static:l3", class_def.id);
        let unscope_id = format!("{}:static:l1", class_def.id);
        class_def.abilities = vec![
            crate::game::artifacts::AbilityDefinition {
                id: format!("{}:fixture:spell", class_def.id),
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
            crate::game::artifacts::AbilityDefinition {
                id: format!("{}:scope:l2", class_def.id),
                kind: AbilityKind::ClassLevelScope {
                    minimum_level: 2,
                    child_ability_ids: vec![l2_id.clone()],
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
            crate::game::artifacts::AbilityDefinition {
                id: format!("{}:scope:l3", class_def.id),
                kind: AbilityKind::ClassLevelScope {
                    minimum_level: 3,
                    child_ability_ids: vec![l3_id.clone()],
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
            crate::game::artifacts::AbilityDefinition {
                id: unscope_id.clone(),
                kind: AbilityKind::Continuous {
                    modifier: ContinuousModifier {
                        recipients: RecipientBinding::Battlefield {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Creature],
                                ..ObjectPredicate::default()
                            },
                        },
                        modifier: Modifier {
                            toughness: 1,
                            ..Modifier::default()
                        },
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
            crate::game::artifacts::AbilityDefinition {
                id: l2_id.clone(),
                kind: AbilityKind::Continuous {
                    modifier: ContinuousModifier {
                        recipients: RecipientBinding::Battlefield {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Creature],
                                ..ObjectPredicate::default()
                            },
                        },
                        modifier: Modifier {
                            power: 1,
                            toughness: 0,
                            ..Modifier::default()
                        },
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
            crate::game::artifacts::AbilityDefinition {
                id: l3_id.clone(),
                kind: AbilityKind::Continuous {
                    modifier: ContinuousModifier {
                        recipients: RecipientBinding::Battlefield {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Creature],
                                ..ObjectPredicate::default()
                            },
                        },
                        modifier: Modifier {
                            power: 0,
                            toughness: 2,
                            ..Modifier::default()
                        },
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
        ];
        let creature = test_card_def(
            "92000000-0000-0000-0000-000000000098",
            "Fixture Student",
            CardType::Creature,
        );
        let catalog = fixture_catalog_v6(vec![creature.clone(), class_def.clone()]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            crate::game::state::Fixture {
                game_id: "class-level-scope-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: ["A", "B"].into_iter().map(|label| crate::game::state::FixturePlayer {
                    label: label.into(),
                    life: 40,
                }).collect(),
                cards: Vec::new(),
            },
        )
        .unwrap();
        let obj = insert_bf(&mut state, &class_def.id, SeatId(0));

        let student = insert_bf(&mut state, &creature.id, SeatId(0));
        let stats = |state: &State| {
            let facts = crate::game::layers::current_characteristics(state, &catalog, student)
                .unwrap().unwrap();
            (facts.power, facts.toughness)
        };

        // Uninitialized class_level defaults to level 1.
        let card = state.object(obj).unwrap();
        assert!(class_level_ability_active(card, &class_def, &unscope_id));
        assert!(!class_level_ability_active(card, &class_def, &l2_id));
        assert!(!class_level_ability_active(card, &class_def, &l3_id));
        assert_eq!(StaticSources::collect(&state, &catalog).unwrap().sources.len(), 1);
        assert_eq!(stats(&state), (Some(2), Some(3)));

        // Level 2 enables level 2 scope while keeping level 3 gated.
        state
            .commit_permanent_status_change(
                obj,
                crate::game::layers::PermanentStatusChange::SetClassLevel {
                    expected: None,
                    level: 2,
                },
            )
            .unwrap();
        let card = state.object(obj).unwrap();
        assert!(class_level_ability_active(card, &class_def, &unscope_id));
        assert!(class_level_ability_active(card, &class_def, &l2_id));
        assert!(!class_level_ability_active(card, &class_def, &l3_id));
        assert_eq!(StaticSources::collect(&state, &catalog).unwrap().sources.len(), 2);
        assert_eq!(stats(&state), (Some(3), Some(3)));

        // Level 3 enables both cumulatively.
        state
            .commit_permanent_status_change(
                obj,
                crate::game::layers::PermanentStatusChange::SetClassLevel {
                    expected: Some(2),
                    level: 3,
                },
            )
            .unwrap();
        let card = state.object(obj).unwrap();
        assert!(class_level_ability_active(card, &class_def, &unscope_id));
        assert!(class_level_ability_active(card, &class_def, &l2_id));
        assert!(class_level_ability_active(card, &class_def, &l3_id));
        assert_eq!(StaticSources::collect(&state, &catalog).unwrap().sources.len(), 3);
        assert_eq!(stats(&state), (Some(3), Some(5)));
    }

    #[test]
    fn station_spacecraft_becomes_creature_and_unlocks_activated_ability() {
        use crate::game::artifacts::continuous::{StationSymbol, StationSymbols};
        use crate::game::artifacts::{
            ActivationAccess, ActivationCost, ActivationRequirements, ActivationResult,
            ActivationSpec, ActivationTiming, ManaCost, ManaOutput, ObjectPredicate,
            fixture_ability, fixture_catalog_v6,
        };
        use crate::game::layers::activation_available;
        use crate::game::state::{GameConfig, SeatId};

        let mut rammer = test_card_def(
            "91000000-0000-0000-0000-000000000100",
            "Wedgelight Rammer Fixture",
            CardType::Artifact,
        );
        rammer.subtypes = vec!["spacecraft".into()];
        rammer.power = Some(3);
        rammer.toughness = Some(4);
        let act_key = format!("{}:act:9", rammer.id);
        rammer.abilities = vec![
            fixture_ability(
                format!("{}:fixture:spell", rammer.id),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            ),
            fixture_ability(
                act_key.clone(),
                AbilityKind::Activated {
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
                        result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                Vec::new(),
                Vec::new(),
            ),
            fixture_ability(
                format!("{}:station:symbols", rammer.id),
                AbilityKind::QualifiedContinuous {
                    modifier: QualifiedContinuousModifier {
                        control_change: None,
                        base: ContinuousModifier {
                            recipients: RecipientBinding::SourceObject {
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    ..ObjectPredicate::default()
                                },
                            },
                            modifier: Modifier::default(),
                        },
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
                        station_symbols: Some(StationSymbols {
                            symbols: vec![StationSymbol {
                                minimum: 9,
                                power: Some(3),
                                toughness: Some(4),
                                keywords: vec![Keyword::FirstStrike, Keyword::Flying],
                                semantic_keys: vec![act_key.clone()],
                            }],
                        }),
                    },
                },
                Vec::new(),
                Vec::new(),
            ),
        ];
        let catalog = fixture_catalog_v6(vec![rammer.clone()]).unwrap();
        let mut state = State::empty(
            "station-spacecraft-test".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();
        let obj = insert_bf(&mut state, &rammer.id, SeatId(0));

        // 0 charge counters: non-creature Artifact, no Flying/First Strike, ability locked.
        let card = state.object(obj).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources::collect(&state, &catalog).unwrap();
        let values = current_values(&state, card, &early, &sources).unwrap();
        assert!(!early.has_type(CardType::Creature));
        assert!(!values.keywords.contains(&Keyword::Flying));
        assert!(!values.keywords.contains(&Keyword::FirstStrike));
        assert!(!activation_available(&state, &catalog, obj, &act_key).unwrap());
        let read = crate::game::layers::CharacteristicRead::new(&state, &catalog);
        let facts = read.current(obj).unwrap().unwrap();
        assert!(!crate::game::layers::has_active_activated_tap_ability(
            &read, obj, &facts,
        ).unwrap());


        // 9 charge counters: Artifact Creature 3/4 with Flying & First Strike, ability unlocked.
        state
            .add_counters(obj, counter_name(CounterKind::Charge), 9)
            .unwrap();
        let card = state.object(obj).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources::collect(&state, &catalog).unwrap();
        let values = current_values(&state, card, &early, &sources).unwrap();
        assert!(early.has_type(CardType::Creature));
        assert_eq!((values.power, values.toughness), (Some(3), Some(4)));
        assert!(values.keywords.contains(&Keyword::Flying));
        assert!(values.keywords.contains(&Keyword::FirstStrike));
        assert!(activation_available(&state, &catalog, obj, &act_key).unwrap());
        let read = crate::game::layers::CharacteristicRead::new(&state, &catalog);
        let facts = read.current(obj).unwrap().unwrap();
        assert!(crate::game::layers::has_active_activated_tap_ability(
            &read, obj, &facts,
        ).unwrap());

    }

    #[test]
    fn station_gated_artifact_count_scales_the_animated_spacecraft_only() {
        use crate::game::artifacts::{ObjectPredicate, fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
        use crate::game::state::{GameConfig, SeatId};
        use serde_json::json;
        let a = SeatId(0);
        let b = SeatId(1);
        let mut ship = test_card_def("91000000-0000-0000-0000-000000000104",
            "Station count fixture", CardType::Artifact);
        ship.subtypes = vec!["spacecraft".into()];
        ship.power = Some(0);
        ship.toughness = Some(8);
        let stat_key = format!("{}:static:front:n2", ship.id);
        let source = |predicate| ContinuousModifier {
            recipients: RecipientBinding::SourceObject { predicate },
            modifier: Modifier::default(),
        };
        let modifier = |value| -> AbilityKind {
            AbilityKind::QualifiedContinuous { modifier: serde_json::from_value(value).unwrap() }
        };
        ship.abilities.push(fixture_ability(format!("{}:static:front:n1", ship.id), modifier(json!({
            "base": source(ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() }),
            "station_symbols": {"symbols":[{"minimum":12,"power":0,"toughness":8,"semantic_keys":[stat_key]}]},
        })), vec![], vec![]));
        ship.abilities.push(fixture_ability(stat_key, modifier(json!({
            "base": source(ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
            }),
            "quantity": QuantityModifier {
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Artifact],
                        controller: crate::game::artifacts::ControllerRelation::ContextController,
                        ..Default::default()
                    },
                },
                power_per: 1, toughness_per: 0,
            },
        })), vec![], vec![]));
        let artifact = test_card_def("91000000-0000-0000-0000-000000000105",
            "Counted artifact", CardType::Artifact);
        let catalog = fixture_catalog_v6(vec![ship.clone(),artifact.clone()]).unwrap();
        let mut state = State::empty("station-artifact-count".into(), 2, a, GameConfig::default(),
            [(String::from("A"),40),(String::from("B"),40)]).unwrap();
        let object = insert_bf(&mut state, &ship.id, a);
        let owned = insert_bf(&mut state, &artifact.id, a);
        insert_bf(&mut state, &artifact.id, b);
        let read = |state: &State| crate::game::layers::CharacteristicRead::new(state, &catalog)
            .current(object).unwrap().unwrap();
        state.add_counters(object, counter_name(CounterKind::Charge), 11).unwrap();
        assert!(!read(&state).has_type(CardType::Creature));
        state.add_counters(object, counter_name(CounterKind::Charge), 1).unwrap();
        assert_eq!((read(&state).power, read(&state).toughness), (Some(2),Some(8)));
        state.move_object(owned, Zone::Graveyard, None).unwrap();
        assert_eq!((read(&state).power, read(&state).toughness), (Some(1),Some(8)));
    }

    #[test]
    fn leveler_protection_qualities_follow_only_the_active_band() {
        use crate::game::artifacts::{ObjectPredicate, fixture_ability, fixture_catalog_v6};
        use crate::game::artifacts::protection::ProtectionQuality;
        use crate::game::state::{GameConfig, SeatId};
        use serde_json::json;
        let a = SeatId(0);
        let mut card = test_card_def("91000000-0000-0000-0000-000000000106",
            "Level protection fixture", CardType::Creature);
        let low = format!("{}:static:front:n2", card.id);
        let high = format!("{}:static:front:n3", card.id);
        let base = ContinuousModifier {
            recipients: RecipientBinding::SourceObject {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                },
            },
            modifier: Modifier::default(),
        };
        let make = |key, value| fixture_ability(key, AbilityKind::QualifiedContinuous {
            modifier: serde_json::from_value(value).unwrap(),
        }, vec![], vec![]);
        card.abilities.push(make(format!("{}:static:front:n1", card.id), json!({
            "base":base,
            "leveler_bands":{"bands":[
                {"minimum_level":3,"maximum_level":7,"power":4,"toughness":4,
                    "keywords":["protection"],"semantic_keys":[low]},
                {"minimum_level":8,"power":6,"toughness":6,
                    "keywords":["protection"],"semantic_keys":[high]}
            ]},
        })));
        card.abilities.push(make(low, json!({"base":base,"protection":[ProtectionQuality::Instant]})));
        card.abilities.push(make(high, json!({"base":base,"protection":[ProtectionQuality::Everything]})));
        let catalog = fixture_catalog_v6(vec![card.clone()]).unwrap();
        let mut state = State::empty("leveler-protection".into(), 3, a, GameConfig::default(),
            [(String::from("A"),40),(String::from("B"),40)]).unwrap();
        let object = insert_bf(&mut state, &card.id, a);
        let read = |state: &State| crate::game::layers::CharacteristicRead::new(state, &catalog)
            .current(object).unwrap().unwrap().protection;
        assert!(read(&state).is_empty());
        state.add_counters(object, counter_name(CounterKind::Level), 3).unwrap();
        assert_eq!(read(&state), [ProtectionQuality::Instant]);
        state.add_counters(object, counter_name(CounterKind::Level), 5).unwrap();
        assert_eq!(read(&state), [ProtectionQuality::Everything]);
    }

    #[test]
    fn current_values_applies_timed_switch_pt_in_layer_7d() {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::state::{GameConfig, SeatId};

        let def = test_card_def(
            "91000000-0000-0000-0000-000000000100",
            "Switch Test Creature",
            CardType::Creature,
        );
        let catalog = fixture_catalog_v6(vec![def.clone()]).unwrap();
        let mut state = State::empty(
            "switch-pt-layer7d-test".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();
        let obj = insert_bf(&mut state, &def.id, SeatId(0));
        let turn = state.turn_sequence();

        // Layer 7b: set base power/toughness to 1/4.
        state.continuous_effects.push(TimedModifier {
            base_power: Some(1),
            base_toughness: Some(4),
            ..TimedModifier::empty_at(obj, turn)
        });
        // Layer 7c: modify power/toughness by +2/+0 -> 3/4 before Layer 7d.
        state.continuous_effects.push(TimedModifier {
            modifier: Modifier {
                power: 2,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
            ..TimedModifier::empty_at(obj, turn)
        });
        // Layer 7d: single switch swaps 3/4 -> 4/3 (strictly after 7b and 7c).
        state.continuous_effects.push(TimedModifier {
            switch_pt: true,
            ..TimedModifier::empty_at(obj, turn)
        });

        let card = state.object(obj).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources::collect(&state, &catalog).unwrap();
        let values = current_values(&state, card, &early, &sources).unwrap();
        assert_eq!((values.power, values.toughness), (Some(4), Some(3)));

        // Second switch cancels back to 3/4.
        state.continuous_effects.push(TimedModifier {
            switch_pt: true,
            ..TimedModifier::empty_at(obj, turn)
        });

        let card = state.object(obj).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources::collect(&state, &catalog).unwrap();
        let values = current_values(&state, card, &early, &sources).unwrap();
        assert_eq!((values.power, values.toughness), (Some(3), Some(4)));
    }

    #[test]
    fn add_copy_values_applies_in_layer_1a_and_expires_at_end_of_turn() {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::state::{GameConfig, SeatId};

        let def = test_card_def(
            "91000000-0000-0000-0000-000000000101",
            "Copy Target Creature",
            CardType::Creature,
        );
        let catalog = fixture_catalog_v6(vec![def.clone()]).unwrap();
        let mut state = State::empty(
            "copy-values-layer1a-test".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();
        let obj = insert_bf(&mut state, &def.id, SeatId(0));

        // Empty recipients returns Ok(false) without pushing an effect.
        let copy = CopyValues {
            name: Some("Clone Model".to_owned()),
            card_types: Some(vec![CardType::Creature]),
            power: Some(Some(5)),
            toughness: Some(Some(3)),
            keywords: Some(vec![Keyword::Flying]),
            ..CopyValues::default()
        };
        assert!(
            !add_copy_values_for_duration(
                &mut state,
                &catalog,
                &[],
                copy.clone(),
                Duration::UntilEndOfTurn,
            )
            .unwrap()
        );
        assert!(state.continuous_effects.is_empty());

        // Apply Layer 1a CopyValues (5/3 Flying) until end of turn.
        assert!(
            add_copy_values_for_duration(
                &mut state,
                &catalog,
                &[obj],
                copy,
                Duration::UntilEndOfTurn,
            )
            .unwrap()
        );
        validate_journal(&state, &catalog).unwrap();

        // Verify Layer 1a sets base 5/3 + Flying before Layers 7b/7c/7d.
        {
            let card = state.object(obj).unwrap();
            let early = early_facts(&state, &catalog, card).unwrap();
            let sources = StaticSources::collect(&state, &catalog).unwrap();
            let values = current_values(&state, card, &early, &sources).unwrap();
            assert_eq!((values.power, values.toughness), (Some(5), Some(3)));
            assert!(values.keywords.contains(&Keyword::Flying));
        }

        // Layer 7b base override and Layer 7c modifier apply strictly after Layer 1a.
        let turn = state.turn_sequence();
        state.continuous_effects.push(TimedModifier {
            base_power: Some(1),
            base_toughness: Some(4),
            ..TimedModifier::empty_at(obj, turn)
        });
        state.continuous_effects.push(TimedModifier {
            modifier: Modifier {
                power: 2,
                toughness: 1,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
            ..TimedModifier::empty_at(obj, turn)
        });
        {
            let card = state.object(obj).unwrap();
            let early = early_facts(&state, &catalog, card).unwrap();
            let sources = StaticSources::collect(&state, &catalog).unwrap();
            let values = current_values(&state, card, &early, &sources).unwrap();
            assert_eq!((values.power, values.toughness), (Some(3), Some(5)));
            assert!(values.keywords.contains(&Keyword::Flying));
        }

        // Cleanup expires Duration::UntilEndOfTurn effects, restoring printed 2/2 with no Flying.
        expire_end_of_turn(&mut state);
        assert!(state.continuous_effects.is_empty());
        let card = state.object(obj).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources::collect(&state, &catalog).unwrap();
        let values = current_values(&state, card, &early, &sources).unwrap();
        assert_eq!((values.power, values.toughness), (Some(2), Some(2)));
        assert!(!values.keywords.contains(&Keyword::Flying));
    }

    #[test]
    fn added_card_types_with_optional_modifier_validates_and_expires() {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::state::{GameConfig, SeatId};

        let def = test_card_def(
            "91000000-0000-0000-0000-000000000102",
            "Artifact Target Creature",
            CardType::Creature,
        );
        let catalog = fixture_catalog_v6(vec![def.clone()]).unwrap();
        let mut state = State::empty(
            "added-card-types-modifier-test".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();
        let obj = insert_bf(&mut state, &def.id, SeatId(0));

        let before = crate::game::layers::current_characteristics(&state, &catalog, obj)
            .unwrap().unwrap();
        set_source_characteristics_until_end_of_turn(
            &mut state, &catalog, obj, Some(0), None, None, None, None, vec![], false, false, false,
        ).unwrap();
        let changed = crate::game::layers::current_characteristics(&state, &catalog, obj)
            .unwrap().unwrap();
        assert_eq!((changed.power, changed.toughness), (Some(0), before.toughness));
        validate_journal(&state, &catalog).unwrap();
        state.continuous_effects[0].base_power = Some(2);
        assert!(validate_journal(&state, &catalog).is_err());
        expire_end_of_turn(&mut state);
        assert_eq!(crate::game::layers::current_characteristics(&state, &catalog, obj)
            .unwrap().unwrap().power, before.power);

        // Additive card type until end of turn (e.g. Liquimetal Coating / Argent Mutation).
        assert!(
            set_source_characteristics_until_end_of_turn(
                &mut state,
                &catalog,
                obj,
                None,
                None,
                Some(vec![CardType::Artifact]),
                None,
                None,
                Vec::new(),
                true,
                false,
                false,
            )
            .unwrap()
        );
        validate_journal(&state, &catalog).unwrap();
        assert!(state.continuous_effects[0].retain_types);

        // Combined +1/+0 modifier with additive Artifact type (e.g. Thran Forge).
        let turn = state.turn_sequence();
        state.continuous_effects.push(TimedModifier {
            duration: Duration::UntilEndOfTurn,
            added_card_types: vec![CardType::Artifact],
            retain_types: true,
            modifier: Modifier {
                power: 1,
                toughness: 0,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            },
            ..TimedModifier::empty_at(obj, turn)
        });
        validate_journal(&state, &catalog).unwrap();

        // Invalid modifier alongside added_card_types must still be rejected.
        state.continuous_effects[1]
            .modifier
            .keywords
            .extend([Keyword::Flying, Keyword::Flying]);
        assert!(validate_journal(&state, &catalog).is_err());
        state.continuous_effects[1].modifier.keywords.clear();

        // Cleanup expires Duration::UntilEndOfTurn effects cleanly.
        expire_end_of_turn(&mut state);
        assert!(state.continuous_effects.is_empty());
    }
    #[test]
    fn graveyard_continuous_brawn_grants_trample_only_from_graveyard_with_forest() {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::artifacts::object_predicate::ObjectPredicate;
        use crate::game::artifacts::quantity::{
            ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
        };
        use crate::game::state::{GameConfig, SeatId};

        let mut brawn = test_card_def(
            "00876e98-d062-4a12-85e6-86a2b20cf867",
            "Brawn",
            CardType::Creature,
        );
        brawn.abilities.push(crate::game::artifacts::AbilityDefinition {
            id: format!("{}:static:front:n2", brawn.id),
            kind: AbilityKind::GraveyardContinuous {
                modifier: QualifiedContinuousModifier {
                    base: ContinuousModifier {
                        recipients: RecipientBinding::Battlefield {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: ControllerRelation::ContextController,
                                types_all: vec![CardType::Creature],
                                ..ObjectPredicate::default()
                            },
                        },
                        modifier: Modifier {
                            power: 0,
                            toughness: 0,
                            keywords: vec![Keyword::Trample],
                            remove_keywords: Vec::new(),
                            protection: Vec::new(),
                            granted_abilities: Vec::new(),
                        },
                    },
                    condition: Some(PublicCondition::QuantityAtLeast {
                        subject: ConditionSubject::Source,
                        quantity: QueryQuantity {
                            domain: QueryDomain::Battlefield,
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: ControllerRelation::ContextController,
                                types_all: vec![CardType::Land],
                                subtypes_all: vec!["forest".into()],
                                ..ObjectPredicate::default()
                            },
                            reduction: QueryReduction::Count,
                        },
                        minimum: 1,
                    }),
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
        let bear = test_card_def(
            "91000000-0000-0000-0000-000000000201",
            "Runeclaw Bear",
            CardType::Creature,
        );
        let mut forest = test_card_def(
            "91000000-0000-0000-0000-000000000202",
            "Forest",
            CardType::Land,
        );
        forest.subtypes = vec!["forest".into()];
        let catalog = fixture_catalog_v6(vec![brawn.clone(), bear.clone(), forest.clone()]).unwrap();
        let mut state = State::empty(
            "graveyard-brawn-test".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();

        let my_bear = insert_bf(&mut state, &bear.id, SeatId(0));
        let opp_bear = insert_bf(&mut state, &bear.id, SeatId(1));
        let brawn_bf = insert_bf(&mut state, &brawn.id, SeatId(0));
        let forest_ref = insert_bf(&mut state, &forest.id, SeatId(0));

        // On the battlefield, Brawn's graveyard-only ability does not apply.
        let sources = StaticSources::collect(&state, &catalog).unwrap();
        let my_card = state.object(my_bear).unwrap();
        let my_early = early_facts(&state, &catalog, my_card).unwrap();
        let vals = current_values(&state, my_card, &my_early, &sources).unwrap();
        assert!(!vals.keywords.contains(&Keyword::Trample));

        // In graveyard WITH a Forest: owner's creature gets trample, opponent's does not.
        let brawn_gy = state.move_object(brawn_bf, Zone::Graveyard, None).unwrap();
        let sources = StaticSources::collect(&state, &catalog).unwrap();
        let my_card = state.object(my_bear).unwrap();
        let my_early = early_facts(&state, &catalog, my_card).unwrap();
        let vals = current_values(&state, my_card, &my_early, &sources).unwrap();
        assert!(vals.keywords.contains(&Keyword::Trample));

        let opp_card = state.object(opp_bear).unwrap();
        let opp_early = early_facts(&state, &catalog, opp_card).unwrap();
        let opp_vals = current_values(&state, opp_card, &opp_early, &sources).unwrap();
        assert!(!opp_vals.keywords.contains(&Keyword::Trample));

        // Removing the Forest turns the grant off.
        state.move_object(forest_ref, Zone::Exile, None).unwrap();
        let sources = StaticSources::collect(&state, &catalog).unwrap();
        let my_card = state.object(my_bear).unwrap();
        let my_early = early_facts(&state, &catalog, my_card).unwrap();
        let vals = current_values(&state, my_card, &my_early, &sources).unwrap();
        assert!(!vals.keywords.contains(&Keyword::Trample));

        // Restore a Forest, then exile Brawn: grant stops immediately.
        let _forest2 = insert_bf(&mut state, &forest.id, SeatId(0));
        state.move_object(brawn_gy, Zone::Exile, None).unwrap();
        let sources = StaticSources::collect(&state, &catalog).unwrap();
        let my_card = state.object(my_bear).unwrap();
        let my_early = early_facts(&state, &catalog, my_card).unwrap();
        let vals = current_values(&state, my_card, &my_early, &sources).unwrap();
        assert!(!vals.keywords.contains(&Keyword::Trample));
    }

    #[test]
    fn graveyard_continuous_riftstone_portal_grants_mana_tap_to_owner_lands() {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::artifacts::object_predicate::ObjectPredicate;
        use crate::game::state::{FixtureCard, GameConfig, ObjectKind, SeatId};

        let mana_grant = GrantedAbility::ActivatedManaTap {
            colors: vec![ManaColor::Green, ManaColor::White],
        };
        let mut portal = test_card_def(
            "8d7e05ba-5406-4d5e-bb8f-a4a6f3b0eaa7",
            "Riftstone Portal",
            CardType::Land,
        );
        portal.abilities = vec![crate::game::artifacts::AbilityDefinition {
            id: format!("{}:static:front:n2", portal.id),
            kind: AbilityKind::GraveyardContinuous {
                modifier: QualifiedContinuousModifier {
                    base: ContinuousModifier {
                        recipients: RecipientBinding::Battlefield {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: ControllerRelation::ContextController,
                                types_all: vec![CardType::Land],
                                ..ObjectPredicate::default()
                            },
                        },
                        modifier: Modifier::default(),
                    },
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
                    granted_abilities: vec![mana_grant.clone()],
                    all_creature_types: false,
                    leveler_bands: None,
                    station_symbols: None,
                    control_change: None,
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
        let wastes = test_card_def(
            "91000000-0000-0000-0000-000000000203",
            "Wastes",
            CardType::Land,
        );
        let catalog = fixture_catalog_v6(vec![portal.clone(), wastes.clone()]).unwrap();
        let mut state = State::empty(
            "graveyard-riftstone-test".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();

        let my_land = insert_bf(&mut state, &wastes.id, SeatId(0));
        let opp_land = insert_bf(&mut state, &wastes.id, SeatId(1));
        let portal_gy = state
            .insert_card(
                FixtureCard {
                    definition: portal.id.clone(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();
        // Simulate stale controller state: CR 109.5 still uses owner (SeatId(0)).
        state.object_mut(portal_gy).unwrap().controller = SeatId(1);

        let sources = StaticSources::collect(&state, &catalog).unwrap();
        let my_card = state.object(my_land).unwrap();
        let my_early = early_facts(&state, &catalog, my_card).unwrap();
        let my_vals = current_values(&state, my_card, &my_early, &sources).unwrap();
        assert!(my_vals.granted_abilities.contains(&mana_grant));

        let opp_card = state.object(opp_land).unwrap();
        let opp_early = early_facts(&state, &catalog, opp_card).unwrap();
        let opp_vals = current_values(&state, opp_card, &opp_early, &sources).unwrap();
        assert!(!opp_vals.granted_abilities.contains(&mana_grant));

        state.move_object(portal_gy, Zone::Exile, None).unwrap();
        let sources = StaticSources::collect(&state, &catalog).unwrap();
        let my_card = state.object(my_land).unwrap();
        let my_early = early_facts(&state, &catalog, my_card).unwrap();
        let my_vals = current_values(&state, my_card, &my_early, &sources).unwrap();
        assert!(!my_vals.granted_abilities.contains(&mana_grant));
    }

    #[test]
    fn single_axis_persistent_base_characteristic_layers_and_phased_rejection() {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::state::{GameConfig, SeatId};

        let mut def = test_card_def(
            "91000000-0000-0000-0000-000000000199",
            "Tree Fixture",
            CardType::Creature,
        );
        def.power = Some(0);
        def.toughness = Some(13);
        let catalog = fixture_catalog_v6(vec![def.clone()]).unwrap();
        let mut state = State::empty(
            "single-axis-base-char-test".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 20)],
        )
        .unwrap();
        let obj = insert_bf(&mut state, &def.id, SeatId(0));

        // +1/+1 counter makes printed 0/13 into 1/14.
        state
            .object_mut(obj)
            .unwrap()
            .counters
            .insert(String::from("+1/+1"), 1);

        // Tree of Perdition sets base toughness only to 20 -> 1/21 (power untouched).
        assert!(
            set_base_characteristic_persistent(&mut state, &catalog, obj, None, Some(20)).unwrap()
        );
        validate_journal(&state, &catalog).unwrap();
        let facts = super::super::current_characteristics(&state, &catalog, obj)
            .unwrap()
            .unwrap();
        assert_eq!((facts.power, facts.toughness), (Some(1), Some(21)));

        // Survives end-of-turn cleanup because duration is Duration::ZoneObject.
        expire_end_of_turn(&mut state);
        let facts = super::super::current_characteristics(&state, &catalog, obj)
            .unwrap()
            .unwrap();
        assert_eq!((facts.power, facts.toughness), (Some(1), Some(21)));

        // Evra sets base power only to 40 -> 41/21 (toughness untouched).
        assert!(
            set_base_characteristic_persistent(&mut state, &catalog, obj, Some(40), None).unwrap()
        );
        validate_journal(&state, &catalog).unwrap();
        let facts = super::super::current_characteristics(&state, &catalog, obj)
            .unwrap()
            .unwrap();
        assert_eq!((facts.power, facts.toughness), (Some(41), Some(21)));

        // Reject both-Some, both-None, and phased-out recipients.
        assert!(
            set_base_characteristic_persistent(&mut state, &catalog, obj, Some(5), Some(5)).is_err()
        );
        assert!(
            set_base_characteristic_persistent(&mut state, &catalog, obj, None, None).is_err()
        );
        state.object_mut(obj).unwrap().phased_out = true;
        assert!(
            set_base_characteristic_persistent(&mut state, &catalog, obj, None, Some(10)).is_err()
        );
    }

    #[test]
    fn persistent_source_animation_replaces_or_retains_types_and_survives_cleanup() {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::state::{GameConfig, SeatId};

        // Opal Champion shape: Enchantment -> 3/3 Knight Creature with First Strike (replaces types).
        let opal_def = test_card_def(
            "91000000-0000-0000-0000-000000000103",
            "Opal Champion Fixture",
            CardType::Enchantment,
        );
        // Stalking Stones shape: Land -> 3/3 Elemental Artifact Creature (retains Land).
        let mut stones_def = test_card_def(
            "91000000-0000-0000-0000-000000000104",
            "Stalking Stones Fixture",
            CardType::Land,
        );
        stones_def.subtypes = vec![String::from("desert")];
        let catalog = fixture_catalog_v6(vec![opal_def.clone(), stones_def.clone()]).unwrap();
        let mut state = State::empty(
            "persistent-source-animation-test".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [(String::from("A"), 40), (String::from("B"), 40)],
        )
        .unwrap();
        let opal = insert_bf(&mut state, &opal_def.id, SeatId(0));
        let stones = insert_bf(&mut state, &stones_def.id, SeatId(0));

        assert!(
            set_source_characteristics_for_duration(
                &mut state,
                &catalog,
                opal,
                Some(3),
                Some(3),
                Some(vec![CardType::Creature]),
                None,
                Some(vec![String::from("knight")]),
                vec![Keyword::FirstStrike],
                false,
                false,
                false,
                Duration::ZoneObject,
            )
            .unwrap()
        );
        assert!(
            set_source_characteristics_for_duration(
                &mut state,
                &catalog,
                stones,
                Some(3),
                Some(3),
                Some(vec![CardType::Artifact, CardType::Creature]),
                None,
                Some(vec![String::from("elemental")]),
                Vec::new(),
                true,
                true,
                false,
                Duration::ZoneObject,
            )
            .unwrap()
        );
        validate_journal(&state, &catalog).unwrap();

        // Unsupported duration fails closed.
        assert!(
            set_source_characteristics_for_duration(
                &mut state,
                &catalog,
                opal,
                Some(1),
                Some(1),
                Some(vec![CardType::Creature]),
                None,
                None,
                Vec::new(),
                false,
                false,
                false,
                Duration::UntilEndOfCombat,
            )
            .is_err()
        );

        // End-of-turn cleanup must NOT expire Duration::ZoneObject animations.
        expire_end_of_turn(&mut state);
        assert_eq!(state.continuous_effects.len(), 2);

        let sources = StaticSources::collect(&state, &catalog).unwrap();
        let opal_card = state.object(opal).unwrap();
        let opal_early = early_facts(&state, &catalog, opal_card).unwrap();
        assert_eq!(opal_early.types.as_ref(), &[CardType::Creature]);
        assert_eq!(opal_early.subtypes.as_ref(), &[String::from("knight")]);
        let opal_values = current_values(&state, opal_card, &opal_early, &sources).unwrap();
        assert_eq!((opal_values.power, opal_values.toughness), (Some(3), Some(3)));
        assert!(opal_values.keywords.contains(&Keyword::FirstStrike));

        let stones_card = state.object(stones).unwrap();
        let stones_early = early_facts(&state, &catalog, stones_card).unwrap();
        assert!(stones_early.types.contains(&CardType::Land));
        assert!(stones_early.types.contains(&CardType::Artifact));
        assert!(stones_early.types.contains(&CardType::Creature));
        assert!(stones_early.subtypes.contains(&String::from("desert")));
        assert!(stones_early.subtypes.contains(&String::from("elemental")));
        let stones_values = current_values(&state, stones_card, &stones_early, &sources).unwrap();
        assert_eq!((stones_values.power, stones_values.toughness), (Some(3), Some(3)));
        assert!(stones_values.keywords.is_empty());
    }
}
