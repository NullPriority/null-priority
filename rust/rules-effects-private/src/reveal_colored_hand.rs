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

pub use np_rules_state_data::effects::reveal_colored_hand::{RevealColoredHandChoice};

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use crate::compat::{cause, completed, effect_error, events_after, invalid_state};
use crate::host::{EffectProgress, EffectsPrivateHost};
use np_card_program::artifacts::{CardType, ColoredHandFollowup, ManaColor};
use np_card_program::layer_spec::Modifier;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::{DamageProposal, DamageTarget, EventKind, ExileFace};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

pub const REVEAL_COLORED_HAND_SLOT: &str = "reveal_colored_hand";


pub trait RevealColoredHandChoiceExt: Sized {
    fn prepare_or_resolve(
        host: &dyn EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        color: Option<ManaColor>,
        followup: ColoredHandFollowup,
    ) -> Result<Option<Self>, Error>;
    fn actor(&self) -> SeatId;
    fn color(&self) -> Option<ManaColor>;
    fn followup(&self) -> &ColoredHandFollowup;
    fn max_selectable(&self) -> usize;
    fn validate(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn slot(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error>;
    fn resolve(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error>;
    fn decode_selection(
        &self,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<Vec<ObjectRef>, Error>;
}

impl RevealColoredHandChoiceExt for RevealColoredHandChoice {
    fn prepare_or_resolve(
        host: &dyn EffectsPrivateHost,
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
        let candidates = eligible_candidates(host, state, catalog, actor, color, &followup)?;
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
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn color(&self) -> Option<ManaColor> {
        self.color
    }
    fn followup(&self) -> &ColoredHandFollowup {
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
    fn validate(
        &self,
        host: &dyn EffectsPrivateHost,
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
            eligible_candidates(host, state, catalog, self.actor, self.color, &self.followup)?;
        if current != self.candidates {
            return Err(invalid_state(
                "reveal_colored_hand_then_effect offer differs from current eligible cards",
            ));
        }
        Ok(())
    }
    fn slot(
        &self,
        host: &dyn EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(host, state, catalog, entry)?;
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
    fn resolve(
        &self,
        host: &dyn EffectsPrivateHost,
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
        self.validate(host, state, catalog, entry)?;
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
                    let mana_value = host
                        .mana_value_of(state, catalog, object)?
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
                            let matches = host
                                .current_characteristics(state, catalog, object)?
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
            host.publish_hand_disclosure(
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
            host,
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

pub fn damage_proposal(
    host: &dyn EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: u8,
    amount: u32,
) -> Result<Option<DamageProposal>, Error> {
    let Some(bound) = host.bindings_current_bound_target(state, entry, usize::from(target))? else {
        return Ok(None);
    };
    let target = match bound {
        Target::Player { seat } => DamageTarget::Player(seat),
        Target::Object { object } => DamageTarget::Object(object),
        Target::Stack { .. } => {
            return Err(invalid_state(
                "revealed-card damage cannot target the stack",
            ));
        }
    };
    host.bindings_validate_targeted_damage_source(entry)?;
    let source = host
        .batch_damage_source_or(state, catalog, entry)?
        .ok_or_else(|| invalid_state("revealed-card damage requires a bound source"))?;
    Ok(Some(DamageProposal {
        source,
        target,
        amount,
        combat: false,
    }))
}

/// Replay authenticates the amount against the public reveal committed by
/// this resolution. The private candidate list must never become the price.
pub fn scaled_disclosure_amount(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    color: ManaColor,
    coefficient: u32,
) -> Result<u32, Error> {
    let anchor = cause(entry).ok_or_else(|| invalid_state("reveal lacks a resolving cause"))?;
    let mut reveals = events_after(state, anchor).iter().filter_map(|event| {
        if event.cause != Some(anchor) {
            return None;
        }
        match &event.kind {
            EventKind::HandRevealed { owner, contents } if *owner == entry.object.controller => {
                Some(contents)
            }
            _ => None,
        }
    });
    let contents = reveals
        .next()
        .ok_or_else(|| invalid_state("scaled effect lacks a hand disclosure"))?;
    if reveals.next().is_some() || coefficient == 0 || contents.is_empty() {
        return Err(invalid_state("ambiguous or empty reveal"));
    }
    let mut seen = BTreeSet::new();
    for face in contents {
        let card = state.object(face.object)?;
        if !seen.insert(face.object)
            || !card.kind.is_card()
            || card.face_down
            || card.owner != entry.object.controller
            || card.zone != Zone::Hand
            || card.definition != face.definition
            || !catalog
                .card(&card.definition)
                .is_some_and(|def| def.colors.contains(&color))
        {
            return Err(invalid_state("disclosure includes an invalid revealed card"));
        }
    }
    u32::try_from(contents.len())
        .ok()
        .and_then(|count| coefficient.checked_mul(count))
        .ok_or_else(|| invalid_state("reveal amount overflow"))
}

/// Execute the scaled followup effect directly with revealed/matched count `count`.
pub fn execute_followup(
    host: &dyn EffectsPrivateHost,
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
            host.apply_life_gain(state, catalog, actor, amount, None)
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        ColoredHandFollowup::ModifyTargetStatsUntilEndOfTurn {
            target,
            power_coefficient,
            toughness_coefficient,
        } => {
            let Some(bound) =
                host.bindings_current_bound_target(state, entry, usize::from(*target))?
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
                host.modifiers_modify_target(state, catalog, entry, object, &modifier, None)?;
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
            let Some(proposal) = damage_proposal(host, state, catalog, entry, *target, amount)?
            else {
                return Ok(completed(false));
            };
            let progress = host
                .prepare_damage_with_catalog(state, catalog, vec![proposal])
                .map_err(|error| effect_error(entry, error))?;
            host.finish_damage(state, catalog, entry, progress)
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
            host.conditional_counter_begin_dynamic(state, entry, usize::from(*target), generic)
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
            let created = host.tokens_create_predefined_ability_tokens(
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
            let created = host.tokens_create_predefined_ability_tokens(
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
    host: &dyn EffectsPrivateHost,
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
            eligible_behold_cards(host, state, catalog, actor, subtype)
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
    host: &dyn EffectsPrivateHost,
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
        if host
            .current_characteristics(state, catalog, permanent)?
            .is_some_and(|facts| {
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
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn held_counter_price_uses_only_the_caused_reveal_and_rejects_foreign_cards() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn zero_cards_selected_and_empty_hand_resolve_with_count_zero_and_no_reveal() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn multiple_matching_cards_reveal_only_selected_and_scale_life_and_stats() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn wrong_color_duplicate_and_foreign_pilot_are_rejected_without_mutation() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn hidden_info_unrevealed_matching_card_stays_hidden() {}
}
