//! Bind Enlist donors and publish their combat triggers.

use super::{
    AbilityKind, Catalog, EventError, EventId, EventKind, ObjectRef, SeatId, State, TriggerContext,
    TriggerEvent, TriggerSpec, damage_source_for_object, enqueue_discoveries_with_multipliers,
    matches,
};

/// Return the paid donor of the named role, only after validating both parent receipts.
pub(crate) fn bound_enlist_donor(
    state: &State,
    catalog: &Catalog,
    cause: EventId,
    source: ObjectRef,
    controller: SeatId,
    definition: &str,
    ability: &str,
    reflexive: bool,
) -> Option<ObjectRef> {
    if catalog.schema_version() < 6 {
        return None;
    }
    let row = super::super::event_at(state, cause)?;
    let EventKind::Combat(crate::game::combat::CombatEvent::Enlisted { receipt }) = &row.kind
    else {
        return None;
    };
    if receipt.attacker != source
        || receipt.controller != controller
        || receipt.definition != definition
        || row.cause != Some(receipt.declaration)
        || receipt.declaration >= cause
        || (reflexive && receipt.program != ability)
        || !crate::game::combat::enlist::receipt_is_valid(state, receipt)
    {
        return None;
    }
    let definition = catalog.card(definition)?;
    if !definition.abilities.iter().any(|item| matches!(&item.kind,
        AbilityKind::EnlistAsAttacks { linked_program } if *linked_program == receipt.program))
        || !definition.abilities.iter().any(|item| item.id == ability && matches!(&item.kind,
            AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                if matches!(sub.timing, super::super::Timing::SelfEnlisted { reflexive: role } if role == reflexive)))
    {
        return None;
    }
    Some(receipt.donor)
}

pub(crate) fn publish_enlisted(
    state: &mut State,
    catalog: &Catalog,
    receipt: crate::game::combat::enlist::EnlistReceipt,
) -> Result<EventId, EventError> {
    if catalog.schema_version() < 6
        || !crate::game::combat::enlist::receipt_is_valid(state, &receipt)
    {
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
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    let observer_active = crate::game::layers::active_source_abilities(&read, attacker)
        .map_err(EventError::Dependency)?
        .is_some_and(|active| active.registry_owner.id == definition.id);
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
                super::super::Timing::SelfEnlisted { reflexive: true }
                    if ability.id == receipt.program =>
                {
                    Some((ability, true))
                }
                super::super::Timing::SelfEnlisted { reflexive: false } if observer_active => {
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
    let event = super::super::emit_caused(
        state,
        receipt.declaration,
        EventKind::Combat(crate::game::combat::CombatEvent::Enlisted { receipt }),
    )?;
    enqueue_discoveries_with_multipliers(state, catalog, event, pending)?;
    Ok(event)
}
