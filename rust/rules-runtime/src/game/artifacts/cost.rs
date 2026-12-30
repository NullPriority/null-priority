//! Closed additional object prices and their authoritative payment linkage.

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

use super::action_targets::{DamageShare, DeclaredTargetGroup};
use super::activation_requirements::{PaidActivationPrice, PaidCounterCost};
use super::cast_permissions::CastMethod;
use super::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};
use super::{
    AbilityId, ActivationCost, CardType, ControllerRelation, ManaBundle, ManaCost, ManaOutput,
    ObjectPredicate,
};
use crate::game::events::{DamageSource, EventId};
use crate::game::state::{
    ConsumedPlayPermission, ObjectRef, PlayPermissionId, SeatId, SpentManaPortion, Zone,
};
use crate::game::wire::{Error, ErrorCode};

/// Stable zero-based position in the normalized price, independent of targets.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(transparent)]
pub struct CostSlotId(pub u16);

/// Stable normalized mode ordinal, never inferred from a selected target or price.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(transparent)]
pub struct ModeId(pub u16);

impl CostSlotId {
    /// Reserved for a printed cost paid with the ability's own source.
    pub const SOURCE: Self = Self(u16::MAX);
}

/// Additional object operands only. The owning spell/activation still supplies
/// its base mana cost, timing, and source access.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CostSpec {
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub objects: Vec<ObjectCost>,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub x_units: u16,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub kicker: Option<ManaCost>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub addons: Vec<RepeatableAddon>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RepeatableAddon {
    pub slot: CostSlotId,
    pub mana: ManaCost,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeclaredAddon {
    pub slot: CostSlotId,
    pub repetitions: u32,
}

fn is_zero(value: &u16) -> bool {
    *value == 0
}
fn is_false(value: &bool) -> bool {
    !*value
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ObjectCost {
    /// Sacrifice a live battlefield object in a closed role controlled by the payer.
    Sacrifice {
        predicate: ObjectPredicate,
    },
    /// Discard another card from the payer's hand.
    Discard,
    Selected {
        term: SelectedCost,
    },
}

impl ObjectCost {
    pub fn count(&self) -> u16 {
        match self {
            Self::Selected { term } => term.count,
            Self::Sacrifice { .. } | Self::Discard => 1,
        }
    }
}

fn mana_cost_is_nonzero(cost: ManaCost) -> bool {
    cost.generic != 0 || cost.colored != [0; 6]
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
    if declaration.kicker_paid {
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

impl CostSpec {
    pub fn validate(&self) -> Result<(), Error> {
        self.validate_shape(false)
    }

    pub fn validate_for_activation(&self) -> Result<(), Error> {
        self.validate_shape(true)
    }

    fn validate_shape(&self, activation: bool) -> Result<(), Error> {
        if self.objects.len() > 1
            || self.objects.is_empty()
                && self.x_units == 0
                && self.kicker.is_none()
                && self.addons.is_empty()
            || self.x_units > 0 && self.kicker.is_some()
            || !self.addons.is_empty() && (activation || self.kicker.is_some())
            || self.addons.len() > 1
            || self
                .addons
                .iter()
                .enumerate()
                .any(|(index, addon)| addon.slot.0 as usize != index || !mana_cost_is_nonzero(addon.mana))
            || self.kicker.is_some_and(|cost| !mana_cost_is_nonzero(cost))
        {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "This combination of object, X or optional mana prices is not admitted",
            ));
        }
        if let [ObjectCost::Sacrifice { predicate }] = self.objects.as_slice() {
            predicate.validate()?;
            let expected = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            };
            let goblin = ObjectPredicate {
                types_any: Vec::new(),
                subtypes_any: vec!["goblin".into()],
                ..expected.clone()
            };
            if predicate != &expected && (!activation || predicate != &goblin) {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Sacrifice price requires an admitted payer-controlled battlefield role",
                ));
            }
        }
        if let [ObjectCost::Selected { term }] = self.objects.as_slice() {
            term.validate()?;
        }
        Ok(())
    }

    pub fn requires_v6(&self) -> bool {
        !self.addons.is_empty()
            || self
                .objects
                .iter()
                .any(|term| matches!(term, ObjectCost::Selected { .. }))
    }

    pub fn object(&self, slot: CostSlotId) -> Option<&ObjectCost> {
        self.objects.get(usize::from(slot.0))
    }
}

/// Existing ActivationSpec remains the one owner for all mana production.
/// This is the extra guard called for a nonzero input on its mana result.
pub fn validate_priced_mana_input(cost: ActivationCost, output: &ManaOutput) -> Result<(), Error> {
    if cost.tap_source
        && !cost.sacrifice_source
        && !cost.has_non_mana_payment()
        && cost.mana.generic == 1
        && cost.mana.colored == [0; 6]
        && matches!(output, ManaOutput::FixedBundle(bundle)
            if bundle.iter().copied().map(u64::from).sum::<u64>() == 2)
    {
        return Ok(());
    }
    Err(Error::new(
        ErrorCode::UnsupportedCapability,
        "Priced mana requires one generic plus tap for one simultaneous fixed two-unit output",
    ))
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub announced_x: Option<u32>,
    /// Only a verified retained record can carry Y. No current spell grants it.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub announced_y: Option<u32>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub kicker_paid: bool,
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
        let authored: Vec<(usize, u16)> = cost
            .into_iter()
            .flat_map(|spec| spec.objects.iter())
            .enumerate()
            .flat_map(|(slot, term)| (0..term.count()).map(move |occurrence| (slot, occurrence)))
            .collect();
        let addons = cost
            .into_iter()
            .flat_map(|spec| spec.addons.iter())
            .map(|addon| addon.slot);
        let escape_slot = cost.map_or(0, |spec| spec.objects.len());
        let objects_match = if self.cast_method == CastMethod::Escape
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
        if (self.cast_method == CastMethod::WithoutManaCost && self.play_permission.is_none())
            || (matches!(self.cast_method, CastMethod::Flashback | CastMethod::Escape)
                && self.play_permission.is_some())
            || (self.cast_method != CastMethod::Printed && self.announced_x.is_some_and(|x| x != 0))
            || self.announced_y.is_some() && self.announced_x.is_none()
            || self.announced_x.is_some() != cost.is_some_and(|spec| spec.x_units > 0)
            || self.kicker_paid && !cost.is_some_and(|spec| spec.kicker.is_some())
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
}

/// Closed keyword grants permitted on a kicked self-entry counter declaration.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum KickerEntryKeyword {
    Flying,
    FirstStrike,
    Haste,
    Trample,
}

/// Authored kicked-entry +1/+1 counter replacement declaration bound to the
/// card's ordinary kicker payment receipt.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct KickerEntryCounterSpec {
    pub counter_amount: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub keyword: Option<KickerEntryKeyword>,
}

impl KickerEntryCounterSpec {
    pub fn validate(&self) -> Result<(), Error> {
        if self.counter_amount == 0 || self.counter_amount > i32::MAX as u32 {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Kicked entry requires a positive bounded +1/+1 counter count",
            ));
        }
        Ok(())
    }

    /// Resolve the entering counter count strictly from the verified paid-cost
    /// receipt. Fails closed when the receipt is invalid or forged.
    pub fn counters_for(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
    ) -> Result<u32, Error> {
        self.validate()?;
        receipt.validate_for(cost)?;
        if !receipt.declaration.kicker_paid {
            return Ok(0);
        }
        if !cost.is_some_and(|spec| spec.kicker.is_some()) {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Kicked entry receipt lacks its authored kicker price",
            ));
        }
        Ok(self.counter_amount)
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
    /// Distinct WUBRG colors in the actual final committed payment. Concrete
    /// count and colorless mana are retained separately in `mana_spent`.
    pub fn mana_colors_spent(&self) -> impl Iterator<Item = super::ManaColor> + '_ {
        super::ManaColor::ALL.into_iter().filter(|&color| {
            color != super::ManaColor::Colorless && self.mana_spent[color.index()] != 0
        })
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
        if self.ability.is_empty()
            || self.default_destination.is_some_and(|zone| {
                !matches!(zone, Zone::Battlefield | Zone::Graveyard | Zone::Exile)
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
                    let spec_object = cost.and_then(|spec| spec.object(selected.slot));
                    let expects_tap = matches!(
                        spec_object,
                        Some(ObjectCost::Selected { term })
                            if term.operation == SelectedOperation::Tap
                    );
                    let forbids_source = matches!(
                        spec_object,
                        Some(ObjectCost::Selected { term })
                            if term.access == PayerAccess::OwnGraveyard
                                && term.source_relation == SourceRelation::Another
                    ) || (spec_object.is_none()
                        && self.declaration.cast_method == CastMethod::Escape);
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
}
