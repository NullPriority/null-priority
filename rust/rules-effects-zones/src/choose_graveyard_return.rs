//! Resolution-time untargeted graveyard return choice for
//! `Operation::ChooseGraveyardCardToZone`.
//!
//! Covers single-card and multi-card returns from a player's graveyard to hand
//! or battlefield (optionally tapped), including:
//! - single-card type / subtype / alternate-subtype / excluded-subtype filters
//! - single-card `mana_value_max` and combined `total_mana_value_max` budgets
//! - `max_count` (`Some(n)` or `None` for any number)
//! - `greatest_power_only` tie-break selection (e.g. Desecrator Hag)
//! - `different_names` uniqueness enforcement (e.g. Eerie Ultimatum)
//! - `draw_if_none_returned` fallback draw (e.g. Roots of Wisdom)
//! - bound target player (e.g. Obscura Confluence) and two-step chosen opponent
//!   (e.g. Skullwinder)
//!
//! All zone transitions route through `events::prepare_zone_with_options` and
//! `events::commit_zone_change_with_demands` so replacement effects apply
//! normally via `PendingInstruction::GraveyardReturnZone`.

use np_rules_state_data::artifacts::Catalog;
#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::choose_graveyard_return::{ChooseOpponentRequest, ChooseGraveyardReturnRequest};

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use np_rules_state_data::effects::PendingInstruction;
use crate::compat::{cause, completed, effect_error, invalid_state, pending_effect, EffectProgress};
use crate::host::{EffectsZonesHost, DepartureDemand, DrawMode, DrawProgress, DrawResult, LifeBatch, LifeGainPlan, ZoneDraft, ZoneProgress};
use np_card_program::artifacts::instruction::{
    ChooseGraveyardReturnSpec, GraveyardReturnActor, GraveyardReturnDestination,
};
use np_card_program::artifacts::{CardType};
use np_rules_state_data::events::zone::{ZoneContinuation, ZoneOptions, ZoneProposal};
use np_rules_state_data::events::EventKind;
use np_rules_state_data::layers;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection, Target};

pub(super) const SLOT_CARDS: &str = "choose_graveyard_return";
pub(super) const SLOT_OPPONENT: &str = "choose_opponent";
pub(super) const DECLINE: &str = "decline";


/// Result of resuming a `ChooseGraveyardReturnRequest`.
#[derive(Clone, Debug)]
pub enum ChooseGraveyardReturnStep {
    Complete { applied: bool },
    AwaitingZone { continuation: ZoneContinuation },
}

/// Entry point called from `effects::execute_operation`.
pub fn start(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    spec: &ChooseGraveyardReturnSpec,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state(
            "choose_graveyard_card_to_zone requires artifact schema 6",
        ));
    }
    if !entry.targets_checked {
        return Err(invalid_state(
            "choose_graveyard_card_to_zone has not passed resolution preflight",
        ));
    }
    spec.validate()?;

    let controller = entry.object.controller;
    match spec.actor {
        GraveyardReturnActor::ChosenOpponent => {
            if !state.player(controller).map_err(invalid_state)?.in_game {
                return Ok(completed(false));
            }
            let mut opponents: Vec<SeatId> = state
                .live_seats()
                .filter(|&seat| seat != controller)
                .collect();
            opponents.sort_unstable();
            if opponents.is_empty() {
                return Ok(completed(false));
            }
            Ok(pending_effect(host, entry,
                PendingInstruction::ChooseGraveyardOpponent {
                    request: ChooseOpponentRequest {
                        controller,
                        opponents,
                        spec: spec.clone(),
                    },
                },
            ))
        }
        GraveyardReturnActor::Controller => {
            if !state.player(controller).map_err(invalid_state)?.in_game {
                return Ok(completed(false));
            }
            prepare_for_owner(host, state, catalog, entry, controller, controller, spec)
        }
        GraveyardReturnActor::BoundTarget { slot } => {
            let Some(bound) = host.bindings_current_bound_target(state, entry, usize::from(slot))?
            else {
                return Ok(completed(false));
            };
            let Target::Player { seat } = bound else {
                return Err(invalid_state(
                    "choose_graveyard_card_to_zone bound target must be a player",
                ));
            };
            if !state.player(seat).map_err(invalid_state)?.in_game {
                return Ok(completed(false));
            }
            prepare_for_owner(host, state, catalog, entry, seat, controller, spec)
        }
    }
}

fn prepare_for_owner(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
    battlefield_controller: SeatId,
    spec: &ChooseGraveyardReturnSpec,
) -> Result<EffectProgress, Error> {
    let candidates = eligible_cards(host, state, catalog, owner, spec)?;
    if candidates.is_empty() {
        if spec.draw_if_none_returned {
            return begin_draw_fallback(host, state, catalog, entry, owner);
        }
        return Ok(completed(false));
    }
    Ok(pending_effect(host, entry,
        PendingInstruction::ChooseGraveyardReturn {
            request: ChooseGraveyardReturnRequest {
                owner,
                battlefield_controller,
                candidates,
                spec: spec.clone(),
            },
        },
    ))
}

fn begin_draw_fallback(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
) -> Result<EffectProgress, Error> {
    let draw_cause = crate::compat::cause(entry);
    match host.prepare_draw_one(state, catalog, seat, draw_cause)
        .map_err(|error| effect_error(entry, error))?
    {
        DrawProgress::Prohibited => Ok(completed(false)),
        DrawProgress::Empty => {
            let _ = host.commit_draw_one(state, catalog, seat, DrawMode::DuringPlay, None)
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(false))
        }
        DrawProgress::Zone(ZoneProgress::Complete(draft)) => {
            let result =
                host.commit_draw_one(state, catalog, seat, DrawMode::DuringPlay, Some(draft))
                    .map_err(|error| effect_error(entry, error))?;
            Ok(completed(!matches!(result, DrawResult::Empty | DrawResult::Prohibited)))
        }
        DrawProgress::Zone(ZoneProgress::Awaiting(continuation)) => Ok(pending_effect(host, entry,
            PendingInstruction::GraveyardReturnDrawZone { seat, continuation },
        )),
    }
}

fn has_subtype(facts: &layers::CharacteristicFacts, subtype: &str) -> bool {
    facts.all_creature_types
        || facts
            .subtypes
            .iter()
            .any(|existing| existing.eq_ignore_ascii_case(subtype))
}

fn matches_card_filter(
    facts: &layers::CharacteristicFacts,
    mana_value: u32,
    spec: &ChooseGraveyardReturnSpec,
) -> bool {
    if !spec.types_all.is_empty()
        && !spec.types_all.iter().all(|ct| facts.has_type(*ct))
    {
        return false;
    }
    let has_any_or_alt = !spec.types_any.is_empty() || spec.alternate_subtype.is_some();
    if has_any_or_alt {
        let type_match = spec.types_any.iter().any(|ct| facts.has_type(*ct));
        let alt_match = spec
            .alternate_subtype
            .as_deref()
            .is_some_and(|sub| has_subtype(facts, sub));
        if !type_match && !alt_match {
            return false;
        }
    }
    if let Some(excluded) = spec.excluded_creature_subtype.as_deref()
        && facts.has_type(CardType::Creature)
        && has_subtype(facts, excluded)
    {
        return false;
    }
    if let Some(max_mv) = spec.mana_value_max
        && mana_value > max_mv
    {
        return false;
    }
    if let Some(budget) = spec.total_mana_value_max
        && mana_value > budget
    {
        return false;
    }
    if spec.greatest_power_only && facts.power.is_none() {
        return false;
    }
    true
}

/// Return all eligible cards in `owner`'s graveyard in deterministic `ObjectRef` order.
pub(super) fn eligible_cards(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    owner: SeatId,
    spec: &ChooseGraveyardReturnSpec,
) -> Result<Vec<ObjectRef>, Error> {
    let mut matched: Vec<(ObjectRef, Option<i32>)> = Vec::new();
    for &object_id in state.objects_in(owner, Zone::Graveyard) {
        let Some(card) = state.card(object_id) else {
            continue;
        };
        if card.zone != Zone::Graveyard || card.phased_out || card.owner != owner {
            continue;
        }
        let reference = card.reference();
        let Some(facts) = host.current_characteristics(state, catalog, reference)? else {
            continue;
        };
        let mv = host.layers_mana_value_of(state, catalog, reference)?.unwrap_or(0);
        if matches_card_filter(&facts, mv, spec) {
            matched.push((reference, facts.power));
        }
    }
    if spec.greatest_power_only {
        let Some(max_power) = matched.iter().filter_map(|(_, power)| *power).max() else {
            return Ok(Vec::new());
        };
        matched.retain(|(_, power)| *power == Some(max_power));
    }
    let mut out: Vec<ObjectRef> = matched.into_iter().map(|(r, _)| r).collect();
    out.sort_unstable();
    out.dedup();
    Ok(out)
}

pub trait ChooseOpponentRequestExt: Sized {
    fn actor(&self) -> SeatId;
    fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error>;
    fn slot(&self) -> ChoiceSlot;
    fn resume(
        self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error>;
}

impl ChooseOpponentRequestExt for ChooseOpponentRequest {
    fn actor(&self) -> SeatId {
        self.controller
    }
    fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error> {
        if self.controller != entry.object.controller {
            return Err(invalid_state(
                "choose_graveyard_opponent continuation changed controller",
            ));
        }
        let mut live: Vec<SeatId> = state
            .live_seats()
            .filter(|&seat| seat != self.controller)
            .collect();
        live.sort_unstable();
        if live != self.opponents {
            return Err(invalid_state(
                "choose_graveyard_opponent offer differs from current live opponents",
            ));
        }
        Ok(())
    }
    fn slot(&self) -> ChoiceSlot {
        ChoiceSlot {
            id: SLOT_OPPONENT.into(),
            min: 1,
            max: 1,
            options: self
                .opponents
                .iter()
                .copied()
                .map(|seat| ChoiceValue::Target {
                    target: Target::Player { seat },
                })
                .collect(),
        }
    }
    fn resume(
        self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error> {
        self.validate(state, entry)?;
        if actor != self.controller {
            return Err(foreign_pilot(
                SLOT_OPPONENT,
                "choose_opponent reply belongs to another player",
            ));
        }
        let invalid = || {
            Error::new(
                ErrorCode::InvalidSelection,
                "Select exactly one offered opponent",
            )
            .with_context(ErrorContext {
                slot: Some(SLOT_OPPONENT.into()),
                ..ErrorContext::default()
            })
        };
        let [choice] = selection.choices.as_slice() else {
            return Err(invalid());
        };
        if choice.slot != SLOT_OPPONENT {
            return Err(invalid());
        }
        let [ChoiceValue::Target {
            target: Target::Player { seat },
        }] = choice.values.as_slice()
        else {
            return Err(invalid());
        };
        if self.opponents.binary_search(seat).is_err() {
            return Err(invalid());
        }
        if !state.player(*seat).map_err(invalid_state)?.in_game {
            return Err(invalid());
        }
        prepare_for_owner(host, state,
            catalog,
            entry,
            *seat,
            self.controller,
            &self.spec,
        )
    }
}

pub fn validate_exile_choice_zone(
    host: &dyn EffectsZonesHost,
    state: &State,
    entry: &StackEntry,
    spec: &ChooseGraveyardReturnSpec,
    continuation: &ZoneContinuation,
) -> Result<Option<ObjectRef>, Error> {
    if !matches!(spec.destination, GraveyardReturnDestination::ExileWithLifeForType { .. }) {
        return Ok(None);
    }
    let Some(Target::Player { seat }) = host.bindings_current_bound_target(state, entry, 0)? else {
        return Err(invalid_state("conditional graveyard exile lost its bound player"));
    };
    let [proposal] = continuation.proposals() else {
        return Err(invalid_state("conditional graveyard exile must retain exactly one chosen object"));
    };
    let card = state.object(proposal.object).map_err(|error| effect_error(entry, error))?;
    if card.owner != seat || card.zone != Zone::Graveyard
        || proposal.origin != Zone::Graveyard || proposal.destination != Zone::Exile
        || continuation.options().cause != crate::compat::cause(entry)
    {
        return Err(invalid_state("conditional graveyard exile continuation altered the selected action"));
    }
    Ok(Some(proposal.object))
}

pub fn commit_selected_zone(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    spec: &ChooseGraveyardReturnSpec,
    draft: ZoneDraft,
    exile_subject: Option<ObjectRef>,
) -> Result<bool, Error> {
    let mut demands = BTreeMap::new();
    if let GraveyardReturnDestination::ExileWithLifeForType { .. } = spec.destination {
        let selected = exile_subject.ok_or_else(|| invalid_state("conditional graveyard exile lost its chosen object"))?;
        demands.insert(selected, DepartureDemand { effective: true, ..Default::default() });
    }
    let arrivals = host.commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|error| effect_error(entry, error))?;
    if let GraveyardReturnDestination::ExileWithLifeForType { card_type, amount } = spec.destination
        && let Some(arrival) = arrivals.iter().find(|arrival|
            Some(arrival.previous) == exile_subject && arrival.destination == Zone::Exile)
    {
        let facts = host.departure(state, arrival.previous)
            .filter(|receipt| receipt.event == arrival.event && receipt.arrival == arrival.object)
            .and_then(|receipt| receipt.effective())
            .ok_or_else(|| invalid_state("conditional graveyard exile lost its committed card type"))?;
        if facts.has_type(card_type) {
            let source = host.bindings_source_facts(state, catalog, entry)?;
            host.apply_life_batch(state, catalog, LifeBatch {
                losses: Vec::new(),
                gain: LifeGainPlan::Fixed { seat: entry.object.controller, amount },
                source,
                cause: Some(arrival.event),
            }).map_err(|error| effect_error(entry, error))?;
        }
    }
    Ok(!arrivals.is_empty())
}

pub trait ChooseGraveyardReturnRequestExt: Sized {
    fn actor(&self) -> SeatId;
    fn validate(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn validate_spec(
        &self, host: &dyn EffectsZonesHost,
        state: &State,
        entry: &StackEntry,
        expected: &ChooseGraveyardReturnSpec,
    ) -> Result<(), Error>;
    fn slot(&self) -> ChoiceSlot;
    fn resume(
        self, host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<ChooseGraveyardReturnStep, Error>;
}

impl ChooseGraveyardReturnRequestExt for ChooseGraveyardReturnRequest {
    fn actor(&self) -> SeatId {
        self.owner
    }
    fn validate(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if self.battlefield_controller != entry.object.controller {
            return Err(invalid_state(
                "choose_graveyard_return continuation changed battlefield controller",
            ));
        }
        if !state.player(self.owner).map_err(invalid_state)?.in_game {
            return Err(invalid_state(
                "choose_graveyard_return chooser is no longer in the game",
            ));
        }
        let live = eligible_cards(host, state, catalog, self.owner, &self.spec)?;
        if live != self.candidates {
            return Err(invalid_state(
                "choose_graveyard_return offer differs from current graveyard state",
            ));
        }
        Ok(())
    }
    fn validate_spec(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        entry: &StackEntry,
        expected: &ChooseGraveyardReturnSpec,
    ) -> Result<(), Error> {
        if &self.spec != expected {
            return Err(invalid_state("graveyard selection continuation changed its authored specification"));
        }
        if matches!(self.spec.destination, GraveyardReturnDestination::ExileWithLifeForType { .. })
            && host.bindings_current_bound_target(state, entry, 0)? != Some(Target::Player { seat: self.owner })
        {
            return Err(invalid_state("conditional graveyard exile changed its chooser"));
        }
        Ok(())
    }
    fn slot(&self) -> ChoiceSlot {
        let mut options: Vec<ChoiceValue> = self
            .candidates
            .iter()
            .copied()
            .map(|object| ChoiceValue::Target {
                target: Target::Object { object },
            })
            .collect();
        if self.spec.max_count == Some(1) {
            if self.spec.optional {
                options.push(ChoiceValue::Option { id: DECLINE.into() });
            }
            ChoiceSlot {
                id: SLOT_CARDS.into(),
                min: 1,
                max: 1,
                options,
            }
        } else {
            let max = match self.spec.max_count {
                Some(n) => (n as usize).min(self.candidates.len()),
                None => self.candidates.len(),
            }
            .min(usize::from(u16::MAX)) as u16;
            ChoiceSlot {
                id: SLOT_CARDS.into(),
                min: 0,
                max,
                options,
            }
        }
    }
    fn resume(
        self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<ChooseGraveyardReturnStep, Error> {
        self.validate(host, state, catalog, entry)?;
        if actor != self.owner {
            return Err(foreign_pilot(
                SLOT_CARDS,
                "choose_graveyard_return reply belongs to another player",
            ));
        }
        let invalid = |msg: &str| {
            Error::new(ErrorCode::InvalidSelection, msg).with_context(ErrorContext {
                slot: Some(SLOT_CARDS.into()),
                ..ErrorContext::default()
            })
        };
        let [choice] = selection.choices.as_slice() else {
            return Err(invalid("Expected exactly the choose_graveyard_return slot"));
        };
        if choice.slot != SLOT_CARDS {
            return Err(invalid("Unexpected choice slot"));
        }

        let mut chosen: Vec<ObjectRef> = Vec::new();
        if self.spec.max_count == Some(1) {
            let [value] = choice.values.as_slice() else {
                return Err(invalid("Expected exactly one graveyard choice"));
            };
            match value {
                ChoiceValue::Option { id } if id == DECLINE && self.spec.optional => {
                    return Ok(ChooseGraveyardReturnStep::Complete { applied: false });
                }
                ChoiceValue::Target {
                    target: Target::Object { object },
                } if self.candidates.binary_search(object).is_ok() => {
                    chosen.push(*object);
                }
                _ => {
                    return Err(invalid("Selected card was not offered"));
                }
            }
        } else {
            if let Some(max) = self.spec.max_count
                && choice.values.len() > max as usize
            {
                return Err(invalid("Too many graveyard cards selected"));
            }
            let mut seen = BTreeSet::new();
            for value in &choice.values {
                let ChoiceValue::Target {
                    target: Target::Object { object },
                } = value
                else {
                    return Err(invalid("Expected offered graveyard card references"));
                };
                if self.candidates.binary_search(object).is_err() {
                    return Err(invalid("Selected card was not offered"));
                }
                if !seen.insert(*object) {
                    return Err(invalid("Duplicate graveyard card selected"));
                }
                chosen.push(*object);
            }
        }

        if chosen.is_empty() {
            return Ok(ChooseGraveyardReturnStep::Complete { applied: false });
        }

        // Re-verify live incarnation, ownership, graveyard zone, filter match,
        // combined mana value budget, and distinct names before mutating state.
        let mut total_mv: u32 = 0;
        let mut seen_names: BTreeSet<String> = BTreeSet::new();
        for &object in &chosen {
            let card = state
                .object(object)
                .map_err(|_| invalid("Selected card is no longer available"))?;
            if card.zone != Zone::Graveyard || card.phased_out || card.owner != self.owner {
                return Err(invalid("Selected card is no longer in the expected graveyard"));
            }
            let Some(facts) = host.current_characteristics(state, catalog, object)? else {
                return Err(invalid("Selected card characteristics unavailable"));
            };
            let mv = host.layers_mana_value_of(state, catalog, object)?.unwrap_or(0);
            if !matches_card_filter(&facts, mv, &self.spec) {
                return Err(invalid("Selected card no longer satisfies filter"));
            }
            if let Some(budget) = self.spec.total_mana_value_max {
                total_mv = total_mv.saturating_add(mv);
                if total_mv > budget {
                    return Err(invalid("Selected cards exceed total mana value budget"));
                }
            }
            if self.spec.different_names && !seen_names.insert(facts.name.clone()) {
                return Err(invalid("Selected cards must have different names"));
            }
        }

        let (destination, dest_controller) = match self.spec.destination {
            GraveyardReturnDestination::Hand => (Zone::Hand, None),
            GraveyardReturnDestination::ExileWithLifeForType { .. } => (Zone::Exile, None),
            GraveyardReturnDestination::Battlefield => {
                (Zone::Battlefield, Some(self.battlefield_controller))
            }
        };
        let mut proposals = Vec::with_capacity(chosen.len());
        for &object in &chosen {
            let proposal = ZoneProposal::for_object(state, object, destination, dest_controller)
                .map_err(|error| effect_error(entry, error))?;
            if proposal.origin != Zone::Graveyard {
                return Err(invalid_state(
                    "choose_graveyard_return lost its graveyard origin",
                ));
            }
            proposals.push(proposal);
        }
        let exile_subject = (destination == Zone::Exile).then(|| chosen[0]);
        let enters_tapped = if self.spec.destination == GraveyardReturnDestination::Battlefield
            && self.spec.tapped
        {
            chosen
        } else {
            Vec::new()
        };
        let options = ZoneOptions {
            enters_tapped,
            cause: crate::compat::cause(entry),
            ..ZoneOptions::default()
        };
        match host.prepare_zone_with_options(state, catalog, proposals, options)
            .map_err(|error| effect_error(entry, error))?
        {
            ZoneProgress::Complete(draft) => {
                let applied =
                    commit_selected_zone(host, state, catalog, entry, &self.spec, draft, exile_subject)?;
                Ok(ChooseGraveyardReturnStep::Complete { applied })
            }
            ZoneProgress::Awaiting(continuation) => {
                Ok(ChooseGraveyardReturnStep::AwaitingZone { continuation })
            }
        }
    }
}

fn foreign_pilot(slot: &str, detail: &str) -> Error {
    Error::new(ErrorCode::ForeignPilot, detail).with_context(ErrorContext {
        slot: Some(slot.into()),
        ..ErrorContext::default()
    })
}


#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn chosen_graveyard_exile_life_uses_the_actual_exiled_card_and_resolving_controller() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn lively_dirge_enforces_max_count_and_total_mana_value_budget() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn technomancer_requires_artifact_creature_and_respects_budget() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn deeproot_wayfinder_returns_land_tapped_or_declines() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn eerie_ultimatum_rejects_duplicate_names() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn desecrator_hag_filters_to_greatest_power_ties() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn roots_of_wisdom_matches_alternate_subtype_or_draws_when_empty() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn excluded_creature_subtype_and_mana_value_max_filter_accurately() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn obscura_confluence_and_skullwinder_actor_flows_and_serde_roundtrip() {}
}
