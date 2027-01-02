//! Committed payment declarations and receipts, with authored cost compatibility paths.

pub use np_rules_state_data::artifacts::cost::{
    CasualtyPayment, ConspirePayment, CostDeclaration, DeclaredAddon, ObjectCostChoice,
    PaidCostReceipt, PaidGrantedPlay, PaidObjectCost, PrintedSymbolPayment, SplicePayment,
    WaterbendPayment,
};

use std::collections::BTreeSet;

use super::cast_permissions::CastMethod;
use super::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};
use super::{ManaBundle, ManaColor};
use np_game_catalog::wire::{Error, ErrorCode};
pub use np_game_types::identity::{CostSlotId, ModeId};
use np_rules_state::ConsumedPlayPermissionExt as _;
use np_rules_state_data::state::{SpentManaPortion, Zone};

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

pub fn validate_required_colored_mana(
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

pub trait CostDeclarationExt: Sized {
    fn validate_for(&self, cost: Option<&CostSpec>) -> Result<(), Error>;
    fn repetitions(&self, slot: CostSlotId) -> Option<u32>;
    fn modes(&self) -> &[ModeId];
    fn is_bargained(&self, instance_id: Option<&str>, cost: Option<&CostSpec>) -> bool;
    fn conspire_payment(&self, instance_id: &str) -> Option<&ConspirePayment>;
    fn casualty_payment(&self, instance_id: &str) -> Option<&CasualtyPayment>;
}

impl CostDeclarationExt for CostDeclaration {
    fn validate_for(&self, cost: Option<&CostSpec>) -> Result<(), Error> {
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
                Error::new(
                    ErrorCode::InvalidSelection,
                    "selected X price needs a bounded announced X",
                )
            })?)
        } else {
            None
        };
        let authored: Vec<(usize, u16)> = cost
            .into_iter()
            .flat_map(|spec| {
                spec.objects
                    .iter()
                    .chain(spec.kicker_object.as_deref().filter(|_| self.kicker_paid))
            })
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
            authored.is_empty()
                && self.repetitions(slot).is_some_and(|count| {
                    usize::try_from(count).ok() == Some(self.objects.len())
                        && count <= u16::MAX as u32
                        && self.objects.iter().enumerate().all(|(i, choice)| {
                            choice.slot == slot && usize::from(choice.occurrence) == i
                        })
                })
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
        } else if self.cast_method == CastMethod::Escape && self.objects.len() > authored.len() {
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
        if self.resolution_parent.is_some_and(|id| {
            id.0 == 0
                || !matches!(
                    self.cast_method,
                    CastMethod::WithoutManaCost | CastMethod::Printed | CastMethod::Awaken
                )
                || self.play_permission.is_some()
        }) || (self.cast_method == CastMethod::WithoutManaCost
            && self.play_permission.is_none()
            && self.resolution_parent.is_none())
            || (matches!(
                self.cast_method,
                CastMethod::Flashback
                    | CastMethod::Escape
                    | CastMethod::WebSlinging
                    | CastMethod::GraveyardDiscard
                    | CastMethod::GraveyardPaid
                    | CastMethod::JumpStart
                    | CastMethod::Aftermath
                    | CastMethod::Harmonize
                    | CastMethod::Offering
                    | CastMethod::Sneak
            ) && self.play_permission.is_some())
            || (!self.cast_method.permits_announced_mana_x()
                && self.announced_x.is_some_and(|x| x != 0))
            || self.announced_y.is_some() && self.announced_x.is_none()
            || self.announced_x.is_some()
                != cost.is_some_and(|spec| {
                    spec.x_units > 0
                        || spec.loyalty_x
                        || spec.has_announced_x_life()
                        || spec.announced_x_objects
                })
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
    fn repetitions(&self, slot: CostSlotId) -> Option<u32> {
        self.addons
            .iter()
            .find(|addon| addon.slot == slot)
            .map(|addon| addon.repetitions)
    }
    fn modes(&self) -> &[ModeId] {
        if let Some(mode) = self.mode.as_ref() {
            std::slice::from_ref(mode)
        } else {
            &self.declared_modes
        }
    }
    fn is_bargained(&self, instance_id: Option<&str>, cost: Option<&CostSpec>) -> bool {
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
    fn conspire_payment(&self, instance_id: &str) -> Option<&ConspirePayment> {
        self.conspire_paid
            .iter()
            .find(|payment| payment.instance_id == instance_id)
    }
    fn casualty_payment(&self, instance_id: &str) -> Option<&CasualtyPayment> {
        self.casualty_paid
            .iter()
            .find(|payment| payment.instance_id == instance_id)
    }
}

pub trait PaidCostReceiptExt: Sized {
    fn total_mana_spent(&self) -> Result<u32, Error>;
    fn mana_colors_spent(&self) -> impl Iterator<Item = ManaColor> + '_;
    fn is_bargained(&self, instance_id: Option<&str>, cost: Option<&CostSpec>) -> bool;
    fn conspire_paid(&self) -> &[ConspirePayment];
    fn casualty_paid(&self) -> &[CasualtyPayment];
    fn splice_paid(&self) -> &[SplicePayment];
    fn validate_for(&self, cost: Option<&CostSpec>) -> Result<(), Error>;
    fn validate_life_payment_receipt(&self, cost: Option<&CostSpec>) -> Result<u32, Error>;
    fn paid_addon_count(&self, slot: CostSlotId) -> Option<u32>;
    fn checked_addon_count(&self, cost: Option<&CostSpec>, slot: CostSlotId) -> Result<u32, Error>;
    fn object_for_slot(&self, slot: CostSlotId) -> Option<&PaidObjectCost>;
    fn departure_for_source(&self) -> Option<&PaidObjectCost>;
}

impl PaidCostReceiptExt for PaidCostReceipt {
    fn total_mana_spent(&self) -> Result<u32, Error> {
        self.mana_spent.into_iter().try_fold(0u32, |sum, units| {
            sum.checked_add(units)
                .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Paid mana total overflow"))
        })
    }
    fn mana_colors_spent(&self) -> impl Iterator<Item = ManaColor> + '_ {
        ManaColor::ALL
            .into_iter()
            .filter(|&color| color != ManaColor::Colorless && self.mana_spent[color.index()] != 0)
    }
    fn is_bargained(&self, instance_id: Option<&str>, cost: Option<&CostSpec>) -> bool {
        self.declaration.is_bargained(instance_id, cost)
    }
    fn conspire_paid(&self) -> &[ConspirePayment] {
        &self.declaration.conspire_paid
    }
    fn casualty_paid(&self) -> &[CasualtyPayment] {
        &self.declaration.casualty_paid
    }
    fn splice_paid(&self) -> &[SplicePayment] {
        &self.declaration.splice_paid
    }
    fn validate_for(&self, cost: Option<&CostSpec>) -> Result<(), Error> {
        self.declaration
            .validate_for(cost)
            .map_err(|error| Error::new(ErrorCode::InvalidState, error.to_string()))?;
        let mut departures = BTreeSet::new();
        validate_spent_sources(self.mana_spent, &self.spent_sources)?;
        validate_required_colored_mana(self.mana_spent, &self.declaration, cost)?;
        if cost.is_some_and(|spec| spec.kicker_life.is_some()) {
            self.validate_life_payment_receipt(cost)?;
            if self.activation_price.is_some() != self.declaration.kicker_paid {
                return Err(Error::new(
                    ErrorCode::InvalidState,
                    "Life kicker witness differs from declared payment",
                ));
            }
        }
        if self.ability.is_empty()
            || self.default_destination.is_some_and(|zone| {
                !matches!(
                    zone,
                    Zone::Battlefield | Zone::Graveyard | Zone::Exile | Zone::Hand
                )
            })
            || self.granted_play.as_ref().map(|grant| grant.permission.id())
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
                        .and_then(|spec| {
                            spec.object_with_kicker(selected.slot, self.declaration.kicker_paid)
                        })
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
    fn validate_life_payment_receipt(&self, cost: Option<&CostSpec>) -> Result<u32, Error> {
        let (fixed, announced_x_life_count) = match cost {
            Some(spec) => (
                spec.checked_life_payment_total()?
                    .checked_add(spec.kicked_life_amount(self.declaration.kicker_paid))
                    .ok_or_else(|| {
                        Error::new(ErrorCode::InvalidState, "Life kicker total overflows")
                    })?,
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
    fn paid_addon_count(&self, slot: CostSlotId) -> Option<u32> {
        (!self.ability.is_empty())
            .then(|| self.declaration.repetitions(slot))
            .flatten()
    }
    fn checked_addon_count(&self, cost: Option<&CostSpec>, slot: CostSlotId) -> Result<u32, Error> {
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
    fn object_for_slot(&self, slot: CostSlotId) -> Option<&PaidObjectCost> {
        let mut payments = self.objects.iter().filter(|paid| paid.slot == slot);
        let payment = payments.next()?;
        payments.next().is_none().then_some(payment)
    }
    fn departure_for_source(&self) -> Option<&PaidObjectCost> {
        self.source_payment.as_ref().or_else(|| {
            self.objects
                .iter()
                .find(|paid| paid.object == self.announced_source)
        })
    }
}

pub trait KickerEntryCounterSpecExt: Sized {
    /// Resolve the entering counter count strictly from the verified paid-cost
    /// receipt. Fails closed when the receipt is invalid or forged.
    fn counters_for(&self, receipt: &PaidCostReceipt, cost: Option<&CostSpec>)
        -> Result<u32, Error>;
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
