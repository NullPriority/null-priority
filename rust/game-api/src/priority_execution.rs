//! Restore the rule-facing priority window from a verified game checkpoint.

use crate::VerifiedCheckpoint;
use crate::checkpoint_io::{active, invalid};
use crate::priority_authority::{player_is_live, read_eliminated_players};
use _quorune_rules_native::priority::{PriorityPassError, PriorityRound, PriorityTransition};
use serde::{Deserialize, de::DeserializeOwned};
use serde_json::value::RawValue;
use std::collections::{BTreeMap, BTreeSet};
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

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct DirectionRecord {
    version: u8,
    reversals: i64,
}

/// Rotate the private scheduler view only. Never rewrite the checkpoint roster.
pub(crate) fn scheduler_order(
    mut seats: Vec<String>,
    field: Option<&RawValue>,
) -> io::Result<Vec<String>> {
    let Some(raw) = field else {
        return Ok(seats);
    };
    if seats.is_empty()
        || seats.iter().any(String::is_empty)
        || seats
            .iter()
            .collect::<std::collections::BTreeSet<_>>()
            .len()
            != seats.len()
    {
        return Err(invalid("Invalid turn direction roster"));
    }
    // Reject array-shaped structs, explicit nulls, duplicate and unknown keys.
    if !raw.get().trim_start().starts_with('{') {
        return Err(invalid("Invalid turn direction record"));
    }
    let record: DirectionRecord =
        serde_json::from_str(raw.get()).map_err(|_| invalid("Invalid turn direction record"))?;
    if record.version != 1 || record.reversals < 1 {
        return Err(invalid("Invalid turn direction revision"));
    }
    if record.reversals % 2 != 0 && seats.len() > 1 {
        seats[1..].reverse();
    }
    Ok(seats)
}

impl PriorityWindow {
    pub fn from_checkpoint(checkpoint: &VerifiedCheckpoint) -> io::Result<Self> {
        let turn_order = scheduler_order(
            member(checkpoint, "turn_order")?,
            checkpoint.state_member("turn_direction"),
        )?;
        let players: BTreeMap<String, PlayerStatus> = member(checkpoint, "players")?;
        if checkpoint.state_member("turn_direction").is_some() {
            let cursor: Option<String> = checkpoint
                .state_member("last_normal_turn_player")
                .map(|row| serde_json::from_str(row.get()))
                .transpose()
                .map_err(|_| invalid("Invalid normal turn cursor"))?
                .flatten();
            if players.len() != turn_order.len()
                || cursor.is_some_and(|seat| !turn_order.contains(&seat))
            {
                return Err(invalid("Turn direction roster does not match checkpoint"));
            }
        }
        let eliminated = read_eliminated_players(checkpoint)?;
        let mut active_seats = Vec::with_capacity(turn_order.len());
        let mut pools = BTreeMap::new();
        for seat in &turn_order {
            let status = players
                .get(seat)
                .ok_or_else(|| invalid("Checkpoint turn order names an unknown seat"))?;
            if player_is_live(seat, status.in_game, &eliminated) {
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
        let passes: Vec<String> = checkpoint
            .state_member("priority_passes")
            .map(|value| serde_json::from_str(value.get()))
            .transpose()
            .map_err(|_| invalid("Invalid checkpoint priority passes"))?
            .unwrap_or_default();
        // Prune seats eliminated mid-round from the saved pass prefix so the
        // surviving live cohort never hangs; preserve duplicates, empty names,
        // and unknown seats so pass() still rejects malformed state.
        let has_duplicate = {
            let mut seen = BTreeSet::new();
            passes.iter().any(|seat| !seen.insert(seat.as_str()))
        };
        let live_passes = if has_duplicate {
            passes
        } else {
            passes
                .into_iter()
                .filter(|seat| !turn_order.contains(seat) || active_seats.contains(seat))
                .collect()
        };
        let stack = checkpoint
            .state_member("stack")
            .ok_or_else(|| invalid("Checkpoint has no stack"))?;
        let stack: Vec<&RawValue> =
            serde_json::from_str(stack.get()).map_err(|_| invalid("Invalid checkpoint stack"))?;
        Ok(Self {
            round: PriorityRound::new(current, live_passes),
            turn_order,
            active_seats,
            pools,
            stack_waiting: !stack.is_empty(),
        })
    }

    pub fn round(&self) -> &PriorityRound {
        &self.round
    }

    pub fn active_seats(&self) -> &[String] {
        &self.active_seats
    }

    /// Return the next live seat in directed turn order starting after `seat`.
    pub fn next_live_after(&self, seat: &str) -> Option<&str> {
        let anchor = self.turn_order.iter().position(|candidate| candidate == seat)?;
        self.turn_order[anchor + 1..]
            .iter()
            .chain(&self.turn_order[..anchor])
            .find(|candidate| self.active_seats.contains(*candidate))
            .map(String::as_str)
    }

    pub(crate) fn stack_waiting(&self) -> bool {
        self.stack_waiting
    }

    pub fn pass(
        &mut self,
        actor: &str,
        automatic: bool,
    ) -> Result<PriorityTransition, PriorityPassError> {
        let pool = self
            .pools
            .get(actor)
            .ok_or(PriorityPassError::InvalidSeat)?;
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::GameRecordDirectory;
    use crate::checkpoint_io::sha256_hex;
    use _quorune_rules_native::priority::PriorityFollowup;
    use serde_json::{Value, json};
    use std::fs;

    fn make_checkpoint(state: Value) -> VerifiedCheckpoint {
        let temp = tempfile::tempdir().unwrap();
        let game = "mp-elim-1";
        let dir = temp.path().join(game);
        fs::create_dir(&dir).unwrap();
        let hash = sha256_hex(&serde_json::to_vec(&state).unwrap());
        let manifest = json!({"schema_version": 3, "game_id": game, "final_state_hash": hash});
        let checkpoint = json!({
            "schema_version": 3,
            "kind": "authoritative-checkpoint",
            "state_hash": hash,
            "state": state,
        });
        fs::write(dir.join("manifest.json"), serde_json::to_vec(&manifest).unwrap()).unwrap();
        fs::write(dir.join("checkpoint.json"), serde_json::to_vec(&checkpoint).unwrap()).unwrap();
        GameRecordDirectory::open(temp.path(), game)
            .unwrap()
            .read_verified_checkpoint()
            .unwrap()
    }

    #[test]
    fn four_player_apnap_round_progresses_and_skips_eliminated_seat() {
        for waiting in [false, true] {
            let state = json!({
                "game_id": "mp-elim-1", "revision": 1, "events": [], "capabilities": {},
                "turn_order": ["A", "B", "C", "D"], "priority_player": "A",
                "players": {"A": {"in_game": true}, "B": {"in_game": false}, "C": {"in_game": true}, "D": {"in_game": true}},
                "priority_passes": [], "stack": if waiting { json!([{"ref": "S1"}]) } else { json!([]) },
                "action_opportunities": [],
            });
            let mut window = PriorityWindow::from_checkpoint(&make_checkpoint(state)).unwrap();
            assert_eq!(window.active_seats(), &["A", "C", "D"]);
            assert_eq!(window.next_live_after("A"), Some("C"));
            assert_eq!(window.pass("B", false), Err(PriorityPassError::InvalidSeat));
            assert_eq!(
                window.pass("A", false).unwrap().followup,
                PriorityFollowup::GivePriority("C".into())
            );
            assert_eq!(
                window.pass("C", false).unwrap().followup,
                PriorityFollowup::GivePriority("D".into())
            );
            let expected = if waiting {
                PriorityFollowup::ResolveStack
            } else {
                PriorityFollowup::AdvanceStep
            };
            assert_eq!(window.pass("D", false).unwrap().followup, expected);
        }
    }

    #[test]
    fn elimination_via_eliminated_players_list_excludes_seat_even_if_in_game_true() {
        let state = json!({
            "game_id": "mp-elim-1", "revision": 1, "events": [], "capabilities": {},
            "turn_order": ["A", "B", "C", "D"], "priority_player": "A",
            "eliminated_players": ["B"],
            "players": {"A": {"in_game": true}, "B": {"in_game": true}, "C": {"in_game": true}, "D": {"in_game": true}},
            "priority_passes": [], "stack": [], "action_opportunities": [],
        });
        let mut window = PriorityWindow::from_checkpoint(&make_checkpoint(state)).unwrap();
        assert_eq!(window.active_seats(), &["A", "C", "D"]);
        assert_eq!(window.pass("B", false), Err(PriorityPassError::InvalidSeat));
        assert_eq!(
            window.pass("A", false).unwrap().followup,
            PriorityFollowup::GivePriority("C".into())
        );
    }

    #[test]
    fn eliminated_seat_in_priority_passes_is_pruned_without_hanging() {
        let state = json!({
            "game_id": "mp-elim-1", "revision": 2, "events": [], "capabilities": {},
            "turn_order": ["A", "B", "C", "D"], "priority_player": "C",
            "players": {"A": {"in_game": true}, "B": {"in_game": false}, "C": {"in_game": true}, "D": {"in_game": true}},
            "priority_passes": ["A", "B"], "stack": [], "action_opportunities": [],
        });
        let mut window = PriorityWindow::from_checkpoint(&make_checkpoint(state)).unwrap();
        assert_eq!(window.round().passes(), &["A"]);
        assert_eq!(
            window.pass("C", false).unwrap().followup,
            PriorityFollowup::GivePriority("D".into())
        );
        assert_eq!(
            window.pass("D", false).unwrap().followup,
            PriorityFollowup::AdvanceStep
        );

        // Two seats eliminated after passing; surviving seat closes cleanly.
        let last_two = json!({
            "game_id": "mp-elim-1", "revision": 3, "events": [], "capabilities": {},
            "turn_order": ["A", "B", "C", "D"], "priority_player": "D",
            "eliminated_players": ["A", "B"],
            "players": {"A": {"in_game": false}, "B": {"in_game": false}, "C": {"in_game": true}, "D": {"in_game": true}},
            "priority_passes": ["A", "B", "C"], "stack": [], "action_opportunities": [],
        });
        let mut window = PriorityWindow::from_checkpoint(&make_checkpoint(last_two)).unwrap();
        assert_eq!(window.round().passes(), &["C"]);
        assert_eq!(
            window.pass("D", false).unwrap().followup,
            PriorityFollowup::AdvanceStep
        );
    }

    #[test]
    fn duplicate_and_unknown_passes_remain_rejected() {
        let dup_state = json!({
            "game_id": "mp-elim-1", "revision": 1, "events": [], "capabilities": {},
            "turn_order": ["A", "B", "C", "D"], "priority_player": "C",
            "players": {"A": {}, "B": {"in_game": false}, "C": {}, "D": {}},
            "priority_passes": ["B", "B"], "stack": [], "action_opportunities": [],
        });
        let mut dup = PriorityWindow::from_checkpoint(&make_checkpoint(dup_state)).unwrap();
        assert_eq!(dup.pass("C", false), Err(PriorityPassError::DuplicatePass));

        let unknown_state = json!({
            "game_id": "mp-elim-1", "revision": 1, "events": [], "capabilities": {},
            "turn_order": ["A", "B", "C", "D"], "priority_player": "C",
            "players": {"A": {}, "B": {}, "C": {}, "D": {}},
            "priority_passes": ["X"], "stack": [], "action_opportunities": [],
        });
        let mut unknown = PriorityWindow::from_checkpoint(&make_checkpoint(unknown_state)).unwrap();
        assert_eq!(unknown.pass("C", false), Err(PriorityPassError::InvalidSeat));
    }

    #[test]
    fn reversed_direction_four_player_elimination_progresses_cleanly() {
        let state = json!({
            "game_id": "mp-elim-1", "revision": 1, "events": [], "capabilities": {},
            "turn_order": ["A", "B", "C", "D"], "priority_player": "A",
            "turn_direction": {"version": 1, "reversals": 1},
            "players": {"A": {}, "B": {}, "C": {"in_game": false}, "D": {}},
            "priority_passes": [], "stack": [], "action_opportunities": [],
        });
        let mut window = PriorityWindow::from_checkpoint(&make_checkpoint(state)).unwrap();
        assert_eq!(window.active_seats(), &["A", "D", "B"]);
        assert_eq!(
            window.pass("A", false).unwrap().followup,
            PriorityFollowup::GivePriority("D".into())
        );
        assert_eq!(
            window.pass("D", false).unwrap().followup,
            PriorityFollowup::GivePriority("B".into())
        );
        assert_eq!(
            window.pass("B", false).unwrap().followup,
            PriorityFollowup::AdvanceStep
        );
    }
}
