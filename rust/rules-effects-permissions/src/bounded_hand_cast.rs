//! A private, immediate cast from the resolving controller's hand (CR 608.2g).

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::bounded_hand_cast::{BoundedHandCastRequest};

use super::{EffectProgress, PendingInstruction, completed, invalid_state, path, pending_effect};
pub mod bounds;

use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::{CardDefinition, CardType, Operation};
use np_rules_state_data::artifacts::Catalog;
use np_card_program::artifacts::instruction::BoundedHandCastLimit;
use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
use np_rules_state_data::events::EventId;
pub use bounds::admits_parent;
use crate::host::{ChildAuthority, ChildRequest, EffectsPermissionsHost};
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{Action, ChoiceSlot, ChoiceValue, Error, Offer, OfferId, Selection};
use serde::{Deserialize, Serialize};

const SLOT: &str = "bounded_hand_cast";
const DECLINE: &str = "decline";


pub trait BoundedHandCastRequestExt: Sized {
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn decline_slot(&self) -> ChoiceSlot;
    fn child_request(&self, source: ObjectRef) -> Result<ChildRequest, Error>;
    fn validate_authored(
        &self, host: &dyn EffectsPermissionsHost, state: &State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<(), Error>;
    fn offers(
        &self, host: &dyn EffectsPermissionsHost, state: &State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<Vec<Offer>, Error>;
    fn resume(
        &self, host: &dyn EffectsPermissionsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry,
        selection: &Selection, grant: &NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error>;
}

impl BoundedHandCastRequestExt for BoundedHandCastRequest {
    fn actor(&self) -> SeatId { self.actor }
    fn path(&self) -> &InstructionPath { &self.path }
    fn decline_slot(&self) -> ChoiceSlot {
        ChoiceSlot {
            id: SLOT.into(), min: 1, max: 1,
            options: vec![ChoiceValue::Option { id: DECLINE.into() }],
        }
    }
    fn child_request(&self, source: ObjectRef) -> Result<ChildRequest, Error> {
        if !self.candidates.contains(&source) {
            return Err(invalid_state("Bounded cast requires an offered hand card"));
        }
        Ok(request(source, self.origin, self.limit))
    }
    fn validate_authored(
        &self, host: &dyn EffectsPermissionsHost, state: &State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<(), Error> {
        let op = authored(catalog, entry, &self.path)?;
        if entry.object.controller != self.actor
            || bounds::live_bound(state, entry, op) != Some((self.origin, self.limit))
            || self.candidates.is_empty()
            || eligible(host, state, catalog, entry, op, self.origin, self.limit)? != self.candidates
        {
            return Err(invalid_state("Bounded cast differs from its authored private choice"));
        }
        Ok(())
    }
    fn offers(
        &self, host: &dyn EffectsPermissionsHost, state: &State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<Vec<Offer>, Error> {
        let mut offers = vec![Offer {
            id: OfferId(0), action: Action::Choose, choices: vec![self.decline_slot()],
        }];
        for (index, &source) in self.candidates.iter().enumerate() {
            let child = host.child_cast_declare(state, catalog, entry, request(source, self.origin, self.limit))?
                .ok_or_else(|| invalid_state("Bounded child is no longer available"))?;
            let id = u32::try_from(index + 1).map_err(|_| invalid_state("Too many bounded cast offers"))?;
            offers.push(Offer { id: OfferId(id), ..child });
        }
        Ok(offers)
    }
    fn resume(
        &self, host: &dyn EffectsPermissionsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry,
        selection: &Selection, grant: &NativeDecisionReceipt,
    ) -> Result<EffectProgress, Error> {
        self.validate_authored(host, state, catalog, entry)?;
        if grant.actor() != self.actor {
            return Err(invalid_state("Bounded cast reply changed its actor"));
        }
        if grant.matches_child_action(&Action::Choose) {
            let [choice] = selection.choices.as_slice() else {
                return Err(invalid_state("Bounded cast decline has no exact choice"));
            };
            if choice.slot != SLOT || choice.values != self.decline_slot().options {
                return Err(invalid_state("Bounded cast decline has an invalid choice"));
            }
            return Ok(completed(false));
        }
        let offer = self.offers(host, state, catalog, entry)?.into_iter().find(|offer| {
            grant.matches_child_action(&offer.action)
        }).ok_or_else(|| invalid_state("Bounded cast reply did not choose an offered spell"))?;
        let Action::Cast { source, .. } = offer.action else {
            return Err(invalid_state("Bounded cast reply has no child source"));
        };
        host.child_cast_cast_declared(state, catalog, entry, self.child_request(source)?, selection, grant)?;
        Ok(completed(true))
    }
}

/// The combat occurrence proves the public equipment incarnation even if it
/// left the battlefield between damage and the later trigger announcement.
pub fn disclosed_equipped_parent(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    cause: Option<EventId>,
) -> bool {
    let Some(occurrence) = entry.trigger_occurrence else { return false };
    let Some(ability_id) = entry.object.program.ability.as_deref() else { return false };
    if Some(occurrence.cause) != cause || entry.object.source != Some(source)
        || !catalog.card_for_ability(ability_id).is_some_and(|card| card.id == entry.object.program.card)
    {
        return false;
    }
    let Some(ability) = catalog.ability(ability_id) else { return false };
    let Some(op @ Operation::BoundedHandCast {
        limit: BoundedHandCastLimit::Amount(AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)),
        ..
    }) = ability.instructions.last() else { return false };
    admits_parent(op, ability)
        && crate::event_reads::event_at(state, occurrence.cause).is_some_and(|row|
            bounds::equipped_damage_bound(&row.kind, source, entry.object.controller).is_some())
}

fn hand() -> Zone { Zone::Hand }

fn is_hand(zone: &Zone) -> bool { *zone == Zone::Hand }

fn request(source: ObjectRef, origin: Zone, limit: u32) -> ChildRequest {
    ChildRequest {
        source,
        origin,
        limit,
        authority: ChildAuthority::BoundedHand,
    }
}

fn authored<'a>(
    catalog: &'a Catalog, entry: &StackEntry, active: &InstructionPath,
) -> Result<&'a Operation, Error> {
    if InstructionPath::flat(entry.instruction).as_ref() != Some(active) {
        return Err(invalid_state("Bounded cast must be a direct terminal instruction"));
    }
    path::operation_at(catalog, entry, active)
}

fn matches_card(op: &Operation, definition: &CardDefinition, limit: u32) -> bool {
    let Operation::BoundedHandCast { types_any, .. } = op else { return false };
    !definition.has_type(CardType::Land)
        && (types_any.is_empty() || types_any.iter().any(|&kind| definition.has_type(kind)))
        && definition.mana_cost.as_ref().map_or(0, |c| {
            u32::from(c.generic) + c.colored.iter().map(|&n| u32::from(n)).sum::<u32>()
        }) <= limit
}

/// Restore rechecks the same authored type and ceiling using the retained
/// exact private hand departure if this card has already become a spell.
pub fn permits_child(
    state: &State, catalog: &Catalog, op: &Operation, actor: SeatId,
    announcement: EventId, origin: Zone, limit: u32, child_source: ObjectRef,
) -> bool {
    if bounds::announced_bound(state, announcement, op) != Some((origin, limit)) {
        return false;
    }
    let definition = if let Ok(card) = state.object(child_source) {
        (card.zone == origin && card.owner == actor && card.physical.is_some() && !card.face_down
            && (origin != Zone::Command || card.commander.is_some()))
            .then(|| card.definition.as_str())
    } else {
        crate::event_reads::departure(state, child_source)
            .filter(|departure| departure.before.origin == origin
                && departure.before.owner == actor && departure.before.physical.is_some()
                && (origin != Zone::Command || departure.before.commander.is_some())
                && departure.destination == Zone::Stack)
            .map(|departure| departure.before.definition.as_str())
    };
    definition.and_then(|id| catalog.card(id))
        .is_some_and(|definition| matches_card(op, definition, limit))
}

fn eligible(
    host: &dyn EffectsPermissionsHost, state: &State, catalog: &Catalog, entry: &StackEntry, op: &Operation, origin: Zone, limit: u32,
) -> Result<Vec<ObjectRef>, Error> {
    let actor = entry.object.controller;
    let announcement = entry.public_announcement.ok_or_else(|| invalid_state("Bounded cast lacks an announcement"))?;
    let mut candidates = Vec::new();
    for &id in state.objects_in(actor, origin) {
        let card = state.card(id).ok_or_else(|| invalid_state("Bounded cast object is missing"))?;
        let child = request(card.reference(), origin, limit);
        if permits_child(state, catalog, op, actor, announcement, origin, limit, card.reference())
            && host.child_cast_declare(state, catalog, entry, child)?.is_some()
        {
            candidates.push(card.reference());
        }
    }
    Ok(candidates)
}

pub fn execute_bounded_hand_cast(
    host: &dyn EffectsPermissionsHost, state: &State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let op = authored(catalog, entry, path)?;
    let (origin, limit) = bounds::live_bound(state, entry, op)
        .ok_or_else(|| invalid_state("Bounded cast lost its exact resolving limit or origin"))?;
    let actor = entry.object.controller;
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return Ok(completed(false));
    }
    let candidates = eligible(host, state, catalog, entry, op, origin, limit)?;
    if candidates.is_empty() {
        return Ok(completed(false));
    }
    Ok(pending_effect(entry, PendingInstruction::BoundedHandCast {
        request: BoundedHandCastRequest { actor, path: path.clone(), candidates, limit, origin },
    }))
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::ext_prelude::*;
    use np_card_program::artifacts::{Operation, OperationValidateExt as _};
    use np_card_program::artifacts::instruction::{BoundedHandCastLimit, BoundedHandCastOrigin};
    use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};

    #[test]
    fn bounded_hand_cast_accepts_represented_limits_and_rejects_missing_routes() {
        for (origin, limit, land_fallback, expected) in [
            (BoundedHandCastOrigin::ControllerHand, BoundedHandCastLimit::None, false, true),
            (BoundedHandCastOrigin::ControllerHand, BoundedHandCastLimit::Amount(AmountExpr::Fixed(0)), false, true),
            (BoundedHandCastOrigin::ControllerHand, BoundedHandCastLimit::Amount(AmountExpr::Fixed(-1)), false, false),
            (BoundedHandCastOrigin::ControllerHand, BoundedHandCastLimit::Amount(AmountExpr::Captured(BoundAmountRef::AnnouncedX)), false, true),
            (BoundedHandCastOrigin::ControllerCommandCommander, BoundedHandCastLimit::None, false, true),
            (BoundedHandCastOrigin::ControllerHand, BoundedHandCastLimit::None, true, false),
        ] {
            let operation = Operation::BoundedHandCast {
                origin, limit, types_any: Vec::new(), exclude_land: true,
                or_put_land_onto_battlefield: land_fallback,
            };
            assert_eq!(operation.validate().is_ok(), expected);
        }
    }
}
