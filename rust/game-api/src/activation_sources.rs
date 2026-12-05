//! Source discovery for the current resident activation catalog.
//! Ability-specific authority, costs, and legality are evaluated after this scan.

use crate::{GameRecordDirectory, PreparedCardPrograms, VerifiedCheckpoint};
use serde::{Deserialize, de::DeserializeOwned};
use std::{collections::BTreeMap, io};

const ACTIVATION_ZONES: [&str; 5] = ["battlefield", "hand", "graveyard", "exile", "command"];

#[derive(Deserialize)]
struct Card {
    owner: String,
    controller: String,
    zone: String,
    #[serde(default)]
    phased_out: bool,
}

#[derive(Deserialize)]
struct Player {
    #[serde(default = "in_play")]
    in_game: bool,
    zones: BTreeMap<String, Vec<String>>,
}

fn in_play() -> bool {
    true
}

pub struct ActivationSourceIndex {
    revision: u64,
    state_hash: String,
    candidates: BTreeMap<String, ActivationSources>,
}

pub struct ActivationSources {
    pub controlled_or_owned: Vec<String>,
    pub other_controllers: Vec<String>,
}

impl ActivationSourceIndex {
    /// Open a read-only view for preparation outside a live writer. Verify
    /// that both inputs came from the same committed rules revision.
    pub fn read(record: &GameRecordDirectory, programs: &PreparedCardPrograms) -> io::Result<Self> {
        let checkpoint = record.read_verified_checkpoint()?;
        let manifest = record.read_manifest()?;
        if manifest["semantics_fingerprint"].as_str() != Some(programs.fingerprint())
            || manifest["final_state_hash"].as_str() != Some(checkpoint.state_hash())
        {
            return Err(invalid(
                "The prepared rules and checkpoint no longer identify the same match revision",
            ));
        }
        Self::build(&checkpoint, programs)
    }

    /// Derive source order from the checkpoint. The index belongs to exactly
    /// one committed revision and carries no rules permission on its own.
    pub fn build(
        checkpoint: &VerifiedCheckpoint,
        programs: &PreparedCardPrograms,
    ) -> io::Result<Self> {
        let cards: BTreeMap<String, Card> = read(checkpoint, "cards")?;
        let players: BTreeMap<String, Player> = read(checkpoint, "players")?;
        let turn_order: Vec<String> = read(checkpoint, "turn_order")?;
        let mut active_battlefields = Vec::with_capacity(turn_order.len());
        let mut local = BTreeMap::new();

        for (seat, player) in &players {
            let mut candidates = Vec::new();
            for zone in ACTIVATION_ZONES {
                candidates.extend(in_zone(&cards, player, seat, zone)?);
            }
            local.insert(seat.as_str(), candidates);
        }
        if programs.may_offer_foreign_activation() {
            for seat in &turn_order {
                let player = players
                    .get(seat)
                    .ok_or_else(|| invalid("The turn order refers to an unknown player"))?;
                if player.in_game {
                    active_battlefields.push((seat, in_zone(&cards, player, seat, "battlefield")?));
                }
            }
        }

        let candidates = local
            .into_iter()
            .map(|(seat, controlled_or_owned)| {
                let other_controllers = active_battlefields
                    .iter()
                    .filter(|(controller, _)| controller.as_str() != seat)
                    .flat_map(|(_, sources)| sources.iter().cloned())
                    .collect();
                (
                    seat.to_owned(),
                    ActivationSources {
                        controlled_or_owned,
                        other_controllers,
                    },
                )
            })
            .collect();
        Ok(Self {
            revision: checkpoint.revision(),
            state_hash: checkpoint.state_hash().into(),
            candidates,
        })
    }

    pub fn revision(&self) -> u64 {
        self.revision
    }

    pub fn state_hash(&self) -> &str {
        &self.state_hash
    }

    pub fn for_seat(&self, seat: &str) -> Option<&ActivationSources> {
        self.candidates.get(seat)
    }
}

fn in_zone(
    cards: &BTreeMap<String, Card>,
    player: &Player,
    seat: &str,
    zone: &str,
) -> io::Result<Vec<String>> {
    let ids = player
        .zones
        .get(zone)
        .ok_or_else(|| invalid("Player is missing an activation source zone"))?;
    let mut candidates = Vec::with_capacity(ids.len());
    for id in ids {
        let card = cards
            .get(id)
            .ok_or_else(|| invalid("An activation source is missing from the checkpoint"))?;
        if card.zone != zone {
            return Err(invalid(
                "An activation source disagrees with its checkpoint zone",
            ));
        }
        let eligible = if zone == "battlefield" {
            !card.phased_out && card.controller == seat
        } else {
            card.owner == seat
        };
        if eligible {
            candidates.push(id.clone());
        }
    }
    Ok(candidates)
}

fn read<T: DeserializeOwned>(checkpoint: &VerifiedCheckpoint, name: &str) -> io::Result<T> {
    let raw = checkpoint
        .state_member(name)
        .ok_or_else(|| invalid("A checkpoint is missing an activation source field"))?;
    serde_json::from_str(raw.get()).map_err(io::Error::other)
}

fn invalid(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message)
}
