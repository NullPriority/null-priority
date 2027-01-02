//! Name scope of an intervening condition bound to a particular entry.
//! Only the original battlefield object is excluded. The same physical card
//! returning as a new object, or now in the graveyard, can defeat the condition.
#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::{
    EventError, EventId, EventKind, InterveningCondition, TriggerContext, events_after,
    history::event_kind_at,
};
use crate::game::artifacts::{AbilityKind, CardType, Catalog, CounterKind, TriggerEvent};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead};
use crate::game::scheduler;
use crate::game::state::{FaceDownForm, ObjectKind, ObjectRef, SeatId, State, Zone};

/// Re-evaluate the public land count while excluding only the original entrant.
pub fn other_entered_land_subtype_count(
    host: &dyn crate::host::EventsZonesHost,
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entrant: ObjectRef,
    event: EventId,
    subtype: &str,
    minimum: i32,
) -> Result<bool, EventError> {
    use crate::game::artifacts::{ControllerRelation, ObjectPredicate};
    use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
    use crate::game::layers::{MatchContext, ReadStage};

    if !matches!(event_kind_at(state, event), Some(EventKind::ZoneChanged {
        origin, destination: Zone::Battlefield, to: Some(actual), entry: Some(facts), ..
    }) if *origin != Zone::Battlefield && *actual == entrant && facts.reference == entrant
        && facts.zone == Zone::Battlefield && facts.controller == controller
        && facts.has_type(CardType::Land) && facts.subtypes.iter().any(|name| name == subtype))
    {
        return Err(EventError::Invalid("other-land condition lost its committed land arrival"));
    }
    let quantity = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Land], subtypes_all: vec![subtype.to_owned()],
            exclude_source: true, ..ObjectPredicate::default()
        },
        reduction: QueryReduction::Count,
    };
    Ok(host.read_quantity_wide(state, catalog, &quantity,
        MatchContext { controller, source: Some(entrant) }, ReadStage::Complete,
    ).map_err(EventError::Dependency)?.is_some_and(|count| count >= i64::from(minimum)))
}

/// Preserve departure facts only while an actual waiting or stacked trigger
/// can still ask about this incarnation. There is no second name cache.
pub fn needs_departure_names(state: &State, catalog: &Catalog, subject: ObjectRef) -> bool {
    if catalog.schema_version() < 6 {
        return false;
    }
    let consumes = |context: &TriggerContext, id: &str| {
        matches!(context, TriggerContext::SubscribedZone { subject: bound, .. } if *bound == subject)
            && matches!(catalog.ability(id).map(|ability| &ability.kind),
                Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) })
                    if subscription.intervening == Some(InterveningCondition::EntrantNameAbsent))
    };
    state
        .events
        .triggers
        .waiting()
        .chain(scheduler::pending_trigger_frames(state))
        .any(|trigger| consumes(&trigger.context, &trigger.ability))
        || scheduler::stack(state).iter().any(|entry| {
            entry
                .object
                .program
                .ability
                .as_deref()
                .is_some_and(|id| consumes(&entry.trigger_context, id))
        })
}

/// Extract the prior battlefield characteristics from a `ZoneChanged`
/// departure of `subject`. Returns `None` if the event is not a departure of
/// `subject`, `Some(None)` if it is a departure missing valid prior facts, or
/// `Some(Some(facts))` when valid prior facts are present.
fn battlefield_departure_details(
    kind: &EventKind,
    subject: ObjectRef,
) -> Option<Option<&CharacteristicFacts>> {
    let EventKind::ZoneChanged {
        origin: Zone::Battlefield,
        from: Some(from),
        details,
        ..
    } = kind
    else {
        return None;
    };
    if *from != subject {
        return None;
    }
    Some(
        details
            .as_ref()
            .and_then(|details| details.before.as_ref())
            .filter(|prior| prior.reference == subject && prior.zone == Zone::Battlefield),
    )
}

fn departure_name(state: &State, arrival: EventId, subject: ObjectRef) -> Result<&str, EventError> {
    for row in events_after(state, arrival) {
        if let Some(prior) = battlefield_departure_details(&row.kind, subject) {
            return prior.map(|prior| prior.name.as_str()).ok_or(EventError::Invalid(
                "missing last public entrant characteristics",
            ));
        }
    }
    Err(EventError::Invalid(
        "entry lost its live object without a departure receipt",
    ))
}

pub fn shares_public_name(first: &str, second: &str) -> bool {
    first
        .split(" // ")
        .any(|part| !part.is_empty() && second.split(" // ").any(|other| part == other))
}

fn conflicts(facts: &CharacteristicFacts, entrant: ObjectRef, name: &str) -> bool {
    facts.reference != entrant
        && facts.has_type(CardType::Creature)
        && shares_public_name(name, &facts.name)
}

fn has_conflicting_name(
    read: &CharacteristicRead<'_>,
    reference: ObjectRef,
    entrant: ObjectRef,
    name: &str,
    missing_message: &'static str,
) -> Result<bool, EventError> {
    let facts = read
        .current(reference)
        .map_err(EventError::Dependency)?
        .ok_or(EventError::Invalid(missing_message))?;
    Ok(conflicts(&facts, entrant, name))
}

/// The event proves which incarnation was admitted. Its name is evaluated
/// again at resolution using the current object or its last public facts.
pub fn entrant_name_absent(
    host: &dyn crate::host::EventsZonesHost,
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    subject: ObjectRef,
    event: EventId,
    resolving: bool,
) -> Result<bool, EventError> {
    if !matches!(
        event_kind_at(state, event),
        Some(EventKind::ZoneChanged {
            origin, to: Some(arrival), destination: Zone::Battlefield,
            entry: Some(entry), details: Some(details), ..
        }) if *origin != Zone::Battlefield && *arrival == subject && !details.token
            && entry.reference == subject && entry.zone == Zone::Battlefield
            && entry.controller == controller && entry.has_type(CardType::Creature)
    ) {
        return Err(EventError::Invalid(
            "entry condition lost the original controlled creature",
        ));
    }
    state.player(controller)?;
    let read = CharacteristicRead::new(state, catalog, host);
    let current = read.current(subject).map_err(EventError::Dependency)?;
    let name = match current.as_ref() {
        Some(current) if current.zone == Zone::Battlefield => current.name.as_str(),
        _ if resolving => departure_name(state, event, subject)?,
        _ => return Err(EventError::Invalid("entry condition needs a live arrival")),
    };
    if name.is_empty() {
        return Ok(true);
    }
    // The relevant public scopes are different: controlled permanents and
    // owned graveyard cards. Never scan a hidden hand or library.
    for card in state.battlefield().filter(|card| {
        card.controller == controller
            && card.reference() != subject
            && !card.phased_out
            && !card.face_down
    }) {
        if has_conflicting_name(
            &read,
            card.reference(),
            subject,
            name,
            "missing public battlefield characteristics",
        )? {
            return Ok(false);
        }
    }
    for &id in state.objects_in(controller, Zone::Graveyard) {
        let card = state
            .card(id)
            .ok_or(EventError::Invalid("missing graveyard object"))?;
        if card.owner != controller || card.zone != Zone::Graveyard {
            return Err(EventError::Invalid("graveyard membership changed"));
        }
        if card.kind != ObjectKind::Card || card.face_down || card.phased_out {
            continue;
        }
        if has_conflicting_name(
            &read,
            card.reference(),
            subject,
            name,
            "missing public graveyard characteristics",
        )? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn is_equipment_facts(facts: &CharacteristicFacts) -> bool {
    facts.has_type(CardType::Artifact)
        && facts
            .subtypes
            .iter()
            .any(|kind| kind.eq_ignore_ascii_case("equipment"))
}

/// Checks whether a permanent that just left the battlefield had at least one
/// Equipment attached to it at departure time, handling both still-live and
/// simultaneously departing Equipment via departure receipts and prior facts.
#[allow(dead_code)]
pub fn departed_with_equipment(
    host: &dyn crate::host::EventsZonesHost,
    state: &State,
    catalog: &Catalog,
    subject: ObjectRef,
) -> Result<bool, EventError> {
    let Some(receipt) = super::departure_receipt(state, subject) else {
        return Ok(false);
    };
    let Some(attachments) = receipt.facts.attachments.as_ref() else {
        return Ok(false);
    };
    if attachments.attachments.is_empty() {
        return Ok(false);
    }
    let read = CharacteristicRead::new(state, catalog, host);
    for &attachment in &attachments.attachments {
        if let Some(current) = read.current(attachment).map_err(EventError::Dependency)?
            && current.zone == Zone::Battlefield
        {
            if is_equipment_facts(&current) {
                return Ok(true);
            }
            continue;
        }
        if let Some(departed) = super::departure_receipt(state, attachment) {
            if let Some(facts) = departed.facts.effective.as_ref()
                && is_equipment_facts(facts)
            {
                return Ok(true);
            }
            if event_kind_at(state, departed.event)
                .and_then(|kind| battlefield_departure_details(kind, attachment))
                .flatten()
                .is_some_and(is_equipment_facts)
            {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

/// Form classification for a permanent that has entered the battlefield.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EntryForm {
    Normal,
    FaceDown(FaceDownForm),
    CopyToken(ObjectRef),
    PhasedOut,
}

/// Battle defense and protector state inspected after a battlefield arrival.
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum BattleEntryStatus {
    NotBattle,
    Suppressed,
    Assigned {
        protector: SeatId,
        defense: u32,
    },
    NeedsProtector {
        controller: SeatId,
        defense: u32,
        eligible_opponents: Vec<SeatId>,
    },
    NoLiveOpponents {
        defense: u32,
    },
}

/// Observer and intrinsic-entry checks derived for a committed arrival.
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct IntrinsicEntryCheck {
    pub form: EntryForm,
    pub fires_self_entry: bool,
    pub fires_external_entry: bool,
    pub saga_lore_counters: Option<u32>,
    pub planeswalker_loyalty: Option<u32>,
    pub battle: BattleEntryStatus,
}

/// Classify a permanent's entry form, failing closed when a face-down arrival
/// lacks an admitted `FaceDownForm`.
#[allow(dead_code)]
pub fn classify_entry_form(
    state: &State,
    _catalog: &Catalog,
    arrived: ObjectRef,
) -> Result<EntryForm, EventError> {
    let card = state.object(arrived)?;
    if card.zone != Zone::Battlefield {
        return Err(EventError::Invalid(
            "entry observer requires a battlefield arrival",
        ));
    }
    if card.phased_out {
        return Ok(EntryForm::PhasedOut);
    }
    if card.face_down {
        let form = state.face_down_form(arrived).ok_or(EventError::Unsupported(
            "face-down entry lacks an admitted FaceDownForm",
        ))?;
        return Ok(EntryForm::FaceDown(form));
    }
    if let Some(copy) = state.copied_token_form(arrived) {
        return Ok(EntryForm::CopyToken(copy.source));
    }
    Ok(EntryForm::Normal)
}

/// Inspect whether `permanent.enter`, `permanent.enter.self`, and
/// `intrinsic_entry` apply to an arrived permanent (handling face-down, copy,
/// Saga lore, Planeswalker loyalty, and Battle defense + protector semantics).
#[allow(dead_code)]
pub fn inspect_intrinsic_entry(
    host: &dyn crate::host::EventsZonesHost,
    state: &State,
    catalog: &Catalog,
    arrived: ObjectRef,
) -> Result<IntrinsicEntryCheck, EventError> {
    let form = classify_entry_form(state, catalog, arrived)?;
    match form {
        EntryForm::PhasedOut => {
            return Ok(IntrinsicEntryCheck {
                form,
                fires_self_entry: false,
                fires_external_entry: false,
                saga_lore_counters: None,
                planeswalker_loyalty: None,
                battle: BattleEntryStatus::Suppressed,
            });
        }
        EntryForm::FaceDown(_) => {
            // CR 708.2: face-down permanents enter as 2/2 colorless nameless
            // creatures. External `permanent.enter` observers see the creature;
            // the hidden face's `permanent.enter.self` and `intrinsic_entry` do not fire.
            return Ok(IntrinsicEntryCheck {
                form,
                fires_self_entry: false,
                fires_external_entry: true,
                saga_lore_counters: None,
                planeswalker_loyalty: None,
                battle: BattleEntryStatus::Suppressed,
            });
        }
        EntryForm::Normal | EntryForm::CopyToken(_) => {}
    }
    let card = state.object(arrived)?;
    let read = CharacteristicRead::new(state, catalog, host);
    let facts = read.current(arrived).map_err(EventError::Dependency)?;
    let mut saga_lore_counters = None;
    let mut planeswalker_loyalty = None;
    let mut battle = BattleEntryStatus::NotBattle;
    if let Some(facts) = facts {
        if facts
            .subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case("saga"))
        {
            saga_lore_counters = Some(card.counters.get("lore").copied().unwrap_or(0));
        }
        if facts.has_type(CardType::Planeswalker) {
            planeswalker_loyalty = Some(card.counters.get("loyalty").copied().unwrap_or(0));
        }
        if facts.has_type(CardType::Battle) {
            let defense = card.counters.get("defense").copied().unwrap_or(0);
            battle = if let Some(protector) = card.battle_protector {
                if protector == card.controller || !state.player(protector)?.in_game {
                    return Err(EventError::Invalid(
                        "Battle protector is not an eligible live opponent",
                    ));
                }
                BattleEntryStatus::Assigned { protector, defense }
            } else {
                let eligible_opponents: Vec<SeatId> = state
                    .players()
                    .iter()
                    .filter(|player| player.in_game && player.id != card.controller)
                    .map(|player| player.id)
                    .collect();
                if eligible_opponents.is_empty() {
                    BattleEntryStatus::NoLiveOpponents { defense }
                } else {
                    BattleEntryStatus::NeedsProtector {
                        controller: card.controller,
                        defense,
                        eligible_opponents,
                    }
                }
            };
        }
    }
    Ok(IntrinsicEntryCheck {
        form,
        fires_self_entry: true,
        fires_external_entry: true,
        saga_lore_counters,
        planeswalker_loyalty,
        battle,
    })
}

/// Fail closed when a face-up Saga enters without its CR 714.3a lore counter,
/// and return the verified Battle/Planeswalker/Saga entry summary.
#[allow(dead_code)]
pub fn validate_battle_and_saga_entry(
    host: &dyn crate::host::EventsZonesHost,
    state: &State,
    catalog: &Catalog,
    arrived: ObjectRef,
) -> Result<IntrinsicEntryCheck, EventError> {
    let check = inspect_intrinsic_entry(host, state, catalog, arrived)?;
    if check.saga_lore_counters == Some(0) {
        return Err(EventError::Invalid(
            "face-up Saga entered without its CR 714.3a lore counter",
        ));
    }
    Ok(check)
}

/// Publish `permanent.enter`, `permanent.enter.self` (via
/// `publish_zone_subscriptions`, which suppresses hidden face-down self-triggers
/// and honors copy-form active abilities), and `intrinsic_entry` counter
/// observers without double-firing zone subscriptions.
#[allow(dead_code)]
pub fn publish_entry_observers(
    host: &dyn crate::host::EventsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    before: crate::host::ZoneBeforeWindow,
    arrival_events: &[EventId],
    intrinsic_counters: &[(ObjectRef, EventId, Vec<(CounterKind, u32)>)],
) -> Result<Vec<EventId>, EventError> {
    host.publish_zone_subscriptions(state, catalog, before, arrival_events)?;
    let mut counter_events = Vec::new();
    for (arrived, entry_event, counters) in intrinsic_counters {
        if !arrival_events.contains(entry_event) {
            return Err(EventError::Invalid(
                "intrinsic entry counter does not reference an arrival in this batch",
            ));
        }
        let emitted =
            host.apply_intrinsic_entry_counters(state, catalog, *arrived, *entry_event, counters)?;
        counter_events.extend(emitted);
    }
    Ok(counter_events)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::shares_public_name;

    #[test]
    fn names_are_sets_of_exact_components_and_nameless_objects_never_match() {
        assert!(shares_public_name("Same", "Same"));
        assert!(shares_public_name("Left // Right", "Right // Other"));
        assert!(!shares_public_name("New", "Renew"));
        assert!(!shares_public_name("", ""));
        assert!(!shares_public_name("", "Named"));
    }
}
