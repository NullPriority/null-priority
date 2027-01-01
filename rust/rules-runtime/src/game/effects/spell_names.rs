//! Lifetime cast and resolving spell names, using actual rules characteristics.
use super::invalid_state;
use crate::game::artifacts::Catalog;
use crate::game::events::{self, EventId, EventKind};
use crate::game::layers;
use crate::game::scheduler::{self, StackEntry, StackKind};
use crate::game::state::{ObjectId, ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::Error;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
use std::num::NonZeroU32;

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ResolvingSpellNames {
    controller: SeatId,
    source: ObjectRef,
    names: BTreeSet<String>,
    first_named_resolution: bool,
}

impl ResolvingSpellNames {
    pub(crate) fn first_named_resolution(&self) -> bool {
        self.first_named_resolution
    }
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct CastNameHistory {
    counts: BTreeMap<SeatId, BTreeMap<String, NonZeroU32>>,
    last_cast: Option<EventId>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct CardNameDesignation {
    pub(crate) object: ObjectRef,
    pub(crate) name: String,
    pub(crate) controller: SeatId,
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SpellNameLedger {
    // The first real resolving stack occurrence establishing each known name.
    known: BTreeMap<SeatId, BTreeMap<String, StackId>>,
    pending: BTreeMap<StackId, ResolvingSpellNames>,
    // Omitted for original resolution-only mode.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    casts: Option<CastNameHistory>,
    // Per-incarnation chosen card name designations (e.g. "as ~ enters, choose a card name").
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    designations: BTreeMap<ObjectId, CardNameDesignation>,
}

impl SpellNameLedger {
    pub(crate) fn with_cast_history() -> Self {
        Self {
            casts: Some(CastNameHistory::default()),
            ..Self::default()
        }
    }

    pub(crate) fn has_cast_history(&self) -> bool {
        self.casts.is_some()
    }

    pub(crate) fn resolving(&self, stack: StackId) -> Option<&ResolvingSpellNames> {
        self.pending.get(&stack)
    }

    pub(crate) fn casts_of(&self, caster: SeatId, name: &str) -> Option<u32> {
        let history = self.casts.as_ref()?;
        Some(
            history
                .counts
                .get(&caster)
                .and_then(|names| names.get(name))
                .map_or(0, |count| count.get()),
        )
    }

    pub(crate) fn has_resolved(&self, controller: SeatId, name: &str) -> bool {
        self.known
            .get(&controller)
            .is_some_and(|names| names.contains_key(name))
    }

    fn begin(
        &mut self,
        stack: StackId,
        controller: SeatId,
        source: ObjectRef,
        names: BTreeSet<String>,
    ) -> Result<(), Error> {
        if let Some(existing) = self.pending.get(&stack) {
            return if existing.controller == controller
                && existing.source == source
                && existing.names == names
            {
                Ok(())
            } else {
                Err(invalid_state(
                    "resuming spell changed its bound names or controller",
                ))
            };
        }
        if !self.pending.is_empty() {
            return Err(invalid_state("another named spell is already resolving"));
        }
        let first_named_resolution = !names.is_empty()
            && names
                .iter()
                .all(|name| !self.has_resolved(controller, name));
        if !names.is_empty() {
            let known = self.known.entry(controller).or_default();
            for name in &names {
                known.entry(name.clone()).or_insert(stack);
            }
        }
        self.pending.insert(
            stack,
            ResolvingSpellNames {
                controller,
                source,
                names,
                first_named_resolution,
            },
        );
        Ok(())
    }

    fn note_cast(
        &mut self,
        event: EventId,
        caster: SeatId,
        names: BTreeSet<String>,
    ) -> Result<(), Error> {
        let Some(history) = &self.casts else {
            return Ok(());
        };
        if history.last_cast.is_some_and(|previous| previous >= event) {
            return Err(invalid_state("spell cast name receipt was already used"));
        }
        let updates = names
            .into_iter()
            .map(|name| {
                let count = self
                    .casts_of(caster, &name)
                    .ok_or_else(|| invalid_state("spell cast names lost their selected history"))?
                    .checked_add(1)
                    .and_then(NonZeroU32::new)
                    .ok_or_else(|| invalid_state("spell cast name count exhausted"))?;
                Ok((name, count))
            })
            .collect::<Result<Vec<_>, Error>>()?;
        let history = self
            .casts
            .as_mut()
            .ok_or_else(|| invalid_state("spell cast names lost their selected history"))?;
        if !updates.is_empty() {
            history.counts.entry(caster).or_default().extend(updates);
        }
        history.last_cast = Some(event);
        Ok(())
    }

    pub(crate) fn validate(&self, state: &State, catalog: &Catalog) -> Result<(), Error> {
        for (seat, known) in &self.known {
            state.player(*seat)?;
            if known.is_empty()
                || known
                    .iter()
                    .any(|(name, stack)| !valid_name(name) || stack.0 == 0)
            {
                return Err(invalid_state("invalid retained spell resolution names"));
            }
        }
        let live = scheduler::stack(state)
            .last()
            .filter(|entry| entry.targets_checked && entry.object.kind == StackKind::Spell);
        if self.pending.len() != usize::from(live.is_some()) {
            return Err(invalid_state(
                "spell name ledger does not match actual held resolution",
            ));
        }
        if let Some(entry) = live {
            let fact = self
                .resolving(entry.id)
                .ok_or_else(|| invalid_state("held spell has no resolving name fact"))?;
            let (source, names) = read_stack_names(state, catalog, entry)?;
            if fact.controller != entry.object.controller
                || fact.source != source
                || fact.names != names
            {
                return Err(invalid_state(
                    "held spell name fact does not match the resolving spell",
                ));
            }
            let known = self.known.get(&fact.controller);
            let first = !fact.names.is_empty()
                && fact
                    .names
                    .iter()
                    .all(|name| known.and_then(|names| names.get(name)) == Some(&entry.id));
            if fact.first_named_resolution() != first
                || fact
                    .names
                    .iter()
                    .any(|name| !known.is_some_and(|names| names.contains_key(name)))
            {
                return Err(invalid_state(
                    "held first resolution claim conflicts with retained names",
                ));
            }
        }
        if let Some(casts) = &self.casts {
            for (seat, names) in &casts.counts {
                state.player(*seat)?;
                if names.is_empty() || names.keys().any(|name| !valid_name(name)) {
                    return Err(invalid_state("invalid retained spell cast names"));
                }
            }
            if casts.last_cast.is_none() && !casts.counts.is_empty()
                || casts
                    .last_cast
                    .is_some_and(|event| cast_event(state, event).is_none())
            {
                return Err(invalid_state(
                    "spell cast name history lost its last committed cast",
                ));
            }
        }
        for (&object_id, designation) in &self.designations {
            if designation.object.id != object_id
                || designation.object.incarnation == 0
                || !valid_name(&designation.name)
                || state.player(designation.controller).is_err()
            {
                return Err(invalid_state("invalid retained card name designation"));
            }
            if let Some(current) = state.card(object_id)
                && designation.object.incarnation > current.incarnation
            {
                return Err(invalid_state(
                    "card name designation references a future incarnation",
                ));
            }
        }
        Ok(())
    }
}

pub(crate) fn begin_resolution(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<(), Error> {
    if entry.object.kind != StackKind::Spell || state.spell_name_ledger().is_none() {
        return Ok(());
    }
    if !entry.targets_checked || scheduler::stack(state).last() != Some(entry) {
        return Err(invalid_state(
            "only the checked resolving spell can establish names",
        ));
    }
    let (source, names) = read_stack_names(state, catalog, entry)?;
    state
        .spell_name_ledger_mut()
        .ok_or_else(|| invalid_state("spell name ledger disappeared"))?
        .begin(entry.id, entry.object.controller, source, names)
}

pub(crate) fn finish_resolution(state: &mut State, entry: &StackEntry) -> Result<(), Error> {
    if entry.object.kind != StackKind::Spell || !entry.targets_checked {
        return Ok(());
    }
    if let Some(ledger) = state.spell_name_ledger_mut() {
        let fact = ledger
            .pending
            .remove(&entry.id)
            .ok_or_else(|| invalid_state("resolving spell lost its name receipt before completion"))?;
        if entry.object.source != Some(fact.source) || entry.object.controller != fact.controller {
            return Err(invalid_state(
                "resolving spell conclusion changed its name receipt owner",
            ));
        }
    }
    Ok(())
}

pub(crate) fn record_cast(
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
) -> Result<(), Error> {
    if !state
        .spell_name_ledger()
        .is_some_and(SpellNameLedger::has_cast_history)
    {
        return Ok(());
    }
    let (seat, source) =
        cast_event(state, event).ok_or_else(|| invalid_state("names require an actual cast event"))?;
    let names = read_object_names(state, catalog, source, seat)?;
    state
        .spell_name_ledger_mut()
        .ok_or_else(|| invalid_state("spell name ledger disappeared"))?
        .note_cast(event, seat, names)
}

fn cast_event(state: &State, event: EventId) -> Option<(SeatId, ObjectRef)> {
    match events::event_at(state, event)?.kind {
        EventKind::SpellCast { seat, source, .. } => Some((seat, source)),
        _ => None,
    }
}

fn read_stack_names(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<(ObjectRef, BTreeSet<String>), Error> {
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("resolving spell has no exact stack object"))?;
    Ok((
        source,
        read_object_names(state, catalog, source, entry.object.controller)?,
    ))
}

fn read_object_names(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    controller: SeatId,
) -> Result<BTreeSet<String>, Error> {
    let card = state.object(source)?;
    if card.zone != Zone::Stack || card.controller != controller {
        return Err(invalid_state(
            "named spell is not the actual controlled stack object",
        ));
    }
    if card.face_down {
        return Ok(BTreeSet::new());
    }
    let facts = layers::current_characteristics(state, catalog, source)?
        .ok_or_else(|| invalid_state("live spell names cannot read current characteristics"))?;
    if facts.name.is_empty() {
        return Ok(BTreeSet::new());
    }
    split_canonical_names(&facts.name)
}

/// Split a canonical card name (including split cards joined by `" // "`) into
/// its validated individual names (CR 201.2 / 201.4).
pub(crate) fn split_canonical_names(raw: &str) -> Result<BTreeSet<String>, Error> {
    if raw.is_empty() {
        return Ok(BTreeSet::new());
    }
    raw.split(" // ")
        .map(|name| {
            if !valid_name(name) {
                return Err(invalid_state("invalid canonical spell name"));
            }
            Ok(name.to_owned())
        })
        .collect()
}

/// True when two canonical name sets share at least one name (CR 201.2).
/// Nameless/face-down objects have empty sets and never match each other.
#[allow(dead_code)]
pub(crate) fn names_intersect(left: &BTreeSet<String>, right: &BTreeSet<String>) -> bool {
    !left.is_empty() && left.iter().any(|name| right.contains(name))
}

/// Check whether a live face-up object currently has `target_name` among its
/// canonical names. Returns `Ok(false)` for stale, outside, phased-out, or
/// face-down objects; fails closed on an invalid `target_name`.
#[allow(dead_code)]
pub(crate) fn object_matches_name(
    state: &State,
    catalog: &Catalog,
    object: ObjectRef,
    target_name: &str,
) -> Result<bool, Error> {
    if !valid_name(target_name) {
        return Err(invalid_state("name match requires a valid canonical card name"));
    }
    let Ok(card) = state.object(object) else {
        return Ok(false);
    };
    if card.zone == Zone::Outside || card.phased_out || card.face_down {
        return Ok(false);
    }
    let Some(facts) = layers::current_characteristics(state, catalog, object)? else {
        return Ok(false);
    };
    Ok(split_canonical_names(&facts.name)?.contains(target_name))
}

/// Check whether the currently resolving stack spell matches `name`.
#[allow(dead_code)]
pub(crate) fn resolving_matches_name(state: &State, stack: StackId, name: &str) -> bool {
    valid_name(name)
        && state
            .spell_name_ledger()
            .and_then(|ledger| ledger.resolving(stack))
            .is_some_and(|fact| fact.names.contains(name))
}

/// The committed cast is part of the history. Require a second same-name cast,
/// and never treat a copied stack item or a different cast origin as the hand cast.
pub(super) fn named_hand_cast_after_another(
    state: &State, entry: &StackEntry, name: &str,
) -> Result<bool, Error> {
    if entry.is_copy || entry.object.kind != StackKind::Spell {
        return Ok(false);
    }
    let Some(source) = entry.object.source else { return Err(invalid_state("named cast lacks its source")); };
    let Some(cast) = entry.action_announcement.and_then(|event| events::event_at(state, event)) else {
        return Err(invalid_state("named cast lacks its committed announcement"));
    };
    let EventKind::SpellCast { seat, source: announced, origin, ability, .. } = &cast.kind else {
        return Err(invalid_state("named result needs the original cast event"));
    };
    if *seat != entry.object.controller || *announced != source || Some(ability) != entry.object.program.ability.as_ref() {
        return Err(invalid_state("named result changed its original cast"));
    }
    if *origin != Zone::Hand {
        return Ok(false);
    }
    let count = state.spell_name_ledger().and_then(|ledger| ledger.casts_of(*seat, name))
        .ok_or_else(|| invalid_state("named cast lacks its lifetime history"))?;
    Ok(count >= 2)
}

/// Returns `Some(true/false)` when cast-name history is active, or `None` when
/// the ledger does not track cast history (fail-closed, never guesses `false`).
#[allow(dead_code)]
pub(crate) fn has_name_cast_before(state: &State, caster: SeatId, name: &str) -> Option<bool> {
    if !valid_name(name) {
        return None;
    }
    state
        .spell_name_ledger()?
        .casts_of(caster, name)
        .map(|count| count > 0)
}

/// Record a chosen card-name designation on an exact face-up battlefield
/// permanent incarnation (e.g. Pithing Needle, Meddling Mage, Nevermore).
#[allow(dead_code)]
pub(crate) fn designate_card_name(
    state: &mut State,
    object: ObjectRef,
    name: &str,
) -> Result<CardNameDesignation, Error> {
    if !valid_name(name) {
        return Err(invalid_state(
            "chosen card name must be nonempty, trimmed, and free of control characters",
        ));
    }
    let card = state.object(object)?;
    if object.incarnation == 0
        || card.zone != Zone::Battlefield
        || card.face_down
        || card.phased_out
    {
        return Err(invalid_state(
            "card name designation requires a live face-up battlefield incarnation",
        ));
    }
    let controller = card.controller;
    if !state.player(controller)?.in_game {
        return Err(invalid_state(
            "card name designation controller is not in the game",
        ));
    }
    let ledger = state
        .spell_name_ledger_mut()
        .ok_or_else(|| invalid_state("card name designations require an active spell name ledger"))?;
    if ledger
        .designations
        .get(&object.id)
        .is_some_and(|existing| existing.object == object)
    {
        return Err(invalid_state(
            "permanent incarnation already has a chosen card name",
        ));
    }
    let designation = CardNameDesignation {
        object,
        name: name.to_owned(),
        controller,
    };
    ledger.designations.insert(object.id, designation.clone());
    Ok(designation)
}

/// Read the active chosen card name for an exact face-up battlefield incarnation.
#[allow(dead_code)]
pub(crate) fn designated_card_name(state: &State, object: ObjectRef) -> Option<&str> {
    let card = state.object(object).ok()?;
    if card.zone != Zone::Battlefield || card.face_down || card.phased_out {
        return None;
    }
    let designation = state.spell_name_ledger()?.designations.get(&object.id)?;
    (designation.object == object).then_some(designation.name.as_str())
}

/// Clear a chosen card-name designation only if it still names `object`.
#[allow(dead_code)]
pub(crate) fn clear_card_name_designation(
    state: &mut State,
    object: ObjectRef,
) -> Option<CardNameDesignation> {
    let ledger = state.spell_name_ledger_mut()?;
    let matches = ledger
        .designations
        .get(&object.id)
        .is_some_and(|designation| designation.object == object);
    matches
        .then(|| ledger.designations.remove(&object.id))
        .flatten()
}

/// Check whether `candidate` currently matches the card name designated on `source`.
#[allow(dead_code)]
pub(crate) fn object_matches_designated_name(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    candidate: ObjectRef,
) -> Result<bool, Error> {
    let Some(name) = designated_card_name(state, source) else {
        return Ok(false);
    };
    object_matches_name(state, catalog, candidate, name)
}

fn valid_name(name: &str) -> bool {
    !name.is_empty() && name.trim() == name && !name.chars().any(char::is_control)
}
