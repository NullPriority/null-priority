//! Restore the rule-facing priority window from a verified game checkpoint.

use crate::VerifiedCheckpoint;
use _quorune_rules_native::priority::{PriorityPassError, PriorityRound, PriorityTransition};
use serde::{Deserialize, de::DeserializeOwned};
use serde_json::value::RawValue;
use std::collections::BTreeMap;
use std::io;

#[derive(Clone)]
pub struct PriorityWindow {
    round: PriorityRound,
    turn_order: Vec<String>,
    active_seats: Vec<String>,
    pools: BTreeMap<String, [u64; 6]>,
    stack_waiting: bool,
}

#[derive(Deserialize)]
struct PlayerStatus {
    #[serde(default = "active")]
    in_game: bool,
    #[serde(default)]
    mana_pool: Option<serde_json::Value>,
}

fn active() -> bool {
    true
}

impl PriorityWindow {
    pub fn from_checkpoint(checkpoint: &VerifiedCheckpoint) -> io::Result<Self> {
        let turn_order: Vec<String> = member(checkpoint, "turn_order")?;
        let players: BTreeMap<String, PlayerStatus> = member(checkpoint, "players")?;
        let mut active_seats = Vec::with_capacity(turn_order.len());
        let mut pools = BTreeMap::new();
        for seat in &turn_order {
            let status = players
                .get(seat)
                .ok_or_else(|| invalid("Checkpoint turn order names an unknown seat"))?;
            if status.in_game {
                let pool = crate::step_mana::normalize_pool(status.mana_pool.as_ref())?;
                pools.insert(seat.clone(), pool.map(|amount| amount as u64));
                active_seats.push(seat.clone());
            }
        }
        let current = checkpoint
            .state_member("priority_player")
            .map(|value| serde_json::from_str(value.get()))
            .transpose()
            .map_err(|_| invalid("Invalid checkpoint priority seat"))?
            .flatten();
        let passes = checkpoint
            .state_member("priority_passes")
            .map(|value| serde_json::from_str(value.get()))
            .transpose()
            .map_err(|_| invalid("Invalid checkpoint priority passes"))?
            .unwrap_or_default();
        let stack = checkpoint
            .state_member("stack")
            .ok_or_else(|| invalid("Checkpoint has no stack"))?;
        let stack: Vec<&RawValue> =
            serde_json::from_str(stack.get()).map_err(|_| invalid("Invalid checkpoint stack"))?;
        Ok(Self {
            round: PriorityRound::new(current, passes),
            turn_order,
            active_seats,
            pools,
            stack_waiting: !stack.is_empty(),
        })
    }

    pub fn round(&self) -> &PriorityRound {
        &self.round
    }

    pub(crate) fn stack_waiting(&self) -> bool {
        self.stack_waiting
    }

    pub fn pass(
        &mut self,
        actor: &str,
        automatic: bool,
    ) -> Result<PriorityTransition, PriorityPassError> {
        let pool = self.pools.get(actor).ok_or(PriorityPassError::InvalidSeat)?;
        self.round.pass_with_mana(
            actor,
            &self.turn_order,
            &self.active_seats,
            self.stack_waiting,
            automatic,
            *pool,
        )
    }
}

fn member<T: DeserializeOwned>(checkpoint: &VerifiedCheckpoint, name: &str) -> io::Result<T> {
    checkpoint
        .state_member(name)
        .and_then(|value| serde_json::from_str(value.get()).ok())
        .ok_or_else(|| invalid("Checkpoint has incomplete priority state"))
}

fn invalid(detail: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, detail)
}
