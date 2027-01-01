//! Interactive hand reveal for `Operation::RevealColoredHandThenEffect` (schema v6+):
//! - Schema v1 (5 *Scent* spells + 5 *Seer* creatures): reveal any number
//!   (`0..=eligible.len()`) of distinct cards of `color` from hand; unrevealed
//!   cards remain strictly hidden and are never emitted in `EventKind::HandRevealed`.
//!   - `GainLife { coefficient }` (*Scent of Jasmine*, *Jasmine Seer*: `2 * N`)
//!   - `ModifyTargetStatsUntilEndOfTurn { target, power_coefficient, toughness_coefficient }`
//!     (*Scent of Nightshade* / *Nightshade Seer*: `-N/-N`; *Scent of Ivy* / *Ivy Seer*: `+N/+N`)
//!   - `DealDamage { target, coefficient }` (*Scent of Cinder*, *Cinder Seer*: `N` damage)
//!   - `CounterUnlessPay { target, generic_coefficient }` (*Scent of Brine*, *Brine Seer*: `{N}`)
//! - Schema v2 (*Vault 21: House Gambit*): reveal up to `maximum` distinct nonland
//!   cards from hand; create a Treasure for each revealed card sharing a mana value
//!   with another revealed card.
//! - Schema v3 (*Sarkhan, Dragon Ascendant*): optionally behold a permanent you
//!   control or card in hand with `subtype`; hand choices emit `EventKind::HandRevealed`
//!   for only the chosen card, battlefield choices stay public with no reveal event,
//!   and beholding creates a Treasure token.

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use super::{
    EffectProgress, batch, bindings, cause, completed, conditional_counter, effect_error,
    finish_damage, invalid_state, modifiers, tokens,
};
use crate::game::{
    artifacts::{CardType, Catalog, ColoredHandFollowup, ManaColor},
    events::{self, DamageProposal, DamageTarget, EventKind, ExileFace},
    layers::{self, Modifier},
    scheduler::StackEntry,
    state::{ObjectRef, SeatId, State, Zone},
    wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target},
};

pub(super) const REVEAL_COLORED_HAND_SLOT: &str = "reveal_colored_hand";

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct RevealColoredHandChoice {
    actor: SeatId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    color: Option<ManaColor>,
    followup: ColoredHandFollowup,
    candidates: Vec<ObjectRef>,
}

impl RevealColoredHandChoice {
    /// Prepare the optional reveal/behold offer at resolution, or return
    /// `Ok(None)` so the caller executes the followup immediately with count 0
    /// when the hand is publicly empty and no permanent qualifies.
    pub(super) fn prepare_or_resolve(
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        color: Option<ManaColor>,
        followup: ColoredHandFollowup,
    ) -> Result<Option<Self>, Error> {
        if catalog.schema_version() < 6 {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "reveal_colored_hand_then_effect requires catalog schema v6 or newer",
            ));
        }
        let actor = entry.object.controller;
        if !state.player(actor).is_ok_and(|player| player.in_game) {
            return Err(invalid_state(
                "reveal_colored_hand_then_effect controller is no longer in the game",
            ));
        }
        let candidates = eligible_candidates(state, catalog, actor, color, &followup)?;
        // The decision owner and pause are observable. A nonempty hand
        // must prompt even when the private color filter matches no card.
        if candidates.is_empty() && state.objects_in(actor, Zone::Hand).is_empty() {
            return Ok(None);
        }
        Ok(Some(Self {
            actor,
            color,
            followup,
            candidates,
        }))
    }

    pub(super) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(super) fn color(&self) -> Option<ManaColor> {
        self.color
    }

    pub(super) fn followup(&self) -> &ColoredHandFollowup {
        &self.followup
    }

    fn max_selectable(&self) -> usize {
        match &self.followup {
            ColoredHandFollowup::MatchingManaValueTreasures { maximum, .. } => {
                self.candidates.len().min(usize::from(*maximum))
            }
            ColoredHandFollowup::BeholdSubtypeTreasure { .. } => {
                usize::from(!self.candidates.is_empty())
            }
            ColoredHandFollowup::GainLife { .. }
            | ColoredHandFollowup::ModifyTargetStatsUntilEndOfTurn { .. }
            | ColoredHandFollowup::DealDamage { .. }
            | ColoredHandFollowup::CounterUnlessPay { .. } => self.candidates.len(),
        }
    }

    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "reveal_colored_hand_then_effect requires catalog schema v6 or newer",
            ));
        }
        if entry.object.controller != self.actor
            || !state.player(self.actor).is_ok_and(|player| player.in_game)
        {
            return Err(invalid_state(
                "reveal_colored_hand_then_effect lost its original controller",
            ));
        }
        let current =
            eligible_candidates(state, catalog, self.actor, self.color, &self.followup)?;
        if current != self.candidates {
            return Err(invalid_state(
                "reveal_colored_hand_then_effect offer differs from current eligible cards",
            ));
        }
        Ok(())
    }

    pub(super) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(state, catalog, entry)?;
        let maximum = u16::try_from(self.max_selectable()).map_err(|_| {
            invalid_state("reveal_colored_hand_then_effect choice exceeds its reply bound")
        })?;
        let options = self
            .candidates
            .iter()
            .copied()
            .map(|object| ChoiceValue::Target {
                target: Target::Object { object },
            })
            .collect();
        Ok(ChoiceSlot {
            id: REVEAL_COLORED_HAND_SLOT.to_owned(),
            min: 0,
            max: maximum,
            options,
        })
    }

    pub(super) fn resolve(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error> {
        if actor != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "only the resolving controller may reveal cards from their hand",
            ));
        }
        self.validate(state, catalog, entry)?;
        let selected = self.decode_selection(selection, actor)?;

        let mut contents = Vec::with_capacity(selected.len());
        let followup_count = match &self.followup {
            ColoredHandFollowup::GainLife { .. }
            | ColoredHandFollowup::ModifyTargetStatsUntilEndOfTurn { .. }
            | ColoredHandFollowup::DealDamage { .. }
            | ColoredHandFollowup::CounterUnlessPay { .. } => {
                let Some(color) = self.color else {
                    return Err(invalid_state(
                        "reveal_colored_hand colored followup missing reveal color",
                    ));
                };
                // Re-verify live hand membership and color before publishing anything.
                for &object in &selected {
                    let card = state.object(object)?;
                    if card.owner != self.actor || card.zone != Zone::Hand || card.face_down || !card.kind.is_card() {
                        return Err(invalid_state(
                            "chosen card is no longer in the controller's hand",
                        ));
                    }
                    let Some(def) = catalog.card(&card.definition) else {
                        return Err(invalid_state(
                            "chosen hand card is missing from the catalog",
                        ));
                    };
                    if !def.colors.contains(&color) {
                        return Err(invalid_state(
                            "chosen hand card does not match the required reveal color",
                        ));
                    }
                    contents.push(ExileFace {
                        object,
                        definition: card.definition.clone(),
                    });
                }
                selected.len()
            }
            ColoredHandFollowup::MatchingManaValueTreasures { .. } => {
                let mut mv_counts: BTreeMap<u32, usize> = BTreeMap::new();
                for &object in &selected {
                    let (owner, zone, is_card, definition) = {
                        let card = state.object(object)?;
                        (
                            card.owner,
                            card.zone,
                            card.kind.is_card(),
                            card.definition.clone(),
                        )
                    };
                    if owner != self.actor || zone != Zone::Hand || !is_card {
                        return Err(invalid_state(
                            "chosen nonland card is no longer a physical card in the controller's hand",
                        ));
                    }
                    let Some(def) = catalog.card(&definition) else {
                        return Err(invalid_state(
                            "chosen hand card is missing from the catalog",
                        ));
                    };
                    if def.card_types.contains(&CardType::Land) {
                        return Err(invalid_state(
                            "chosen hand card is a land and cannot be revealed as nonland",
                        ));
                    }
                    let mana_value = layers::predicates::mana_value_of(state, catalog, object)?
                        .ok_or_else(|| {
                            invalid_state("chosen hand card has no resolvable mana value")
                        })?;
                    *mv_counts.entry(mana_value).or_insert(0) += 1;
                    contents.push(ExileFace { object, definition });
                }
                mv_counts.values().copied().filter(|&n| n > 1).sum()
            }
            ColoredHandFollowup::BeholdSubtypeTreasure { subtype, .. } => {
                if let [object] = selected.as_slice() {
                    let object = *object;
                    let (owner, controller, zone, is_card, phased_out, definition) = {
                        let card = state.object(object)?;
                        (
                            card.owner,
                            card.controller,
                            card.zone,
                            card.kind.is_card(),
                            card.phased_out,
                            card.definition.clone(),
                        )
                    };
                    match zone {
                        Zone::Hand => {
                            if owner != self.actor || !is_card {
                                return Err(invalid_state(
                                    "chosen behold hand card is no longer owned in the controller's hand",
                                ));
                            }
                            let Some(def) = catalog.card(&definition) else {
                                return Err(invalid_state(
                                    "chosen behold hand card is missing from the catalog",
                                ));
                            };
                            if !def
                                .subtypes
                                .iter()
                                .any(|s| s.eq_ignore_ascii_case(subtype))
                            {
                                return Err(invalid_state(
                                    "chosen behold hand card no longer has the required subtype",
                                ));
                            }
                            contents.push(ExileFace { object, definition });
                        }
                        Zone::Battlefield => {
                            if phased_out || controller != self.actor {
                                return Err(invalid_state(
                                    "chosen behold permanent is no longer controlled on the battlefield",
                                ));
                            }
                            let matches = layers::current_characteristics(state, catalog, object)?
                                .is_some_and(|facts| {
                                    facts.all_creature_types
                                        || facts
                                            .subtypes
                                            .iter()
                                            .any(|s| s.eq_ignore_ascii_case(subtype))
                                });
                            if !matches {
                                return Err(invalid_state(
                                    "chosen behold permanent no longer has the required subtype",
                                ));
                            }
                            // Battlefield permanents are already public; emit no HandRevealed event.
                        }
                        _ => {
                            return Err(invalid_state(
                                "chosen behold object is no longer in hand or on the battlefield",
                            ));
                        }
                    }
                    1
                } else {
                    0
                }
            }
        };

        // Strict hidden-info: only publicly reveal the exact chosen hand subset.
        // If 0 hand cards were chosen, emit no HandRevealed event at all.
        if !contents.is_empty() {
            events::publish_hand_disclosure(
                state,
                cause(entry),
                EventKind::HandRevealed {
                    owner: self.actor,
                    contents,
                },
            )
            .map_err(|error| effect_error(entry, error))?;
        }

        execute_followup(
            state,
            catalog,
            entry,
            self.actor,
            &self.followup,
            followup_count,
        )
    }

    fn decode_selection(
        &self,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<Vec<ObjectRef>, Error> {
        let invalid = |msg: &'static str| Error::new(ErrorCode::InvalidSelection, msg);
        if actor != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "only the resolving controller may reveal cards from their hand",
            ));
        }
        let values = match selection.choices.as_slice() {
            [] => return Ok(Vec::new()),
            [choice] if choice.slot == REVEAL_COLORED_HAND_SLOT => choice.values.as_slice(),
            _ => {
                return Err(invalid(
                    "expected a single reveal_colored_hand choice slot",
                ));
            }
        };
        if values.len() > self.max_selectable() {
            return Err(invalid(
                "cannot select more cards than allowed by reveal_colored_hand",
            ));
        }

        let mut chosen = BTreeSet::new();
        for value in values {
            match value {
                ChoiceValue::Target {
                    target: Target::Object { object },
                } => {
                    if self.candidates.binary_search(object).is_err() {
                        return Err(invalid(
                            "chosen object is not an eligible candidate for reveal_colored_hand",
                        ));
                    }
                    if !chosen.insert(*object) {
                        return Err(invalid("duplicate card selected for reveal_colored_hand"));
                    }
                }
                _ => {
                    return Err(invalid(
                        "reveal_colored_hand selection accepts only object targets",
                    ));
                }
            }
        }
        Ok(chosen.into_iter().collect())
    }
}

pub(super) fn damage_proposal(
    state: &State, catalog: &Catalog, entry: &StackEntry, target: u8, amount: u32,
) -> Result<Option<DamageProposal>, Error> {
    let Some(bound) = bindings::current_bound_target(state, entry, usize::from(target))? else {
        return Ok(None);
    };
    let target = match bound {
        Target::Player { seat } => DamageTarget::Player(seat),
        Target::Object { object } => DamageTarget::Object(object),
        Target::Stack { .. } => return Err(invalid_state("revealed-card damage cannot target the stack")),
    };
    bindings::validate_targeted_damage_source(entry)?;
    let source = batch::damage_source_or(state, catalog, entry, || {
        invalid_state("revealed-card damage requires a bound source")
    })?;
    Ok(Some(DamageProposal { source, target, amount, combat: false }))
}

/// Replay authenticates the amount against the public reveal committed by
/// this resolution. The private candidate list must never become the price.
pub(super) fn scaled_disclosure_amount(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    color: ManaColor,
    coefficient: u32,
) -> Result<u32, Error> {
    let anchor = cause(entry).ok_or_else(|| invalid_state("reveal lacks a resolving cause"))?;
    let mut reveals = events::events_after(state, anchor).iter().filter_map(|event| {
        if event.cause != Some(anchor) { return None; }
        match &event.kind {
            EventKind::HandRevealed { owner, contents } if *owner == entry.object.controller => Some(contents),
            _ => None,
        }
    });
    let contents = reveals.next().ok_or_else(|| invalid_state("scaled effect lacks a hand disclosure"))?;
    if reveals.next().is_some() || coefficient == 0 || contents.is_empty() {
        return Err(invalid_state("ambiguous or empty reveal"));
    }
    let mut seen = BTreeSet::new();
    for face in contents {
        let card = state.object(face.object)?;
        if !seen.insert(face.object) || !card.kind.is_card() || card.face_down
            || card.owner != entry.object.controller || card.zone != Zone::Hand
            || card.definition != face.definition
            || !catalog.card(&card.definition).is_some_and(|def| def.colors.contains(&color))
        {
            return Err(invalid_state("disclosure includes an invalid revealed card"));
        }
    }
    u32::try_from(contents.len()).ok().and_then(|count| coefficient.checked_mul(count))
        .ok_or_else(|| invalid_state("reveal amount overflow"))
}

/// Execute the scaled followup effect directly with revealed/matched count `count`.
pub(super) fn execute_followup(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    followup: &ColoredHandFollowup,
    count: usize,
) -> Result<EffectProgress, Error> {
    let count_i64 = i64::try_from(count)
        .map_err(|_| invalid_state("reveal_colored_hand count overflow"))?;
    match followup {
        ColoredHandFollowup::GainLife { coefficient } => {
            let delta = i64::from(*coefficient)
                .checked_mul(count_i64)
                .ok_or_else(|| invalid_state("reveal_colored_hand life gain overflow"))?;
            if delta == 0 {
                return Ok(completed(false));
            }
            if delta < 0 {
                return Err(invalid_state(
                    "reveal_colored_hand gain_life coefficient must be non-negative",
                ));
            }
            let amount = u32::try_from(delta)
                .map_err(|_| invalid_state("reveal_colored_hand life gain exceeds u32 range"))?;
            events::apply_life_gain(state, catalog, actor, amount, None)
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        ColoredHandFollowup::ModifyTargetStatsUntilEndOfTurn {
            target,
            power_coefficient,
            toughness_coefficient,
        } => {
            let Some(bound) =
                bindings::current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let Target::Object { object } = bound else {
                return Err(invalid_state(
                    "reveal_colored_hand modify_stats target must be a permanent",
                ));
            };
            if count == 0 {
                return Ok(completed(false));
            }
            let power = i32::try_from(
                i64::from(*power_coefficient)
                    .checked_mul(count_i64)
                    .ok_or_else(|| invalid_state("reveal_colored_hand power overflow"))?,
            )
            .map_err(|_| invalid_state("reveal_colored_hand power exceeds i32 range"))?;
            let toughness = i32::try_from(
                i64::from(*toughness_coefficient)
                    .checked_mul(count_i64)
                    .ok_or_else(|| invalid_state("reveal_colored_hand toughness overflow"))?,
            )
            .map_err(|_| invalid_state("reveal_colored_hand toughness exceeds i32 range"))?;
            let modifier = Modifier {
                power,
                toughness,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            };
            let applied =
                modifiers::modify_target(state, catalog, entry, object, &modifier, None)?;
            Ok(completed(applied))
        }
        ColoredHandFollowup::DealDamage {
            target,
            coefficient,
        } => {
            let amount_i64 = i64::from(*coefficient)
                .checked_mul(count_i64)
                .ok_or_else(|| invalid_state("reveal_colored_hand damage overflow"))?;
            if amount_i64 == 0 {
                return Ok(completed(false));
            }
            if amount_i64 < 0 {
                return Err(invalid_state(
                    "reveal_colored_hand damage coefficient must be non-negative",
                ));
            }
            let amount = u32::try_from(amount_i64)
                .map_err(|_| invalid_state("reveal_colored_hand damage exceeds u32 range"))?;
            let Some(proposal) = damage_proposal(state, catalog, entry, *target, amount)? else {
                return Ok(completed(false));
            };
            let progress = events::prepare_damage_with_catalog(state, catalog, vec![proposal])
            .map_err(|error| effect_error(entry, error))?;
            finish_damage(state, catalog, entry, progress)
        }
        ColoredHandFollowup::CounterUnlessPay {
            target,
            generic_coefficient,
        } => {
            let count_u32 = u32::try_from(count)
                .map_err(|_| invalid_state("reveal_colored_hand count exceeds u32 range"))?;
            let generic = generic_coefficient
                .checked_mul(count_u32)
                .ok_or_else(|| invalid_state("reveal_colored_hand counter price overflow"))?;
            conditional_counter::begin_dynamic(state, entry, usize::from(*target), generic)
        }
        ColoredHandFollowup::MatchingManaValueTreasures {
            maximum,
            treasure_token,
        } => {
            if count > usize::from(*maximum) {
                return Err(invalid_state(
                    "reveal_colored_hand matching_mana_value_treasures count exceeds maximum",
                ));
            }
            if count == 0 {
                return Ok(completed(false));
            }
            let amount = u32::try_from(count)
                .map_err(|_| invalid_state("reveal_colored_hand treasure count exceeds u32"))?;
            let created = tokens::create_predefined_ability_tokens(
                state,
                catalog,
                entry,
                treasure_token,
                None,
                amount,
            )?;
            Ok(completed(!created.is_empty()))
        }
        ColoredHandFollowup::BeholdSubtypeTreasure { treasure_token, .. } => {
            if count == 0 {
                return Ok(completed(false));
            }
            if count != 1 {
                return Err(invalid_state(
                    "reveal_colored_hand behold_subtype_treasure expects count 0 or 1",
                ));
            }
            let created = tokens::create_predefined_ability_tokens(
                state,
                catalog,
                entry,
                treasure_token,
                None,
                1,
            )?;
            Ok(completed(!created.is_empty()))
        }
    }
}

fn eligible_candidates(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    color: Option<ManaColor>,
    followup: &ColoredHandFollowup,
) -> Result<Vec<ObjectRef>, Error> {
    match followup {
        ColoredHandFollowup::GainLife { .. }
        | ColoredHandFollowup::ModifyTargetStatsUntilEndOfTurn { .. }
        | ColoredHandFollowup::DealDamage { .. }
        | ColoredHandFollowup::CounterUnlessPay { .. } => {
            let Some(color) = color else {
                return Err(invalid_state(
                    "reveal_colored_hand colored followup requires a color",
                ));
            };
            eligible_hand_cards(state, catalog, actor, color)
        }
        ColoredHandFollowup::MatchingManaValueTreasures { .. } => {
            if color.is_some() {
                return Err(invalid_state(
                    "reveal_colored_hand matching_mana_value_treasures must not specify a color",
                ));
            }
            eligible_nonland_hand_cards(state, catalog, actor)
        }
        ColoredHandFollowup::BeholdSubtypeTreasure { subtype, .. } => {
            if color.is_some() {
                return Err(invalid_state(
                    "reveal_colored_hand behold_subtype_treasure must not specify a color",
                ));
            }
            eligible_behold_cards(state, catalog, actor, subtype)
        }
    }
}

fn eligible_hand_cards(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    color: ManaColor,
) -> Result<Vec<ObjectRef>, Error> {
    let mut matching = Vec::new();
    for &id in state.objects_in(actor, Zone::Hand) {
        let Some(card) = state.card(id) else {
            continue;
        };
        if card.owner != actor || card.zone != Zone::Hand || card.face_down || !card.kind.is_card() {
            continue;
        }
        let Some(def) = catalog.card(&card.definition) else {
            continue;
        };
        if def.colors.contains(&color) {
            matching.push(card.reference());
        }
    }
    matching.sort();
    Ok(matching)
}

fn eligible_nonland_hand_cards(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Vec<ObjectRef>, Error> {
    let mut matching = Vec::new();
    for &id in state.objects_in(actor, Zone::Hand) {
        let Some(card) = state.card(id) else {
            continue;
        };
        if card.owner != actor || card.zone != Zone::Hand || !card.kind.is_card() {
            continue;
        }
        let Some(def) = catalog.card(&card.definition) else {
            continue;
        };
        if !def.card_types.contains(&CardType::Land) {
            matching.push(card.reference());
        }
    }
    matching.sort();
    Ok(matching)
}

fn eligible_behold_cards(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    subtype: &str,
) -> Result<Vec<ObjectRef>, Error> {
    let mut matching = Vec::new();
    for &id in state.objects_in(actor, Zone::Hand) {
        let Some(card) = state.card(id) else {
            continue;
        };
        if card.owner != actor || card.zone != Zone::Hand || !card.kind.is_card() {
            continue;
        }
        let Some(def) = catalog.card(&card.definition) else {
            continue;
        };
        if def
            .subtypes
            .iter()
            .any(|s| s.eq_ignore_ascii_case(subtype))
        {
            matching.push(card.reference());
        }
    }
    let permanent_refs: Vec<ObjectRef> = state
        .battlefield()
        .filter(|card| !card.phased_out && card.controller == actor)
        .map(|card| card.reference())
        .collect();
    for permanent in permanent_refs {
        if layers::current_characteristics(state, catalog, permanent)?.is_some_and(|facts| {
            facts.all_creature_types
                || facts
                    .subtypes
                    .iter()
                    .any(|s| s.eq_ignore_ascii_case(subtype))
        }) {
            matching.push(permanent);
        }
    }
    matching.sort();
    Ok(matching)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::{
        artifacts::{
            AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaCost,
            Operation, fixture_catalog_v6_with_tokens,
        },
        scheduler::{ProgramRef, StackKind, StackObject},
        state::{Fixture, FixtureCard, FixturePlayer, GameConfig, StackId},
        wire::{ChoiceInput, Selection},
    };

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL: &str = "32000000-0000-0000-0000-000000000001";
    const BLACK_A: &str = "32000000-0000-0000-0000-000000000002";
    const BLACK_B: &str = "32000000-0000-0000-0000-000000000003";
    const WHITE_A: &str = "32000000-0000-0000-0000-000000000004";
    const WHITE_B: &str = "32000000-0000-0000-0000-000000000005";
    const RED_A: &str = "32000000-0000-0000-0000-000000000006";
    const CREATURE: &str = "32000000-0000-0000-0000-000000000007";

    fn card_def(
        id: &str,
        card_type: CardType,
        colors: Vec<ManaColor>,
        instructions: Vec<Operation>,
        power: Option<i32>,
        toughness: Option<i32>,
    ) -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            id: id.into(),
            name: id.into(),
            layout: Default::default(),
            secondary_face: None,
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            keywords: Vec::new(),
            power,
            toughness,
            color_identity: colors.clone(),
            colors,
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: if matches!(instructions.as_slice(), [
                    Operation::RevealColoredHandThenEffect {
                        followup: ColoredHandFollowup::ModifyTargetStatsUntilEndOfTurn { .. }, ..
                    }
                ]) {
                    vec![crate::game::artifacts::TargetRequirement::Creature]
                } else {
                    Vec::new()
                },
                instructions,
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn make_entry(object: ObjectRef, targets: Vec<Target>) -> StackEntry {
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
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(object),
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn reveal_selection(cards: &[ObjectRef]) -> Selection {
        if cards.is_empty() {
            return Selection {
                choices: Vec::new(),
            };
        }
        Selection {
            choices: vec![ChoiceInput {
                slot: REVEAL_COLORED_HAND_SLOT.to_owned(),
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

    fn setup_board(
        color: ManaColor,
        followup: ColoredHandFollowup,
        hand_defs: Vec<&str>,
    ) -> (Catalog, State, StackEntry, Vec<ObjectRef>, ObjectRef) {
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                card_def(
                    SPELL,
                    CardType::Instant,
                    vec![color],
                    vec![Operation::RevealColoredHandThenEffect { color: Some(color), followup }],
                    None,
                    None,
                ),
                card_def(
                    BLACK_A,
                    CardType::Creature,
                    vec![ManaColor::Black],
                    vec![],
                    Some(2),
                    Some(2),
                ),
                card_def(
                    BLACK_B,
                    CardType::Instant,
                    vec![ManaColor::Black],
                    vec![Operation::GainLife { amount: 1 }],
                    None,
                    None,
                ),
                card_def(
                    WHITE_A,
                    CardType::Creature,
                    vec![ManaColor::White],
                    vec![],
                    Some(1),
                    Some(1),
                ),
                card_def(
                    WHITE_B,
                    CardType::Instant,
                    vec![ManaColor::White],
                    vec![Operation::GainLife { amount: 1 }],
                    None,
                    None,
                ),
                card_def(
                    RED_A,
                    CardType::Sorcery,
                    vec![ManaColor::Red],
                    vec![Operation::GainLife { amount: 1 }],
                    None,
                    None,
                ),
                card_def(
                    CREATURE,
                    CardType::Creature,
                    vec![ManaColor::Green],
                    vec![],
                    Some(4),
                    Some(4),
                ),
            ],
            vec![],
        )
        .unwrap();

        let mut cards = vec![FixtureCard {
            definition: SPELL.into(),
            owner: CASTER,
            controller: CASTER,
            zone: Zone::Hand,
            tapped: false,
            commander: false,
        }];
        for def in &hand_defs {
            cards.push(FixtureCard {
                definition: (*def).into(),
                owner: CASTER,
                controller: CASTER,
                zone: Zone::Hand,
                tapped: false,
                commander: false,
            });
        }
        cards.push(FixtureCard {
            definition: CREATURE.into(),
            owner: OPPONENT,
            controller: OPPONENT,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        });

        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-reveal-colored-hand".into(),
                seed: 7,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap();

        let spell_hand_ref = state
            .objects_in(CASTER, Zone::Hand)
            .first()
            .and_then(|id| state.card(*id))
            .unwrap()
            .reference();
        let spell_ref = state
            .move_object(spell_hand_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let hand_refs: Vec<ObjectRef> = state
            .objects_in(CASTER, Zone::Hand)
            .iter()
            .filter_map(|id| state.card(*id))
            .map(|c| c.reference())
            .collect();
        let creature_ref = state
            .objects_in(OPPONENT, Zone::Battlefield)
            .first()
            .and_then(|id| state.card(*id))
            .unwrap()
            .reference();
        let targets = if catalog.card(SPELL).unwrap().abilities[0].targets.is_empty() {
            Vec::new()
        } else {
            vec![Target::Object { object: creature_ref }]
        };
        let entry = make_entry(spell_ref, targets);
        (catalog, state, entry, hand_refs, creature_ref)
    }

    #[test]
    fn held_counter_price_uses_only_the_caused_reveal_and_rejects_foreign_cards() {
        let (catalog, mut state, mut entry, hand, _) = setup_board(
            ManaColor::White, ColoredHandFollowup::GainLife { coefficient: 2 },
            vec![WHITE_A, WHITE_B, BLACK_A],
        );
        let anchor = events::emit(&mut state, EventKind::LifeChanged { seat: CASTER, delta: 1 }).unwrap();
        entry.action_announcement = Some(anchor);
        let price = |state: &State| scaled_disclosure_amount(
            state, &catalog, &entry, ManaColor::White, 2,
        );
        assert!(price(&state).is_err());
        let face = |object: ObjectRef| ExileFace {
            object, definition: state.object(object).unwrap().definition.clone(),
        };
        let white = face(hand[0]);
        let black = face(hand[2]);
        let disclose = |state: &mut State, owner, contents| {
            events::publish_hand_disclosure(
                state, Some(anchor), EventKind::HandRevealed { owner, contents },
            ).unwrap();
        };
        let mut foreign = state.clone();
        disclose(&mut foreign, OPPONENT, vec![white.clone()]);
        assert!(price(&foreign).is_err());
        let mut wrong_color = state.clone();
        disclose(&mut wrong_color, CASTER, vec![black]);
        assert!(price(&wrong_color).is_err());
        let mut duplicated = state.clone();
        disclose(&mut duplicated, CASTER, vec![white.clone(), white.clone()]);
        assert!(price(&duplicated).is_err());
        disclose(&mut state, CASTER, vec![white.clone()]);
        assert_eq!(price(&state).unwrap(), 2);
        assert_eq!(price(&state.clone()).unwrap(), 2);
        disclose(&mut state, CASTER, vec![white]);
        assert!(price(&state).is_err());
    }

    #[test]
    fn zero_cards_selected_and_empty_hand_resolve_with_count_zero_and_no_reveal() {
        // A nonempty hand with no matches must still receive a private decision.
        let (catalog, mut state, entry, _hand, _creature) = setup_board(
            ManaColor::White,
            ColoredHandFollowup::GainLife { coefficient: 2 },
            vec![BLACK_A, RED_A],
        );
        let before = events::tail(&state);
        let held = RevealColoredHandChoice::prepare_or_resolve(
            &mut state, &catalog, &entry, Some(ManaColor::White),
            ColoredHandFollowup::GainLife { coefficient: 2 },
        ).unwrap().expect("nonempty hand still gets an actor-only offer");
        let slot = held.slot(&state, &catalog, &entry).unwrap();
        assert_eq!((slot.min, slot.max), (0, 0));
        assert!(slot.options.is_empty());
        assert!(held.resolve(&mut state, &catalog, &entry, &Selection::default(), OPPONENT).is_err());
        held.resolve(&mut state, &catalog, &entry, &Selection::default(), CASTER).unwrap();
        assert_eq!(state.player(CASTER).unwrap().life, 40);
        assert!(
            events::events_after(&state, before)
                .iter()
                .all(|row| !matches!(row.kind, EventKind::HandRevealed { .. }))
        );

        // Case 2: Matching cards exist, controller chooses 0 -> no reveal, 0 life gained.
        let (catalog, mut state, entry, _hand, _creature) = setup_board(
            ManaColor::White,
            ColoredHandFollowup::GainLife { coefficient: 2 },
            vec![WHITE_A, WHITE_B],
        );
        let choice = RevealColoredHandChoice::prepare_or_resolve(
            &mut state,
            &catalog,
            &entry,
            Some(ManaColor::White),
            ColoredHandFollowup::GainLife { coefficient: 2 },
        )
        .unwrap()
        .expect("should offer white cards in hand");
        let before = events::tail(&state);
        choice
            .resolve(&mut state, &catalog, &entry, &reveal_selection(&[]), CASTER)
            .unwrap();
        assert_eq!(state.player(CASTER).unwrap().life, 40);
        assert!(
            events::events_after(&state, before)
                .iter()
                .all(|row| !matches!(row.kind, EventKind::HandRevealed { .. }))
        );
    }

    #[test]
    fn multiple_matching_cards_reveal_only_selected_and_scale_life_and_stats() {
        // Scent of Jasmine: 2 white cards revealed -> gain 4 life.
        let (catalog, mut state, entry, hand, _creature) = setup_board(
            ManaColor::White,
            ColoredHandFollowup::GainLife { coefficient: 2 },
            vec![WHITE_A, BLACK_A, WHITE_B],
        );
        let choice = RevealColoredHandChoice::prepare_or_resolve(
            &mut state,
            &catalog,
            &entry,
            Some(ManaColor::White),
            ColoredHandFollowup::GainLife { coefficient: 2 },
        )
        .unwrap()
        .unwrap();
        let before = events::tail(&state);
        choice
            .resolve(
                &mut state,
                &catalog,
                &entry,
                &reveal_selection(&[hand[0], hand[2]]),
                CASTER,
            )
            .unwrap();
        assert_eq!(state.player(CASTER).unwrap().life, 44);
        let revealed: Vec<_> = events::events_after(&state, before)
            .iter()
            .filter_map(|row| match &row.kind {
                EventKind::HandRevealed { owner, contents } => Some((*owner, contents.clone())),
                _ => None,
            })
            .collect();
        assert_eq!(revealed.len(), 1);
        assert_eq!(revealed[0].0, CASTER);
        let revealed_refs: BTreeSet<ObjectRef> = revealed[0].1.iter().map(|f| f.object).collect();
        assert_eq!(revealed_refs, BTreeSet::from([hand[0], hand[2]]));
        // Unrevealed black card MUST NOT appear in HandRevealed!
        assert!(!revealed_refs.contains(&hand[1]));

        // Scent of Nightshade: 2 black cards revealed -> target creature gets -2/-2 EOT.
        let (catalog, mut state, entry, hand, creature) = setup_board(
            ManaColor::Black,
            ColoredHandFollowup::ModifyTargetStatsUntilEndOfTurn {
                target: 0,
                power_coefficient: -1,
                toughness_coefficient: -1,
            },
            vec![BLACK_A, WHITE_A, BLACK_B],
        );
        let choice = RevealColoredHandChoice::prepare_or_resolve(
            &mut state,
            &catalog,
            &entry,
            Some(ManaColor::Black),
            ColoredHandFollowup::ModifyTargetStatsUntilEndOfTurn {
                target: 0,
                power_coefficient: -1,
                toughness_coefficient: -1,
            },
        )
        .unwrap()
        .unwrap();
        choice
            .resolve(
                &mut state,
                &catalog,
                &entry,
                &reveal_selection(&[hand[0], hand[2]]),
                CASTER,
            )
            .unwrap();
        let facts = crate::game::layers::current_characteristics(&state, &catalog, creature)
            .unwrap()
            .unwrap();
        assert_eq!(facts.power, Some(2));
        assert_eq!(facts.toughness, Some(2));
    }

    #[test]
    fn wrong_color_duplicate_and_foreign_pilot_are_rejected_without_mutation() {
        let (catalog, mut state, entry, hand, _creature) = setup_board(
            ManaColor::Black,
            ColoredHandFollowup::GainLife { coefficient: 2 },
            vec![BLACK_A, WHITE_A, BLACK_B],
        );
        let choice = RevealColoredHandChoice::prepare_or_resolve(
            &mut state,
            &catalog,
            &entry,
            Some(ManaColor::Black),
            ColoredHandFollowup::GainLife { coefficient: 2 },
        )
        .unwrap()
        .unwrap();
        let before = events::tail(&state);

        // Wrong color rejected.
        assert_eq!(
            choice
                .resolve(
                    &mut state,
                    &catalog,
                    &entry,
                    &reveal_selection(&[hand[1]]),
                    CASTER,
                )
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );

        // Duplicate rejected.
        assert_eq!(
            choice
                .resolve(
                    &mut state,
                    &catalog,
                    &entry,
                    &reveal_selection(&[hand[0], hand[0]]),
                    CASTER,
                )
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );

        // Foreign pilot rejected.
        assert_eq!(
            choice
                .resolve(
                    &mut state,
                    &catalog,
                    &entry,
                    &reveal_selection(&[hand[0]]),
                    OPPONENT,
                )
                .unwrap_err()
                .code,
            ErrorCode::ForeignPilot
        );

        // Zero mutation: life unchanged and no reveal event emitted.
        assert_eq!(state.player(CASTER).unwrap().life, 40);
        assert_eq!(events::tail(&state), before);
    }

    #[test]
    fn hidden_info_unrevealed_matching_card_stays_hidden() {
        let (catalog, mut state, entry, hand, _creature) = setup_board(
            ManaColor::White,
            ColoredHandFollowup::GainLife { coefficient: 2 },
            vec![WHITE_A, WHITE_B, RED_A],
        );
        let choice = RevealColoredHandChoice::prepare_or_resolve(
            &mut state,
            &catalog,
            &entry,
            Some(ManaColor::White),
            ColoredHandFollowup::GainLife { coefficient: 2 },
        )
        .unwrap()
        .unwrap();
        let before = events::tail(&state);
        // Only reveal WHITE_A; WHITE_B (also matching!) and RED_A must stay hidden.
        choice
            .resolve(
                &mut state,
                &catalog,
                &entry,
                &reveal_selection(&[hand[0]]),
                CASTER,
            )
            .unwrap();
        assert_eq!(state.player(CASTER).unwrap().life, 42);
        let revealed: Vec<_> = events::events_after(&state, before)
            .iter()
            .filter_map(|row| match &row.kind {
                EventKind::HandRevealed { contents, .. } => Some(contents.clone()),
                _ => None,
            })
            .collect();
        assert_eq!(revealed.len(), 1);
        assert_eq!(revealed[0].len(), 1);
        assert_eq!(revealed[0][0].object, hand[0]);
        assert!(!revealed[0].iter().any(|f| f.object == hand[1] || f.object == hand[2]));
    }
}
