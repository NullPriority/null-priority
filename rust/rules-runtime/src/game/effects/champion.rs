//! Champion's non-targeted choice and occurrence-scoped exile (CR 702.72a, 607.2a).

use serde::{Deserialize, Serialize};

use super::{EffectProgress, PendingInstruction, cause, completed, effect_error, invalid_state};
use crate::game::artifacts::{Catalog, ObjectPredicate};
use crate::game::events::{
    self, EventKind, TriggerContext, ZoneContinuation, ZoneOptions, ZoneProgress, ZoneProposal,
};
use crate::game::scheduler::{self, StackEntry};
use crate::game::state::{ChampionPairKey, ExileLinkLifetime, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

const SLOT: &str = "champion_exile";
const DECLINE: &str = "decline";

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct ChampionRequest {
    controller: SeatId,
    source: ObjectRef,
    candidates: Vec<ObjectRef>,
}

/// A champion trigger carries the original zone occurrence even if that object
/// has since left or returned under a different incarnation.
pub(super) fn source(
    state: &State,
    entry: &StackEntry,
    entering: bool,
) -> Result<ObjectRef, Error> {
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("champion lacks its source"))?;
    let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
        return Err(invalid_state(
            "champion lacks its committed zone occurrence",
        ));
    };
    if subject != source
        || !entry
            .trigger_occurrence
            .is_some_and(|receipt| receipt.cause == event && receipt.discovery.is_some())
        || !state.recognized_incarnation(source)
    {
        return Err(invalid_state(
            "champion source differs from its committed occurrence",
        ));
    }
    let matching = match events::event_at(state, event).map(|record| &record.kind) {
        Some(EventKind::ZoneChanged {
            origin,
            destination,
            to,
            ..
        }) if entering => {
            *origin != Zone::Battlefield && *destination == Zone::Battlefield && *to == Some(source)
        }
        Some(EventKind::ZoneChanged {
            origin,
            destination,
            from,
            ..
        }) => {
            *origin == Zone::Battlefield
                && *destination != Zone::Battlefield
                && *from == Some(source)
        }
        _ => false,
    };
    if !matching {
        return Err(invalid_state(
            "champion source lost its exact entry or departure",
        ));
    }
    Ok(source)
}

impl ChampionRequest {
    pub(super) fn prepare(
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        predicate: &ObjectPredicate,
    ) -> Result<Self, Error> {
        if catalog.schema_version() < 6 || !entry.targets_checked {
            return Err(invalid_state("champion requires resolution preflight"));
        }
        let source = source(state, entry, true)?;
        let mut candidates = crate::game::layers::select_battlefield(
            state,
            catalog,
            predicate,
            super::match_context(entry),
        )?;
        candidates.sort_unstable();
        Ok(Self {
            controller: entry.object.controller,
            source,
            candidates,
        })
    }

    pub(super) fn actor(&self) -> SeatId {
        self.controller
    }

    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        predicate: &ObjectPredicate,
    ) -> Result<(), Error> {
        if self.candidates.is_empty() || *self != Self::prepare(state, catalog, entry, predicate)? {
            return Err(invalid_state(
                "champion choice changed its source or candidates",
            ));
        }
        Ok(())
    }

    pub(super) fn slot(&self) -> ChoiceSlot {
        let options = self
            .candidates
            .iter()
            .copied()
            .map(|object| ChoiceValue::Target {
                target: Target::Object { object },
            })
            .chain(std::iter::once(ChoiceValue::Option { id: DECLINE.into() }))
            .collect();
        ChoiceSlot {
            id: SLOT.into(),
            min: 1,
            max: 1,
            options,
        }
    }

    pub(super) fn selected(
        &self,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<Option<ObjectRef>, Error> {
        let invalid = || {
            Error::new(
                ErrorCode::InvalidSelection,
                "Select one offered champion answer",
            )
        };
        let [choice] = selection.choices.as_slice() else {
            return Err(invalid());
        };
        if actor != self.controller || choice.slot != SLOT {
            return Err(invalid());
        }
        match choice.values.as_slice() {
            [ChoiceValue::Option { id }] if id == DECLINE => Ok(None),
            [
                ChoiceValue::Target {
                    target: Target::Object { object },
                },
            ] if self.candidates.binary_search(object).is_ok() => Ok(Some(*object)),
            _ => Err(invalid()),
        }
    }

    fn proposal(
        &self,
        state: &State,
        selected: Option<ObjectRef>,
    ) -> Result<Option<ZoneProposal>, Error> {
        if let Some(object) = selected {
            if self.candidates.binary_search(&object).is_err() {
                return Err(invalid_state("champion movement was not offered"));
            }
            return ZoneProposal::for_object(state, object, Zone::Exile, None)
                .map(Some)
                .map_err(Into::into);
        }
        // The resolving controller can only sacrifice the exact original
        // permanent they still control. A new incarnation is a different object.
        if !state.object(self.source).is_ok_and(|card| {
            card.zone == Zone::Battlefield && !card.phased_out && card.controller == self.controller
        }) {
            return Ok(None);
        }
        ZoneProposal::for_object(state, self.source, Zone::Graveyard, None)
            .map(Some)
            .map_err(Into::into)
    }
}

fn options(entry: &StackEntry) -> ZoneOptions {
    ZoneOptions {
        cause: cause(entry),
        ..Default::default()
    }
}

pub(super) fn start(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    pair: ChampionPairKey,
    predicate: &ObjectPredicate,
) -> Result<EffectProgress, Error> {
    let request = ChampionRequest::prepare(state, catalog, entry, predicate)?;
    if request.candidates.is_empty() {
        return start_move(state, catalog, entry, pair, &request, None);
    }
    Ok(super::pending_effect(
        entry,
        PendingInstruction::Champion { request },
    ))
}

pub(super) fn start_move(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    pair: ChampionPairKey,
    request: &ChampionRequest,
    selected: Option<ObjectRef>,
) -> Result<EffectProgress, Error> {
    let Some(proposal) = request.proposal(state, selected)? else {
        return Ok(completed(false));
    };
    let progress =
        events::prepare_zone_with_options(state, catalog, vec![proposal], options(entry))
            .map_err(|error| effect_error(entry, error))?;
    finish_move(state, catalog, entry, pair, selected, progress)
}

pub(super) fn validate_move(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    selected: Option<ObjectRef>,
    continuation: &ZoneContinuation,
) -> Result<(), Error> {
    let current = ChampionRequest::prepare(state, catalog, entry, predicate)?;
    let expected = current
        .proposal(state, selected)?
        .ok_or_else(|| invalid_state("champion held movement lost its authorized permanent"))?;
    if continuation.proposals() != [expected] || continuation.options() != &options(entry) {
        return Err(invalid_state(
            "champion held movement changed its source or purpose",
        ));
    }
    events::validate_zone_continuation(state, catalog, continuation)
        .map_err(|error| effect_error(entry, error))
}

pub(super) fn resume_move(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    pair: ChampionPairKey,
    selected: Option<ObjectRef>,
    continuation: ZoneContinuation,
    selection: &Selection,
) -> Result<EffectProgress, Error> {
    let choice = scheduler::decode_zone_choice(continuation.choice(), selection)?;
    let progress = events::resume_zone_change(state, catalog, continuation, choice)
        .map_err(|error| effect_error(entry, error))?;
    finish_move(state, catalog, entry, pair, selected, progress)
}

fn finish_move(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    pair: ChampionPairKey,
    selected: Option<ObjectRef>,
    progress: ZoneProgress,
) -> Result<EffectProgress, Error> {
    let source = source(state, entry, true)?;
    match progress {
        ZoneProgress::Awaiting(continuation) => Ok(super::pending_effect(
            entry,
            PendingInstruction::ChampionMove {
                selected,
                continuation,
            },
        )),
        ZoneProgress::Complete(mut draft) => {
            if selected.is_none() {
                draft
                    .mark_source_sacrifice(source, entry.object.controller)
                    .map_err(|error| effect_error(entry, error))?;
            }
            let path = super::InstructionPath::flat(entry.instruction)
                .ok_or_else(|| invalid_state("champion lost its authored path"))?;
            let mut demands = super::zone_results::departure_demands(catalog, entry, Some(&path))?;
            if let Some(object) = selected {
                demands.entry(object).or_default();
            }
            let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
                .map_err(|error| effect_error(entry, error))?;
            if selected.is_some() {
                state
                    .bind_card_exile_links(source, ExileLinkLifetime::Champion { pair }, &arrivals)
                    .map_err(|error| effect_error(entry, error))?;
            }
            Ok(completed(!arrivals.is_empty()))
        }
    }
}
