//! Native presentation facts for one established live projection gap.
//!
//! Create `VisibleBoundary` only after viewer admission and public visibility
//! checks in the view owner. Object references never enter the browser DTO.

use std::collections::{BTreeMap, BTreeSet};

use serde_json::{Value, json};

use super::{Observation, stack_ref};
use crate::host::ViewHost;
use np_rules_state_data::combat::CombatEvent;
use np_rules_state_data::events::{DamageTarget, Event, EventId, EventKind};
use np_rules_state_data::scheduler::{SchedulerEvent, StackConclusion, StackKind};
use np_rules_state_data::state::{ObjectRef, SeatId, StackId, State, Zone};
use np_rules_state_data::wire::Viewer;

const MAX_BROWSER_ID: u64 = (1 << 53) - 1;

fn receipt(rows: &[Event], id: EventId) -> Option<&Event> {
    rows.iter().find(|event| event.id == id)
}

pub(super) struct PublicPermanent {
    pub seat: SeatId,
    pub alias: String,
    pub zone: Zone,
}

pub(super) struct PublicStackRow {
    pub controller: SeatId,
    pub kind: StackKind,
    pub announcement: EventId,
    pub physical_source: ObjectRef,
    pub action_announcement: Option<EventId>,
}

/// The adapter retains this only with the authenticated prior view cursor.
pub struct VisibleBoundary {
    pub game: String,
    pub viewer: Viewer,
    pub timeline: Option<String>,
    pub revision: u64,
    pub event: EventId,
    pub seats: BTreeMap<SeatId, String>,
    pub(super) objects: BTreeMap<ObjectRef, PublicPermanent>,
    pub(super) stack: BTreeMap<StackId, PublicStackRow>,
}

impl VisibleBoundary {
    pub fn capture(host: &dyn ViewHost, view: &Observation, state: &State, timeline: Option<String>) -> Self {
        let mut seats = BTreeMap::new();
        let mut objects = BTreeMap::new();
        for player in &view.players {
            seats.insert(player.seat, player.label.clone());
            for (zone, cards) in [
                (Zone::Battlefield, &player.battlefield),
                (Zone::Graveyard, &player.graveyard),
                (Zone::Exile, &player.exile),
                (Zone::Command, &player.command),
            ] {
                for card in cards {
                    if card.definition.is_some()
                        && state.object(card.reference).is_ok_and(|live| {
                            !live.face_down && !live.phased_out && live.zone == zone
                        })
                    {
                        objects.insert(
                            card.reference,
                            PublicPermanent {
                                seat: player.seat,
                                alias: card.public_ref.clone(),
                                zone,
                            },
                        );
                    }
                }
            }
        }
        let stack = view
            .stack
            .iter()
            .zip(host.stack(state))
            .filter_map(|(row, entry)| {
                // Public stack title has already passed the native announcement check.
                // A spell on the stack is not an authorized visible card in a player zone.
                let announcement = row.announcement?;
                let EventKind::Scheduler(SchedulerEvent::StackAdded {
                    stack,
                    controller,
                    disclosure: Some(disclosure),
                }) = &host.event_at(state, announcement)?.kind
                else {
                    return None;
                };
                if *stack != row.id
                    || entry.id != row.id
                    || *controller != row.controller
                    || entry.public_announcement != Some(announcement)
                    || entry.object.source != Some(disclosure.source)
                {
                    return None;
                }
                Some((
                    row.id,
                    PublicStackRow {
                        controller: row.controller,
                        kind: row.kind,
                        announcement,
                        physical_source: disclosure.source,
                        action_announcement: entry.action_announcement,
                    },
                ))
            })
            .collect();
        Self {
            game: view.game_id.clone(),
            viewer: view.viewer,
            timeline,
            revision: view.revision,
            event: EventId(view.event),
            seats,
            objects,
            stack,
        }
    }

    pub fn follows(&self, previous: &Self) -> bool {
        (previous.game.as_str(), previous.viewer, &previous.timeline)
            == (self.game.as_str(), self.viewer, &self.timeline)
            && previous.revision.checked_add(1) == Some(self.revision)
            && previous.event.0 <= self.event.0
            && self.event.0 <= MAX_BROWSER_ID
    }
}

enum CueProof {
    ExactEvent,
    StackAnnouncement { stack: StackId, controller: SeatId },
}

pub(super) struct MotionRow {
    pub id: EventId,
    pub code: &'static str,
    pub actor: Option<String>,
    pub motion: Option<Value>,
    pub entry_cues: Option<Value>,
    proof: CueProof,
}

fn stack_entry_code(kind: StackKind) -> &'static str {
    match kind {
        StackKind::Spell => "stack.cast",
        StackKind::ActivatedAbility => "stack.activate",
        StackKind::TriggeredAbility => "stack.trigger",
    }
}

fn zone_pile(zone: Zone) -> Option<&'static str> {
    match zone {
        Zone::Battlefield => Some("bf"),
        Zone::Graveyard => Some("gy"),
        Zone::Exile => Some("ex"),
        Zone::Command => Some("cmd"),
        _ => None,
    }
}

fn public_card(
    previous: &VisibleBoundary,
    current: &VisibleBoundary,
    object: ObjectRef,
) -> Option<Value> {
    let row = current
        .objects
        .get(&object)
        .or_else(|| previous.objects.get(&object))?;
    (row.zone == Zone::Battlefield).then(|| json!({"kind": "card", "ref": row.alias}))
}

fn public_target(
    previous: &VisibleBoundary,
    current: &VisibleBoundary,
    target: DamageTarget,
) -> Option<Value> {
    match target {
        DamageTarget::Player(seat) => {
            Some(json!({"kind": "seat", "ref": current.seats.get(&seat)?}))
        }
        DamageTarget::Object(object) => public_card(previous, current, object),
    }
}

fn arrival(
    events: &[&Event],
    current: &VisibleBoundary,
    source: ObjectRef,
    finish: EventId,
) -> Option<Value> {
    let mut matches = events.iter().filter_map(|event| {
        let EventKind::ZoneChanged { from: Some(from), origin: Zone::Stack, to: Some(to), destination, .. } = event.kind else {
            return None;
        };
        if event.id >= finish || from != source { return None; }
        let live = current.objects.get(&to)?;
        if live.zone != destination { return None; }
        Some(json!({"ref": live.alias, "seat": current.seats.get(&live.seat)?, "zone": zone_pile(destination)?}))
    });
    let exact = matches.next()?;
    matches.next().is_none().then_some(exact)
}

pub(super) fn cues(
    previous: &VisibleBoundary,
    current: &VisibleBoundary,
    retained: &[Event],
    authorized_public: &BTreeSet<EventId>,
) -> Vec<MotionRow> {
    if !current.follows(previous) || previous.event == current.event {
        return Vec::new();
    }
    let start = retained.partition_point(|event| event.id <= previous.event);
    let end = retained.partition_point(|event| event.id <= current.event);
    let events = if start <= end {
        &retained[start..end]
    } else {
        return Vec::new();
    };
    if events.first().map(|event| event.id.0) != previous.event.0.checked_add(1)
        || events.last().map(|event| event.id) != Some(current.event)
        || events.len() as u64 != current.event.0 - previous.event.0
    {
        return Vec::new();
    }
    let fresh = events
        .iter()
        .filter(|event| {
            authorized_public.contains(&event.id)
                || matches!(
                    event.kind,
                    EventKind::Scheduler(SchedulerEvent::StackAdded {
                        disclosure: Some(_),
                        ..
                    })
                )
        })
        .collect::<Vec<_>>();
    let projected = fresh.iter().filter_map(|event| {
        let label = |seat| current.seats.get(&seat).cloned();
        let (code, actor, motion, entry_cues) = match &event.kind {
            EventKind::Scheduler(SchedulerEvent::StackAdded { stack, controller, disclosure: Some(_) }) => {
                let live = current.stack.get(stack)?;
                if previous.stack.contains_key(stack) || live.announcement != event.id || live.controller != *controller { return None; }
                (stack_entry_code(live.kind), label(*controller), Some(json!({"v": 1, "kind": "stack", "ref": stack_ref(*stack)})), None)
            }
            EventKind::Scheduler(SchedulerEvent::StackResolved { stack } | SchedulerEvent::StackFizzled { stack }) => {
                let old = previous.stack.get(stack)?;
                if current.stack.contains_key(stack) { return None; }
                let resolved = matches!(event.kind, EventKind::Scheduler(SchedulerEvent::StackResolved { .. }));
                let mut motion = json!({"v": 1, "kind": "stack", "ref": stack_ref(*stack)});
                if !resolved { motion["did_not_resolve"] = json!(true); }
                let mut entry = None;
                if old.kind == StackKind::Spell
                    && let Some(endpoint) = arrival(&fresh, current, old.physical_source, event.id) {
                    if endpoint["zone"] == "bf" {
                        entry = Some(json!({"v": 1, "cards": [{"ref": endpoint["ref"], "seat": endpoint["seat"]}]}));
                    }
                    motion["arrival"] = endpoint;
                }
                (if resolved { "stack.resolve" } else { "stack.counter" }, label(old.controller), Some(motion), entry)
            }
            EventKind::Damage { source, target, dealt, combat: false, .. } if *dealt > 0 => {
                let endpoint = public_target(previous, current, *target)?;
                ("effect.damage", label(source.controller), Some(json!({"v": 1, "kind": "effect_damage", "hits": [{"recipient": endpoint, "amount": dealt}]})), None)
            }
            EventKind::Combat(CombatEvent::DamageCommitted { turn, step, first_strike, damage })
                if (1..=2).contains(step) && *turn <= MAX_BROWSER_ID && !damage.is_empty() && damage.len() <= 32 => {
                let mut seen = BTreeSet::new();
                let mut hits = Vec::new();
                for &id in damage {
                    if !seen.insert(id) || id <= previous.event || id >= event.id { return None; }
                    let atom = receipt(retained, id)?;
                    let EventKind::Damage { source, target, dealt, combat: true, .. } = &atom.kind else { return None; };
                    if *dealt == 0 || !authorized_public.contains(&id) { continue; }
                    let Some(recipient) = public_target(previous, current, *target) else { continue; };
                    let mut hit = json!({"recipient": recipient, "amount": dealt});
                    if let Some(from) = source.object.and_then(|source| public_card(previous, current, source)) {
                        hit["source"] = from;
                    }
                    hits.push(hit);
                }
                if hits.is_empty() { return None; }
                ("combat.damage", None, Some(json!({"v": 1, "kind": "hits", "turn": turn,
                                                      "step": step, "firstStrike": first_strike, "hits": hits})), None)
            }
            EventKind::CardDrawn { seat, .. } => (
                "card.draw", label(*seat), Some(json!({"v": 1, "kind": "draw", "count": 1})), None,
            ),
            EventKind::ZoneChanged { from: Some(from), origin: Zone::Battlefield, to: Some(to), destination, .. }
                if matches!(destination, Zone::Graveyard | Zone::Exile | Zone::Command) => {
                let old = previous.objects.get(from)?;
                let live = current.objects.get(to)?;
                if old.zone != Zone::Battlefield || live.zone != *destination || current.objects.contains_key(from) { return None; }
                ("zone.move", label(old.seat), Some(json!({"v": 1, "kind": "depart", "ref": old.alias, "to": zone_pile(*destination)?, "seat": label(live.seat)?})), None)
            }
            EventKind::ZoneChanged { origin: Zone::Library, to: Some(to), destination: Zone::Battlefield, entry: Some(_), .. } => {
                let live = current.objects.get(to)?;
                if live.zone != Zone::Battlefield || previous.objects.contains_key(to) {
                    return None;
                }
                let seat = label(live.seat)?;
                ("zone.move", Some(seat.clone()), None, Some(json!({"v": 1, "cards": [{"ref": live.alias, "seat": seat, "from": "lib"}]})))
            }
            _ => return None,
        };
        let proof = match &event.kind {
            EventKind::Scheduler(SchedulerEvent::StackAdded { stack, controller, disclosure: Some(_) }) =>
                CueProof::StackAnnouncement { stack: *stack, controller: *controller },
            _ => CueProof::ExactEvent,
        };
        Some(MotionRow { id: event.id, code, actor, motion, entry_cues, proof })
    }).collect::<Vec<_>>();
    resolution_credits(previous, current, retained, events, projected)
}

fn public_conclusion(journal: &[Event], completion: &StackConclusion) -> bool {
    let Some(announcement) = completion.announcement.and_then(|id| receipt(journal, id)) else {
        return false;
    };
    matches!(&announcement.kind,
        EventKind::Scheduler(SchedulerEvent::StackAdded { stack, controller, disclosure: Some(disclosure) })
        if *stack == completion.stack && *controller == completion.controller && Some(disclosure.source) == completion.source)
}

fn completion_face(
    previous: &VisibleBoundary,
    current: &VisibleBoundary,
    journal: &[Event],
    completion: &StackConclusion,
) -> Option<Value> {
    let original = completion.source?;
    let (face, kind) = match completion.kind {
        StackKind::Spell => {
            let event = receipt(journal, completion.arrival?)?;
            let EventKind::ZoneChanged {
                from: Some(from),
                origin: Zone::Stack,
                to: Some(to),
                destination,
                ..
            } = event.kind
            else {
                return None;
            };
            if from != original
                || destination == Zone::Battlefield
                || previous.objects.contains_key(&to)
            {
                return None;
            }
            (
                current
                    .objects
                    .get(&to)
                    .filter(|face| face.zone == destination)?,
                "spell",
            )
        }
        StackKind::ActivatedAbility | StackKind::TriggeredAbility => {
            let before = previous.objects.get(&original)?;
            let face = current.objects.get(&original)?;
            if before.zone != Zone::Battlefield
                || face.zone != Zone::Battlefield
                || before.alias != face.alias
            {
                return None;
            }
            (face, "ability")
        }
    };
    Some(
        json!({"kind": kind, "ref": face.alias, "seat": current.seats.get(&face.seat)?, "zone": zone_pile(face.zone)?}),
    )
}

fn resolution_credits(
    previous: &VisibleBoundary,
    current: &VisibleBoundary,
    journal: &[Event],
    fresh: &[Event],
    mut rows: Vec<MotionRow>,
) -> Vec<MotionRow> {
    for proof in fresh {
        let EventKind::Scheduler(SchedulerEvent::StackConcluded { conclusion }) = &proof.kind
        else {
            continue;
        };
        let Some(terminal) = proof.cause.and_then(|id| receipt(journal, id)) else {
            continue;
        };
        if !matches!(&terminal.kind, EventKind::Scheduler(SchedulerEvent::StackResolved { stack }) if *stack == conclusion.stack)
            || terminal.id <= previous.event
            || current.stack.contains_key(&conclusion.stack)
            || !public_conclusion(journal, conclusion)
        {
            continue;
        }
        let Some(cause) = conclusion.effect_cause else {
            continue;
        };
        let Some(face) = completion_face(previous, current, journal, conclusion) else {
            continue;
        };
        let (damage, departures) = rows
            .iter()
            .filter(|row| {
                row.id < terminal.id
                    && receipt(journal, row.id).is_some_and(|event| event.cause == Some(cause))
            })
            .fold((Vec::new(), Vec::new()), |(mut hits, mut moves), row| {
                match row
                    .motion
                    .as_ref()
                    .and_then(|motion| motion["kind"].as_str())
                {
                    Some("effect_damage") => hits.push(row.id.0),
                    Some("depart") => moves.push(row.id.0),
                    _ => {}
                }
                (hits, moves)
            });
        if damage.is_empty() && departures.is_empty() || damage.len() + departures.len() > 128 {
            continue;
        }
        let mut fields = json!({"v": 1, "kind": "stack", "ref": stack_ref(conclusion.stack), "source": face,
                                "damage_events": damage, "departure_events": departures});
        if let Some(row) = rows.iter_mut().find(|row| row.id == terminal.id) {
            if let Some(arrival) = row.motion.as_ref().and_then(|motion| motion.get("arrival")) {
                fields["arrival"] = arrival.clone();
            }
            row.motion = Some(fields);
        } else {
            rows.push(MotionRow {
                id: terminal.id,
                code: "stack.resolve",
                actor: current.seats.get(&conclusion.controller).cloned(),
                motion: Some(fields),
                entry_cues: None,
                proof: CueProof::ExactEvent,
            });
        }
    }
    rows
}

fn stack_narrative(
    event_id: EventId,
    proof: &CueProof,
    after: EventId,
    current: &VisibleBoundary,
    journal: &[Event],
) -> Option<EventId> {
    let CueProof::StackAnnouncement { stack, controller } = proof else {
        return None;
    };
    let live = current.stack.get(stack)?;
    let event = receipt(journal, event_id)?;
    let EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack: actual_stack,
        controller: actual_controller,
        disclosure: Some(disclosure),
    }) = &event.kind
    else {
        return None;
    };
    if live.announcement != event.id
        || live.controller != *controller
        || actual_stack != stack
        || actual_controller != controller
        || disclosure.source != live.physical_source
    {
        return None;
    }
    let narrative = receipt(journal, live.action_announcement?)?;
    if narrative.id <= after || narrative.id >= event_id {
        return None;
    }
    match (&narrative.kind, live.kind) {
        (
            EventKind::SpellCast {
                seat,
                source,
                ability,
                ..
            },
            StackKind::Spell,
        )
        | (
            EventKind::AbilityActivated {
                seat,
                source,
                ability,
                ..
            },
            StackKind::ActivatedAbility,
        ) if seat == controller
            && *source == disclosure.source
            && disclosure.program.ability.as_ref() == Some(ability) =>
        {
            Some(narrative.id)
        }
        _ => None,
    }
}

fn public_packet_row(rows: &mut [Value], event: Option<EventId>) -> Option<&mut Value> {
    let event = event?;
    rows.iter_mut()
        .find(|row| row["pub"].as_bool() == Some(true) && row["id"].as_u64() == Some(event.0))
}

pub fn attach(
    host: &dyn ViewHost,
    previous: &VisibleBoundary,
    current: &VisibleBoundary,
    view: &Observation,
    state: &State,
    journal: &[Event],
    rows: &mut [Value],
) {
    let public = rows
        .iter()
        .filter(|row| row["pub"] == true)
        .filter_map(|row| row["id"].as_u64().map(EventId))
        .collect::<BTreeSet<_>>();
    for mut annotation in cues(previous, current, journal, &public) {
        if annotation.code == "card.draw"
            && let Viewer::Seat(actor) = view.viewer
            && let Some(player) = view.player(actor)
            && let Some(motion) = annotation.motion.as_mut()
        {
            let receipt = host.owner_draw_occurrence(state, &view.viewer, annotation.id);
            let mut found = player.hand.iter().filter(|card| match receipt.as_ref() {
                Some(draw) => {
                    card.reference == draw.object
                        && card.definition.as_ref() == Some(&draw.definition)
                }
                None => {
                    view.catalog_schema < 6
                        && card.definition.is_some()
                        && host.drawn_card_matches(state, actor, card.reference, annotation.id)
                }
            });
            if let Some(card) = found.next()
                && found.next().is_none()
            {
                motion["ref"] = json!(card.public_ref);
            }
        }
        let id = if public.contains(&annotation.id) {
            Some(annotation.id)
        } else {
            stack_narrative(
                annotation.id,
                &annotation.proof,
                previous.event,
                current,
                journal,
            )
            .filter(|event| public.contains(event))
        };
        let Some(row) = public_packet_row(rows, id) else {
            continue;
        };
        row["c"] = json!(annotation.code);
        row["a"] = json!(annotation.actor);
        if let Some(motion) = annotation.motion {
            row["motion"] = motion;
        }
        if let Some(entries) = annotation.entry_cues {
            row["entry_cues"] = entries;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn boundary(revision: u64, event: u64) -> VisibleBoundary {
        VisibleBoundary {
            game: "motion-scope".into(),
            viewer: Viewer::Spectator,
            timeline: None,
            revision,
            event: EventId(event),
            seats: BTreeMap::from([(SeatId(0), "A".into())]),
            objects: BTreeMap::new(),
            stack: BTreeMap::new(),
        }
    }

    #[test]
    fn packet_motion_requires_an_explicit_authorized_id_and_event() {
        let mut rows = [
            json!({"pub": true}),
            json!({"id": 4, "pub": false}),
            json!({"id": 5, "pub": true}),
        ];
        assert!(public_packet_row(&mut rows, None).is_none());
        assert!(public_packet_row(&mut rows, Some(EventId(4))).is_none());
        assert!(public_packet_row(&mut rows, Some(EventId(5))).is_some());
    }

    #[test]
    fn incomplete_or_unapproved_event_window_has_no_motion() {
        let before = boundary(7, 1);
        let current = boundary(8, 3);
        let draw = |id| Event {
            id: EventId(id),
            cause: None,
            kind: EventKind::CardDrawn {
                seat: SeatId(0),
                facts: None,
            },
        };
        assert!(
            cues(
                &before,
                &current,
                &[draw(1), draw(3)],
                &BTreeSet::from([EventId(3)])
            )
            .is_empty()
        );
        let sealed = [draw(1), draw(2), draw(3)];
        assert!(cues(&before, &current, &sealed, &BTreeSet::new()).is_empty());
        let rows = cues(&before, &current, &sealed, &BTreeSet::from([EventId(3)]));
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0].id, EventId(3));
        assert!(
            stack_narrative(EventId(3), &rows[0].proof, before.event, &current, &sealed).is_none()
        );
    }
}
