//! Bind Enlist donors and publish their combat triggers.

use crate::history::event_at;
use crate::subscriptions::Timing;
use crate::{
    Catalog, DamageSource, EventError, EventId, EventKind, ObjectRef, SeatId, State,
    TriggerContext, TriggerSpec, emit_caused,
};
use np_card_program::artifacts::{AbilityKind, TriggerEvent};
use np_rules_state_data::combat::enlist::EnlistReceipt;
use np_rules_state_data::combat::CombatEvent;

/// Return the paid donor of the named role, only after validating both parent receipts.
pub fn bound_enlist_donor(
    state: &State,
    catalog: &Catalog,
    cause: EventId,
    source: ObjectRef,
    controller: SeatId,
    definition: &str,
    ability: &str,
    reflexive: bool,
    enlist_receipt_is_valid: impl FnOnce(&State, &EnlistReceipt) -> bool,
) -> Option<ObjectRef> {
    if catalog.schema_version() < 6 {
        return None;
    }
    let row = event_at(state, cause)?;
    let EventKind::Combat(CombatEvent::Enlisted { receipt }) = &row.kind else {
        return None;
    };
    if receipt.attacker != source
        || receipt.controller != controller
        || receipt.definition != definition
        || row.cause != Some(receipt.declaration)
        || receipt.declaration >= cause
        || (reflexive && receipt.program != ability)
        || !enlist_receipt_is_valid(state, receipt)
    {
        return None;
    }
    let definition = catalog.card(definition)?;
    if !definition.abilities.iter().any(|item| {
        matches!(&item.kind,
        AbilityKind::EnlistAsAttacks { linked_program } if *linked_program == receipt.program)
    }) || !definition.abilities.iter().any(|item| {
        item.id == ability
            && matches!(&item.kind,
            AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                if matches!(sub.timing, Timing::SelfEnlisted { reflexive: role } if role == reflexive))
    }) {
        return None;
    }
    Some(receipt.donor)
}

pub fn publish_enlisted(
    state: &mut State,
    catalog: &Catalog,
    receipt: EnlistReceipt,
    enlist_receipt_is_valid: impl FnOnce(&State, &EnlistReceipt) -> bool,
    observer_active: impl FnOnce(&State, &Catalog, ObjectRef, &str) -> Result<bool, EventError>,
    damage_source_for_object: impl FnOnce(
        &State,
        &Catalog,
        ObjectRef,
    ) -> Result<Option<DamageSource>, EventError>,
    enqueue_discoveries_with_multipliers: impl FnOnce(
        &mut State,
        &Catalog,
        EventId,
        Vec<(TriggerSpec, TriggerContext, Option<DamageSource>, bool)>,
    ) -> Result<(), EventError>,
) -> Result<EventId, EventError> {
    if catalog.schema_version() < 6 || !enlist_receipt_is_valid(state, &receipt) {
        return Err(EventError::Invalid(
            "Enlist publication lacks a committed declaration and tap",
        ));
    }
    let attacker = receipt.attacker;
    let controller = receipt.controller;
    let definition = catalog
        .card(&receipt.definition)
        .ok_or(EventError::Invalid(
            "Enlist lost its paid source definition",
        ))?;
    let observer_active = observer_active(state, catalog, attacker, &definition.id)?;
    if !definition.abilities.iter().any(|ability| {
        matches!(&ability.kind, AbilityKind::EnlistAsAttacks {
        linked_program,
    } if *linked_program == receipt.program)
    }) {
        return Err(EventError::Invalid(
            "Enlist attacker lacks its paid instance",
        ));
    }
    let claimed = definition
        .abilities
        .iter()
        .filter_map(|ability| {
            let AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } = &ability.kind
            else {
                return None;
            };
            match sub.timing {
                Timing::SelfEnlisted { reflexive: true } if ability.id == receipt.program => {
                    Some((ability, true))
                }
                Timing::SelfEnlisted { reflexive: false } if observer_active => {
                    Some((ability, false))
                }
                _ => None,
            }
        })
        .collect::<Vec<_>>();
    if claimed.iter().filter(|(_, reflexive)| *reflexive).count() != 1 {
        return Err(EventError::Invalid(
            "Enlist payment lacks its exact reflexive trigger",
        ));
    }
    let source_damage = damage_source_for_object(state, catalog, attacker)?;
    let pending: Vec<_> = claimed
        .into_iter()
        .map(|(ability, _)| {
            (
                TriggerSpec {
                    source: Some(attacker),
                    controller,
                    card: definition.id.clone(),
                    ability: ability.id.clone(),
                },
                TriggerContext::None,
                source_damage,
                true,
            )
        })
        .collect();
    let event = emit_caused(
        state,
        receipt.declaration,
        EventKind::Combat(CombatEvent::Enlisted { receipt }),
    )?;
    enqueue_discoveries_with_multipliers(state, catalog, event, pending)?;
    Ok(event)
}
