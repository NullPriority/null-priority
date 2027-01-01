//! Alternate cast facts supplied by the paid, resolving spell's actual arrival.

use crate::game::artifacts::CardDefinitionExt as _;
use crate::game::artifacts::cast_permissions::{
    AlternativeCastCondition, CastMethod, CastPermission,
};
use crate::game::artifacts::{AbilityKind, Catalog};
use crate::game::events::subscriptions::EntryPaidMethod;
use crate::game::events::{self, EventError, EventId, EventKind};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, State, Zone};

pub(crate) fn record_entry_paid_method(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Option<EntryPaidMethod>, EventError> {
    let Some(paid) = entry.paid_cost.as_ref() else {
        return Ok(None);
    };
    let method = paid.declaration.cast_method;
    if !matches!(
        method,
        CastMethod::Escape | CastMethod::AlternativeFixedMana
    ) {
        return Ok(None);
    }
    let Some(definition) = catalog.card(&entry.object.program.card) else {
        return Ok(None);
    };
    let Some(source) = entry.object.source else {
        return Ok(None);
    };
    let programs = definition.live_face_abilities(state.object(source)?);
    let origin = if method == CastMethod::Escape {
        if !programs.iter().any(|ability| {
            matches!(
                ability.instructions.as_slice(),
                [crate::game::artifacts::Operation::SacrificeSourceUnlessEscaped]
            )
        }) {
            return Ok(None);
        }
        Zone::Graveyard
    } else {
        if !programs.iter().any(|ability| {
            matches!(&ability.kind, AbilityKind::Triggered { event }
            if event.subscriptions().iter().any(|sub| sub.intervening ==
                Some(crate::game::events::InterveningCondition::SourceSurgePaid)))
        }) {
            return Ok(None);
        }
        let mut fixed = programs.iter().filter_map(|ability| match &ability.kind {
            AbilityKind::CastPermission {
                permission: CastPermission::AlternativeFixedMana { condition, .. },
            } => Some(condition),
            _ => None,
        });
        if fixed.next() != Some(&AlternativeCastCondition::ControllerCastAnotherSpell)
            || fixed.next().is_some()
        {
            return Ok(None);
        }
        Zone::Hand
    };
    let (Some(source), Some(cast), Some(ability)) = (
        entry.object.source,
        entry.action_announcement,
        entry
            .object
            .program
            .ability
            .as_deref()
            .and_then(|id| catalog.ability(id)),
    ) else {
        return Err(EventError::Invalid(
            "paid entry method lost its original cast",
        ));
    };
    if entry.is_copy
        || paid.payer != entry.object.controller
        || !matches!(
            events::event_at(state, cast).map(|row| &row.kind),
            Some(EventKind::SpellCast { source: actual, seat, origin: actual_origin, ability: cast_ability,
                spent, .. }) if *actual == source && *seat == paid.payer && *actual_origin == origin
                && cast_ability == &ability.id && spent == &paid.mana_spent
        )
    {
        return Err(EventError::Invalid(
            "paid entry method differs from the resolving spell",
        ));
    }
    crate::game::actions::validate_cast_method_receipt(state, catalog, entry, ability, origin)
        .map_err(EventError::Dependency)?;
    Ok(Some(if method == CastMethod::Escape {
        EntryPaidMethod::Escape(cast)
    } else {
        EntryPaidMethod::Surge(cast)
    }))
}

fn actual_entry_method(
    state: &State,
    subject: ObjectRef,
    event: EventId,
) -> Option<EntryPaidMethod> {
    let row = events::event_at(state, event)?;
    let EventKind::ZoneChanged {
        from: Some(spell),
        to: Some(entered),
        origin: Zone::Stack,
        destination: Zone::Battlefield,
        details: Some(details),
        ..
    } = &row.kind
    else {
        return None;
    };
    let method = details.entry_paid_method?;
    let (cast, origin) = match method {
        EntryPaidMethod::Surge(cast) => (cast, Zone::Hand),
        EntryPaidMethod::Escape(cast) => (cast, Zone::Graveyard),
    };
    (*entered == subject && spell.id == subject.id
        && spell.incarnation.checked_add(1) == Some(subject.incarnation)
        && row.cause == Some(cast) && cast < event
        && matches!(events::event_at(state, cast).map(|row| &row.kind),
            Some(EventKind::SpellCast { source, origin: actual, .. }) if source == spell && *actual == origin))
        .then_some(method)
}

pub(crate) fn entered_using_escape(state: &State, subject: ObjectRef, event: EventId) -> bool {
    matches!(
        actual_entry_method(state, subject, event),
        Some(EntryPaidMethod::Escape(_))
    )
}

pub(super) fn entered_using_surge(state: &State, subject: ObjectRef, event: EventId) -> bool {
    matches!(
        actual_entry_method(state, subject, event),
        Some(EntryPaidMethod::Surge(_))
    )
}
