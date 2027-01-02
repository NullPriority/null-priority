//! Fixed-mana Disguise uses a nameless creature spell program and a later special-action payment.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use std::sync::LazyLock;

use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardType, CastMethod, CastPermission, Catalog,
    ManaCost,
};
use crate::game::events::{self, EventId, EventKind};
use crate::game::layers::CharacteristicFacts;
use crate::game::scheduler::{StackEntry, StackKind};
use crate::game::state::{FaceDownForm, ManaPool, ObjectRef, SeatId, State, Zone};
use crate::game::wire::Error;

pub const PROGRAM: &str = "rules:face_down_disguise";
pub const CAST_PRICE: ManaCost = ManaCost {
    generic: 3,
    colored: [0; 6],
};

pub fn spell_program() -> &'static AbilityDefinition {
    static SPELL: LazyLock<AbilityDefinition> = LazyLock::new(|| AbilityDefinition {
        id: PROGRAM.into(),
        kind: AbilityKind::Spell,
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    });
    &SPELL
}

pub fn turn_price(definition: &CardDefinition) -> Option<ManaCost> {
    if definition.secondary_face.is_some()
        || definition.token
        || !definition
            .card_types
            .iter()
            .any(|kind| matches!(kind, CardType::Creature | CardType::Land))
    {
        return None;
    }
    let mut permissions = definition
        .abilities
        .iter()
        .filter_map(|ability| match ability.kind {
            AbilityKind::CastPermission {
                permission:
                    CastPermission::Disguise {
                        mana,
                        extended_mana: None,
                    },
            } => Some(mana),
            _ => None,
        });
    let result = permissions.next()?;
    permissions.next().is_none().then_some(result)
}

pub fn is_disguised_spell(entry: &StackEntry) -> bool {
    entry.object.kind == StackKind::Spell
        && entry.object.program.ability.as_deref() == Some(PROGRAM)
        && entry
            .paid_cost
            .as_ref()
            .is_some_and(|paid| paid.declaration.cast_method == CastMethod::Disguise)
}

pub fn validate_stack_spell(
    host: &dyn crate::host::ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    printed: &CardDefinition,
) -> Result<bool, Error> {
    let Some(source) = entry.object.source else {
        return Ok(false);
    };
    let Some(cast) = entry
        .action_announcement
        .and_then(|event| events::event_at(state, event))
    else {
        return Ok(false);
    };
    let card = state.object(source)?;
    let facts = host.current_characteristics(state, catalog, source)?;
    Ok(turn_price(printed).is_some()
        && is_disguised_spell(entry)
        && !entry.is_copy
        && entry.object.targets.is_empty()
        && card.physical.is_some()
        && card.owner == entry.object.controller
        && state.face_down_form(source) == Some(FaceDownForm::Disguise)
        && entry.paid_cost.as_ref().is_some_and(|paid| {
            paid.default_destination == Some(Zone::Battlefield)
                && paid.declaration.play_permission.is_none()
        })
        && matches!(&cast.kind, EventKind::SpellCast {
            seat, source: actual, origin: Zone::Hand, ability, facts: recorded, ..
        } if *seat == card.owner && *actual == source && ability == PROGRAM
            && facts.as_ref() == recorded.as_ref())
        && events::journal(state).iter().any(|row| {
            row.id < cast.id
                && matches!(row.kind, EventKind::ZoneChanged {
                from: None, to: Some(placed), origin: Zone::Hand, destination: Zone::Stack, ..
            } if placed == source)
        }))
}

pub fn arrival(state: &State, permanent: ObjectRef) -> Option<EventId> {
    let previous = ObjectRef {
        id: permanent.id,
        incarnation: permanent.incarnation.checked_sub(1)?,
    };
    events::journal(state).iter().rev().find_map(|row| {
        if !matches!(row.kind, EventKind::ZoneChanged {from: Some(prior), to: Some(arrived),
            origin: Zone::Stack, destination: Zone::Battlefield, ..}
            if prior == previous && arrived == permanent)
        {
            return None;
        }
        let cast = events::event_at(state, row.cause?)?;
        matches!(&cast.kind, EventKind::SpellCast { source, origin: Zone::Hand, ability, .. }
            if *source == previous && ability == PROGRAM)
        .then_some(row.id)
    })
}

pub fn validate_turn_receipt(
    host: &dyn crate::host::ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    event: EventId,
    permanent: ObjectRef,
    controller: SeatId,
    facts: &CharacteristicFacts,
    spent: &ManaPool,
) -> bool {
    let Some(card) = state.card(permanent.id) else {
        return false;
    };
    let Some(price) = catalog.card(&card.definition).and_then(turn_price) else {
        return false;
    };
    super::uses_native_mana_receipts(host, state)
        && state.recognized_incarnation(permanent)
        && state.player(controller).is_ok()
        && facts.reference == permanent
        && facts.zone == Zone::Battlefield
        && facts.controller == controller
        && events::exact_mana_cost_payment(spent, &price)
        && host.historical_battlefield_control(state, event, permanent, controller)
        && (card.reference() != permanent || !card.face_down)
}

pub fn reveal_current(
    host: &dyn crate::host::ActionsCastingHost,
    state: &mut State,
    departing: Option<&[SeatId]>,
) -> Result<(), Error> {
    if departing.is_none() && state.result().is_none() {
        return Err(Error::from(events::EventError::Invalid(
            "global Disguise reveal requires a terminal result",
        )));
    }
    let stack_cards = crate::game::scheduler::stack(state)
        .iter()
        .filter(|entry| is_disguised_spell(entry))
        .filter_map(|entry| state.object(entry.object.source?).ok());
    let permanents = state.battlefield().filter(|card| {
        state.face_down_form(card.reference()) == Some(FaceDownForm::Disguise)
            && arrival(state, card.reference()).is_some()
    });
    let mut owners = std::collections::BTreeMap::<SeatId, Vec<events::ExileFace>>::new();
    for card in stack_cards.chain(permanents) {
        if departing.is_some_and(|seats| !seats.contains(&card.owner)) {
            continue;
        }
        owners
            .entry(card.owner)
            .or_default()
            .push(events::ExileFace {
                object: card.reference(),
                definition: card.definition.clone(),
            });
    }
    for (owner, contents) in owners {
        host.emit_event(state, EventKind::DisguiseRevealed { owner, contents })?;
    }
    Ok(())
}

pub fn validate_reveals(
    host: &dyn crate::host::ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
) -> Result<(), crate::game::state::StateError> {
    use crate::game::scheduler::SchedulerEvent;
    let invalid =
        || crate::game::state::StateError::InvalidSnapshot("unproven public Disguise reveal");
    let mut disclosed = std::collections::BTreeSet::new();
    for row in events::journal(state) {
        let EventKind::DisguiseRevealed { owner, contents } = &row.kind else {
            continue;
        };
        if contents.is_empty() {
            return Err(invalid());
        }
        for face in contents {
            let card = state.card(face.object.id).ok_or_else(invalid)?;
            if !disclosed.insert(face.object)
                || card.owner != *owner
                || card.definition != face.definition
                || catalog
                    .card(&face.definition)
                    .and_then(turn_price)
                    .is_none()
                || !state.recognized_incarnation(face.object)
            {
                return Err(invalid());
            }
            let is_face_down = if let Some(arrival) = arrival(state, face.object) {
                arrival < row.id
                    && !events::journal(state).iter().any(|prior| {
                        prior.id < row.id
                            && matches!(prior.kind,
                        EventKind::TurnedFaceUp { permanent, .. } if permanent == face.object)
                    })
            } else {
                events::journal(state).iter().any(|cast| {
                    cast.id < row.id
                        && matches!(&cast.kind,
                    EventKind::SpellCast { source, ability, .. }
                        if *source == face.object && ability == PROGRAM)
                })
            };
            if !is_face_down {
                return Err(invalid());
            }
            if let Some(movement) = row.cause {
                if contents.len() != 1
                    || !events::event_at(state, movement).is_some_and(|event| {
                        matches!(event.kind, EventKind::ZoneChanged { from: Some(source), .. }
                        if source == face.object)
                    })
                {
                    return Err(invalid());
                }
            } else {
                let time = host.event_time(state, row.id).ok_or_else(invalid)?;
                if !events::events_after(state, row.id).iter().any(|later| {
                    host.event_time(state, later.id).is_some_and(|later_time| later_time.revision == time.revision)
                    && (matches!(later.kind, EventKind::Scheduler(SchedulerEvent::GameEnded { .. }))
                        || matches!(later.kind, EventKind::Scheduler(SchedulerEvent::PlayerEliminated { seat }) if seat == *owner))
                }) {
                    return Err(invalid());
                }
            }
        }
    }
    Ok(())
}
