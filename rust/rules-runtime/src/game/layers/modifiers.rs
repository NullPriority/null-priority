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
use crate::game::artifacts::{
    AbilityKind, CardDefinition, CardType, Catalog, ContinuousModifier, ControllerRelation,
    CounterKind, Keyword, ManaColor,
};
use crate::game::attachments::current_object_attachment;
use crate::game::combat::{BandQuality, declaration_rules::DeclarationRestriction};
use crate::game::events::counter_name;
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
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(super) keyword_loss: Vec<Keyword>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(super) added_card_types: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(super) added_subtypes: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) base_power: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) base_toughness: Option<i32>,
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
            added_card_types: Vec::new(),
            added_subtypes: Vec::new(),
            base_power: None,
            base_toughness: None,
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
                if !leveler_ability_active(source, owner, &ability.id) {
                    continue;
                }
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
    for ability in &owner.abilities {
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
    pub(super) fn printed(printed: Option<&CardDefinition>) -> Self {
        let keywords = printed.map_or_else(Vec::new, |printed| printed.keywords.clone());
        let toxic_value = count_toxic_keywords(&keywords);
        Self {
            power: printed.and_then(|printed| printed.power),
            toughness: printed.and_then(|printed| printed.toughness),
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
    stats: Stats,
    keywords: Vec<Keyword>,
    protection: Vec<ProtectionQuality>,
    hexproof_from: Vec<ManaColor>,
    hexproof_from_qualities: Vec<HexproofQuality>,
    granted_abilities: Vec<GrantedAbility>,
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

    fn apply_protection(&mut self, qualities: &[ProtectionQuality]) {
        for quality in qualities {
            if !self.protection.contains(quality) {
                self.protection.push(quality.clone());
            }
        }
    }

    fn apply_declaration_rule(&mut self, rule: &DeclarationRestriction) {
        if !self.declaration_rules.contains(rule) {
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
        | GrantedAbility::WardSacrificePermanent => Some(Keyword::Ward),
        GrantedAbility::ActivatedManaTap { .. }
        | GrantedAbility::TapActivated { .. }
        | GrantedAbility::Triggered { .. } => None,
    }
}

fn recipient_quantity_stat_deltas(
    state: &State,
    catalog: &Catalog,
    card: &Card,
    early: &EarlyFacts<'_>,
    modifier: &RecipientQuantityModifier,
    context: MatchContext,
) -> Result<(i32, i32), Error> {
    let raw_count: u64 = match &modifier.kind {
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
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "recipient creature type count requires a finite creature subtype set",
                ));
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
        | RecipientBinding::BattlefieldOfChosenColor { .. } => true,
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
    if !active.base().modifier.keywords.is_empty() {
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
    source: &'a Card,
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
    source: &'e Card,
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
        controller: source.controller,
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
                sources.catalog,
                card,
                early,
                recipient_quantity,
                context,
            )?;
            values.adjust_stats(opcode, i64::from(power), i64::from(toughness))?;
        }
        if early.ability_loss_at.is_none_or(|loss| timestamp >= loss) {
            values.apply_protection(&qualified.protection);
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
                if let GrantedAbility::Toxic { value } = granted {
                    values.granted_toxic = values.granted_toxic.saturating_add(*value);
                }
                push_unique(&mut values.granted_abilities, granted.clone());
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
    if let Some(edits) = keyword_edits {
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
                controller: entry.source.controller,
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
                controller: entry.source.controller,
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
            controller: entry.source.controller,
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
    let base = base_values(state, sources.catalog, card, early, card.controller)?;
    let opcode = stat_operations::operation_code("modify_power_toughness")
        .ok_or_else(|| Error::new(ErrorCode::InvalidState, "missing layer-seven operation"))?;
    let mut values = AdditiveValues {
        stats: (base.power.map(i64::from), base.toughness.map(i64::from)),
        keywords: base.keywords,
        protection: base.protection,
        hexproof_from: base.hexproof_from,
        hexproof_from_qualities: base.hexproof_from_qualities,
        granted_abilities: base.granted_abilities,
        granted_toxic: 0,
        declaration_rules: base.declaration_rules,
        band_qualities: base.band_qualities,
    };
    let earlier = PredicateFacts::before_modifiers(card, early);
    let timed = || {
        state
            .continuous_effects
            .iter()
            .filter(|effect| effect.target == card.reference())
    };
    let mut keyword_edits = (early.ability_loss_at.is_some()
        || !early.removed_keywords.is_empty()
        || timed().any(|effect| !effect.keyword_loss.is_empty()))
    .then(Vec::new);
    if let Some(edits) = &mut keyword_edits {
        for &(timestamp, keywords) in &early.removed_keywords {
            edits.push(StampedKeywordEdit {
                timestamp,
                edit: KeywordEdit::Remove(keywords),
            });
        }
    }
    // CR 711: Leveler bands set Layer 7b base P/T (before counters and Layer 7c)
    // and grant Layer 6 keywords when the active level-counter striation matches.
    for &(source, active) in &sources.sources {
        let StaticEffect::Qualified(qualified) = active else {
            continue;
        };
        let Some(bands) = &qualified.leveler_bands else {
            continue;
        };
        if source.reference() != card.reference() {
            continue;
        }
        if early
            .ability_loss_at
            .is_some_and(|loss| source.timestamp < loss)
        {
            continue;
        }
        let level_count = card
            .counters
            .get(counter_name(CounterKind::Level))
            .copied()
            .unwrap_or(0);
        if let Some(band) = bands.active_band(level_count) {
            if early.has_type(CardType::Creature) && early.base_override.is_none() {
                values.stats = (Some(i64::from(band.power)), Some(i64::from(band.toughness)));
            }
            if !band.keywords.is_empty() {
                if let Some(edits) = &mut keyword_edits {
                    edits.push(StampedKeywordEdit {
                        timestamp: source.timestamp,
                        edit: KeywordEdit::Grant(&band.keywords),
                    });
                } else {
                    grant_keywords(&mut values.keywords, &band.keywords);
                }
            }
        }
    }
    // CR 613.4b: Resolution-time Layer 7b base P/T overrides apply before
    // counters and Layer 7c modifiers.
    for effect in timed() {
        if let (Some(base_power), Some(base_toughness)) = (effect.base_power, effect.base_toughness)
        {
            if duration_survived_cleanup(effect.duration, effect.applied_turn, state.turn_sequence())
                && (effect.duration.expires_on_turn_end()
                    || effect.duration.expires_on_end_of_next_turn())
            {
                return Err(turn_duration_error());
            }
            if early.has_type(CardType::Creature) {
                values.stats = (Some(i64::from(base_power)), Some(i64::from(base_toughness)));
            }
        }
    }
    let counter_delta = i64::from(*card.counters.get("+1/+1").unwrap_or(&0))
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
        target,
        duration: Duration::ZoneObject,
        applied_turn,
        modifier,
        declaration_rule: None,
        keyword_timestamp,
        keyword_loss: Vec::new(),
        added_card_types: Vec::new(),
        added_subtypes: Vec::new(),
        base_power: None,
        base_toughness: None,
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
    state.continuous_effects.push(TimedModifier {
        duration: Duration::UntilEndOfTurn,
        base_power: Some(base_power),
        base_toughness: Some(base_toughness),
        ..TimedModifier::empty_at(target, applied_turn)
    });
    Ok(true)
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
            added_card_types: Vec::new(),
            added_subtypes: Vec::new(),
            base_power: None,
            base_toughness: None,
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

fn valid_added_card_types(types: &[CardType]) -> bool {
    !types.is_empty()
        && types
            .iter()
            .enumerate()
            .all(|(index, card_type)| !types[..index].contains(card_type))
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
                    && effect.added_card_types.is_empty()
                    && effect.added_subtypes.is_empty()
                    && effect.base_power.is_none()
                    && effect.base_toughness.is_none()
                    && effect.modifier.is_empty()
                    && rule.validate(catalog.schema_version()).is_ok()
            }
            None if !effect.keyword_loss.is_empty() => {
                effect.added_card_types.is_empty()
                    && effect.added_subtypes.is_empty()
                    && effect.base_power.is_none()
                    && effect.base_toughness.is_none()
                    && effect.modifier.is_empty()
                    && valid_keyword_loss(&effect.keyword_loss)
            }
            None if !effect.added_card_types.is_empty() => {
                catalog.schema_version() >= 6
                    && effect.added_subtypes.is_empty()
                    && effect.base_power.is_none()
                    && effect.base_toughness.is_none()
                    && effect.modifier.is_empty()
                    && valid_added_card_types(&effect.added_card_types)
            }
            None if !effect.added_subtypes.is_empty() => {
                catalog.schema_version() >= 6
                    && effect.duration == Duration::ZoneObject
                    && effect.base_power.is_none()
                    && effect.base_toughness.is_none()
                    && effect.modifier.is_empty()
                    && valid_added_subtypes(&effect.added_subtypes)
            }
            None if effect.base_power.is_some() || effect.base_toughness.is_some() => {
                catalog.schema_version() >= 6
                    && effect.duration == Duration::UntilEndOfTurn
                    && effect.base_power.is_some()
                    && effect.base_toughness.is_some()
                    && effect.modifier.is_empty()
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
        CardDefinition {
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
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![crate::game::artifacts::AbilityDefinition {
                id: format!("{id}:fixture:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                target_groups: Vec::new(),
            }],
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

        // Unbounded Changeling creature-type count fails closed with UnsupportedCapability.
        let mut early = early_facts(&state, &catalog, card).unwrap();
        early.all_creature_types = true;
        let err = recipient_quantity_stat_deltas(
            &state,
            &catalog,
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
        .unwrap_err();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);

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
            },
        };
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![(card, StaticEffect::Fixed(&completed_mod))],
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
            },
        };
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![(card, StaticEffect::Fixed(&non_battlefield_completed))],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let err = current_values(&state, card, &early, &sources).err().unwrap();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);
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
            },
        };

        // Without flying: -2/-0 applies (2/2 -> 0/2).
        let card = state.object(creature).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![
                (state.object(shift_src).unwrap(), StaticEffect::Fixed(&with_flying)),
                (
                    state.object(shift_src).unwrap(),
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
                (state.object(shift_src).unwrap(), StaticEffect::Fixed(&with_flying)),
                (
                    state.object(shift_src).unwrap(),
                    StaticEffect::Fixed(&without_flying),
                ),
                (state.object(grant_src).unwrap(), StaticEffect::Fixed(&grant_flying)),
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
            },
        )
        .unwrap();
        let card = state.object(creature).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![
                (state.object(shift_src).unwrap(), StaticEffect::Fixed(&with_flying)),
                (
                    state.object(shift_src).unwrap(),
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
                (state.object(shift_src).unwrap(), StaticEffect::Fixed(&with_flying)),
                (
                    state.object(shift_src).unwrap(),
                    StaticEffect::Fixed(&without_flying),
                ),
                (state.object(grant_src).unwrap(), StaticEffect::Fixed(&grant_flying)),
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
            },
        };

        // Poison < 3 with toxic: no lifelink.
        let card = state.object(creature).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![
                (state.object(hive_src).unwrap(), StaticEffect::Qualified(&hive)),
                (state.object(toxic_src).unwrap(), StaticEffect::Fixed(&grant_toxic)),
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
            sources: vec![(state.object(hive_src).unwrap(), StaticEffect::Qualified(&hive))],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let res = current_values(&state, card, &early, &sources_no_toxic).unwrap();
        assert!(!res.keywords.contains(&Keyword::Lifelink));

        // Poison >= 3 with toxic: grants lifelink.
        let sources_with_toxic = StaticSources {
            catalog: &catalog,
            sources: vec![
                (state.object(hive_src).unwrap(), StaticEffect::Qualified(&hive)),
                (state.object(toxic_src).unwrap(), StaticEffect::Fixed(&grant_toxic)),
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
            },
        };

        // At 3/3 (2/2 + one +1/+1 counter): neither applies.
        state.add_counters(creature, "+1/+1", 1).unwrap();
        let card = state.object(creature).unwrap();
        let early = early_facts(&state, &catalog, card).unwrap();
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![
                (state.object(src).unwrap(), StaticEffect::Qualified(&troll)),
                (state.object(src).unwrap(), StaticEffect::Fixed(&power_buff)),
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
                (state.object(src).unwrap(), StaticEffect::Qualified(&troll)),
                (state.object(src).unwrap(), StaticEffect::Fixed(&power_buff)),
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
            },
        };
        let sources_cross = StaticSources {
            catalog: &catalog,
            sources: vec![
                (state.object(src).unwrap(), StaticEffect::Fixed(&with_flying)),
                (state.object(src).unwrap(), StaticEffect::Fixed(&without_flying)),
                (state.object(src).unwrap(), StaticEffect::Fixed(&power_flying)),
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
            },
        };
        let card2 = state2.object(c2).unwrap();
        let early2 = early_facts(&state2, &catalog2, card2).unwrap();
        let sources2 = StaticSources {
            catalog: &catalog2,
            sources: vec![
                (state2.object(s2).unwrap(), StaticEffect::Fixed(&power_trample)),
                (state2.object(s2).unwrap(), StaticEffect::Fixed(&with_flying)),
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
            },
        };
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![(state.object(src).unwrap(), StaticEffect::Fixed(&kw_cycle))],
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
            },
        };
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![(state.object(src).unwrap(), StaticEffect::Fixed(&pt_cycle))],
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
            },
        };
        let sources = StaticSources {
            catalog: &catalog,
            sources: vec![
                (state.object(src).unwrap(), StaticEffect::Fixed(&low_power_flying)),
                (state.object(src).unwrap(), StaticEffect::Fixed(&flying_pump)),
            ],
            band_grants: Vec::new(),
            equipment_grants: Vec::new(),
        };
        let err = current_values(&state, card, &early, &sources).err().unwrap();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);
    }
}
