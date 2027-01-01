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

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use super::{
    EffectProgress, PendingInstruction, bindings, completed, effect_error, invalid_state,
    pending_effect,
};
use crate::game::artifacts::instruction::{
    ChooseGraveyardReturnSpec, GraveyardReturnActor, GraveyardReturnDestination,
};
use crate::game::artifacts::{CardType, Catalog};
use crate::game::events::{
    self, DrawMode, DrawProgress, DrawResult, ZoneContinuation, ZoneOptions, ZoneProgress,
    ZoneProposal,
};
use crate::game::layers;
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection, Target};

pub(super) const SLOT_CARDS: &str = "choose_graveyard_return";
pub(super) const SLOT_OPPONENT: &str = "choose_opponent";
pub(super) const DECLINE: &str = "decline";

/// First step for `GraveyardReturnActor::ChosenOpponent`: the resolving
/// ability's controller chooses an opponent still in the game.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct ChooseOpponentRequest {
    controller: SeatId,
    opponents: Vec<SeatId>,
    spec: ChooseGraveyardReturnSpec,
}

/// Held choice state for selecting card(s) from `owner`'s graveyard.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct ChooseGraveyardReturnRequest {
    owner: SeatId,
    battlefield_controller: SeatId,
    candidates: Vec<ObjectRef>,
    spec: ChooseGraveyardReturnSpec,
}

/// Result of resuming a `ChooseGraveyardReturnRequest`.
#[derive(Clone, Debug)]
pub(super) enum ChooseGraveyardReturnStep {
    Complete { applied: bool },
    AwaitingZone { continuation: ZoneContinuation },
}

/// Entry point called from `effects::execute_operation`.
pub(super) fn start(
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
            Ok(pending_effect(
                entry,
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
            prepare_for_owner(state, catalog, entry, controller, controller, spec)
        }
        GraveyardReturnActor::BoundTarget { slot } => {
            let Some(bound) = bindings::current_bound_target(state, entry, usize::from(slot))?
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
            prepare_for_owner(state, catalog, entry, seat, controller, spec)
        }
    }
}

fn prepare_for_owner(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
    battlefield_controller: SeatId,
    spec: &ChooseGraveyardReturnSpec,
) -> Result<EffectProgress, Error> {
    let candidates = eligible_cards(state, catalog, owner, spec)?;
    if candidates.is_empty() {
        if spec.draw_if_none_returned {
            return begin_draw_fallback(state, catalog, entry, owner);
        }
        return Ok(completed(false));
    }
    Ok(pending_effect(
        entry,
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
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
) -> Result<EffectProgress, Error> {
    let draw_cause = super::cause(entry);
    match events::prepare_draw_one(state, catalog, seat, draw_cause)
        .map_err(|error| effect_error(entry, error))?
    {
        DrawProgress::Prohibited => Ok(completed(false)),
        DrawProgress::Empty => {
            let _ = events::commit_draw_one(state, catalog, seat, DrawMode::DuringPlay, None)
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(false))
        }
        DrawProgress::Zone(ZoneProgress::Complete(draft)) => {
            let result =
                events::commit_draw_one(state, catalog, seat, DrawMode::DuringPlay, Some(draft))
                    .map_err(|error| effect_error(entry, error))?;
            Ok(completed(!matches!(result, DrawResult::Empty | DrawResult::Prohibited)))
        }
        DrawProgress::Zone(ZoneProgress::Awaiting(continuation)) => Ok(pending_effect(
            entry,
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
        let Some(facts) = layers::current_characteristics(state, catalog, reference)? else {
            continue;
        };
        let mv = layers::predicates::mana_value_of(state, catalog, reference)?.unwrap_or(0);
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

impl ChooseOpponentRequest {
    pub(super) fn actor(&self) -> SeatId {
        self.controller
    }

    pub(super) fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error> {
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

    pub(super) fn slot(&self) -> ChoiceSlot {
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

    pub(super) fn resume(
        self,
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
        prepare_for_owner(
            state,
            catalog,
            entry,
            *seat,
            self.controller,
            &self.spec,
        )
    }
}

pub(super) fn validate_exile_choice_zone(
    state: &State,
    entry: &StackEntry,
    spec: &ChooseGraveyardReturnSpec,
    continuation: &ZoneContinuation,
) -> Result<Option<ObjectRef>, Error> {
    if !matches!(spec.destination, GraveyardReturnDestination::ExileWithLifeForType { .. }) {
        return Ok(None);
    }
    let Some(Target::Player { seat }) = bindings::current_bound_target(state, entry, 0)? else {
        return Err(invalid_state("conditional graveyard exile lost its bound player"));
    };
    let [proposal] = continuation.proposals() else {
        return Err(invalid_state("conditional graveyard exile must retain exactly one chosen object"));
    };
    let card = state.object(proposal.object).map_err(|error| effect_error(entry, error))?;
    if card.owner != seat || card.zone != Zone::Graveyard
        || proposal.origin != Zone::Graveyard || proposal.destination != Zone::Exile
        || continuation.options().cause != super::cause(entry)
    {
        return Err(invalid_state("conditional graveyard exile continuation altered the selected action"));
    }
    Ok(Some(proposal.object))
}

pub(super) fn commit_selected_zone(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    spec: &ChooseGraveyardReturnSpec,
    draft: events::ZoneDraft,
    exile_subject: Option<ObjectRef>,
) -> Result<bool, Error> {
    let mut demands = BTreeMap::new();
    if let GraveyardReturnDestination::ExileWithLifeForType { .. } = spec.destination {
        let selected = exile_subject.ok_or_else(|| invalid_state("conditional graveyard exile lost its chosen object"))?;
        demands.insert(selected, events::DepartureDemand { effective: true, ..Default::default() });
    }
    let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|error| effect_error(entry, error))?;
    if let GraveyardReturnDestination::ExileWithLifeForType { card_type, amount } = spec.destination
        && let Some(arrival) = arrivals.iter().find(|arrival|
            Some(arrival.previous) == exile_subject && arrival.destination == Zone::Exile)
    {
        let facts = events::departure(state, arrival.previous)
            .filter(|receipt| receipt.event == arrival.event && receipt.arrival == arrival.object)
            .and_then(|receipt| receipt.effective())
            .ok_or_else(|| invalid_state("conditional graveyard exile lost its committed card type"))?;
        if facts.has_type(card_type) {
            let source = bindings::source_facts(state, catalog, entry)?;
            events::apply_life_batch(state, catalog, events::LifeBatch {
                losses: Vec::new(),
                gain: events::LifeGainPlan::Fixed { seat: entry.object.controller, amount },
                source,
                cause: Some(arrival.event),
            }).map_err(|error| effect_error(entry, error))?;
        }
    }
    Ok(!arrivals.is_empty())
}

impl ChooseGraveyardReturnRequest {
    pub(super) fn actor(&self) -> SeatId {
        self.owner
    }

    pub(super) fn validate(
        &self,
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
        let live = eligible_cards(state, catalog, self.owner, &self.spec)?;
        if live != self.candidates {
            return Err(invalid_state(
                "choose_graveyard_return offer differs from current graveyard state",
            ));
        }
        Ok(())
    }

    pub(super) fn validate_spec(
        &self,
        state: &State,
        entry: &StackEntry,
        expected: &ChooseGraveyardReturnSpec,
    ) -> Result<(), Error> {
        if &self.spec != expected {
            return Err(invalid_state("graveyard selection continuation changed its authored specification"));
        }
        if matches!(self.spec.destination, GraveyardReturnDestination::ExileWithLifeForType { .. })
            && bindings::current_bound_target(state, entry, 0)? != Some(Target::Player { seat: self.owner })
        {
            return Err(invalid_state("conditional graveyard exile changed its chooser"));
        }
        Ok(())
    }

    /// Build the closed-domain wire slot for this graveyard return prompt.
    ///
    /// - Mandatory single card (`max_count == Some(1)`, `!optional`): `min=1, max=1`, candidates.
    /// - Optional single card (`max_count == Some(1)`, `optional`): `min=1, max=1`, candidates + `"decline"`.
    /// - Multi-card (`max_count != Some(1)`): `min=0, max=effective_max`, candidates.
    pub(super) fn slot(&self) -> ChoiceSlot {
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

    pub(super) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<ChooseGraveyardReturnStep, Error> {
        self.validate(state, catalog, entry)?;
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
            let Some(facts) = layers::current_characteristics(state, catalog, object)? else {
                return Err(invalid("Selected card characteristics unavailable"));
            };
            let mv = layers::predicates::mana_value_of(state, catalog, object)?.unwrap_or(0);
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
            cause: super::cause(entry),
            ..ZoneOptions::default()
        };
        match events::prepare_zone_with_options(state, catalog, proposals, options)
            .map_err(|error| effect_error(entry, error))?
        {
            ZoneProgress::Complete(draft) => {
                let applied =
                    commit_selected_zone(state, catalog, entry, &self.spec, draft, exile_subject)?;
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
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationSpec, CardDefinition, CardProvenance, ManaColor,
        ManaCost, Operation, fixture_catalog_v6,
    };
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, StackId};
    use crate::game::wire::ChoiceInput;

    const CONTROLLER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL_ID: &str = "70000000-0000-0000-0000-000000000001";
    const BEAR_ID: &str = "70000000-0000-0000-0000-000000000002";
    const OGRE_ID: &str = "70000000-0000-0000-0000-000000000003";
    const ART_CRITTER_2_ID: &str = "70000000-0000-0000-0000-000000000004";
    const ART_CRITTER_4_ID: &str = "70000000-0000-0000-0000-000000000005";
    const ARTIFACT_ID: &str = "70000000-0000-0000-0000-000000000006";
    const LAND_ID: &str = "70000000-0000-0000-0000-000000000007";
    const ELF_ID: &str = "70000000-0000-0000-0000-000000000008";
    const AVATAR_ID: &str = "70000000-0000-0000-0000-000000000009";
    const BEAR_DUP_ID: &str = "70000000-0000-0000-0000-000000000010";
    const GIANT_ID: &str = "70000000-0000-0000-0000-000000000011";

    fn card_def(
        id: &str,
        name: &str,
        card_types: Vec<CardType>,
        subtypes: Vec<&str>,
        generic_mv: u16,
        power: Option<i32>,
        toughness: Option<i32>,
        keywords: Vec<crate::game::artifacts::Keyword>,
    ) -> CardDefinition {
        let pin = "2".repeat(64);
        let is_land = card_types == [CardType::Land];
        let is_spell = card_types.contains(&CardType::Instant)
            || card_types.contains(&CardType::Sorcery);
        let mana_cost = if is_land {
            None
        } else {
            Some(ManaCost {
                generic: generic_mv,
                colored: [0, 0, 0, 0, 0, 0],
            })
        };
        let abilities = if is_land {
            vec![AbilityDefinition {
                id: format!("{id}:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec::from_v1(ManaColor::Green),
                },
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }]
        } else {
            vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: if is_spell {
                    vec![Operation::GainLife { amount: 1 }]
                } else {
                    vec![]
                },
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }]
        };
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types,
            legendary: false,
            basic: false,
            token: false,
            subtypes: subtypes.into_iter().map(str::to_string).collect(),
            power,
            toughness,
            keywords,
            colors: if is_land {
                vec![]
            } else {
                vec![ManaColor::Black]
            },
            color_identity: if is_land {
                vec![ManaColor::Green]
            } else {
                vec![ManaColor::Black]
            },
            mana_cost,
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn test_catalog() -> Catalog {
        fixture_catalog_v6(vec![
            card_def(SPELL_ID, "Test Return", vec![CardType::Sorcery], vec![], 2, None, None, vec![]),
            card_def(BEAR_ID, "Grizzly Bears", vec![CardType::Creature], vec!["Bear"], 2, Some(2), Some(2), vec![]),
            card_def(BEAR_DUP_ID, "Grizzly Bears", vec![CardType::Creature], vec!["Bear"], 2, Some(2), Some(2), vec![]),
            card_def(OGRE_ID, "Hill Giant", vec![CardType::Creature], vec!["Giant"], 3, Some(3), Some(3), vec![]),
            card_def(GIANT_ID, "Apex Beast", vec![CardType::Creature], vec!["Beast"], 4, Some(3), Some(3), vec![]),
            card_def(ART_CRITTER_2_ID, "Myr Retriever", vec![CardType::Artifact, CardType::Creature], vec!["Myr"], 2, Some(1), Some(1), vec![]),
            card_def(ART_CRITTER_4_ID, "Solemn Simulacrum", vec![CardType::Artifact, CardType::Creature], vec!["Golem"], 4, Some(2), Some(2), vec![]),
            card_def(ARTIFACT_ID, "Sol Ring", vec![CardType::Artifact], vec![], 1, None, None, vec![]),
            card_def(LAND_ID, "Forest", vec![CardType::Land], vec!["Forest"], 0, None, None, vec![]),
            card_def(ELF_ID, "Llanowar Elves", vec![CardType::Creature], vec!["Elf"], 1, Some(1), Some(1), vec![]),
            card_def(AVATAR_ID, "Avatar of Woe", vec![CardType::Creature], vec!["Avatar"], 2, Some(6), Some(5), vec![]),
        ])
        .unwrap()
    }

    fn gy_card(definition: &str, owner: SeatId) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone: Zone::Graveyard,
            tapped: false,
            commander: false,
        }
    }

    fn lib_card(definition: &str, owner: SeatId) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone: Zone::Library,
            tapped: false,
            commander: false,
        }
    }

    fn test_state(catalog: &Catalog, cards: Vec<FixtureCard>) -> State {
        State::from_fixture(
            catalog,
            Fixture {
                game_id: "fixture-gy-return".into(),
                seed: 42,
                first_player: CONTROLLER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 20 },
                    FixturePlayer { label: "B".into(), life: 20 },
                ],
                cards,
            },
        )
        .unwrap()
    }

    fn test_entry(targets: Vec<Target>) -> StackEntry {
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: CONTROLLER,
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: SPELL_ID.into(),
                    ability: Some(format!("{SPELL_ID}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn base_spec() -> ChooseGraveyardReturnSpec {
        ChooseGraveyardReturnSpec {
            actor: GraveyardReturnActor::Controller,
            destination: GraveyardReturnDestination::Hand,
            types_any: Vec::new(),
            types_all: Vec::new(),
            alternate_subtype: None,
            excluded_creature_subtype: None,
            mana_value_max: None,
            total_mana_value_max: None,
            max_count: Some(1),
            tapped: false,
            optional: false,
            greatest_power_only: false,
            different_names: false,
            draw_if_none_returned: false,
        }
    }

    fn select_cards(cards: &[ObjectRef]) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: SLOT_CARDS.into(),
                values: cards
                    .iter()
                    .copied()
                    .map(|object| ChoiceValue::Target {
                        target: Target::Object { object },
                    })
                    .collect(),
            }],
        }
    }

    #[test]
    fn chosen_graveyard_exile_life_uses_the_actual_exiled_card_and_resolving_controller() {
        let catalog = test_catalog();
        for (definition, life_after) in [(BEAR_ID, 22), (ARTIFACT_ID, 20)] {
            let mut state = test_state(&catalog, vec![
                gy_card(definition, OPPONENT), gy_card(ELF_ID, CONTROLLER),
            ]);
            let target = state.card(state.objects_in(OPPONENT, Zone::Graveyard)[0]).unwrap().reference();
            let own = state.card(state.objects_in(CONTROLLER, Zone::Graveyard)[0]).unwrap().reference();
            let entry = test_entry(vec![Target::Player { seat: OPPONENT }]);
            let spec = ChooseGraveyardReturnSpec::exile_with_life(CardType::Creature, 2);
            let EffectProgress::Pending(decision) = start(&mut state, &catalog, &entry, &spec).unwrap()
            else { panic!("target must choose a graveyard card") };
            let PendingInstruction::ChooseGraveyardReturn { request } = decision.continuation.pending
            else { panic!("expected exactly one graveyard choice") };
            assert_eq!(request.actor(), OPPONENT);
            assert!(request.clone().resume(
                &mut state, &catalog, &entry, &select_cards(&[target]), CONTROLLER,
            ).is_err());
            assert!(request.clone().resume(
                &mut state, &catalog, &entry, &select_cards(&[own]), OPPONENT,
            ).is_err());
            assert!(matches!(request.resume(
                &mut state, &catalog, &entry, &select_cards(&[target]), OPPONENT,
            ).unwrap(), ChooseGraveyardReturnStep::Complete { applied: true }));
            assert_eq!(state.objects_in(OPPONENT, Zone::Exile).len(), 1);
            assert_eq!(state.player(CONTROLLER).unwrap().life, life_after);
            assert_eq!(state.player(OPPONENT).unwrap().life, 20);
        }
    }

    #[test]
    fn lively_dirge_enforces_max_count_and_total_mana_value_budget() {
        let catalog = test_catalog();
        let mut state = test_state(
            &catalog,
            vec![
                gy_card(BEAR_ID, CONTROLLER),
                gy_card(ELF_ID, CONTROLLER),
                gy_card(OGRE_ID, CONTROLLER),
                gy_card(GIANT_ID, CONTROLLER),
            ],
        );
        let gy: Vec<ObjectRef> = state
            .objects_in(CONTROLLER, Zone::Graveyard)
            .iter()
            .map(|&id| state.card(id).unwrap().reference())
            .collect();
        let (bear, elf, ogre, giant) = (gy[0], gy[1], gy[2], gy[3]);
        let spec = ChooseGraveyardReturnSpec {
            destination: GraveyardReturnDestination::Battlefield,
            types_any: vec![CardType::Creature],
            total_mana_value_max: Some(4),
            max_count: Some(2),
            optional: true,
            ..base_spec()
        };
        let entry = test_entry(vec![]);
        let req = ChooseGraveyardReturnRequest {
            owner: CONTROLLER,
            battlefield_controller: CONTROLLER,
            candidates: eligible_cards(&state, &catalog, CONTROLLER, &spec).unwrap(),
            spec: spec.clone(),
        };
        assert_eq!(req.candidates.len(), 4);
        assert_eq!(req.slot().min, 0);
        assert_eq!(req.slot().max, 2);

        // Over budget (2 + 3 = 5 > 4) fails closed.
        let err = req
            .clone()
            .resume(&mut state, &catalog, &entry, &select_cards(&[bear, ogre]), CONTROLLER)
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidSelection);

        // Valid pair (2 + 1 = 3 <= 4) enters battlefield untapped.
        let step = req
            .resume(&mut state, &catalog, &entry, &select_cards(&[bear, elf]), CONTROLLER)
            .unwrap();
        assert!(matches!(step, ChooseGraveyardReturnStep::Complete { applied: true }));
        assert_eq!(state.card(bear.id).unwrap().zone, Zone::Battlefield);
        assert_eq!(state.card(elf.id).unwrap().zone, Zone::Battlefield);
        assert!(!state.card(bear.id).unwrap().tapped);
        assert_eq!(state.card(ogre.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(state.card(giant.id).unwrap().zone, Zone::Graveyard);
    }

    #[test]
    fn technomancer_requires_artifact_creature_and_respects_budget() {
        let catalog = test_catalog();
        let mut state = test_state(
            &catalog,
            vec![
                gy_card(ART_CRITTER_2_ID, CONTROLLER),
                gy_card(ART_CRITTER_4_ID, CONTROLLER),
                gy_card(ARTIFACT_ID, CONTROLLER),
                gy_card(BEAR_ID, CONTROLLER),
            ],
        );
        let gy: Vec<ObjectRef> = state
            .objects_in(CONTROLLER, Zone::Graveyard)
            .iter()
            .map(|&id| state.card(id).unwrap().reference())
            .collect();
        let spec = ChooseGraveyardReturnSpec {
            destination: GraveyardReturnDestination::Battlefield,
            types_all: vec![CardType::Artifact, CardType::Creature],
            total_mana_value_max: Some(6),
            max_count: None,
            optional: true,
            ..base_spec()
        };
        let candidates = eligible_cards(&state, &catalog, CONTROLLER, &spec).unwrap();
        assert_eq!(candidates, vec![gy[0], gy[1]]);

        let entry = test_entry(vec![]);
        let req = ChooseGraveyardReturnRequest {
            owner: CONTROLLER,
            battlefield_controller: CONTROLLER,
            candidates,
            spec,
        };
        let step = req
            .resume(&mut state, &catalog, &entry, &select_cards(&[gy[0], gy[1]]), CONTROLLER)
            .unwrap();
        assert!(matches!(step, ChooseGraveyardReturnStep::Complete { applied: true }));
        assert_eq!(state.card(gy[0].id).unwrap().zone, Zone::Battlefield);
        assert_eq!(state.card(gy[1].id).unwrap().zone, Zone::Battlefield);
        assert_eq!(state.card(gy[2].id).unwrap().zone, Zone::Graveyard);
        assert_eq!(state.card(gy[3].id).unwrap().zone, Zone::Graveyard);
    }

    #[test]
    fn deeproot_wayfinder_returns_land_tapped_or_declines() {
        let catalog = test_catalog();
        let mut state = test_state(&catalog, vec![gy_card(LAND_ID, CONTROLLER)]);
        let land = state.card(state.objects_in(CONTROLLER, Zone::Graveyard)[0]).unwrap().reference();
        let spec = ChooseGraveyardReturnSpec {
            destination: GraveyardReturnDestination::Battlefield,
            types_any: vec![CardType::Land],
            max_count: Some(1),
            tapped: true,
            optional: true,
            ..base_spec()
        };
        let entry = test_entry(vec![]);
        let req = ChooseGraveyardReturnRequest {
            owner: CONTROLLER,
            battlefield_controller: CONTROLLER,
            candidates: eligible_cards(&state, &catalog, CONTROLLER, &spec).unwrap(),
            spec: spec.clone(),
        };
        let decline = Selection {
            choices: vec![ChoiceInput {
                slot: SLOT_CARDS.into(),
                values: vec![ChoiceValue::Option { id: DECLINE.into() }],
            }],
        };
        let step = req.clone().resume(&mut state, &catalog, &entry, &decline, CONTROLLER).unwrap();
        assert!(matches!(step, ChooseGraveyardReturnStep::Complete { applied: false }));
        assert_eq!(state.card(land.id).unwrap().zone, Zone::Graveyard);

        let step = req.resume(&mut state, &catalog, &entry, &select_cards(&[land]), CONTROLLER).unwrap();
        assert!(matches!(step, ChooseGraveyardReturnStep::Complete { applied: true }));
        assert_eq!(state.card(land.id).unwrap().zone, Zone::Battlefield);
        assert!(state.card(land.id).unwrap().tapped);
    }

    #[test]
    fn eerie_ultimatum_rejects_duplicate_names() {
        let catalog = test_catalog();
        let mut state = test_state(
            &catalog,
            vec![
                gy_card(BEAR_ID, CONTROLLER),
                gy_card(BEAR_DUP_ID, CONTROLLER),
                gy_card(LAND_ID, CONTROLLER),
            ],
        );
        let gy: Vec<ObjectRef> = state
            .objects_in(CONTROLLER, Zone::Graveyard)
            .iter()
            .map(|&id| state.card(id).unwrap().reference())
            .collect();
        let spec = ChooseGraveyardReturnSpec {
            destination: GraveyardReturnDestination::Battlefield,
            types_any: vec![
                CardType::Artifact,
                CardType::Battle,
                CardType::Creature,
                CardType::Enchantment,
                CardType::Land,
                CardType::Planeswalker,
            ],
            max_count: None,
            optional: true,
            different_names: true,
            ..base_spec()
        };
        let entry = test_entry(vec![]);
        let req = ChooseGraveyardReturnRequest {
            owner: CONTROLLER,
            battlefield_controller: CONTROLLER,
            candidates: eligible_cards(&state, &catalog, CONTROLLER, &spec).unwrap(),
            spec,
        };
        let err = req
            .clone()
            .resume(&mut state, &catalog, &entry, &select_cards(&[gy[0], gy[1]]), CONTROLLER)
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidSelection);

        let step = req
            .resume(&mut state, &catalog, &entry, &select_cards(&[gy[0], gy[2]]), CONTROLLER)
            .unwrap();
        assert!(matches!(step, ChooseGraveyardReturnStep::Complete { applied: true }));
    }

    #[test]
    fn desecrator_hag_filters_to_greatest_power_ties() {
        let catalog = test_catalog();
        let state = test_state(
            &catalog,
            vec![
                gy_card(BEAR_ID, CONTROLLER),
                gy_card(OGRE_ID, CONTROLLER),
                gy_card(GIANT_ID, CONTROLLER),
            ],
        );
        let gy: Vec<ObjectRef> = state
            .objects_in(CONTROLLER, Zone::Graveyard)
            .iter()
            .map(|&id| state.card(id).unwrap().reference())
            .collect();
        let spec = ChooseGraveyardReturnSpec {
            types_any: vec![CardType::Creature],
            greatest_power_only: true,
            ..base_spec()
        };
        assert_eq!(
            eligible_cards(&state, &catalog, CONTROLLER, &spec).unwrap(),
            vec![gy[1], gy[2]]
        );
    }

    #[test]
    fn roots_of_wisdom_matches_alternate_subtype_or_draws_when_empty() {
        let catalog = test_catalog();
        let mut state = test_state(
            &catalog,
            vec![gy_card(ELF_ID, CONTROLLER), gy_card(ARTIFACT_ID, CONTROLLER)],
        );
        let elf = state.card(state.objects_in(CONTROLLER, Zone::Graveyard)[0]).unwrap().reference();
        let spec = ChooseGraveyardReturnSpec {
            types_any: vec![CardType::Land],
            alternate_subtype: Some("elf".into()),
            draw_if_none_returned: true,
            ..base_spec()
        };
        assert_eq!(eligible_cards(&state, &catalog, CONTROLLER, &spec).unwrap(), vec![elf]);

        let mut empty_state = test_state(
            &catalog,
            vec![gy_card(ARTIFACT_ID, CONTROLLER), lib_card(BEAR_ID, CONTROLLER)],
        );
        let entry = test_entry(vec![]);
        let progress = start(&mut empty_state, &catalog, &entry, &spec).unwrap();
        assert!(matches!(progress, EffectProgress::Complete(_)));
        assert_eq!(empty_state.objects_in(CONTROLLER, Zone::Hand).len(), 1);
    }

    #[test]
    fn excluded_creature_subtype_and_mana_value_max_filter_accurately() {
        let catalog = test_catalog();
        let state = test_state(
            &catalog,
            vec![
                gy_card(AVATAR_ID, CONTROLLER),
                gy_card(BEAR_ID, CONTROLLER),
                gy_card(OGRE_ID, CONTROLLER),
            ],
        );
        let gy: Vec<ObjectRef> = state
            .objects_in(CONTROLLER, Zone::Graveyard)
            .iter()
            .map(|&id| state.card(id).unwrap().reference())
            .collect();
        let spec_excl = ChooseGraveyardReturnSpec {
            types_any: vec![CardType::Creature],
            excluded_creature_subtype: Some("avatar".into()),
            ..base_spec()
        };
        assert_eq!(
            eligible_cards(&state, &catalog, CONTROLLER, &spec_excl).unwrap(),
            vec![gy[1], gy[2]]
        );

        let spec_mv = ChooseGraveyardReturnSpec {
            destination: GraveyardReturnDestination::Battlefield,
            types_any: vec![CardType::Creature],
            mana_value_max: Some(2),
            optional: true,
            ..base_spec()
        };
        assert_eq!(
            eligible_cards(&state, &catalog, CONTROLLER, &spec_mv).unwrap(),
            vec![gy[0], gy[1]]
        );
    }

    #[test]
    fn obscura_confluence_and_skullwinder_actor_flows_and_serde_roundtrip() {
        let catalog = test_catalog();
        let mut state = test_state(&catalog, vec![gy_card(BEAR_ID, OPPONENT)]);
        let opp_bear = state
            .card(state.objects_in(OPPONENT, Zone::Graveyard)[0])
            .unwrap()
            .reference();

        let target_spec = ChooseGraveyardReturnSpec {
            actor: GraveyardReturnActor::BoundTarget { slot: 0 },
            types_any: vec![CardType::Creature],
            ..base_spec()
        };
        let entry = test_entry(vec![Target::Player { seat: OPPONENT }]);
        let EffectProgress::Pending(decision) =
            start(&mut state, &catalog, &entry, &target_spec).unwrap()
        else {
            panic!("expected target player prompt");
        };
        assert_eq!(decision.actor, OPPONENT);
        let PendingInstruction::ChooseGraveyardReturn { request } = decision.continuation.pending else {
            panic!("expected ChooseGraveyardReturn");
        };
        // Serde round-trip
        let encoded = serde_json::to_value(&request).unwrap();
        let decoded: ChooseGraveyardReturnRequest = serde_json::from_value(encoded).unwrap();
        assert_eq!(decoded, request);
        // Wrong actor rejected
        let err = request
            .clone()
            .resume(&mut state, &catalog, &entry, &select_cards(&[opp_bear]), CONTROLLER)
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::ForeignPilot);
        // Right actor returns card to their hand
        let step = request
            .resume(&mut state, &catalog, &entry, &select_cards(&[opp_bear]), OPPONENT)
            .unwrap();
        assert!(matches!(step, ChooseGraveyardReturnStep::Complete { applied: true }));
        assert_eq!(state.card(opp_bear.id).unwrap().zone, Zone::Hand);

        // Two-step Skullwinder opponent choice
        let mut state2 = test_state(&catalog, vec![gy_card(ARTIFACT_ID, OPPONENT)]);
        let opp_art = state2
            .card(state2.objects_in(OPPONENT, Zone::Graveyard)[0])
            .unwrap()
            .reference();
        let skull_spec = ChooseGraveyardReturnSpec {
            actor: GraveyardReturnActor::ChosenOpponent,
            ..base_spec()
        };
        let skull_entry = test_entry(vec![]);
        let EffectProgress::Pending(d1) =
            start(&mut state2, &catalog, &skull_entry, &skull_spec).unwrap()
        else {
            panic!("expected opponent choice prompt");
        };
        assert_eq!(d1.actor, CONTROLLER);
        let PendingInstruction::ChooseGraveyardOpponent { request: opp_req } = d1.continuation.pending else {
            panic!("expected ChooseGraveyardOpponent");
        };
        let pick_opp = Selection {
            choices: vec![ChoiceInput {
                slot: SLOT_OPPONENT.into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: OPPONENT },
                }],
            }],
        };
        let EffectProgress::Pending(d2) = opp_req
            .resume(&mut state2, &catalog, &skull_entry, &pick_opp, CONTROLLER)
            .unwrap()
        else {
            panic!("expected opponent graveyard card prompt");
        };
        assert_eq!(d2.actor, OPPONENT);
        let PendingInstruction::ChooseGraveyardReturn { request: ret_req } = d2.continuation.pending else {
            panic!("expected ChooseGraveyardReturn");
        };
        let step = ret_req
            .resume(&mut state2, &catalog, &skull_entry, &select_cards(&[opp_art]), OPPONENT)
            .unwrap();
        assert!(matches!(step, ChooseGraveyardReturnStep::Complete { applied: true }));
        assert_eq!(state2.card(opp_art.id).unwrap().zone, Zone::Hand);
    }
}
