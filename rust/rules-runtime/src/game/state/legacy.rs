//! Typed one-use restore candidate for an ordinary Game Record v3 boundary.
//!
//! The record adapter proves which legacy fields have a compatible meaning
//! before constructing these values. No raw wire member enters live gameplay.

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use super::{
    CardId, Catalog, CommanderDesignationId, FixtureCard, GameConfig, ManaPool, ObjectKind, SeatId,
    Snapshot, State, StateError, Zone,
};
use crate::game::{
    scheduler::{Direction, PendingDecision, PendingKind, Step, TurnState},
    wire::DecisionId,
};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LegacyObjectIdentity {
    pub object_id: String,
    pub public_ref: String,
    pub commander_designation: Option<String>,
    incarnation: u32,
}

impl LegacyObjectIdentity {
    pub(super) fn incarnation(&self) -> u32 {
        self.incarnation
    }
}

impl super::Card {
    pub fn legacy_identity(&self) -> Option<&LegacyObjectIdentity> {
        self.legacy_identity.as_ref()
    }
}

pub type LegacyCounterLedger = BTreeMap<String, u32>;

pub struct LegacyPriorityPlayer {
    pub label: String,
    pub life: i32,
    pub poison: u32,
    pub energy: u32,
    pub mana: ManaPool,
    pub turns_begun: u64,
    pub last_upkeep_timestamp: u64,
    pub land_plays_remaining: u32,
    pub max_hand_size: usize,
    pub mulligans_taken: u32,
    pub attempted_empty_draw: bool,
    pub commander_casts: LegacyCounterLedger,
    pub commander_damage: LegacyCounterLedger,
}

/// Rows must be supplied in verified owner/zone membership order.
pub struct LegacyPriorityCard {
    pub definition: CardId,
    pub printed_name: String,
    pub historical_object_id: String,
    pub historical_ref: String,
    pub commander_designation: Option<String>,
    pub commander_zone_pending: bool,
    pub owner: SeatId,
    pub controller: SeatId,
    pub zone: Zone,
    pub incarnation: u32,
    pub timestamp: u64,
    pub control_since: u64,
    pub control_timestamp: u64,
    pub entered_on: u64,
    pub tapped: bool,
    pub marked_damage: u32,
    pub deathtouch_damage: bool,
    pub counters: BTreeMap<String, u32>,
    pub known_to: BTreeSet<SeatId>,
    pub revealed_to: BTreeSet<SeatId>,
}

/// A closed priority boundary. Unconverted scheduler variants cannot be put
/// into this constructor, and arbitrary legacy values do not survive it.
pub struct LegacyPriorityCandidate {
    pub game_id: String,
    pub revision: u64,
    pub timestamp: u64,
    pub seed: u64,
    pub config: GameConfig,
    pub players: Vec<LegacyPriorityPlayer>,
    pub cards: Vec<LegacyPriorityCard>,
    pub active: SeatId,
    pub priority: SeatId,
    pub passes: Vec<SeatId>,
    pub decision: u64,
    pub turn: u64,
    pub step: Step,
}

impl LegacyPriorityCandidate {
    pub fn into_native_snapshot(self, catalog: &Catalog) -> Result<Snapshot, StateError> {
        let Self {
            game_id,
            revision,
            timestamp,
            seed,
            config,
            players,
            cards,
            active,
            priority,
            passes,
            decision,
            turn,
            step,
        } = self;
        if turn == 0
            || decision == 0
            || !matches!(
                step,
                Step::PrecombatMain | Step::PostcombatMain | Step::Upkeep | Step::Draw | Step::End
            )
        {
            return Err(StateError::Unsupported(
                "historical decision is outside the ordinary priority import boundary",
            ));
        }
        let mut state = State::empty(
            game_id,
            seed,
            SeatId(0),
            config,
            players
                .iter()
                .map(|player| (player.label.clone(), player.life)),
        )?;
        state.revision = revision;
        state.scheduler.initialized = true;
        state.scheduler.turn = TurnState {
            number: turn,
            active,
            step,
            priority: Some(priority),
            direction: Direction::Forward,
        };
        state.scheduler.passes = passes;
        state.scheduler.next_decision = decision;
        state.scheduler.pending = Some(PendingDecision {
            id: DecisionId(decision),
            issued_revision: Some(revision),
            actor: priority,
            kind: PendingKind::Priority,
        });
        let mut historic_ids = BTreeSet::new();
        let mut historic_refs = BTreeSet::new();
        let mut designations = BTreeMap::new();
        for input in cards {
            if input.historical_object_id.is_empty()
                || !historic_ids.insert(input.historical_object_id.clone())
                || input.historical_ref.is_empty()
                || !historic_refs.insert(input.historical_ref.clone())
                || input.zone == Zone::Stack
            {
                return Err(StateError::InvalidSnapshot(
                    "bad historical object identity or stacked card",
                ));
            }
            if !catalog
                .card(&input.definition)
                .is_some_and(|card| card.name == input.printed_name && !card.token)
            {
                return Err(StateError::Unsupported(
                    "historical object has no matching immutable card definition",
                ));
            }
            let reference = state.insert_card(
                FixtureCard {
                    definition: input.definition,
                    owner: input.owner,
                    controller: input.controller,
                    zone: input.zone,
                    tapped: input.tapped,
                    commander: input.commander_designation.is_some(),
                },
                ObjectKind::Card,
            )?;
            let card = state.object_mut(reference)?;
            if let (Some(historical), Some(native)) = (&input.commander_designation, card.commander)
            {
                if historical.is_empty()
                    || designations.insert(historical.clone(), native).is_some()
                {
                    return Err(StateError::InvalidSnapshot(
                        "bad historical commander designation",
                    ));
                }
            }
            card.legacy_identity = Some(LegacyObjectIdentity {
                object_id: input.historical_object_id,
                public_ref: input.historical_ref,
                commander_designation: input.commander_designation,
                incarnation: input.incarnation,
            });
            card.incarnation = input.incarnation;
            card.timestamp = input.timestamp;
            card.control_since = input.control_since;
            card.control_timestamp = input.control_timestamp;
            card.entered_on = input.entered_on;
            card.marked_damage = input.marked_damage;
            card.deathtouch_damage = input.deathtouch_damage;
            card.counters = input.counters;
            card.known_to = input.known_to;
            card.revealed_to = input.revealed_to;
            card.commander_zone_pending = input.commander_zone_pending;
        }
        state.timestamp = timestamp;
        for (index, historical) in players.into_iter().enumerate() {
            let player = state.player_mut(SeatId(index as u16))?;
            player.mana = historical.mana;
            player.poison = historical.poison;
            player.energy = historical.energy;
            player.turns_begun = historical.turns_begun;
            player.last_turn_started_at = historical.last_upkeep_timestamp;
            player.land_plays_remaining = historical.land_plays_remaining;
            player.max_hand_size = historical.max_hand_size;
            player.mulligans_taken = historical.mulligans_taken;
            player.kept_hand = true;
            player.attempted_empty_draw = historical.attempted_empty_draw;
            player.commander_casts = ledger(&designations, historical.commander_casts)?;
            player.commander_damage = ledger(&designations, historical.commander_damage)?;
        }
        Ok(state.into_snapshot(catalog.fingerprint()))
    }
}

fn ledger(
    designations: &BTreeMap<String, CommanderDesignationId>,
    historic: LegacyCounterLedger,
) -> Result<BTreeMap<CommanderDesignationId, u32>, StateError> {
    historic
        .into_iter()
        .map(|(name, value)| {
            let current = designations.get(&name).ok_or(StateError::Unsupported(
                "historical commander ledger key lacks a physical designation",
            ))?;
            Ok((*current, value))
        })
        .collect()
}
