//! Typed game designations (monarch, day/night CR 730) and double-faced
//! permanent transformation helpers delegating to `State`'s canonical
//! `FaceState` APIs (CR 701.27 / CR 712.14 / CR 712.18).

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::designations::{DayNightDesignation, DesignationState};

use std::collections::BTreeMap;

use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::host::EffectsRulesHost;
use np_card_program::artifacts::{CardId, CardType};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::EventId;
use np_rules_state_data::scheduler::StackEntry;
pub use np_rules_state_data::state::FaceState;
use np_rules_state_data::state::{ObjectKind, ObjectRef, SeatId, State, StateError, Zone};
use np_rules_state_data::wire::{Error, ErrorCode, Target};
use serde::{Deserialize, Serialize};


pub trait DayNightDesignationExt: Sized {
    fn flip(self) -> Self;
    fn is_day(self) -> bool;
    fn is_night(self) -> bool;
}

impl DayNightDesignationExt for DayNightDesignation {
    fn flip(self) -> Self {
        match self {
            Self::Day => Self::Night,
            Self::Night => Self::Day,
        }
    }
    fn is_day(self) -> bool {
        matches!(self, Self::Day)
    }
    fn is_night(self) -> bool {
        matches!(self, Self::Night)
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DayNightChange {
    previous: Option<DayNightDesignation>,
    current: DayNightDesignation,
}

impl DayNightChange {
    pub(crate) fn new(
        previous: Option<DayNightDesignation>,
        current: DayNightDesignation,
    ) -> Self {
        Self { previous, current }
    }

    pub(crate) fn previous(self) -> Option<DayNightDesignation> {
        self.previous
    }

    pub(crate) fn current(self) -> DayNightDesignation {
        self.current
    }
}

/// CR 730.2a / 730.2b: Derive the day/night transition triggered at the
/// beginning of a turn from the number of spells cast by the previous turn's
/// active player.
pub fn compute_day_night_transition(
    current: Option<DayNightDesignation>,
    previous_active_spells_cast: u32,
) -> Option<DayNightChange> {
    match current {
        Some(DayNightDesignation::Day) if previous_active_spells_cast == 0 => {
            Some(DayNightChange::new(current, DayNightDesignation::Night))
        }
        Some(DayNightDesignation::Night) if previous_active_spells_cast >= 2 => {
            Some(DayNightChange::new(current, DayNightDesignation::Day))
        }
        _ => None,
    }
}


#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DesignationChange {
    previous: Option<SeatId>,
    current: Option<SeatId>,
}

impl DesignationChange {
    pub(crate) fn new(previous: Option<SeatId>, current: Option<SeatId>) -> Self {
        Self { previous, current }
    }

    pub(crate) fn previous(self) -> Option<SeatId> {
        self.previous
    }

    pub(crate) fn current(self) -> Option<SeatId> {
        self.current
    }
}

pub trait DesignationStateExt: Sized {
    fn is_empty(&self) -> bool;
    fn monarch(&self) -> Option<SeatId>;
    fn day_night(&self) -> Option<DayNightDesignation>;
    fn is_day(&self) -> bool;
    fn is_night(&self) -> bool;
    fn apply(&mut self, change: DesignationChange) -> Result<(), StateError>;
    fn apply_monarch(
        &mut self,
        state: &State,
        change: DesignationChange,
    ) -> Result<(), StateError>;
    fn apply_day_night(&mut self, change: DayNightChange) -> Result<(), StateError>;
    fn validate(&self, state: &State) -> Result<(), StateError>;
}

impl DesignationStateExt for DesignationState {
    fn is_empty(&self) -> bool {
        self.monarch.is_none() && self.day_night.is_none()
    }
    fn monarch(&self) -> Option<SeatId> {
        self.monarch
    }
    fn day_night(&self) -> Option<DayNightDesignation> {
        self.day_night
    }
    fn is_day(&self) -> bool {
        self.day_night.is_some_and(DayNightDesignation::is_day)
    }
    fn is_night(&self) -> bool {
        self.day_night.is_some_and(DayNightDesignation::is_night)
    }
    fn apply(&mut self, change: DesignationChange) -> Result<(), StateError> {
        if self.monarch != change.previous() || change.previous() == change.current() {
            return Err(StateError::InvalidMutation(
                "monarch holder changed before commit",
            ));
        }
        self.monarch = change.current();
        Ok(())
    }
    fn apply_monarch(
        &mut self,
        state: &State,
        change: DesignationChange,
    ) -> Result<(), StateError> {
        if let Some(seat) = change.current()
            && !state.player(seat)?.in_game
        {
            return Err(StateError::InvalidMutation(
                "new monarch seat is out of the game",
            ));
        }
        self.apply(change)
    }
    fn apply_day_night(&mut self, change: DayNightChange) -> Result<(), StateError> {
        if self.day_night != change.previous() || change.previous() == Some(change.current()) {
            return Err(StateError::InvalidMutation(
                "day/night designation changed before commit",
            ));
        }
        self.day_night = Some(change.current());
        Ok(())
    }
    fn validate(&self, state: &State) -> Result<(), StateError> {
        if let Some(seat) = self.monarch {
            if !state.player(seat)?.in_game {
                return Err(StateError::InvalidSnapshot(
                    "monarch names a departed seat",
                ));
            }
        }
        Ok(())
    }
}

/// Optional double-faced metadata anchored to an exact permanent `ObjectRef`
/// for daybound/nightbound syncing and back-face definition lookup.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TransformFaceState {
    pub(crate) object: ObjectRef,
    pub(crate) active_face: FaceState,
    pub(crate) front_definition: CardId,
    pub(crate) back_definition: CardId,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub(crate) daybound: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub(crate) nightbound: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) last_transform_event: Option<EventId>,
}

impl TransformFaceState {
    pub(crate) fn current_definition(&self) -> &CardId {
        self.definition_for(self.active_face)
    }

    pub(crate) fn definition_for(&self, face: FaceState) -> &CardId {
        match face {
            FaceState::Front => &self.front_definition,
            FaceState::Back => &self.back_definition,
        }
    }

    pub(crate) fn validate(&self, catalog: &Catalog) -> Result<(), Error> {
        if self.front_definition.is_empty()
            || self.back_definition.is_empty()
            || self.front_definition == self.back_definition
        {
            return Err(invalid_state(
                "double-faced state requires distinct non-empty front and back definitions",
            ));
        }
        if catalog.card(&self.front_definition).is_none()
            || catalog.card(&self.back_definition).is_none()
        {
            return Err(invalid_state(
                "double-faced state references an unloaded card definition",
            ));
        }
        Ok(())
    }
}

/// Registry of transforming double-faced permanents tracked for daybound/nightbound
/// transitions and optional back-face definition linkage.
#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TransformTracker {
    entries: BTreeMap<ObjectRef, TransformFaceState>,
}

impl TransformTracker {
    pub(crate) fn register(
        &mut self,
        state: &State,
        catalog: &Catalog,
        entry: TransformFaceState,
    ) -> Result<(), Error> {
        entry.validate(catalog)?;
        let card = state.object(entry.object)?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return Err(invalid_state(
                "double-faced tracking requires a live battlefield permanent",
            ));
        }
        if card.kind == ObjectKind::Copy {
            return Err(invalid_state(
                "non-token copies cannot be tracked as transforming double-faced permanents",
            ));
        }
        if state.face_state(entry.object) != Some(entry.active_face) {
            return Err(invalid_state(
                "double-faced tracking disagrees with State face_state",
            ));
        }
        self.entries.insert(entry.object, entry);
        Ok(())
    }

    pub(crate) fn get(&self, object: ObjectRef) -> Option<&TransformFaceState> {
        self.entries.get(&object)
    }

    pub(crate) fn get_mut(&mut self, object: ObjectRef) -> Option<&mut TransformFaceState> {
        self.entries.get_mut(&object)
    }

    pub(crate) fn forget_departed(&mut self, state: &State) {
        self.entries.retain(|&object, _| {
            state
                .object(object)
                .is_ok_and(|card| card.zone == Zone::Battlefield)
        });
    }

    pub(crate) fn entries(&self) -> impl Iterator<Item = &TransformFaceState> {
        self.entries.values()
    }
}

/// Result of a CR 701.27 / CR 712.18 in-place transformation.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TransformOutcome {
    pub(crate) object: ObjectRef,
    pub(crate) from_face: FaceState,
    pub(crate) to_face: FaceState,
    pub(crate) transformed_timestamp: Option<u64>,
    pub(crate) from_definition: CardId,
    pub(crate) to_definition: CardId,
    pub(crate) identity_preserved: bool,
}

/// CR 712.18: Transforming a permanent never creates a new object or incarnation.
pub fn validate_transform_identity(before: ObjectRef, after: ObjectRef) -> Result<(), Error> {
    if before != after {
        return Err(invalid_state(
            "transform must preserve exact permanent ObjectRef identity (CR 712.18)",
        ));
    }
    Ok(())
}

/// Resolve the subject of `Operation::Transform { target }`.
/// Returns `Ok(None)` if the targeted or source permanent left the battlefield
/// or phased out before resolution.
pub fn resolve_transform_target(
    state: &State,
    entry: &StackEntry,
    target_slot: Option<u8>,
) -> Result<Option<ObjectRef>, Error> {
    match target_slot {
        None => Ok(entry.object.source.filter(|&o| {
            state.object(o).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out)
        })),
        Some(slot) => {
            let Some(Target::Object { object }) =
                entry.object.targets.get(usize::from(slot)).copied()
            else {
                return Ok(None);
            };
            let live = state
                .object(object)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out);
            Ok(live.then_some(object))
        }
    }
}

/// Validate whether `object` can legally transform right now.
/// Face-down permanents (CR 712.16) and non-token copies (`ObjectKind::Copy`)
/// cannot transform.
fn transform_prohibited(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    object: ObjectRef,
) -> Result<bool, Error> {
    Ok(host
        .current_characteristics(state, catalog, object)?
        .is_some_and(|facts| facts.declaration_rules.contains(
            &np_rules_state_data::combat::declaration_rules::DeclarationRestriction::CantTransform,
        )))
}

pub fn can_transform_object(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    object: ObjectRef,
    back_definition: Option<&CardId>,
) -> Result<bool, Error> {
    let Ok(card) = state.object(object) else {
        return Ok(false);
    };
    if card.zone != Zone::Battlefield || card.phased_out || card.face_down
        || transform_prohibited(host, state, catalog, object)?
    {
        return Ok(false);
    }
    match card.kind {
        ObjectKind::Copy => return Ok(false),
        ObjectKind::Card | ObjectKind::Token => {}
    }
    if catalog.card(&card.definition).is_none() {
        return Err(invalid_state(
            "transform subject lacks its loaded card definition",
        ));
    }
    let Some(target_def_id) = back_definition else {
        return Ok(true);
    };
    if target_def_id == &card.definition {
        return Ok(false);
    }
    let Some(target_def) = catalog.card(target_def_id) else {
        return Err(invalid_state(
            "transform target face lacks its loaded card definition",
        ));
    };
    let kind_matches = match card.kind {
        ObjectKind::Card => !target_def.token,
        ObjectKind::Token => target_def.token,
        ObjectKind::Copy => false,
    };
    if !kind_matches {
        return Ok(false);
    }
    if card.commander.is_some()
        && (!target_def.legendary
            || !target_def.source.commander_legal
            || !target_def.has_type(CardType::Creature))
    {
        return Ok(false);
    }
    Ok(true)
}

fn transformed_after_trigger(
    journal: &[np_rules_state_data::events::Event],
    source: ObjectRef,
    origin: EventId,
) -> bool {
    journal.iter().rev().take_while(|row| row.id > origin).any(|row| matches!(
        &row.kind,
        np_rules_state_data::events::EventKind::PermanentTransformed { after, .. } if after.reference == source
    ))
}

/// Direct `State::transform_object` / `State::transform_object_if_untransformed_since`
/// execution helper for `Operation::Transform { target }`.
///
/// When `ability_timestamp` is `Some(stamp)`, enforces CR 701.27f so a permanent
/// that has already transformed at or after `stamp` is left untouched (`Skipped`).
pub fn execute_transform_operation(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target_slot: Option<u8>,
    ability_timestamp: Option<u64>,
) -> Result<EffectProgress, Error> {
    let Some(object) = resolve_transform_target(state, entry, target_slot)? else {
        return Ok(completed(false));
    };
    if let Ok(card) = state.object(object)
        && (card.face_down || card.kind == ObjectKind::Copy
            || catalog.card(&card.definition).is_some_and(|definition| {
                definition.layout == np_card_program::artifacts::CardLayout::Flip
            }))
    {
        return Ok(completed(false));
    }
    if target_slot.is_none() {
        use crate::event_reads as events;
use np_rules_state_data::events::{ EventKind};
        use np_rules_state_data::scheduler::{SchedulerEvent, StackKind};

        let origin = match entry.object.kind {
            StackKind::TriggeredAbility =>
                host.original_source_transform_cause(state, entry),
            StackKind::ActivatedAbility => {
                let before = crate::event_reads::journal(state).iter().rev().find(|row| matches!(
                    &row.kind, EventKind::Scheduler(SchedulerEvent::StackAdded {
                        stack, controller, ..
                    }) if *stack == entry.id && *controller == entry.object.controller
                )).ok_or_else(|| invalid_state("self-transform lost its activated stack placement"))?;
                Some(before.id)
            }
            StackKind::Spell => None,
        };
        if origin.is_some_and(|origin|
            transformed_after_trigger(crate::event_reads::journal(state), object, origin))
        {
            return Ok(completed(false));
        }
    }
    let card = state.object(object).map_err(|error| effect_error(entry, error))?;
    let before = card.reference();
    let has_transform_faces = if let Some(form) = host.synthetic_token_form(state, object) {
        form.is_double_faced()
    } else {
        let definition = state.copied_token_form(object)
            .map_or(&card.definition, |copy| &copy.definition);
        catalog.card(definition).is_some_and(|printed| {
            printed.layout == np_card_program::artifacts::CardLayout::Transform
                && printed.secondary_face.is_some()
        })
    };
    if !has_transform_faces {
        return Ok(completed(false));
    }
    let from_face = state.face_state(object).ok_or_else(|| invalid_state(
        "transform target lacks its face state",
    ))?;
    let facts = host.current_characteristics(state, catalog, object).map_err(|error| effect_error(entry, error))?
        .ok_or_else(|| invalid_state("transform target lacks its current characteristics"))?;
    if facts.declaration_rules.contains(&np_rules_state_data::combat::declaration_rules::DeclarationRestriction::CantTransform) {
        return Ok(completed(false));
    }
    let changed = match ability_timestamp {
        Some(stamp) if state.transformed_timestamp(object).is_some_and(|ts| ts >= stamp) => false,
        _ => {
            host.transform_object(state, catalog, object)
                .map_err(|error| effect_error(entry, error))?;
            true
        }
    };
    let after = state
        .object(before)
        .map_err(|error| effect_error(entry, error))?
        .reference();
    validate_transform_identity(before, after)?;
    if changed {
        host.publish_transformation(state, catalog, facts, from_face, super::cause(entry))
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(completed(changed))
}

/// Resolve the subtype selection from the old battlefield and publish
/// every observer from the new battlefield.
pub fn execute_transform_subtype_set(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    subtype: &str,
) -> Result<EffectProgress, Error> {
    use np_card_program::artifacts::{AbilityKind, CardLayout};
    use np_rules_state_data::combat::declaration_rules::DeclarationRestriction;
    use crate::host::MatchContext;

    let mut transformations = Vec::new();
    for card in state.battlefield() {
        if card.phased_out || card.face_down || card.kind == ObjectKind::Copy {
            continue;
        }
        let object = card.reference();
        let double_faced = if let Some(form) = host.synthetic_token_form(state, object) {
            form.is_double_faced()
        } else {
            let definition = state.copied_token_form(object)
                .map_or(&card.definition, |copy| &copy.definition);
            catalog.card(definition).is_some_and(|printed|
                printed.layout == CardLayout::Transform && printed.secondary_face.is_some())
        };
        if !double_faced {
            continue;
        }
        let Some(facts) = host.current_characteristics(state, catalog, object)? else { continue };
        if !facts.subtypes.iter().any(|actual| actual.eq_ignore_ascii_case(subtype))
            || facts.declaration_rules.contains(&DeclarationRestriction::CantTransform)
            || host.active_source_abilities(state, catalog, object)?.is_some_and(|active| {
                active.programs.into_iter().any(|ability|
                    matches!(ability.kind, AbilityKind::Daybound | AbilityKind::Nightbound))
            })
        {
            continue;
        }
        transformations.push((object, card.face_state(), facts));
    }
    if transformations.is_empty() {
        return Ok(completed(false));
    }
    let members: Vec<_> = transformations.iter().map(|(object, _, _)| *object).collect();
    host.transform_cohort(state, catalog, &members)?;
    for (_, from_face, facts) in transformations {
        host.publish_transformation(state, catalog, facts, from_face, super::cause(entry))
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(completed(true))
}

/// CR 712.14a: Place a fresh battlefield arrival directly onto its transformed
/// (`Back`) face via `State::install_transformed_entry`.
#[allow(dead_code)]
pub fn install_transformed_entry(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    occurrence: ObjectRef,
) -> Result<(), Error> {
    host.install_transformed_entry(state, catalog, occurrence)
        .map_err(|error| effect_error(entry, error))
}

/// Transform a tracked permanent via `State::transform_object` and keep its
/// `TransformFaceState` record synchronized without changing `ObjectRef`
/// (CR 701.27 / CR 712.18).
pub fn transform_permanent_in_place(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    object: ObjectRef,
    expected_target_face: FaceState,
    face_state: &mut TransformFaceState,
) -> Result<TransformOutcome, Error> {
    if face_state.object != object {
        return Err(invalid_state(
            "transform state record does not match the target permanent",
        ));
    }
    face_state.validate(catalog)?;
    if face_state.active_face == expected_target_face {
        return Err(invalid_state(
            "permanent is already on the requested transform face",
        ));
    }
    let (before, from_definition, from_face) = {
        let card = state.object(object)?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return Err(invalid_state(
                "transform requires a live phased-in battlefield permanent",
            ));
        }
        if card.face_down || card.kind == ObjectKind::Copy {
            return Err(invalid_state(
                "face-down permanents and non-token copies cannot transform",
            ));
        }
        let current = state.face_state(object).ok_or_else(|| {
            invalid_state("transform permanent lacks an observable face state")
        })?;
        if current != face_state.active_face {
            return Err(invalid_state(
                "transform tracker disagrees with State face_state",
            ));
        }
        (card.reference(), card.definition.clone(), current)
    };
    let to_face = host.transform_object(state, catalog, object)?;
    if to_face != expected_target_face {
        return Err(invalid_state(
            "State::transform_object produced an unexpected face",
        ));
    }
    let to_definition = face_state.definition_for(to_face).clone();
    face_state.active_face = to_face;
    let after = state.object(before)?.reference();
    validate_transform_identity(before, after)?;
    let transformed_timestamp = state.transformed_timestamp(after);
    Ok(TransformOutcome {
        object: after,
        from_face,
        to_face,
        transformed_timestamp,
        from_definition,
        to_definition,
        identity_preserved: true,
    })
}

/// Tracker-aware variant of `execute_transform_operation` that also updates
/// `TransformFaceState` metadata (including `last_transform_event`).
#[allow(dead_code)]
pub fn execute_transform_with_tracker(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target_slot: Option<u8>,
    back_definition: Option<&CardId>,
    tracker: &mut TransformTracker,
) -> Result<EffectProgress, Error> {
    let Some(object) = resolve_transform_target(state, entry, target_slot)? else {
        return Ok(completed(false));
    };
    if let Ok(card) = state.object(object)
        && (card.face_down || card.kind == ObjectKind::Copy)
    {
        return Ok(completed(false));
    }
    if transform_prohibited(host, state, catalog, object)? {
        return Ok(completed(false));
    }
    if let Some(face_state) = tracker.get_mut(object) {
        let next_face = face_state.active_face.toggled();
        let _outcome = transform_permanent_in_place(host, state, catalog, object, next_face, face_state)
            .map_err(|error| effect_error(entry, error))?;
        face_state.last_transform_event = super::cause(entry);
        return Ok(completed(true));
    }
    if let Some(back_def) = back_definition {
        let current_face = state
            .face_state(object)
            .ok_or_else(|| invalid_state("transform target lacks an observable face state"))?;
        let front_def = state
            .object(object)
            .map_err(|error| effect_error(entry, error))?
            .definition
            .clone();
        let mut face_state = TransformFaceState {
            object,
            active_face: current_face,
            front_definition: front_def,
            back_definition: back_def.clone(),
            daybound: false,
            nightbound: false,
            last_transform_event: None,
        };
        let next_face = current_face.toggled();
        transform_permanent_in_place(host, state, catalog, object, next_face, &mut face_state)
            .map_err(|error| effect_error(entry, error))?;
        face_state.last_transform_event = super::cause(entry);
        tracker.register(state, catalog, face_state)?;
        return Ok(completed(true));
    }
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "transforming double-faced objects require catalog schema v6 or newer",
        ));
    }
    execute_transform_operation(host, state, catalog, entry, target_slot, None)
}

/// CR 702.145 / CR 730: Synchronize every tracked daybound/nightbound permanent
/// to match the current global `DayNightDesignation`, delegating to
/// `State::transform_object` and preserving every `ObjectRef`.
pub fn sync_daybound_nightbound(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    designations: &DesignationState,
    tracker: &mut TransformTracker,
) -> Result<Vec<TransformOutcome>, Error> {
    let Some(current_dn) = designations.day_night() else {
        return Ok(Vec::new());
    };
    let to_transform: Vec<(ObjectRef, FaceState)> = tracker
        .entries()
        .filter_map(|face| {
            let card = state.object(face.object).ok()?;
            if card.zone != Zone::Battlefield
                || card.phased_out
                || card.face_down
                || card.kind == ObjectKind::Copy
            {
                return None;
            }
            match current_dn {
                DayNightDesignation::Night
                    if face.daybound && face.active_face == FaceState::Front =>
                {
                    Some((face.object, FaceState::Back))
                }
                DayNightDesignation::Day
                    if face.nightbound && face.active_face == FaceState::Back =>
                {
                    Some((face.object, FaceState::Front))
                }
                _ => None,
            }
        })
        .collect();
    let mut outcomes = Vec::with_capacity(to_transform.len());
    for (object, target_face) in to_transform {
        if transform_prohibited(host, state, catalog, object)? {
            continue;
        }
        if let Some(face_state) = tracker.get_mut(object) {
            outcomes.push(transform_permanent_in_place(
                host,
                state,
                catalog,
                object,
                target_face,
                face_state,
            )?);
        }
    }
    Ok(outcomes)
}

/// CR 702.131a. Recompute static ascend against the effective battlefield at
/// a rules boundary. This does not create a trigger or a priority window.
pub fn reconcile_static_ascend(
    host: &dyn EffectsRulesHost,
    catalog: &Catalog,
    state: &mut State,
) -> Result<(), Error> {
    use np_card_program::artifacts::AbilityKind;
    use crate::host::MatchContext;
    if catalog.schema_version() < 6 {
        return Ok(());
    }

    let mut eligible: Vec<SeatId> = state.live_seats()
        .filter(|seat| should_grant_citys_blessing(state, *seat, true)).collect();
    if eligible.is_empty() {
        return Ok(());
    }

    let mut attained = Vec::new();
    for permanent in state.battlefield().filter(|card| !card.phased_out) {
        if let Some(index) = eligible.iter().position(|seat| *seat == permanent.controller)
            && host
                .active_source_abilities(state, catalog, permanent.reference())?
                .is_some_and(|active| {
                    active
                        .programs
                        .into_iter()
                        .any(|ability| matches!(ability.kind, AbilityKind::Ascend))
                })
        {
            attained.push(eligible.remove(index));
            if eligible.is_empty() {
                break;
            }
        }
    }
    for seat in attained {
        try_grant_citys_blessing(state, seat, true)?;
    }
    Ok(())
}

/// CR 702.131a: Minimum phased-in permanents controlled to gain the city's blessing from ascend.
pub const ASCEND_PERMANENT_THRESHOLD: usize = 10;

/// CR 702.131a / CR 702.26b: Count phased-in battlefield permanents currently controlled by `seat`.
pub fn controlled_permanent_count(state: &State, seat: SeatId) -> usize {
    state
        .battlefield()
        .filter(|card| !card.phased_out && card.controller == seat)
        .count()
}

/// CR 702.131a/b/c: Return whether `seat` should newly receive the city's blessing
/// given whether it currently has an active ascend source. Never revokes an existing blessing.
pub fn should_grant_citys_blessing(
    state: &State,
    seat: SeatId,
    has_active_ascend: bool,
) -> bool {
    has_active_ascend
        && state.player(seat).is_ok_and(|player| player.in_game)
        && !state.has_citys_blessing(seat)
        && controlled_permanent_count(state, seat) >= ASCEND_PERMANENT_THRESHOLD
}

/// CR 702.131a/b/c: Grant the city's blessing to `seat` via `State::grant_citys_blessing`
/// when `seat` is in the game, not yet blessed, has an active ascend source, and controls
/// at least `ASCEND_PERMANENT_THRESHOLD` phased-in permanents.
/// Returns `Ok(true)` only when newly granted; `Ok(false)` is sticky and idempotent.
pub fn try_grant_citys_blessing(
    state: &mut State,
    seat: SeatId,
    has_active_ascend: bool,
) -> Result<bool, StateError> {
    if !should_grant_citys_blessing(state, seat, has_active_ascend) {
        return Ok(false);
    }
    state.grant_citys_blessing(seat)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::ext_prelude::*;
    use super::*;
    use np_rules_state_data::state::{FixtureCard, GameConfig, ObjectId};

    // UNIQUE-DEFERRED-TO-RUNTIME: citys_blessing_threshold_is_sticky_and_counts_only_controlled_permanents (requires State::empty + State::insert_card)
    #[cfg(any())]
    #[test]
    fn citys_blessing_threshold_is_sticky_and_counts_only_controlled_permanents() {
        let mut state = State::empty(
            "ascend-citys-blessing-test".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [("p0".into(), 40), ("p1".into(), 40)],
        )
        .expect("empty state");

        let insert_perm = |state: &mut State, seat: SeatId| {
            state
                .insert_card(
                    FixtureCard {
                        definition: "fixture-definition".into(),
                        owner: seat,
                        controller: seat,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    ObjectKind::Card,
                )
                .expect("insert permanent")
        };

        // 9 permanents controlled by p0 + opponent permanent + phased-out permanent.
        for _ in 0..9 {
            let _ = insert_perm(&mut state, SeatId(0));
        }
        let _opp_perm = insert_perm(&mut state, SeatId(1));
        let phased_perm = insert_perm(&mut state, SeatId(0));
        state.object_mut(phased_perm).expect("phased card").phased_out = true;

        assert_eq!(controlled_permanent_count(&state, SeatId(0)), 9);
        assert_eq!(controlled_permanent_count(&state, SeatId(1)), 1);
        assert!(!try_grant_citys_blessing(&mut state, SeatId(0), true).expect("below 10"));
        assert!(!state.has_citys_blessing(SeatId(0)));

        // Phasing back in reaches 10 permanents, but without active ascend it must NOT grant.
        state.object_mut(phased_perm).expect("phased card").phased_out = false;
        assert_eq!(controlled_permanent_count(&state, SeatId(0)), 10);
        assert!(!try_grant_citys_blessing(&mut state, SeatId(0), false).expect("no ascend"));
        assert!(!state.has_citys_blessing(SeatId(0)));

        // With active ascend and 10 controlled permanents, grants only to p0.
        assert!(try_grant_citys_blessing(&mut state, SeatId(0), true).expect("grant p0"));
        assert!(state.has_citys_blessing(SeatId(0)));
        assert!(!state.has_citys_blessing(SeatId(1)));

        // Sticky & idempotent: losing ascend or dropping below 10 never revokes or re-grants.
        state.object_mut(phased_perm).expect("phased card").phased_out = true;
        assert_eq!(controlled_permanent_count(&state, SeatId(0)), 9);
        assert!(!try_grant_citys_blessing(&mut state, SeatId(0), true).expect("idempotent"));
        assert!(!try_grant_citys_blessing(&mut state, SeatId(0), false).expect("no revoke"));
        assert!(state.has_citys_blessing(SeatId(0)));
    }

    #[test]
    fn designation_state_serde_and_day_night_transitions() {
        let legacy: DesignationState = serde_json::from_str("{}").unwrap();
        assert_eq!(legacy.monarch(), None);
        assert_eq!(legacy.day_night(), None);

        let mut designations = DesignationState::default();
        assert_eq!(
            compute_day_night_transition(designations.day_night(), 0),
            None
        );
        designations
            .apply_day_night(DayNightChange::new(None, DayNightDesignation::Day))
            .unwrap();
        assert!(designations.is_day());
        assert!(
            designations
                .apply_day_night(DayNightChange::new(
                    Some(DayNightDesignation::Day),
                    DayNightDesignation::Day,
                ))
                .is_err()
        );
        let to_night = compute_day_night_transition(designations.day_night(), 0).unwrap();
        assert_eq!(to_night.current(), DayNightDesignation::Night);
        designations.apply_day_night(to_night).unwrap();
        assert!(designations.is_night());
        assert_eq!(
            compute_day_night_transition(designations.day_night(), 1),
            None
        );
        let to_day = compute_day_night_transition(designations.day_night(), 2).unwrap();
        assert_eq!(to_day.current(), DayNightDesignation::Day);
        designations.apply_day_night(to_day).unwrap();
        assert!(designations.is_day());
    }

    #[test]
    fn source_transform_guard_uses_original_incarnation_and_strict_event_order() {
        use np_rules_state_data::events::{Event, EventKind};
        use np_rules_state_data::layers::CharacteristicFacts;

        let source = ObjectRef { id: ObjectId(11), incarnation: 2 };
        let successor = ObjectRef { incarnation: 3, ..source };
        let prior = |sequence, reference| {
            let facts = CharacteristicFacts {
                reference, zone: Zone::Battlefield, controller: SeatId(0),
                name: "fixture".into(), types: vec![CardType::Creature], subtypes: Vec::new(),
                all_creature_types: false, basic: false, legendary: false, snow: false, world: false,
                colors: Vec::new(), mana_value: Some(3), power: Some(2), toughness: Some(2),
                keywords: Vec::new(), protection: Vec::new(), hexproof_from: Vec::new(),
                hexproof_from_qualities: Vec::new(), toxic_value: 0, declaration_rules: Vec::new(),
                band_qualities: Vec::new(),
            };
            Event {
                id: EventId(sequence), cause: None,
                kind: EventKind::PermanentTransformed {
                    before: facts.clone(), after: facts,
                    from_face: FaceState::Front, to_face: FaceState::Back,
                },
            }
        };
        let history = [prior(5, source), prior(7, successor)];
        assert!(transformed_after_trigger(&history, source, EventId(4)));
        assert!(!transformed_after_trigger(&history, source, EventId(5)));
        assert!(transformed_after_trigger(&history, successor, EventId(6)));
        assert!(!transformed_after_trigger(&history, successor, EventId(7)));
    }

    #[test]
    fn transform_identity_and_face_toggle_preserve_object_ref() {
        assert_eq!(FaceState::Front.toggled(), FaceState::Back);
        assert_eq!(FaceState::Back.toggled(), FaceState::Front);
        let a = ObjectRef {
            id: ObjectId(11),
            incarnation: 2,
        };
        let b = ObjectRef {
            id: ObjectId(11),
            incarnation: 3,
        };
        assert!(validate_transform_identity(a, a).is_ok());
        assert!(validate_transform_identity(a, b).is_err());
    }
}
