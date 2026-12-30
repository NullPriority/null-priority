//! Closed additional object prices and their authoritative payment linkage.

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

use super::{
    AbilityId, ActivationCost, CardType, ControllerRelation, ManaBundle, ManaCost, ManaOutput,
    ObjectPredicate,
};
use crate::game::events::{DamageSource, EventId};
use crate::game::state::{ObjectRef, SeatId, Zone};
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
    /// Sacrifice a live battlefield creature controlled by the payer.
    Sacrifice { predicate: ObjectPredicate },
    /// Discard another card from the payer's hand.
    Discard,
}

impl CostSpec {
    pub fn validate(&self) -> Result<(), Error> {
        if self.objects.len() > 1
            || self.objects.is_empty() && self.x_units == 0 && self.kicker.is_none()
            || self.x_units > 0 && self.kicker.is_some()
            || self
                .kicker
                .is_some_and(|cost| cost.colored == [0; 6] && cost.generic == 0)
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
            if predicate != &expected {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Sacrifice price requires one creature controlled by the payer",
                ));
            }
        }
        Ok(())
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub announced_x: Option<u32>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub kicker_paid: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mode: Option<ModeId>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ObjectCostChoice {
    pub slot: CostSlotId,
    pub object: ObjectRef,
}

impl CostDeclaration {
    /// Check immutable slot shape. Action commitment checks actual legality,
    /// reservation, consent and availability against its staged state.
    pub fn validate_for(&self, cost: Option<&CostSpec>) -> Result<(), Error> {
        let required = cost.map_or(0, |spec| spec.objects.len());
        let mut physical_sources = BTreeSet::new();
        if self.announced_x.is_some() != cost.is_some_and(|spec| spec.x_units > 0)
            || self.kicker_paid && !cost.is_some_and(|spec| spec.kicker.is_some())
            || self.objects.len() != required
            || self.objects.iter().enumerate().any(|(index, choice)| {
                usize::from(choice.slot.0) != index || !physical_sources.insert(choice.object.id)
            })
        {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Additional price choices do not bind the exact object cost slots",
            ));
        }
        Ok(())
    }
}

/// Exact old incarnation and committed paid-departure event, never a current
/// object search or an unverified caller-supplied observation.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaidObjectCost {
    pub slot: CostSlotId,
    pub object: ObjectRef,
    pub departure_event: EventId,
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
    pub objects: Vec<PaidObjectCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_damage: Option<DamageSource>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_payment: Option<PaidObjectCost>,
}

impl PaidCostReceipt {
    /// Verify the link structure after restore. Scheduler/event authority
    /// must also verify each paid event's actor, ability, cause and old ref.
    pub fn validate_for(&self, cost: Option<&CostSpec>) -> Result<(), Error> {
        self.declaration
            .validate_for(cost)
            .map_err(|error| Error::new(ErrorCode::InvalidState, error.to_string()))?;
        let mut departures = BTreeSet::new();
        if self.ability.is_empty()
            || self.source_damage.is_some_and(|source| {
                source.object != Some(self.announced_source) || source.controller != self.payer
            })
            || self.source_payment.is_some_and(|paid| {
                paid.slot != CostSlotId::SOURCE
                    || paid.object != self.announced_source
                    || paid.departure_event.0 == 0
                    || !departures.insert(paid.departure_event)
            })
            || self.objects.len() != self.declaration.objects.len()
            || self
                .objects
                .iter()
                .zip(&self.declaration.objects)
                .any(|(paid, selected)| {
                    paid.slot != selected.slot
                        || paid.object != selected.object
                        || paid.departure_event.0 == 0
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

    pub fn object_for_slot(&self, slot: CostSlotId) -> Option<&PaidObjectCost> {
        self.objects
            .get(usize::from(slot.0))
            .filter(|paid| paid.slot == slot)
    }
}
