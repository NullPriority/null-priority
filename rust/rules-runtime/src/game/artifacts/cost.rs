//! Committed payment declarations and receipts, with authored cost compatibility paths.

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

use super::action_targets::{DamageShare, DeclaredTargetGroup};
use super::activation_requirements::{PaidActivationPrice, PaidCounterCost};
use super::cast_permissions::CastMethod;
use super::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};
use super::{AbilityId, ManaBundle, ManaColor};
#[cfg(test)]
use super::selected_cost::SelectedCost;
#[cfg(test)]
use super::{CardType, ControllerRelation, CounterKind, ManaCost, ObjectPredicate};
use crate::game::events::{DamageSource, EventId};
use crate::game::state::{
    ConsumedPlayPermission, ObjectRef, PlayPermissionId, SeatId, SpentManaPortion, Zone,
};
use crate::game::wire::{Error, ErrorCode};

pub use np_game_types::identity::{CostSlotId, ModeId};

pub use np_card_program::artifacts::cost::{
    AlternativeCostOption, AnnouncedXLimit, BargainCostSpec, CastModeLimitCondition,
    CastModeLimitSpec, CasualtyCostSpec, ConspireCostSpec, CostPaymentModifier, CostSpec,
    EntwineCostSpec, EscalateCostSpec, EscalateKind, ExtendedManaCost, GiftCostSpec, GiftKind,
    KickerEntryCounterSpec, KickerEntryKeyword, ModeManaPriceSpec, ObjectCost,
    PaidEntryCopyCostSpec, PaidEntryCopyKeyword, PerTargetManaCost, RepeatableAddon,
    RepeatableModeSpec, ReplicateCostSpec, SpecialManaSymbol, SpliceCostSpec, SpliceQuality,
    SpliceTapCostSpec, SpliceZoneChangeOp, SpliceZoneChangeSpec, checked_mana_cost_add,
    checked_mana_cost_mul, checked_mana_cost_total_value, checked_mana_cost_value,
    parse_special_mana_symbol, saturating_mana_cost_sub_generic, validate_priced_mana_input,
};

fn is_zero(value: &u16) -> bool {
    *value == 0
}

fn is_false(value: &bool) -> bool {
    !*value
}

/// Declared Conspire payment binding one `instance_id` to two tapped creatures (CR 702.78).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ConspirePayment {
    pub instance_id: String,
    pub creatures: [ObjectRef; 2],
}

/// Declared Casualty payment binding one `instance_id` to a sacrificed creature (CR 702.153).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CasualtyPayment {
    pub instance_id: String,
    pub creature: ObjectRef,
}

/// One revealed CR 702.47 Splice card payment committed onto a host spell.
///
/// `source` is the exact hand-card incarnation (which remains in its owner's
/// hand per CR 702.47d), `card` is its definition id for resolution lookup, and
/// `cost_objects` records any distinct objects tapped or moved to pay a
/// nonmana splice cost.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SplicePayment {
    pub source: ObjectRef,
    pub card: super::CardId,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub cost_objects: Vec<ObjectRef>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeclaredAddon {
    pub slot: CostSlotId,
    pub repetitions: u32,
}

fn add_colored_requirement(
    required: &mut [u32; 6],
    unit: [u16; 6],
    multiplier: u32,
    overflow_detail: &'static str,
) -> Result<(), Error> {
    for (total, added) in required.iter_mut().zip(unit) {
        let term = u32::from(added)
            .checked_mul(multiplier)
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, overflow_detail))?;
        *total = total
            .checked_add(term)
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, overflow_detail))?;
    }
    Ok(())
}

fn validate_spent_sources(
    mana_spent: ManaBundle,
    spent_sources: &[SpentManaPortion],
) -> Result<(), Error> {
    let mut unattributed = mana_spent;
    for payment in spent_sources {
        if payment.amounts == [0; 6] || payment.production_event.is_some_and(|id| id.0 == 0) {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Paid mana provenance contains an empty or invalid lot",
            ));
        }
        for (remaining, taken) in unattributed.iter_mut().zip(payment.amounts) {
            *remaining = remaining.checked_sub(taken).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "Attributed mana exceeds the actual final debit",
                )
            })?;
        }
    }
    Ok(())
}

pub(crate) fn validate_required_colored_mana(
    mana_spent: ManaBundle,
    declaration: &CostDeclaration,
    cost: Option<&CostSpec>,
) -> Result<(), Error> {
    let mut required_colored = [0u32; 6];
    if declaration.kicker_paid && !cost.is_some_and(|spec| spec.kicker_life.is_some()) {
        let Some(kicker) = cost.and_then(|spec| spec.kicker.as_ref()) else {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Kicker payment receipt lacks its authored kicker price",
            ));
        };
        add_colored_requirement(
            &mut required_colored,
            kicker.colored,
            1,
            "Kicker colored mana requirement overflowed",
        )?;
    }
    for declared in &declaration.addons {
        let Some(approved) = cost.and_then(|spec| {
            spec.addons
                .iter()
                .find(|addon| addon.slot == declared.slot)
        }) else {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Repeatable addon receipt lacks its authored price slot",
            ));
        };
        add_colored_requirement(
            &mut required_colored,
            approved.mana.colored,
            declared.repetitions,
            "Repeatable addon colored mana requirement overflowed",
        )?;
    }
    if mana_spent
        .iter()
        .zip(required_colored)
        .any(|(&spent, required)| spent < required)
    {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Paid mana is insufficient for the declared kicker or repeatable addon count",
        ));
    }
    Ok(())
}

/// The declared payment branch for the printed special mana symbols.
/// The single-symbol alternatives retain their historical wire.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum PrintedSymbolPayment {
    Mana { color: super::ManaColor },
    Life,
    Aggregate {
        generic: u16,
        colored: [u16; 6],
        snow: u16,
        life: u32,
    },
}

/// Choice data bound by the authoritative action declaration. X and optional
/// price commitments belong on this same declaration when those variants ship.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CostDeclaration {
    pub objects: Vec<ObjectCostChoice>,
    #[serde(default, skip_serializing_if = "CastMethod::is_printed")]
    pub cast_method: CastMethod,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub play_permission: Option<PlayPermissionId>,
    /// Resolution-only authority is distinct from a consumed public play grant.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub resolution_parent: Option<crate::game::state::StackId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub announced_x: Option<u32>,
    /// Only a verified retained record can carry Y. No current spell grants it.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub announced_y: Option<u32>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub kicker_paid: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub entwine_paid: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mode: Option<ModeId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub declared_modes: Vec<ModeId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub addons: Vec<DeclaredAddon>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub target_groups: Vec<DeclaredTargetGroup>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub damage_shares: Vec<DamageShare>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub gift_recipient: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub alternative_option: Option<u8>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub conspire_paid: Vec<ConspirePayment>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub bargain_sacrifice: Option<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub casualty_paid: Vec<CasualtyPayment>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub splice_paid: Vec<SplicePayment>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub waterbend: Option<WaterbendPayment>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub payer_cost: Option<super::activation_requirements::PayerCostReceipt>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub colored_life_sources: Vec<crate::game::actions::colored_life::Authority>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub printed_symbol: Option<PrintedSymbolPayment>,
}

/// Locked before payment, independent of subsequent changes to cost modifiers.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct WaterbendPayment {
    pub adjusted_generic: u16,
    pub taps: Vec<(ObjectRef, EventId)>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ObjectCostChoice {
    pub slot: CostSlotId,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub occurrence: u16,
    pub object: ObjectRef,
}

impl CostDeclaration {
    /// Check immutable slot shape. Action commitment checks actual legality,
    /// reservation, consent and availability against its staged state.
    pub fn validate_for(&self, cost: Option<&CostSpec>) -> Result<(), Error> {
        let has_alternative = cost.is_some_and(CostSpec::has_alternative);
        if let Some(idx) = self.alternative_option {
            if idx > 1 {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "alternative_option must be 0 or 1",
                ));
            }
            if !has_alternative {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "alternative_option requires an authored Alternative cost",
                ));
            }
        } else if has_alternative {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Alternative cost requires alternative_option to be 0 or 1",
            ));
        }
        let x_count = if cost.is_some_and(|spec| spec.announced_x_objects) {
            Some(self.announced_x.and_then(|x| u16::try_from(x).ok()).ok_or_else(|| {
                Error::new(ErrorCode::InvalidSelection, "selected X price needs a bounded announced X")
            })?)
        } else {
            None
        };
        let authored: Vec<(usize, u16)> = cost
            .into_iter()
            .flat_map(|spec| spec.objects.iter().chain(spec.kicker_object.as_deref().filter(|_| self.kicker_paid)))
            .enumerate()
            .flat_map(|(slot, term)| {
                let count = match (term, self.alternative_option) {
                    (ObjectCost::Alternative { options }, Some(idx)) => options
                        .get(usize::from(idx))
                        .map_or(0, AlternativeCostOption::count),
                    _ => x_count.unwrap_or_else(|| term.count()),
                };
                (0..count).map(move |occurrence| (slot, occurrence))
            })
            .collect();
        let addons = cost
            .into_iter()
            .flat_map(|spec| spec.addons.iter())
            .map(|addon| addon.slot);
        let escape_slot = cost.map_or(0, |spec| spec.objects.len());
        let has_remove_counter = cost.is_some_and(|spec| {
            spec.objects
                .iter()
                .any(|term| matches!(term, ObjectCost::RemoveCounter { .. }))
        });
        let objects_match = if let Some(slot) = cost.and_then(CostSpec::squad_discard_slot) {
            authored.is_empty() && self.repetitions(slot).is_some_and(|count|
                usize::try_from(count).ok() == Some(self.objects.len())
                && count <= u16::MAX as u32
                && self.objects.iter().enumerate().all(|(i, choice)|
                    choice.slot == slot && usize::from(choice.occurrence) == i))
        } else if has_remove_counter {
            let spec = cost.expect("checked above");
            let mut expected = Vec::new();
            let mut ok = true;
            for (slot_idx, term) in spec.objects.iter().enumerate() {
                if let ObjectCost::RemoveCounter { distributed, .. } = term {
                    let chosen: Vec<_> = self
                        .objects
                        .iter()
                        .filter(|c| usize::from(c.slot.0) == slot_idx)
                        .collect();
                    let len_ok = if *distributed {
                        matches!(chosen.len(), 1 | 2)
                    } else {
                        chosen.len() == 1
                    };
                    if !len_ok {
                        ok = false;
                        break;
                    }
                    for occ in 0..chosen.len() {
                        expected.push((slot_idx, occ as u16));
                    }
                } else {
                    let count = match (term, self.alternative_option) {
                        (ObjectCost::Alternative { options }, Some(idx)) => options
                            .get(usize::from(idx))
                            .map_or(0, AlternativeCostOption::count),
                        _ => term.count(),
                    };
                    for occ in 0..count {
                        expected.push((slot_idx, occ));
                    }
                }
            }
            ok && self
                .objects
                .iter()
                .map(|choice| (usize::from(choice.slot.0), choice.occurrence))
                .eq(expected)
        } else if self.cast_method == CastMethod::Escape
            && self.objects.len() > authored.len()
        {
            let (prefix, escape_choices) = self.objects.split_at(authored.len());
            prefix
                .iter()
                .map(|choice| (usize::from(choice.slot.0), choice.occurrence))
                .eq(authored.iter().copied())
                && escape_choices
                    .iter()
                    .enumerate()
                    .all(|(occurrence, choice)| {
                        usize::from(choice.slot.0) == escape_slot
                            && usize::from(choice.occurrence) == occurrence
                    })
        } else {
            self.objects
                .iter()
                .map(|choice| (usize::from(choice.slot.0), choice.occurrence))
                .eq(authored.iter().copied())
        };
        let mut physical_sources = BTreeSet::new();
        // Resolving printed-price offers may bind the separate Awaken program.
        // The native child receipt verifies the method against its exact parent and quote.
        if self.resolution_parent.is_some_and(|id| id.0 == 0
            || !matches!(self.cast_method, CastMethod::WithoutManaCost | CastMethod::Printed | CastMethod::Awaken)
            || self.play_permission.is_some())
            || (self.cast_method == CastMethod::WithoutManaCost
                && self.play_permission.is_none()
                && self.resolution_parent.is_none())
            || (matches!(self.cast_method, CastMethod::Flashback | CastMethod::Escape | CastMethod::WebSlinging | CastMethod::GraveyardDiscard | CastMethod::GraveyardPaid | CastMethod::JumpStart | CastMethod::Aftermath | CastMethod::Harmonize | CastMethod::Offering | CastMethod::Sneak)
                && self.play_permission.is_some())
            || (!self.cast_method.permits_announced_mana_x() && self.announced_x.is_some_and(|x| x != 0))
            || self.announced_y.is_some() && self.announced_x.is_none()
            || self.announced_x.is_some()
                != cost.is_some_and(|spec| spec.x_units > 0 || spec.loyalty_x || spec.has_announced_x_life() || spec.announced_x_objects)
            || cost.is_some_and(|spec| {
                spec.x_min > 0 && self.announced_x.is_some_and(|x| x < u32::from(spec.x_min))
            })
            || self.kicker_paid && !cost.is_some_and(CostSpec::has_kicker)
            || self.entwine_paid && !cost.is_some_and(|spec| spec.entwine.is_some())
            || self.gift_recipient.is_some() && !cost.is_some_and(|spec| spec.gift.is_some())
            || self.mode.is_some() && !self.declared_modes.is_empty()
            || !self.addons.iter().map(|addon| addon.slot).eq(addons)
            || !objects_match
            || self
                .objects
                .iter()
                .any(|choice| !physical_sources.insert(choice.object.id))
        {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Additional price choices do not bind the exact object cost slots",
            ));
        }
        if let Some(pec) = cost.and_then(|spec| spec.paid_entry_copy.as_ref())
            && let Some(max) = pec.keyword.max_repetitions()
            && self.repetitions(pec.slot).is_some_and(|count| count > max)
        {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Offspring additional cost may be paid at most once",
            ));
        }
        if let Some(bargain_obj) = self.bargain_sacrifice {
            if !cost.is_some_and(CostSpec::has_bargain) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "bargain_sacrifice requires an authored Bargain cost",
                ));
            }
            if !physical_sources.insert(bargain_obj.id) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "bargain_sacrifice cannot reuse a permanent committed to another cost slot",
                ));
            }
        }
        if !self.casualty_paid.is_empty() {
            let mut seen_casualty = BTreeSet::new();
            for payment in &self.casualty_paid {
                let valid_instance = cost.is_some_and(|spec| {
                    spec.casualty
                        .iter()
                        .any(|entry| entry.instance_id == payment.instance_id)
                });
                if !valid_instance {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "casualty_paid names an unauthored Casualty instance_id",
                    ));
                }
                if !seen_casualty.insert(payment.instance_id.as_str()) {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "casualty_paid contains a duplicate instance_id",
                    ));
                }
                if !physical_sources.insert(payment.creature.id) {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Casualty payment cannot reuse a creature already committed to a cost",
                    ));
                }
            }
        }
        if !self.conspire_paid.is_empty() {
            let mut seen_conspire = BTreeSet::new();
            for payment in &self.conspire_paid {
                let valid_instance = cost.is_some_and(|spec| {
                    spec.conspire
                        .iter()
                        .any(|entry| entry.instance_id == payment.instance_id)
                });
                if !valid_instance {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "conspire_paid names an unauthored Conspire instance_id",
                    ));
                }
                if !seen_conspire.insert(payment.instance_id.as_str()) {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "conspire_paid contains a duplicate instance_id",
                    ));
                }
                if payment.creatures[0].id == payment.creatures[1].id {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Conspire payment requires two distinct creatures",
                    ));
                }
                if !physical_sources.insert(payment.creatures[0].id)
                    || !physical_sources.insert(payment.creatures[1].id)
                {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Conspire payment cannot reuse a creature already committed to a cost",
                    ));
                }
            }
        }
        if !self.splice_paid.is_empty() {
            let mut seen_splice = BTreeSet::new();
            for payment in &self.splice_paid {
                if payment.card.trim().is_empty() {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "splice_paid requires a non-empty card definition id",
                    ));
                }
                if !seen_splice.insert(payment.source.id) {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "The same card cannot be spliced onto a spell more than once",
                    ));
                }
                for &cost_obj in &payment.cost_objects {
                    if !physical_sources.insert(cost_obj.id) {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "Splice cost payment cannot reuse an object already committed to a cost",
                        ));
                    }
                }
            }
        }
        let modes = self.modes();
        if self.entwine_paid {
            let Some(entwine) = cost.and_then(|spec| spec.entwine.as_ref()) else {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "entwine_paid requires an authored Entwine cost",
                ));
            };
            if modes != entwine.mode_ids.as_slice() {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Declared modes must match all entwine mode_ids in order when entwine is paid",
                ));
            }
        }
        if !modes.is_empty() {
            if let Some(entwine) = cost.and_then(|spec| spec.entwine.as_ref()) {
                if !self.entwine_paid && modes.iter().any(|mode| !entwine.mode_ids.contains(mode)) {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Declared modes must belong to entwine mode_ids",
                    ));
                }
            }
            if let Some(limit) = cost.and_then(|spec| spec.cast_mode_limit.as_ref()) {
                let mut seen = BTreeSet::new();
                if modes.len() > usize::from(limit.max_modes())
                    || modes.iter().any(|mode| !seen.insert(*mode))
                {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Declared modes violate cast_mode_limit bounds or distinctness",
                    ));
                }
            }
            if let Some(repeatable) = cost.and_then(|spec| spec.repeatable_modes.as_ref()) {
                if modes.len() > usize::from(repeatable.count)
                    || modes.iter().any(|mode| !repeatable.mode_ids.contains(mode))
                {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Declared modes violate repeatable_modes count or allowed mode_ids",
                    ));
                }
            }
            if let Some(prices) = cost.and_then(|spec| spec.mode_mana_prices.as_ref()) {
                if modes.len() > usize::from(prices.max_modes)
                    || modes
                        .iter()
                        .any(|mode| usize::from(mode.0) >= prices.mode_costs.len())
                {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Declared modes violate mode_mana_prices max_modes or mode_costs bounds",
                    ));
                }
            }
            if let Some(escalate) = cost.and_then(|spec| spec.escalate.as_ref()) {
                if modes.len() > usize::from(escalate.mode_count)
                    || modes
                        .iter()
                        .any(|mode| usize::from(mode.0) >= usize::from(escalate.mode_count))
                {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Declared modes violate escalate mode_count bounds",
                    ));
                }
            }
        }
        Ok(())
    }

    pub fn repetitions(&self, slot: CostSlotId) -> Option<u32> {
        self.addons
            .iter()
            .find(|addon| addon.slot == slot)
            .map(|addon| addon.repetitions)
    }

    pub fn modes(&self) -> &[ModeId] {
        if let Some(mode) = self.mode.as_ref() {
            std::slice::from_ref(mode)
        } else {
            &self.declared_modes
        }
    }

    pub fn is_bargained(&self, instance_id: Option<&str>, cost: Option<&CostSpec>) -> bool {
        if self.bargain_sacrifice.is_none() {
            return false;
        }
        match instance_id {
            None => true,
            Some(id) => cost
                .and_then(|spec| spec.bargain.as_ref())
                .is_some_and(|bargain| bargain.instance_id == id),
        }
    }

    pub fn conspire_payment(&self, instance_id: &str) -> Option<&ConspirePayment> {
        self.conspire_paid
            .iter()
            .find(|payment| payment.instance_id == instance_id)
    }

    pub fn casualty_payment(&self, instance_id: &str) -> Option<&CasualtyPayment> {
        self.casualty_paid
            .iter()
            .find(|payment| payment.instance_id == instance_id)
    }
}

/// Exact old incarnation and committed paid-departure event, never a current
/// object search or an unverified caller-supplied observation.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaidObjectCost {
    pub slot: CostSlotId,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub occurrence: u16,
    pub object: ObjectRef,
    pub departure_event: EventId,
    #[serde(default, skip_serializing_if = "is_false")]
    pub tap_paid: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PaidGrantedPlay {
    pub permission: ConsumedPlayPermission,
    pub arrival: EventId,
}

/// Sealed after authoritative payment. The announced source is the original
/// incarnation before moving to stack or paying a source cost.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaidCostReceipt {
    pub payer: SeatId,
    pub announced_source: ObjectRef,
    pub ability: AbilityId,
    pub declaration: CostDeclaration,
    pub mana_spent: ManaBundle,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub spent_sources: Vec<SpentManaPortion>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub default_destination: Option<Zone>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub intrinsic_counter_prohibition: bool,
    pub objects: Vec<PaidObjectCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_damage: Option<DamageSource>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_payment: Option<PaidObjectCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub counter: Option<PaidCounterCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub activation_price: Option<PaidActivationPrice>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) granted_play: Option<PaidGrantedPlay>,
}

impl PaidCostReceipt {
    pub(crate) fn total_mana_spent(&self) -> Result<u32, Error> {
        self.mana_spent.into_iter().try_fold(0u32, |sum, units| {
            sum.checked_add(units)
                .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Paid mana total overflow"))
        })
    }

    /// Distinct WUBRG colors in the actual final committed payment. Concrete
    /// count and colorless mana are retained separately in `mana_spent`.
    pub fn mana_colors_spent(&self) -> impl Iterator<Item = super::ManaColor> + '_ {
        super::ManaColor::ALL.into_iter().filter(|&color| {
            color != super::ManaColor::Colorless && self.mana_spent[color.index()] != 0
        })
    }

    pub fn is_bargained(&self, instance_id: Option<&str>, cost: Option<&CostSpec>) -> bool {
        self.declaration.is_bargained(instance_id, cost)
    }

    pub fn conspire_paid(&self) -> &[ConspirePayment] {
        &self.declaration.conspire_paid
    }

    pub fn casualty_paid(&self) -> &[CasualtyPayment] {
        &self.declaration.casualty_paid
    }

    pub fn splice_paid(&self) -> &[SplicePayment] {
        &self.declaration.splice_paid
    }

    /// Verify the link structure after restore. Scheduler/event authority
    /// must also verify each paid event's actor, ability, cause and old ref.
    pub fn validate_for(&self, cost: Option<&CostSpec>) -> Result<(), Error> {
        self.declaration
            .validate_for(cost)
            .map_err(|error| Error::new(ErrorCode::InvalidState, error.to_string()))?;
        let mut departures = BTreeSet::new();
        validate_spent_sources(self.mana_spent, &self.spent_sources)?;
        validate_required_colored_mana(self.mana_spent, &self.declaration, cost)?;
        if cost.is_some_and(|spec| spec.kicker_life.is_some()) {
            self.validate_life_payment_receipt(cost)?;
            if self.activation_price.is_some() != self.declaration.kicker_paid {
                return Err(Error::new(ErrorCode::InvalidState, "Life kicker witness differs from declared payment"));
            }
        }
        if self.ability.is_empty()
            || self.default_destination.is_some_and(|zone| {
                !matches!(zone, Zone::Battlefield | Zone::Graveyard | Zone::Exile | Zone::Hand)
            })
            || self
                .granted_play
                .as_ref()
                .map(|grant| grant.permission.id())
                != self.declaration.play_permission
            || self.granted_play.as_ref().is_some_and(|grant| {
                grant.permission.actor() != self.payer
                    || grant.permission.object() != self.announced_source
                    || grant.arrival.0 == 0
            })
            || self.source_damage.is_some_and(|source| {
                source.object != Some(self.announced_source) || source.controller != self.payer
            })
            || self.source_payment.is_some_and(|paid| {
                paid.slot != CostSlotId::SOURCE
                    || paid.occurrence != 0
                    || paid.tap_paid
                    || paid.object != self.announced_source
                    || paid.departure_event.0 == 0
                    || !departures.insert(paid.departure_event)
            })
            || self.counter.is_some_and(|paid| {
                paid.object != self.announced_source
                    || paid.amount == 0
                    || paid.removal.0 == 0
                    || !departures.insert(paid.removal)
            })
            || self.activation_price.is_some_and(|price| {
                price
                    .life_payment
                    .is_some_and(|event| event.0 == 0 || !departures.insert(event))
            })
            || self.objects.len() != self.declaration.objects.len()
            || self
                .objects
                .iter()
                .zip(&self.declaration.objects)
                .any(|(paid, selected)| {
                    let spec_object = cost
                        .and_then(|spec| spec.object_with_kicker(selected.slot, self.declaration.kicker_paid))
                        .and_then(|term| match (term, self.declaration.alternative_option) {
                            (ObjectCost::Alternative { options }, Some(idx)) => {
                                match options.get(usize::from(idx)) {
                                    Some(AlternativeCostOption::Object(inner)) => Some(inner),
                                    _ => None,
                                }
                            }
                            _ => Some(term),
                        });
                    let expects_tap = matches!(
                        spec_object,
                        Some(ObjectCost::TapOther { .. } | ObjectCost::TapMultiple { .. })
                    ) || matches!(
                        spec_object,
                        Some(ObjectCost::Selected { term })
                            if term.operation == SelectedOperation::Tap
                    );
                    let forbids_source = matches!(
                        spec_object,
                        Some(ObjectCost::TapOther { .. })
                            | Some(ObjectCost::TapMultiple {
                                source_relation: SourceRelation::Another,
                                ..
                            })
                            | Some(ObjectCost::ExileFromGraveyard {
                                source_relation: SourceRelation::Another,
                                ..
                            })
                            | Some(ObjectCost::RemoveCounter {
                                source_relation: SourceRelation::Another,
                                ..
                            })
                    ) || matches!(
                        spec_object,
                        Some(ObjectCost::Selected { term })
                            if (term.access == PayerAccess::OwnGraveyard
                                || term.operation == SelectedOperation::Tap)
                                && term.source_relation == SourceRelation::Another
                    ) || (spec_object.is_none()
                        && (self.declaration.cast_method == CastMethod::Escape
                            || cost.and_then(CostSpec::squad_discard_slot) == Some(selected.slot)));
                    paid.slot != selected.slot
                        || paid.occurrence != selected.occurrence
                        || paid.object != selected.object
                        || paid.departure_event.0 == 0
                        || (paid.tap_paid && !expects_tap)
                        || (forbids_source && paid.object.id == self.announced_source.id)
                        || !departures.insert(paid.departure_event)
                })
        {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Paid object receipts do not link to their declared incarnations",
            ));
        }
        Ok(())
    }

    /// Verify that any authored `ObjectCost::LifePayment` or
    /// `ObjectCost::AnnouncedXLife` total on `cost` is backed by a nonzero
    /// committed life-payment event on this receipt.
    pub fn validate_life_payment_receipt(&self, cost: Option<&CostSpec>) -> Result<u32, Error> {
        let (fixed, announced_x_life_count) = match cost {
            Some(spec) => (
                spec.checked_life_payment_total()?
                    .checked_add(spec.kicked_life_amount(self.declaration.kicker_paid))
                    .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Life kicker total overflows"))?,
                spec.objects
                    .iter()
                    .filter(|term| matches!(term, ObjectCost::AnnouncedXLife))
                    .count(),
            ),
            None => (0, 0),
        };
        let x_life = if announced_x_life_count > 0 {
            let announced_x = self.declaration.announced_x.ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "Paid cost receipt lacks announced_x for AnnouncedXLife cost",
                )
            })?;
            let count = u32::try_from(announced_x_life_count).map_err(|_| {
                Error::new(
                    ErrorCode::InvalidState,
                    "AnnouncedXLife cost count overflow",
                )
            })?;
            announced_x.checked_mul(count).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "AnnouncedXLife life payment total overflow",
                )
            })?
        } else {
            0
        };
        let required = fixed.checked_add(x_life).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "Cost life payment total overflow",
            )
        })?;
        if required > i32::MAX as u32 {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Cost life payment total exceeds i32 range",
            ));
        }
        if required == 0 {
            return Ok(0);
        }
        let has_event = self
            .activation_price
            .and_then(|price| price.life_payment)
            .is_some_and(|event| event.0 != 0);
        if !has_event {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Paid cost receipt lacks a committed life-payment event for LifePayment cost",
            ));
        }
        Ok(required)
    }

    /// Return the committed repetition count for an exact repeatable addon slot,
    /// without fabricating a default when the slot is absent.
    pub fn paid_addon_count(&self, slot: CostSlotId) -> Option<u32> {
        (!self.ability.is_empty())
            .then(|| self.declaration.repetitions(slot))
            .flatten()
    }

    /// Validate the full receipt (including non-reducible colored mana and
    /// overflow checks) and return the verified paid count for `slot`.
    pub fn checked_addon_count(
        &self,
        cost: Option<&CostSpec>,
        slot: CostSlotId,
    ) -> Result<u32, Error> {
        self.validate_for(cost)?;
        if !cost.is_some_and(|spec| spec.addons.iter().any(|addon| addon.slot == slot)) {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Requested repeatable addon slot is not authored on this cost",
            ));
        }
        self.paid_addon_count(slot).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "Paid cost receipt is missing the requested repeatable addon count",
            )
        })
    }

    pub fn object_for_slot(&self, slot: CostSlotId) -> Option<&PaidObjectCost> {
        let mut payments = self.objects.iter().filter(|paid| paid.slot == slot);
        let payment = payments.next()?;
        payments.next().is_none().then_some(payment)
    }

    pub fn departure_for_source(&self) -> Option<&PaidObjectCost> {
        self.source_payment.as_ref().or_else(|| {
            self.objects
                .iter()
                .find(|paid| paid.object == self.announced_source)
        })
    }
}

pub trait KickerEntryCounterSpecExt {
    /// Resolve the entering counter count strictly from the verified paid-cost
    /// receipt. Fails closed when the receipt is invalid or forged.
    fn counters_for(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
    ) -> Result<u32, Error>;
}

impl KickerEntryCounterSpecExt for KickerEntryCounterSpec {
    /// Resolve the entering counter count strictly from the verified paid-cost
    /// receipt. Fails closed when the receipt is invalid or forged.
    fn counters_for(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
    ) -> Result<u32, Error> {
        self.validate()?;
        receipt.validate_for(cost)?;
        if !receipt.declaration.kicker_paid {
            return Ok(0);
        }
        if !cost.is_some_and(CostSpec::has_kicker) {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Kicked entry receipt lacks its authored kicker price",
            ));
        }
        Ok(self.counter_amount)
    }
}

#[cfg(test)]
mod tests {


    use super::*;
    use crate::game::state::ObjectId;

    fn obj(id: u64) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        }
    }

    fn escape_decl(objects: Vec<ObjectCostChoice>) -> CostDeclaration {
        CostDeclaration {
            cast_method: CastMethod::Escape,
            objects,
            ..CostDeclaration::default()
        }
    }

    #[test]
    fn escape_declaration_admits_graveyard_exile_objects() {
        let valid = escape_decl(vec![
            ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 0,
                object: obj(10),
            },
            ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 1,
                object: obj(11),
            },
        ]);
        assert!(valid.validate_for(None).is_ok());

        let receipt = PaidCostReceipt {
            payer: SeatId(0),
            announced_source: obj(5),
            ability: "card:spell".into(),
            declaration: valid.clone(),
            mana_spent: [1, 0, 0, 0, 0, 0],
            spent_sources: Vec::new(),
            default_destination: Some(Zone::Battlefield),
            intrinsic_counter_prohibition: false,
            objects: vec![
                PaidObjectCost {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: obj(10),
                    departure_event: EventId(1),
                    tap_paid: false,
                },
                PaidObjectCost {
                    slot: CostSlotId(0),
                    occurrence: 1,
                    object: obj(11),
                    departure_event: EventId(2),
                    tap_paid: false,
                },
            ],
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        };
        assert!(receipt.validate_for(None).is_ok());

        // Rejects self-exile on Escape receipt.
        let mut self_exile = receipt.clone();
        self_exile.declaration.objects[0].object = obj(5);
        self_exile.objects[0].object = obj(5);
        assert!(self_exile.validate_for(None).is_err());

        // Rejects tap_paid on Escape exile choice.
        let mut tapped = receipt;
        tapped.objects[0].tap_paid = true;
        assert!(tapped.validate_for(None).is_err());

        // Rejects non-Escape unexpected objects.
        let printed = CostDeclaration {
            cast_method: CastMethod::Printed,
            ..valid
        };
        assert!(printed.validate_for(None).is_err());

        // Rejects wrong slot, non-consecutive occurrences, duplicate physical objects, play_permission.
        assert!(
            escape_decl(vec![ObjectCostChoice {
                slot: CostSlotId(1),
                occurrence: 0,
                object: obj(10),
            }])
            .validate_for(None)
            .is_err()
        );
        assert!(
            escape_decl(vec![ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 1,
                object: obj(10),
            }])
            .validate_for(None)
            .is_err()
        );
        assert!(
            escape_decl(vec![
                ObjectCostChoice {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: obj(10),
                },
                ObjectCostChoice {
                    slot: CostSlotId(0),
                    occurrence: 1,
                    object: obj(10),
                },
            ])
            .validate_for(None)
            .is_err()
        );
        let with_perm = CostDeclaration {
            play_permission: Some(serde_json::from_str::<PlayPermissionId>("1").unwrap()),
            ..escape_decl(vec![])
        };
        assert!(with_perm.validate_for(None).is_err());
    }

    #[test]
    fn resolving_cast_requires_one_authority_and_excludes_paid_alternatives() {
        use crate::game::state::StackId;
        let mut declaration = CostDeclaration {
            cast_method: CastMethod::WithoutManaCost,
            ..Default::default()
        };
        assert!(declaration.validate_for(None).is_err());
        declaration.resolution_parent = Some(StackId(0));
        assert!(declaration.validate_for(None).is_err());
        declaration.resolution_parent = Some(StackId(3));
        declaration.validate_for(None).unwrap();
        declaration.play_permission = Some(serde_json::from_str::<PlayPermissionId>("1").unwrap());
        assert!(declaration.validate_for(None).is_err());
        declaration.play_permission = None;
        declaration.cast_method = CastMethod::Printed;
        declaration.validate_for(None).unwrap();
        declaration.cast_method = CastMethod::Escape;
        assert!(declaration.validate_for(None).is_err());
    }

    #[test]
    fn station_tap_other_receipt_forbids_source() {
        let station_spec = CostSpec {
            objects: vec![ObjectCost::Selected {
                term: SelectedCost::tap_other(Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                })),
            }],
            ..CostSpec::default()
        };
        assert!(station_spec.validate_for_activation().is_ok());

        let make_receipt = |tapped_obj: ObjectRef| {
            let decl = CostDeclaration {
                objects: vec![ObjectCostChoice {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: tapped_obj,
                }],
                ..CostDeclaration::default()
            };
            PaidCostReceipt {
                payer: SeatId(0),
                announced_source: obj(5),
                ability: "rammer:station".into(),
                declaration: decl,
                mana_spent: [0; 6],
                spent_sources: Vec::new(),
                default_destination: None,
                intrinsic_counter_prohibition: false,
                objects: vec![PaidObjectCost {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: tapped_obj,
                    departure_event: EventId(1),
                    tap_paid: true,
                }],
                source_damage: None,
                source_payment: None,
                counter: None,
                activation_price: None,
                granted_play: None,
            }
        };

        assert!(make_receipt(obj(10)).validate_for(Some(&station_spec)).is_ok());
        assert!(make_receipt(obj(5)).validate_for(Some(&station_spec)).is_err());
    }

    #[test]
    fn announced_x_life_validates_round_trips_and_requires_receipt_event() {
        use super::super::activation_requirements::PriceOptionId;

        let spec = CostSpec {
            objects: vec![ObjectCost::AnnouncedXLife],
            ..CostSpec::default()
        };
        assert!(spec.validate().is_ok());
        assert!(spec.requires_v6());
        assert!(spec.has_life_payment());
        assert!(spec.has_announced_x_life());
        assert_eq!(spec.checked_life_payment_total().unwrap(), 0);
        assert_eq!(spec.total_object_count().unwrap(), 0);
        assert!(!ObjectCost::AnnouncedXLife.requires_object_departure());
        assert!(ObjectCost::AnnouncedXLife.to_selected_cost().is_none());

        let encoded = serde_json::to_string(&spec).expect("serialize AnnouncedXLife CostSpec");
        assert!(encoded.contains(r#""kind":"announced_x_life""#));
        let decoded: CostSpec =
            serde_json::from_str(&encoded).expect("deserialize AnnouncedXLife CostSpec");
        assert_eq!(decoded, spec);

        assert!(CostDeclaration::default().validate_for(Some(&spec)).is_err());
        let zero_x = CostDeclaration {
            announced_x: Some(0),
            ..CostDeclaration::default()
        };
        assert!(zero_x.validate_for(Some(&spec)).is_ok());
        let decl = CostDeclaration {
            announced_x: Some(3),
            ..CostDeclaration::default()
        };
        assert!(decl.validate_for(Some(&spec)).is_ok());

        let base_receipt = PaidCostReceipt {
            payer: SeatId(0),
            announced_source: obj(5),
            ability: "card:toxic_deluge".into(),
            declaration: decl,
            mana_spent: [0, 0, 1, 0, 0, 0],
            spent_sources: Vec::new(),
            default_destination: Some(Zone::Graveyard),
            intrinsic_counter_prohibition: false,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        };
        assert!(base_receipt.validate_life_payment_receipt(Some(&spec)).is_err());

        let zero_receipt = PaidCostReceipt {
            declaration: zero_x,
            ..base_receipt.clone()
        };
        assert_eq!(
            zero_receipt
                .validate_life_payment_receipt(Some(&spec))
                .unwrap(),
            0
        );

        let paid_receipt = PaidCostReceipt {
            activation_price: Some(PaidActivationPrice {
                option: PriceOptionId(0),
                life_payment: Some(EventId(7)),
            }),
            ..base_receipt
        };
        assert_eq!(
            paid_receipt
                .validate_life_payment_receipt(Some(&spec))
                .unwrap(),
            3
        );
    }






    #[test]
    fn w6m_spell_price_costs_validate_round_trip_and_require_v6() {
        let generic = |n: u16| ManaCost {
            generic: n,
            colored: [0; 6],
        };
        let repeatable = CostSpec {
            repeatable_modes: Some(RepeatableModeSpec {
                count: 3,
                mode_ids: vec![ModeId(0), ModeId(1), ModeId(2)],
            }),
            ..CostSpec::default()
        };
        assert!(repeatable.validate().is_ok());
        assert!(repeatable.validate_for_activation().is_err());
        assert!(repeatable.requires_v6());
        assert!(repeatable.has_repeatable_modes());

        let rep_decl = CostDeclaration {
            declared_modes: vec![ModeId(0), ModeId(0), ModeId(2)],
            ..CostDeclaration::default()
        };
        assert!(rep_decl.validate_for(Some(&repeatable)).is_ok());
        let bad_rep_decl = CostDeclaration {
            declared_modes: vec![ModeId(0), ModeId(3)],
            ..CostDeclaration::default()
        };
        assert!(bad_rep_decl.validate_for(Some(&repeatable)).is_err());
        let over_rep_decl = CostDeclaration {
            declared_modes: vec![ModeId(0), ModeId(1), ModeId(2), ModeId(0)],
            ..CostDeclaration::default()
        };
        assert!(over_rep_decl.validate_for(Some(&repeatable)).is_err());

        for kind in [
            GiftKind::Card,
            GiftKind::ExtraTurn,
            GiftKind::Fish,
            GiftKind::Food,
            GiftKind::Treasure,
            GiftKind::Octopus,
        ] {
            let gift_spec = CostSpec {
                gift: Some(GiftCostSpec { kind }),
                ..CostSpec::default()
            };
            assert!(gift_spec.validate().is_ok());
            assert!(gift_spec.validate_for_activation().is_err());
            assert!(gift_spec.requires_v6());
            assert!(gift_spec.has_gift());
            let encoded = serde_json::to_string(&gift_spec).expect("serialize gift CostSpec");
            let decoded: CostSpec =
                serde_json::from_str(&encoded).expect("deserialize gift CostSpec");
            assert_eq!(decoded, gift_spec);
        }

        let gift_spec = CostSpec {
            gift: Some(GiftCostSpec {
                kind: GiftKind::Treasure,
            }),
            ..CostSpec::default()
        };
        let promised = CostDeclaration {
            gift_recipient: Some(SeatId(1)),
            ..CostDeclaration::default()
        };
        assert!(promised.validate_for(Some(&gift_spec)).is_ok());
        assert!(CostDeclaration::default().validate_for(Some(&gift_spec)).is_ok());
        assert!(promised.validate_for(Some(&repeatable)).is_err());
        assert!(promised.validate_for(None).is_err());
        assert!(!GiftKind::Card.is_token_gift());
        assert!(!GiftKind::ExtraTurn.is_token_gift());
        assert!(GiftKind::Fish.is_token_gift());
        assert!(GiftKind::Food.is_token_gift());
        assert!(GiftKind::Treasure.is_token_gift());
        assert!(GiftKind::Octopus.is_token_gift());

        let spree = CostSpec {
            mode_mana_prices: Some(ModeManaPriceSpec {
                mode_costs: vec![generic(0), generic(2), generic(5)],
                max_modes: 3,
            }),
            ..CostSpec::default()
        };
        assert!(spree.validate().is_ok());
        assert!(spree.validate_for_activation().is_err());
        assert!(spree.requires_v6());
        assert!(spree.has_mode_mana_prices());
        let spree_decl = CostDeclaration {
            declared_modes: vec![ModeId(0), ModeId(2)],
            ..CostDeclaration::default()
        };
        assert!(spree_decl.validate_for(Some(&spree)).is_ok());
        let bad_spree_decl = CostDeclaration {
            declared_modes: vec![ModeId(3)],
            ..CostDeclaration::default()
        };
        assert!(bad_spree_decl.validate_for(Some(&spree)).is_err());

        for kind in [
            EscalateKind::Mana(generic(2)),
            EscalateKind::TapCreature,
            EscalateKind::Discard,
        ] {
            let esc = CostSpec {
                escalate: Some(EscalateCostSpec {
                    kind,
                    mode_count: 3,
                }),
                ..CostSpec::default()
            };
            assert!(esc.validate().is_ok());
            assert!(esc.validate_for_activation().is_err());
            assert!(esc.requires_v6());
            assert!(esc.has_escalate());
            let encoded = serde_json::to_string(&esc).expect("serialize escalate CostSpec");
            let decoded: CostSpec =
                serde_json::from_str(&encoded).expect("deserialize escalate CostSpec");
            assert_eq!(decoded, esc);
        }

        // Composing gift with a modal pricing spec is admitted; combining two modal pricing specs is not.
        let combo = CostSpec {
            repeatable_modes: repeatable.repeatable_modes.clone(),
            gift: gift_spec.gift,
            ..CostSpec::default()
        };
        assert!(combo.validate().is_ok());
        let conflict = CostSpec {
            repeatable_modes: repeatable.repeatable_modes.clone(),
            mode_mana_prices: spree.mode_mana_prices.clone(),
            ..CostSpec::default()
        };
        assert!(conflict.validate().is_err());

        // Invalid individual specs fail validation.
        assert!(
            RepeatableModeSpec {
                count: 0,
                mode_ids: vec![ModeId(0)],
            }
            .validate()
            .is_err()
        );
        assert!(
            RepeatableModeSpec {
                count: 2,
                mode_ids: Vec::new(),
            }
            .validate()
            .is_err()
        );
        assert!(
            RepeatableModeSpec {
                count: 2,
                mode_ids: vec![ModeId(0), ModeId(0)],
            }
            .validate()
            .is_err()
        );
        assert!(
            ModeManaPriceSpec {
                mode_costs: Vec::new(),
                max_modes: 1,
            }
            .validate()
            .is_err()
        );
        assert!(
            ModeManaPriceSpec {
                mode_costs: vec![generic(1)],
                max_modes: 0,
            }
            .validate()
            .is_err()
        );
        assert!(
            ModeManaPriceSpec {
                mode_costs: vec![generic(1)],
                max_modes: 2,
            }
            .validate()
            .is_err()
        );
        assert!(
            EscalateCostSpec {
                kind: EscalateKind::Mana(generic(0)),
                mode_count: 3,
            }
            .validate()
            .is_err()
        );
        assert!(
            EscalateCostSpec {
                kind: EscalateKind::Discard,
                mode_count: 1,
            }
            .validate()
            .is_err()
        );

        // Legacy JSON missing new optional fields deserializes cleanly.
        let legacy: CostSpec = serde_json::from_str(r#"{"objects":[{"kind":"discard"}]}"#)
            .expect("legacy CostSpec deserialize");
        assert!(legacy.repeatable_modes.is_none());
        assert!(legacy.gift.is_none());
        assert!(legacy.mode_mana_prices.is_none());
        assert!(legacy.escalate.is_none());
        assert!(legacy.entwine.is_none());
        let legacy_decl: CostDeclaration = serde_json::from_str(r#"{"objects":[]}"#)
            .expect("legacy CostDeclaration deserialize");
        assert!(legacy_decl.gift_recipient.is_none());
        assert!(legacy_decl.alternative_option.is_none());
    }

    #[test]
    fn entwine_cost_spec_validates_round_trips_and_requires_v6() {
        let generic = |n: u16| ManaCost {
            generic: n,
            colored: [0; 6],
        };
        let entwine = CostSpec {
            entwine: Some(EntwineCostSpec {
                mode_ids: vec![ModeId(0), ModeId(1)],
                mana: generic(2),
            }),
            ..CostSpec::default()
        };
        assert!(entwine.validate().is_ok());
        assert!(entwine.validate_for_activation().is_err());
        assert!(entwine.requires_v6());
        assert!(entwine.has_entwine());
        let encoded = serde_json::to_string(&entwine).expect("serialize entwine CostSpec");
        let decoded: CostSpec =
            serde_json::from_str(&encoded).expect("deserialize entwine CostSpec");
        assert_eq!(decoded, entwine);

        // Combining entwine with another modal pricing spec fails closed.
        let conflict = CostSpec {
            entwine: entwine.entwine.clone(),
            repeatable_modes: Some(RepeatableModeSpec {
                count: 2,
                mode_ids: vec![ModeId(0), ModeId(1)],
            }),
            ..CostSpec::default()
        };
        assert!(conflict.validate().is_err());

        // Reject fewer than 2 modes, duplicate mode_ids, and zero mana cost.
        assert!(
            EntwineCostSpec {
                mode_ids: vec![ModeId(0)],
                mana: generic(2),
            }
            .validate()
            .is_err()
        );
        assert!(
            EntwineCostSpec {
                mode_ids: vec![ModeId(0), ModeId(0)],
                mana: generic(2),
            }
            .validate()
            .is_err()
        );
        assert!(
            EntwineCostSpec {
                mode_ids: vec![ModeId(0), ModeId(1)],
                mana: generic(0),
            }
            .validate()
            .is_err()
        );

        // CostDeclaration enforces entwine_paid mode selection and round-trips cleanly.
        let paid_ok = CostDeclaration {
            entwine_paid: true,
            declared_modes: vec![ModeId(0), ModeId(1)],
            ..CostDeclaration::default()
        };
        assert!(paid_ok.validate_for(Some(&entwine)).is_ok());
        let encoded_decl =
            serde_json::to_string(&paid_ok).expect("serialize entwine CostDeclaration");
        let decoded_decl: CostDeclaration =
            serde_json::from_str(&encoded_decl).expect("deserialize entwine CostDeclaration");
        assert_eq!(decoded_decl, paid_ok);

        // Reject missing cost spec, empty modes, partial modes, and reversed mode order when paid.
        assert!(paid_ok.validate_for(None).is_err());
        assert!(
            CostDeclaration {
                entwine_paid: true,
                ..CostDeclaration::default()
            }
            .validate_for(Some(&entwine))
            .is_err()
        );
        assert!(
            CostDeclaration {
                entwine_paid: true,
                mode: Some(ModeId(0)),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&entwine))
            .is_err()
        );
        assert!(
            CostDeclaration {
                entwine_paid: true,
                declared_modes: vec![ModeId(1), ModeId(0)],
                ..CostDeclaration::default()
            }
            .validate_for(Some(&entwine))
            .is_err()
        );

        // Unpaid declaration accepts a single in-range mode and rejects an out-of-range mode.
        assert!(
            CostDeclaration {
                entwine_paid: false,
                mode: Some(ModeId(0)),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&entwine))
            .is_ok()
        );
        assert!(
            CostDeclaration {
                entwine_paid: false,
                mode: Some(ModeId(2)),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&entwine))
            .is_err()
        );
    }

    #[test]
    fn alternative_cost_validates_round_trips_and_binds_option() {
        let dragon_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            subtypes_any: vec!["dragon".into()],
            ..ObjectPredicate::default()
        };
        let mana_alt = ObjectCost::Alternative {
            options: Box::new([
                AlternativeCostOption::RevealFromHand {
                    subtype: "dragon".into(),
                },
                AlternativeCostOption::Mana(ManaCost {
                    generic: 2,
                    colored: [0; 6],
                }),
            ]),
        };
        let spec = CostSpec {
            objects: vec![mana_alt.clone()],
            ..CostSpec::default()
        };
        assert!(spec.validate().is_ok());
        assert!(spec.requires_v6());
        assert!(spec.has_alternative());
        assert!(mana_alt.has_choice());
        assert!(!mana_alt.requires_object_departure());
        assert!(mana_alt.to_selected_cost().is_none());
        assert!(mana_alt.alternative_options().is_some());

        let encoded = serde_json::to_string(&spec).expect("serialize Alternative CostSpec");
        let decoded: CostSpec =
            serde_json::from_str(&encoded).expect("deserialize Alternative CostSpec");
        assert_eq!(decoded, spec);

        // Missing or out-of-range alternative_option rejected.
        assert!(CostDeclaration::default().validate_for(Some(&spec)).is_err());
        assert!(
            CostDeclaration {
                alternative_option: Some(2),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&spec))
            .is_err()
        );
        assert!(
            CostDeclaration {
                alternative_option: Some(0),
                ..CostDeclaration::default()
            }
            .validate_for(None)
            .is_err()
        );
        // Option 0 (RevealFromHand) binds 1 object choice; option 1 (Mana) binds 0.
        assert!(
            CostDeclaration {
                alternative_option: Some(0),
                objects: vec![ObjectCostChoice {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: obj(42),
                }],
                ..CostDeclaration::default()
            }
            .validate_for(Some(&spec))
            .is_ok()
        );
        assert!(
            CostDeclaration {
                alternative_option: Some(0),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&spec))
            .is_err()
        );
        assert!(
            CostDeclaration {
                alternative_option: Some(1),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&spec))
            .is_ok()
        );

        // Cover Object, Behold, and CounterPlacement variants.
        let obj_behold = CostSpec {
            objects: vec![ObjectCost::Alternative {
                options: Box::new([
                    AlternativeCostOption::Object(ObjectCost::Discard),
                    AlternativeCostOption::Behold {
                        subtype: "dragon".into(),
                    },
                ]),
            }],
            ..CostSpec::default()
        };
        assert!(obj_behold.validate().is_ok());
        let counter_alt = CostSpec {
            objects: vec![ObjectCost::Alternative {
                options: Box::new([
                    AlternativeCostOption::CounterPlacement {
                        amount: 1,
                        counter: CounterKind::PlusOnePlusOne,
                        predicate: dragon_pred.clone(),
                    },
                    AlternativeCostOption::Mana(ManaCost {
                        generic: 1,
                        colored: [0; 6],
                    }),
                ]),
            }],
            ..CostSpec::default()
        };
        assert!(counter_alt.validate().is_ok());

        // Reject nested Alternative, empty/non-normalized subtype, zero counter amount, and multiple Alternative slots.
        let nested = ObjectCost::Alternative {
            options: Box::new([
                AlternativeCostOption::Object(mana_alt.clone()),
                AlternativeCostOption::Mana(ManaCost {
                    generic: 1,
                    colored: [0; 6],
                }),
            ]),
        };
        assert!(nested.validate(false).is_err());
        assert!(
            AlternativeCostOption::RevealFromHand {
                subtype: "Dragon".into(),
            }
            .validate(false)
            .is_err()
        );
        assert!(
            AlternativeCostOption::Behold {
                subtype: String::new(),
            }
            .validate(false)
            .is_err()
        );
        assert!(
            AlternativeCostOption::CounterPlacement {
                amount: 0,
                counter: CounterKind::PlusOnePlusOne,
                predicate: dragon_pred,
            }
            .validate(false)
            .is_err()
        );
        let double_alt = CostSpec {
            objects: vec![mana_alt.clone(), mana_alt],
            ..CostSpec::default()
        };
        assert!(double_alt.validate().is_err());
    }

    #[test]
    fn conspire_and_bargain_specs_validate_roundtrip_and_enforce_disjointness() {
        use crate::game::state::ObjectId;

        let obj = |id: u64| ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        };

        // Conspire spec validation, requires_v6, and serde round-trip.
        let conspire_spec = CostSpec {
            conspire: vec![
                ConspireCostSpec {
                    instance_id: "front:conspire:1".into(),
                },
                ConspireCostSpec {
                    instance_id: "front:conspire:2".into(),
                },
            ],
            ..CostSpec::default()
        };
        assert!(conspire_spec.requires_v6());
        assert!(conspire_spec.has_conspire());
        assert!(conspire_spec.validate().is_ok());
        assert!(conspire_spec.validate_for_activation().is_err());

        let roundtrip: CostSpec =
            serde_json::from_str(&serde_json::to_string(&conspire_spec).unwrap()).unwrap();
        assert_eq!(roundtrip, conspire_spec);

        let empty_conspire = CostSpec {
            conspire: vec![ConspireCostSpec {
                instance_id: "   ".into(),
            }],
            ..CostSpec::default()
        };
        assert!(empty_conspire.validate().is_err());

        let dup_conspire = CostSpec {
            conspire: vec![
                ConspireCostSpec {
                    instance_id: "front:conspire:1".into(),
                },
                ConspireCostSpec {
                    instance_id: "front:conspire:1".into(),
                },
            ],
            ..CostSpec::default()
        };
        assert!(dup_conspire.validate().is_err());

        // Conspire declaration: unpaid, single paid, two disjoint paid, and illegal reuse.
        assert!(CostDeclaration::default().validate_for(Some(&conspire_spec)).is_ok());
        let paid_one = CostDeclaration {
            conspire_paid: vec![ConspirePayment {
                instance_id: "front:conspire:1".into(),
                creatures: [obj(10), obj(11)],
            }],
            ..CostDeclaration::default()
        };
        assert!(paid_one.validate_for(Some(&conspire_spec)).is_ok());
        assert!(paid_one.conspire_payment("front:conspire:1").is_some());
        assert!(paid_one.conspire_payment("front:conspire:2").is_none());
        let paid_one_rt: CostDeclaration =
            serde_json::from_str(&serde_json::to_string(&paid_one).unwrap()).unwrap();
        assert_eq!(paid_one_rt, paid_one);

        let paid_two_disjoint = CostDeclaration {
            conspire_paid: vec![
                ConspirePayment {
                    instance_id: "front:conspire:1".into(),
                    creatures: [obj(10), obj(11)],
                },
                ConspirePayment {
                    instance_id: "front:conspire:2".into(),
                    creatures: [obj(12), obj(13)],
                },
            ],
            ..CostDeclaration::default()
        };
        assert!(paid_two_disjoint.validate_for(Some(&conspire_spec)).is_ok());

        let same_creature = CostDeclaration {
            conspire_paid: vec![ConspirePayment {
                instance_id: "front:conspire:1".into(),
                creatures: [obj(10), obj(10)],
            }],
            ..CostDeclaration::default()
        };
        assert!(same_creature.validate_for(Some(&conspire_spec)).is_err());

        let reused_across_instances = CostDeclaration {
            conspire_paid: vec![
                ConspirePayment {
                    instance_id: "front:conspire:1".into(),
                    creatures: [obj(10), obj(11)],
                },
                ConspirePayment {
                    instance_id: "front:conspire:2".into(),
                    creatures: [obj(11), obj(12)],
                },
            ],
            ..CostDeclaration::default()
        };
        assert!(reused_across_instances.validate_for(Some(&conspire_spec)).is_err());

        let unknown_instance = CostDeclaration {
            conspire_paid: vec![ConspirePayment {
                instance_id: "front:conspire:99".into(),
                creatures: [obj(10), obj(11)],
            }],
            ..CostDeclaration::default()
        };
        assert!(unknown_instance.validate_for(Some(&conspire_spec)).is_err());

        // Bargain spec validation, requires_v6, optional None, and source disjointness.
        let bargain_spec = CostSpec {
            bargain: Some(BargainCostSpec {
                instance_id: "front:bargain:1".into(),
                generic_reduction: 0,
            }),
            ..CostSpec::default()
        };
        assert!(bargain_spec.requires_v6());
        assert!(bargain_spec.has_bargain());
        assert!(bargain_spec.validate().is_ok());
        assert!(bargain_spec.validate_for_activation().is_err());

        let bargain_rt: CostSpec =
            serde_json::from_str(&serde_json::to_string(&bargain_spec).unwrap()).unwrap();
        assert_eq!(bargain_rt, bargain_spec);

        let empty_bargain = CostSpec {
            bargain: Some(BargainCostSpec {
                instance_id: String::new(),
                generic_reduction: 0,
            }),
            ..CostSpec::default()
        };
        assert!(empty_bargain.validate().is_err());

        let unpaid_bargain = CostDeclaration::default();
        assert!(unpaid_bargain.validate_for(Some(&bargain_spec)).is_ok());
        assert!(!unpaid_bargain.is_bargained(None, Some(&bargain_spec)));
        assert!(!unpaid_bargain.is_bargained(Some("front:bargain:1"), Some(&bargain_spec)));

        let paid_bargain = CostDeclaration {
            bargain_sacrifice: Some(obj(20)),
            ..CostDeclaration::default()
        };
        assert!(paid_bargain.validate_for(Some(&bargain_spec)).is_ok());
        assert!(paid_bargain.validate_for(None).is_err());
        assert!(paid_bargain.is_bargained(None, Some(&bargain_spec)));
        assert!(paid_bargain.is_bargained(Some("front:bargain:1"), Some(&bargain_spec)));
        assert!(!paid_bargain.is_bargained(Some("front:bargain:2"), Some(&bargain_spec)));

        let combined = CostSpec {
            objects: vec![ObjectCost::Discard],
            conspire: vec![ConspireCostSpec {
                instance_id: "front:conspire:1".into(),
            }],
            bargain: Some(BargainCostSpec {
                instance_id: "front:bargain:1".into(),
                generic_reduction: 0,
            }),
            ..CostSpec::default()
        };
        let overlap_bargain_conspire = CostDeclaration {
            objects: vec![ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 0,
                object: obj(30),
            }],
            bargain_sacrifice: Some(obj(20)),
            conspire_paid: vec![ConspirePayment {
                instance_id: "front:conspire:1".into(),
                creatures: [obj(20), obj(21)],
            }],
            ..CostDeclaration::default()
        };
        assert!(overlap_bargain_conspire.validate_for(Some(&combined)).is_err());

        let overlap_bargain_object = CostDeclaration {
            objects: vec![ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 0,
                object: obj(20),
            }],
            bargain_sacrifice: Some(obj(20)),
            ..CostDeclaration::default()
        };
        assert!(overlap_bargain_object.validate_for(Some(&combined)).is_err());
    }


    #[test]
    fn cast_mode_limit_cost_spec_validates_roundtrips_and_enforces_decl_bounds() {
        for condition in [
            CastModeLimitCondition::ControlsCommander,
            CastModeLimitCondition::ControlsWizard,
        ] {
            let spec = CostSpec {
                cast_mode_limit: Some(CastModeLimitSpec { condition }),
                ..CostSpec::default()
            };
            assert!(spec.requires_v6());
            assert!(spec.has_cast_mode_limit());
            assert!(spec.validate().is_ok());
            assert!(spec.validate_for_activation().is_err());
            let encoded = serde_json::to_string(&spec).expect("serialize cast_mode_limit");
            let decoded: CostSpec =
                serde_json::from_str(&encoded).expect("deserialize cast_mode_limit");
            assert_eq!(decoded, spec);

            let one = CostDeclaration {
                declared_modes: vec![ModeId(0)],
                ..CostDeclaration::default()
            };
            let two = CostDeclaration {
                declared_modes: vec![ModeId(0), ModeId(1)],
                ..CostDeclaration::default()
            };
            let three = CostDeclaration {
                declared_modes: vec![ModeId(0), ModeId(1), ModeId(2)],
                ..CostDeclaration::default()
            };
            let dup = CostDeclaration {
                declared_modes: vec![ModeId(1), ModeId(1)],
                ..CostDeclaration::default()
            };
            assert!(one.validate_for(Some(&spec)).is_ok());
            assert!(two.validate_for(Some(&spec)).is_ok());
            assert!(three.validate_for(Some(&spec)).is_err());
            assert!(dup.validate_for(Some(&spec)).is_err());
        }

        let conflict = CostSpec {
            cast_mode_limit: Some(CastModeLimitSpec {
                condition: CastModeLimitCondition::ControlsCommander,
            }),
            entwine: Some(EntwineCostSpec {
                mode_ids: vec![ModeId(0), ModeId(1)],
                mana: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
            }),
            ..CostSpec::default()
        };
        assert!(conflict.validate().is_err());
    }


    #[test]
    fn discard_squad_needs_ordered_distinct_payments_for_every_repetition() {
        let slot = CostSlotId(0);
        let mut spec = CostSpec {
            addons: vec![RepeatableAddon { slot, mana: ManaCost { generic:1, colored:[0;6] } }],
            paid_entry_copy: Some(PaidEntryCopyCostSpec {
                instance_id:"squad-test".into(), keyword:PaidEntryCopyKeyword::SquadWithDiscard, slot,
            }),
            ..Default::default()
        };
        spec.validate().unwrap();
        let mut decl = CostDeclaration {
            addons: vec![DeclaredAddon { slot, repetitions:0 }], ..Default::default()
        };
        decl.validate_for(Some(&spec)).unwrap();
        decl.addons[0].repetitions = 2;
        assert!(decl.validate_for(Some(&spec)).is_err());
        decl.objects = vec![ObjectCostChoice { slot, occurrence:0, object:obj(2) },
            ObjectCostChoice { slot, occurrence:1, object:obj(3) }];
        decl.validate_for(Some(&spec)).unwrap();
        decl.objects[1].object = obj(2);
        assert!(decl.validate_for(Some(&spec)).is_err());
        decl.objects[1].object = obj(3);
        decl.objects[1].occurrence = 0;
        assert!(decl.validate_for(Some(&spec)).is_err());
        spec.addons[0].mana.generic = 2;
        assert!(spec.validate().is_err());
    }

    #[test]
    fn paid_entry_copy_spec_validates_offspring_and_squad_caps() {
        let make_spec = |keyword: PaidEntryCopyKeyword| CostSpec {
            addons: vec![RepeatableAddon {
                slot: CostSlotId(0),
                mana: ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 1, 0, 0],
                },
            }],
            paid_entry_copy: Some(PaidEntryCopyCostSpec {
                instance_id: "front:n1".into(),
                keyword,
                slot: CostSlotId(0),
            }),
            ..CostSpec::default()
        };
        let offspring = make_spec(PaidEntryCopyKeyword::Offspring);
        assert!(offspring.has_paid_entry_copy());
        assert!(offspring.requires_v6());
        assert!(offspring.validate().is_ok());
        assert!(offspring.validate_for_activation().is_err());
        let rt: CostSpec =
            serde_json::from_str(&serde_json::to_string(&offspring).unwrap()).unwrap();
        assert_eq!(rt, offspring);

        let decl = |repetitions: u32| CostDeclaration {
            addons: vec![DeclaredAddon {
                slot: CostSlotId(0),
                repetitions,
            }],
            ..CostDeclaration::default()
        };
        assert!(decl(0).validate_for(Some(&offspring)).is_ok());
        assert!(decl(1).validate_for(Some(&offspring)).is_ok());
        assert!(decl(2).validate_for(Some(&offspring)).is_err());

        let squad = make_spec(PaidEntryCopyKeyword::Squad);
        assert!(squad.validate().is_ok());
        assert!(decl(0).validate_for(Some(&squad)).is_ok());
        assert!(decl(1).validate_for(Some(&squad)).is_ok());
        assert!(decl(3).validate_for(Some(&squad)).is_ok());

        let orphan = CostSpec {
            paid_entry_copy: Some(PaidEntryCopyCostSpec {
                instance_id: "front:n1".into(),
                keyword: PaidEntryCopyKeyword::Squad,
                slot: CostSlotId(0),
            }),
            ..CostSpec::default()
        };
        assert!(orphan.validate().is_err());

        let blank_id = CostSpec {
            addons: vec![RepeatableAddon {
                slot: CostSlotId(0),
                mana: ManaCost {
                    generic: 2,
                    colored: [0; 6],
                },
            }],
            paid_entry_copy: Some(PaidEntryCopyCostSpec {
                instance_id: "   ".into(),
                keyword: PaidEntryCopyKeyword::Offspring,
                slot: CostSlotId(0),
            }),
            ..CostSpec::default()
        };
        assert!(blank_id.validate().is_err());

        let legacy: CostSpec = serde_json::from_str(r#"{"x_units":1}"#).unwrap();
        assert!(legacy.paid_entry_copy.is_none());
    }

    #[test]
    fn casualty_cost_spec_and_declaration_validate_roundtrip_and_disjointness() {
        let obj = |id: u64| ObjectRef {
            id: crate::game::state::ObjectId(id),
            incarnation: 1,
        };
        let casualty_spec = CostSpec {
            x_units: 1,
            casualty: vec![
                CasualtyCostSpec {
                    instance_id: "front:casualty:line:1".into(),
                    minimum_power: 3,
                },
                CasualtyCostSpec {
                    instance_id: "front:casualty:line:2".into(),
                    minimum_power: 1,
                },
            ],
            ..CostSpec::default()
        };
        assert!(casualty_spec.requires_v6());
        assert!(casualty_spec.has_casualty());
        assert!(casualty_spec.validate().is_ok());
        assert!(casualty_spec.validate_for_activation().is_err());

        let rt: CostSpec =
            serde_json::from_str(&serde_json::to_string(&casualty_spec).unwrap()).unwrap();
        assert_eq!(rt, casualty_spec);

        let zero_power = CostSpec {
            casualty: vec![CasualtyCostSpec {
                instance_id: "front:casualty:line:1".into(),
                minimum_power: 0,
            }],
            ..CostSpec::default()
        };
        assert!(zero_power.validate().is_err());

        let empty_id = CostSpec {
            casualty: vec![CasualtyCostSpec {
                instance_id: String::new(),
                minimum_power: 1,
            }],
            ..CostSpec::default()
        };
        assert!(empty_id.validate().is_err());

        let dup_id = CostSpec {
            casualty: vec![
                CasualtyCostSpec {
                    instance_id: "front:casualty:line:1".into(),
                    minimum_power: 1,
                },
                CasualtyCostSpec {
                    instance_id: "front:casualty:line:1".into(),
                    minimum_power: 2,
                },
            ],
            ..CostSpec::default()
        };
        assert!(dup_id.validate().is_err());

        let unpaid = CostDeclaration {
            announced_x: Some(2),
            ..CostDeclaration::default()
        };
        assert!(unpaid.validate_for(Some(&casualty_spec)).is_ok());
        assert!(unpaid.casualty_payment("front:casualty:line:1").is_none());

        let paid_one = CostDeclaration {
            announced_x: Some(2),
            casualty_paid: vec![CasualtyPayment {
                instance_id: "front:casualty:line:1".into(),
                creature: obj(41),
            }],
            ..CostDeclaration::default()
        };
        assert!(paid_one.validate_for(Some(&casualty_spec)).is_ok());
        assert!(paid_one.validate_for(None).is_err());
        assert!(paid_one.casualty_payment("front:casualty:line:1").is_some());
        let paid_rt: CostDeclaration =
            serde_json::from_str(&serde_json::to_string(&paid_one).unwrap()).unwrap();
        assert_eq!(paid_rt, paid_one);

        let unknown_instance = CostDeclaration {
            announced_x: Some(0),
            casualty_paid: vec![CasualtyPayment {
                instance_id: "front:casualty:line:99".into(),
                creature: obj(41),
            }],
            ..CostDeclaration::default()
        };
        assert!(unknown_instance.validate_for(Some(&casualty_spec)).is_err());

        let reused_creature = CostDeclaration {
            announced_x: Some(0),
            casualty_paid: vec![
                CasualtyPayment {
                    instance_id: "front:casualty:line:1".into(),
                    creature: obj(41),
                },
                CasualtyPayment {
                    instance_id: "front:casualty:line:2".into(),
                    creature: obj(41),
                },
            ],
            ..CostDeclaration::default()
        };
        assert!(reused_creature.validate_for(Some(&casualty_spec)).is_err());
    }


    #[test]
    fn announced_x_bounds_are_scoped_to_their_price_kind() {
        let activation = CostSpec {
            x_units: 1,
            x_min: 1,
            ..CostSpec::default()
        };
        assert!(activation.validate_for_activation().is_ok());
        assert!(activation.validate().is_err());
        assert!(activation.requires_v6());
        for x in [0, 1, 2] {
            let declaration = CostDeclaration {
                announced_x: Some(x),
                ..CostDeclaration::default()
            };
            assert_eq!(declaration.validate_for(Some(&activation)).is_ok(), x >= 1);
        }
        let spell = CostSpec {
            x_units: 1,
            x_limit: Some(AnnouncedXLimit::PlayersInGame),
            ..CostSpec::default()
        };
        assert!(spell.validate().is_ok());
        assert!(spell.validate_for_activation().is_err());
        assert!(spell.requires_v6());
    }

}
