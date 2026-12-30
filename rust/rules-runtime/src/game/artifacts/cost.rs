//! Closed additional object prices and their authoritative payment linkage.

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

use super::action_targets::{DamageShare, DeclaredTargetGroup};
use super::activation_requirements::{PaidActivationPrice, PaidCounterCost};
use super::cast_permissions::CastMethod;
use super::selected_cost::SelectedCost;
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
            || self.addons.iter().enumerate().any(|(index, addon)| {
                addon.slot.0 as usize != index
                    || addon.mana.generic == 0 && addon.mana.colored == [0; 6]
            })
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
        let authored = cost
            .into_iter()
            .flat_map(|spec| spec.objects.iter())
            .enumerate()
            .flat_map(|(slot, term)| (0..term.count()).map(move |occurrence| (slot, occurrence)));
        let addons = cost
            .into_iter()
            .flat_map(|spec| spec.addons.iter())
            .map(|addon| addon.slot);
        let mut physical_sources = BTreeSet::new();
        if (self.cast_method == CastMethod::WithoutManaCost && self.play_permission.is_none())
            || (self.cast_method == CastMethod::Flashback && self.play_permission.is_some())
            || (self.cast_method != CastMethod::Printed && self.announced_x.is_some_and(|x| x != 0))
            || self.announced_y.is_some() && self.announced_x.is_none()
            || self.announced_x.is_some() != cost.is_some_and(|spec| spec.x_units > 0)
            || self.kicker_paid && !cost.is_some_and(|spec| spec.kicker.is_some())
            || self.mode.is_some() && !self.declared_modes.is_empty()
            || !self.addons.iter().map(|addon| addon.slot).eq(addons)
            || !self
                .objects
                .iter()
                .map(|choice| (usize::from(choice.slot.0), choice.occurrence))
                .eq(authored)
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
        let mut unattributed = self.mana_spent;
        for payment in &self.spent_sources {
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
                    paid.slot != selected.slot
                        || paid.occurrence != selected.occurrence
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
