//! Source discovery for the current resident activation catalog.
//! Ability-specific authority, costs, and legality are evaluated after this scan.

use crate::checkpoint_io::{active, invalid, read_member};
use crate::{GameRecordDirectory, PreparedCardPrograms, VerifiedCheckpoint};
use serde::{Deserialize, de::DeserializeOwned};
use std::{
    collections::{BTreeMap, BTreeSet},
    io,
};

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
    #[serde(default = "active")]
    in_game: bool,
    zones: BTreeMap<String, Vec<String>>,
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
        let mut seen_turn_seats = BTreeSet::new();
        for seat in &turn_order {
            if !seen_turn_seats.insert(seat.as_str()) {
                return Err(invalid("The turn order contains a duplicate player"));
            }
            let player = players
                .get(seat)
                .ok_or_else(|| invalid("The turn order refers to an unknown player"))?;
            if programs.may_offer_foreign_activation() && player.in_game {
                active_battlefields.push((seat, in_zone(&cards, player, seat, "battlefield")?));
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
    let mut seen = BTreeSet::new();
    let mut candidates = Vec::with_capacity(ids.len());
    for id in ids {
        if !seen.insert(id.as_str()) {
            return Err(invalid("A zone contains a duplicate activation source"));
        }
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
    read_member(
        checkpoint,
        name,
        "A checkpoint is missing an activation source field",
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn player_with_zone(in_game: bool, zone: &str, ids: Vec<&str>) -> Player {
        let mut zones = BTreeMap::new();
        zones.insert(
            zone.into(),
            ids.into_iter().map(str::to_owned).collect(),
        );
        Player { in_game, zones }
    }

    #[test]
    fn in_zone_filters_phased_out_controller_and_owner_and_rejects_duplicates() {
        let mut cards = BTreeMap::new();
        cards.insert(
            "c1".into(),
            Card {
                owner: "A".into(),
                controller: "A".into(),
                zone: "battlefield".into(),
                phased_out: false,
            },
        );
        cards.insert(
            "c2".into(),
            Card {
                owner: "A".into(),
                controller: "A".into(),
                zone: "battlefield".into(),
                phased_out: true,
            },
        );
        cards.insert(
            "c3".into(),
            Card {
                owner: "A".into(),
                controller: "B".into(),
                zone: "battlefield".into(),
                phased_out: false,
            },
        );
        cards.insert(
            "h1".into(),
            Card {
                owner: "A".into(),
                controller: "A".into(),
                zone: "hand".into(),
                phased_out: false,
            },
        );
        let p = player_with_zone(true, "battlefield", vec!["c1", "c2", "c3"]);
        assert_eq!(in_zone(&cards, &p, "A", "battlefield").unwrap(), vec!["c1"]);

        let dup = player_with_zone(true, "battlefield", vec!["c1", "c1"]);
        assert!(in_zone(&cards, &dup, "A", "battlefield").is_err());

        let wrong_zone = player_with_zone(true, "battlefield", vec!["h1"]);
        assert!(in_zone(&cards, &wrong_zone, "A", "battlefield").is_err());

        let missing = player_with_zone(true, "battlefield", vec!["missing"]);
        assert!(in_zone(&cards, &missing, "A", "battlefield").is_err());
    }
}
