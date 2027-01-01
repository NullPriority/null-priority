//! One borrowed event lookup, including a verified imported history suffix.

use std::collections::BTreeSet;

use super::{
    Event, EventError, EventId, EventKind, TargetedPermanent, event_time, journal, tail,
};
use crate::game::scheduler::SchedulerEvent;
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::Target;

/// Fetch an exact retained event without copying an occurrence or assuming
/// the imported journal begins at event one.
pub fn event_at(state: &State, id: EventId) -> Option<&Event> {
    event_at_rows(journal(state), id)
}

/// Fetch the payload of an exact retained event without copying it.
pub(super) fn event_kind_at(state: &State, id: EventId) -> Option<&EventKind> {
    event_at(state, id).map(|event| &event.kind)
}

/// Fetch the causal parent of an exact retained event without copying it.
#[allow(dead_code)]
pub(super) fn event_cause_at(state: &State, id: EventId) -> Option<EventId> {
    event_at(state, id)?.cause
}

/// Walk causal links strictly backward from `event` to check whether `ancestor`
/// is reachable. Stops on missing links or non-decreasing parent IDs (cycles).
#[allow(dead_code)]
pub(super) fn has_causal_ancestor(state: &State, mut event: EventId, ancestor: EventId) -> bool {
    loop {
        if event == ancestor {
            return event_at(state, event).is_some();
        }
        let Some(parent) = event_cause_at(state, event) else {
            return false;
        };
        if parent.0 >= event.0 {
            return false;
        }
        event = parent;
    }
}

/// Verify that `count` consecutive event IDs can be appended past the tail.
pub(super) fn reserve_event_ids(
    state: &State,
    count: usize,
    exhausted: &'static str,
) -> Result<(), EventError> {
    let span = u64::try_from(count).map_err(|_| EventError::Invalid(exhausted))?;
    tail(state)
        .0
        .checked_add(span)
        .ok_or(EventError::Invalid(exhausted))?;
    Ok(())
}

/// Compute the next event ID without advancing the journal.
pub(super) fn next_event_id(state: &State, exhausted: &'static str) -> Result<EventId, EventError> {
    tail(state)
        .0
        .checked_add(1)
        .map(EventId)
        .ok_or(EventError::Invalid(exhausted))
}

/// Return the contiguous retained suffix starting at `first` when present.
#[allow(dead_code)]
pub(crate) fn event_range_from(rows: &[Event], first: EventId) -> &[Event] {
    let Some(origin) = rows.first().map(|row| row.id) else {
        return &[];
    };
    if origin.0 == 0 {
        return &[];
    }
    let Some(offset) = first.0.checked_sub(origin.0).and_then(|d| usize::try_from(d).ok()) else {
        return &[];
    };
    let Some(slice) = rows.get(offset..) else {
        return &[];
    };
    if slice.first().is_some_and(|row| row.id == first) {
        slice
    } else {
        &[]
    }
}

pub(crate) fn event_at_rows(rows: &[Event], id: EventId) -> Option<&Event> {
    let first = rows.first()?.id;
    if first.0 == 0 {
        return None;
    }
    let offset = usize::try_from(id.0.checked_sub(first.0)?).ok()?;
    let event = rows.get(offset)?;
    (event.id == id).then_some(event)
}

/// CR 700.13 target classes matched by a single qualifying crime action.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
#[allow(dead_code)]
pub(crate) struct CrimeTargetClasses {
    pub(crate) opponent: bool,
    pub(crate) opponent_permanent: bool,
    pub(crate) opponent_spell_or_ability: bool,
    pub(crate) opponent_graveyard_card: bool,
}

impl CrimeTargetClasses {
    #[allow(dead_code)]
    pub(crate) fn any(self) -> bool {
        self.opponent
            || self.opponent_permanent
            || self.opponent_spell_or_ability
            || self.opponent_graveyard_card
    }
}

/// Aggregated crime classification for one targeted action (one record even
/// when multiple opponents or targets are affected).
#[derive(Clone, Debug, Eq, PartialEq)]
#[allow(dead_code)]
pub(crate) struct CrimeSummary {
    pub(crate) affected_opponents: Vec<SeatId>,
    pub(crate) classes: CrimeTargetClasses,
}

/// One committed crime occurrence resolved from retained event history.
#[derive(Clone, Debug, Eq, PartialEq)]
#[allow(dead_code)]
pub(crate) struct CrimeRecord {
    pub(crate) event: EventId,
    pub(crate) stack: StackId,
    pub(crate) actor: SeatId,
    pub(crate) turn_sequence: u64,
    pub(crate) summary: CrimeSummary,
}

/// Classify a single action's announced targets under CR 700.13.
///
/// Returns `None` for non-targeting actions or friendly-only selections.
/// Multiple qualifying targets produce one [`CrimeSummary`] preserving all
/// matched target classes and sorted, deduplicated affected opponents.
#[allow(dead_code)]
pub(super) fn classify_crime_targets(
    actor: SeatId,
    targets: &[Target],
    permanents: &[TargetedPermanent],
    resolve_graveyard_owner: impl Fn(ObjectRef) -> Option<SeatId>,
    resolve_stack_controller: impl Fn(StackId) -> Option<SeatId>,
) -> Option<CrimeSummary> {
    if targets.is_empty() {
        return None;
    }
    let mut classes = CrimeTargetClasses::default();
    let mut affected_opponents = BTreeSet::new();
    let mut permanent_refs = BTreeSet::new();

    for permanent in permanents {
        if targets.contains(&Target::Object {
            object: permanent.object,
        }) {
            permanent_refs.insert(permanent.object);
            if permanent.controller != actor {
                classes.opponent_permanent = true;
                affected_opponents.insert(permanent.controller);
            }
        }
    }

    for target in targets {
        match *target {
            Target::Player { seat } => {
                if seat != actor {
                    classes.opponent = true;
                    affected_opponents.insert(seat);
                }
            }
            Target::Stack { stack } => {
                if let Some(controller) = resolve_stack_controller(stack)
                    && controller != actor
                {
                    classes.opponent_spell_or_ability = true;
                    affected_opponents.insert(controller);
                }
            }
            Target::Object { object } => {
                if permanent_refs.contains(&object) {
                    continue;
                }
                if let Some(owner) = resolve_graveyard_owner(object)
                    && owner != actor
                {
                    classes.opponent_graveyard_card = true;
                    affected_opponents.insert(owner);
                }
            }
        }
    }

    if !classes.any() || affected_opponents.is_empty() {
        return None;
    }
    Some(CrimeSummary {
        affected_opponents: affected_opponents.into_iter().collect(),
        classes,
    })
}

/// Resolve the controller of a stack entry from retained `StackAdded` history
/// so resolved spells and abilities remain queryable.
#[allow(dead_code)]
pub(super) fn stack_controller_from_rows(rows: &[Event], stack: StackId) -> Option<SeatId> {
    rows.iter().find_map(|row| match row.kind {
        EventKind::Scheduler(SchedulerEvent::StackAdded {
            stack: added,
            controller,
            ..
        }) if added == stack => Some(controller),
        _ => None,
    })
}

/// Resolve the historical incarnation, never its replacement object.
pub(super) fn crime_object_at(
    state: &State, event: EventId, object: ObjectRef,
) -> Option<(Zone, SeatId)> {
    for row in super::events_after(state, event) {
        match &row.kind {
            EventKind::ControlChanged { permanent, previous, .. } if *permanent == object => {
                return Some((Zone::Battlefield, *previous));
            }
            EventKind::ZoneChanged { from: Some(prior), origin, details, .. } if *prior == object => {
                let roles = details.as_ref()?.participants?;
                return Some((*origin, if *origin == Zone::Battlefield { roles.controller } else { roles.owner }));
            }
            _ => {}
        }
    }
    let card = state.object(object).ok()?;
    Some((card.zone, if card.zone == Zone::Battlefield { card.controller } else { card.owner }))
}

/// CR 700.13. A prepayment announcement alone is provisional. Bind the
/// initial declaration to this placement, never a retarget or a later copy.
pub(super) fn crime_for_placement(state: &State, id: EventId) -> Option<CrimeRecord> {
    use crate::game::scheduler::StackDisclosureBasis;
    let row = event_at(state, id)?;
    let EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack, controller, disclosure,
    }) = &row.kind else { return None };
    let time = event_time(state, id)?;
    let prior = id.0.checked_sub(1).and_then(|n| event_at(state, EventId(n)));
    let (declared, targets) = match prior {
        Some(Event { id: event, cause, kind: EventKind::Scheduler(SchedulerEvent::TriggerDeclared {
            stack: placed, controller: actor, targets, occurrence, ..
        }) }) if placed == stack && actor == controller && *cause == Some(occurrence.cause)
            && row.cause == *cause => (*event, targets),
        Some(Event { id: event, cause: Some(parent), kind: EventKind::Scheduler(
            SchedulerEvent::TriggerCopyDeclared { stack: placed, original, controller: actor, targets }
        ) }) if placed == stack && actor == controller && row.cause.is_none()
            && *parent < *event && original != stack
            && matches!(event_kind_at(state, *parent),
                Some(EventKind::Scheduler(SchedulerEvent::StackAdded { stack: src, .. })) if src == original)
            => (*event, targets),
        _ => {
            let public = disclosure.as_ref()?;
            match public.basis {
                StackDisclosureBasis::PublicActivation { event } => {
                    let EventKind::AbilityActivated { seat, source, ability, targets, .. } =
                        event_kind_at(state, event)? else { return None };
                    if seat != controller || *source != public.source
                        || public.program.ability.as_ref() != Some(ability) || row.cause.is_some()
                    {
                        return None;
                    }
                    (event, targets)
                }
                StackDisclosureBasis::PublicSource => {
                    let cast = row.cause?;
                    let EventKind::SpellCast { seat, source, ability, targets, .. } =
                        event_kind_at(state, cast)? else { return None };
                    if seat != controller || *source != public.source
                        || public.program.ability.as_ref() != Some(ability) || targets.is_empty()
                        || cast >= id || event_time(state, cast)? != time
                    {
                        return None;
                    }
                    let announcement = journal(state).iter().rev().find(|e| matches!(
                        &e.kind, EventKind::TargetsAnnounced {
                            stack: announced, actor, source: original, ability: name, targets: sealed, ..
                        } if announced == stack && actor == controller && original == source
                            && name == ability && sealed == targets && e.id < cast
                    ))?;
                    (announcement.id, targets)
                }
            }
        }
    };
    if declared >= id || targets.is_empty() || event_time(state, declared)? != time {
        return None;
    }
    let rows = journal(state);
    let until = rows.partition_point(|event| event.id < declared);
    // A temporary change of control can end on elimination without
    // emitting ControlChanged. Preserve the sealed prepayment roles.
    let sealed = match event_kind_at(state, declared)? {
        EventKind::TargetsAnnounced { permanents, .. } => Some(permanents),
        _ => None,
    };
    let mut permanents = sealed.cloned().unwrap_or_default();
    let mut graveyard = std::collections::BTreeMap::new();
    for target in targets {
        if let Target::Object { object } = *target {
            if permanents.iter().any(|prior| prior.object == object) {
                continue;
            }
            match crime_object_at(state, declared, object) {
                Some((Zone::Battlefield, controller)) => {
                    permanents.push(TargetedPermanent { object, controller });
                }
                Some((Zone::Graveyard, owner)) => {
                    graveyard.insert(object, owner);
                }
                _ => {}
            }
        }
    }
    let summary = classify_crime_targets(
        *controller, targets, &permanents,
        |object| graveyard.get(&object).copied(),
        |target| stack_controller_from_rows(&rows[..until], target),
    )?;
    Some(CrimeRecord {
        event: id, stack: *stack, actor: *controller, turn_sequence: time.turn_sequence, summary,
    })
}

pub(crate) fn crime_events_in_turn(
    state: &State,
    turn_sequence: u64,
    actor: Option<SeatId>,
) -> Vec<CrimeRecord> {
    journal(state).iter().filter_map(|row| {
        let EventKind::Scheduler(SchedulerEvent::StackAdded { controller, .. }) = &row.kind
        else { return None };
        if actor.is_some_and(|seat| seat != *controller)
            || event_time(state, row.id)?.turn_sequence != turn_sequence
        {
            return None;
        }
        crime_for_placement(state, row.id)
    }).collect()
}

/// Return whether `actor` has committed at least one crime during
/// `turn_sequence` according to retained event history.
#[allow(dead_code)]
pub(crate) fn has_committed_crime_in_turn(
    state: &State,
    turn_sequence: u64,
    actor: SeatId,
) -> bool {
    !crime_events_in_turn(state, turn_sequence, Some(actor)).is_empty()
}

/// Return the number of distinct committed crime occurrences during
/// `turn_sequence`, optionally filtered to one acting seat.
pub(crate) fn crime_count_in_turn(
    state: &State,
    turn_sequence: u64,
    actor: Option<SeatId>,
) -> usize {
    crime_events_in_turn(state, turn_sequence, actor).len()
}

#[allow(dead_code)]
pub(crate) fn crime_record_for_stack(state: &State, stack: StackId) -> Option<CrimeRecord> {
    let placed = journal(state).iter().find(|row| matches!(
        row.kind, EventKind::Scheduler(SchedulerEvent::StackAdded { stack: id, .. }) if id == stack
    ))?;
    crime_for_placement(state, placed.id)
}

/// Check whether `actor` matches a crime trigger's `PlayerRelation` relative to
/// the observing ability's controller (or owner when observing from a graveyard).
pub(crate) fn crime_matches_actor(
    actor: SeatId,
    relative_to: SeatId,
    relation: crate::game::artifacts::trigger::PlayerRelation,
) -> bool {
    match relation {
        crate::game::artifacts::trigger::PlayerRelation::Any => true,
        crate::game::artifacts::trigger::PlayerRelation::Controller => actor == relative_to,
        crate::game::artifacts::trigger::PlayerRelation::Opponent => actor != relative_to,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::{ObjectId, SeatId};

    fn obj(id: u64) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        }
    }

    #[test]
    fn revolt_counts_battlefield_departure_for_the_last_controller_in_the_current_turn() {
        use crate::game::artifacts::{CardDefinition, CardType, ManaCost, AbilityKind,
            fixture_ability, fixture_card_provenance, fixture_catalog_v6};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        let card = "00000000-0000-0000-0000-000000000381";
        let [owner, controller] = [SeatId(0), SeatId(1)];
        let catalog = fixture_catalog_v6(vec![CardDefinition {
            id: card.into(), name:"Departure fixture".into(), layout:Default::default(),
            secondary_face:None, card_types:vec![CardType::Creature], legendary:false, basic:false,
            snow:false, world:false, token:false, subtypes:vec![], keywords:vec![], colors:vec![],
            color_identity:vec![], power:Some(2), toughness:Some(2),
            mana_cost:Some(ManaCost {generic:2,colored:[0;6]}), aura_enchant:None,
            abilities:vec![fixture_ability(format!("{card}:spell"),AbilityKind::Spell,vec![],vec![])],
            source:fixture_card_provenance(),saga_final_chapter:None,
        }]).unwrap();
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id:"revolt-history".into(),seed:78,first_player:owner,config:GameConfig::default(),
            players:vec![FixturePlayer {label:"Owner".into(),life:40},FixturePlayer {label:"Controller".into(),life:40}],
            cards: vec![FixtureCard {definition:card.into(), owner, controller,
                zone:Zone::Battlefield,tapped:false,commander:false}],
        }).unwrap();
        crate::game::events::enable_event_time(&mut state).unwrap();
        crate::game::scheduler::initialize_fixture(&catalog, &mut state).unwrap();
        let subject=state.battlefield().next().unwrap().reference();
        assert!(!controller_had_battlefield_departure_this_turn(&state,controller));
        let proposal=crate::game::events::ZoneProposal::for_object(&state,subject,Zone::Exile,None).unwrap();
        let crate::game::events::ZoneProgress::Complete(draft)=
            crate::game::events::prepare_zone_change(&state,&catalog,vec![proposal]).unwrap()
        else { panic!("ordinary departure has no selection") };
        let arrival = crate::game::events::commit_zone_change(&mut state,&catalog,draft)
            .unwrap().remove(0);
        assert!(matches!(event_kind_at(&state, arrival.event),
            Some(EventKind::ZoneChanged { from: Some(prior), details: Some(details), .. })
                if *prior == subject && details.before.is_none()
                    && details.participants.is_some_and(|roles| roles.controller == controller)));
        assert!(controller_had_battlefield_departure_this_turn(&state,controller));
        assert!(!controller_had_battlefield_departure_this_turn(&state,owner));
        state.scheduler.turn.number=2;
        assert!(!controller_had_battlefield_departure_this_turn(&state,controller));
    }

    #[test]
    fn imported_suffix_checks_actual_identity_and_nonzero_origin() {
        let make = |id| Event {
            id: EventId(id),
            cause: None,
            kind: EventKind::CardDrawn {
                seat: SeatId(0),
                facts: None,
            },
        };
        let rows = [make(19), make(20), make(22)];
        assert!(event_at_rows(&rows, EventId(18)).is_none());
        assert_eq!(event_at_rows(&rows, EventId(20)), Some(&rows[1]));
        assert!(event_at_rows(&rows, EventId(21)).is_none());
        assert!(event_at_rows(&rows, EventId(22)).is_none());
        assert!(event_at_rows(&[make(0)], EventId(0)).is_none());
        assert_eq!(event_range_from(&rows, EventId(20)), &rows[1..]);
        assert!(event_range_from(&rows, EventId(18)).is_empty());
        assert!(event_range_from(&rows, EventId(22)).is_empty());
    }

    #[test]
    fn crime_targets_two_opponents_produces_one_summary_with_both_opponents() {
        let targets = [
            Target::Player { seat: SeatId(2) },
            Target::Player { seat: SeatId(1) },
            Target::Player { seat: SeatId(2) },
        ];
        let summary = classify_crime_targets(SeatId(0), &targets, &[], |_| None, |_| None)
            .expect("targeting opponents must be a crime");
        assert_eq!(summary.affected_opponents, vec![SeatId(1), SeatId(2)]);
        assert!(summary.classes.opponent);
        assert!(!summary.classes.opponent_permanent);
        assert!(!summary.classes.opponent_spell_or_ability);
        assert!(!summary.classes.opponent_graveyard_card);
    }

    #[test]
    fn crime_preserves_all_four_target_classes_and_ignores_friendly_targets() {
        let perm_opp = obj(10);
        let perm_own = obj(11);
        let gy_opp = obj(20);
        let gy_own = obj(21);
        let stack_opp = StackId(30);
        let stack_own = StackId(31);
        let targets = [
            Target::Player { seat: SeatId(0) },
            Target::Player { seat: SeatId(1) },
            Target::Object { object: perm_opp },
            Target::Object { object: perm_own },
            Target::Object { object: gy_opp },
            Target::Object { object: gy_own },
            Target::Stack { stack: stack_opp },
            Target::Stack { stack: stack_own },
        ];
        let permanents = [
            TargetedPermanent {
                object: perm_opp,
                controller: SeatId(2),
            },
            TargetedPermanent {
                object: perm_own,
                controller: SeatId(0),
            },
        ];
        let summary = classify_crime_targets(
            SeatId(0),
            &targets,
            &permanents,
            |object| match object {
                x if x == gy_opp => Some(SeatId(3)),
                x if x == gy_own => Some(SeatId(0)),
                _ => None,
            },
            |stack| match stack {
                x if x == stack_opp => Some(SeatId(1)),
                x if x == stack_own => Some(SeatId(0)),
                _ => None,
            },
        )
        .expect("mixed opponent targets must be a crime");
        assert_eq!(
            summary.affected_opponents,
            vec![SeatId(1), SeatId(2), SeatId(3)]
        );
        assert!(summary.classes.opponent);
        assert!(summary.classes.opponent_permanent);
        assert!(summary.classes.opponent_spell_or_ability);
        assert!(summary.classes.opponent_graveyard_card);
    }

    #[test]
    fn non_targeting_and_friendly_only_choices_record_no_crime() {
        assert!(classify_crime_targets(SeatId(0), &[], &[], |_| None, |_| None).is_none());
        let own_perm = obj(5);
        let own_gy = obj(6);
        let own_stack = StackId(7);
        let friendly = [
            Target::Player { seat: SeatId(0) },
            Target::Object { object: own_perm },
            Target::Object { object: own_gy },
            Target::Stack { stack: own_stack },
        ];
        let permanents = [TargetedPermanent {
            object: own_perm,
            controller: SeatId(0),
        }];
        assert!(
            classify_crime_targets(
                SeatId(0),
                &friendly,
                &permanents,
                |obj| (obj == own_gy).then_some(SeatId(0)),
                |st| (st == own_stack).then_some(SeatId(0)),
            )
            .is_none()
        );
    }

    #[test]
    fn crime_matches_actor_respects_player_relation() {
        use crate::game::artifacts::trigger::PlayerRelation;
        assert!(crime_matches_actor(SeatId(0), SeatId(0), PlayerRelation::Controller));
        assert!(!crime_matches_actor(SeatId(1), SeatId(0), PlayerRelation::Controller));
        assert!(crime_matches_actor(SeatId(1), SeatId(0), PlayerRelation::Opponent));
        assert!(!crime_matches_actor(SeatId(0), SeatId(0), PlayerRelation::Opponent));
        assert!(crime_matches_actor(SeatId(0), SeatId(0), PlayerRelation::Any));
        assert!(crime_matches_actor(SeatId(1), SeatId(0), PlayerRelation::Any));
    }
}

/// Query the controller immediately before an actual battlefield departure in the current turn.
pub(crate) fn controller_had_battlefield_departure_this_turn(state: &State, controller: SeatId) -> bool {
    let turn = state.turn_sequence();
    turn != 0 && super::journal(state).iter().rev().any(|row| {
        matches!(&row.kind,
            EventKind::ZoneChanged {
                from: Some(_), origin: Zone::Battlefield, destination, details: Some(details), ..
            } if *destination != Zone::Battlefield
                && details.participants.map(|roles| roles.controller)
                    .or_else(|| details.before.as_ref().map(|before| before.controller))
                    == Some(controller))
            && super::event_time(state, row.id).is_some_and(|time| time.turn_sequence == turn)
    })
}
