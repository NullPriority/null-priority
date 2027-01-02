use std::collections::{BTreeMap, BTreeSet};
use std::io;
use serde_json::value::RawValue;
use crate::{VerifiedCheckpoint, native_record_state::malformed};

pub(crate) use null_priority_record_codec::native_record::admission::*;
pub(crate) use null_priority_record_cohort1::{
    CohortOneAdmission, abilities, casting, characteristics, combat, entry, events,
    identities, mana, registration, schedule,
};

pub(crate) use null_priority_record_combat::AdmittedBattlefield;

pub(crate) mod continuations;

/// Complete strict read/validate snapshot across all 10 Cohort 1 admission
/// modules and all 13 Cohort 2 continuation modules.
#[allow(dead_code)]
pub(crate) struct FullRecordAdmission {
    pub(crate) cohort1: CohortOneAdmission,
    pub(crate) opening: continuations::opening::read::AdmittedOpening,
    pub(crate) turns: continuations::turns::read::TurnsAdmissionInput,
    pub(crate) priority: continuations::priority::read::AdmittedPriorityFields,
    pub(crate) players: continuations::players::read::AdmittedPlayersState,
    pub(crate) stack: continuations::stack::read::StackContinuationInput,
    pub(crate) decisions: continuations::decisions::read::AdmittedDecisionEnvelope,
    pub(crate) triggers: continuations::triggers::read::TriggersAdmissionInput,
    pub(crate) battlefield: AdmittedBattlefield,
    pub(crate) conditions: continuations::conditions::read::ConditionsAdmission,
    pub(crate) attack: continuations::attack::read::AttackContinuationInput,
    pub(crate) combat_damage:
        continuations::combat_damage::read::CombatDamageContinuationInput,
    pub(crate) history: continuations::history::read::HistoryAdmissionInput,
    pub(crate) yield_policies:
        BTreeMap<String, continuations::yield_policy::read::ParsedYieldPolicy>,
}

impl FullRecordAdmission {
    #[allow(dead_code)]
    pub(crate) fn battlefield_admission(
        &self,
    ) -> continuations::battlefield::read::BattlefieldAdmission<'_> {
        self.battlefield
            .as_battlefield(&self.cohort1.characteristics)
    }
}

/// Run all 10 Cohort 1 admission validators and all 13 Cohort 2 continuation
/// validators in dependency order over `verified` with zero silent fallbacks.
///
/// Cross-cohort consistency checks enforce that `config` has unique keys,
/// `opening.turn_order` and `turns.turn_order` match `schedule.turn_order`,
/// `opening.mulligan_bottom_on_keep_version` matches `schedule.config_markers`,
/// `players` matches `schedule` liveness/elimination/departed-life rosters, and
/// `registration` commander/pairing seats exist in `players`. Borrowed
/// `characteristics` data feeds directly into `battlefield` and `conditions`,
/// and `players.in_game` feeds directly into `priority` without re-parsing.
#[allow(dead_code)]
pub(crate) fn admit_full_record_snapshot(
    verified: &VerifiedCheckpoint,
    manifest_format: Option<&BTreeMap<String, Box<RawValue>>>,
) -> io::Result<FullRecordAdmission> {
    let config_raw = read_checkpoint_object(verified, "config")?;
    let config_raw_value = verified.state_member("config");

    // Cohort 1 (10 admission modules)
    let registration = registration::read::read_registration(verified, manifest_format)?;
    let identities = identities::read::read_identities(verified, manifest_format)?;
    let mana = mana::read::read_mana(verified, &config_raw, manifest_format)?;
    let casting = casting::read::read_casting(verified, config_raw_value, manifest_format)?;
    let characteristics =
        characteristics::read::read_characteristics(verified, manifest_format)?;
    let combat = combat::read::read_combat(verified, &config_raw, manifest_format)?;
    let events = events::read::read_events(verified, manifest_format)?;
    let entry = entry::read::read_entry(verified, manifest_format)?;
    let abilities = abilities::read::read_abilities(verified, &config_raw, manifest_format)?;
    let schedule = schedule::read::read_schedule(verified, &config_raw, manifest_format)?;

    // Cohort 2 (13 continuation modules)
    let opening = continuations::opening::read::read_opening(verified)?;
    if opening.turn_order != schedule.turn_order {
        return Err(malformed("state.turn_order"));
    }
    let schedule_bottom_version = match schedule.config_markers.mulligan_bottom_on_keep {
        schedule::read::BinaryVersion::Absent => None,
        schedule::read::BinaryVersion::V1 => Some(1),
    };
    if opening.mulligan_bottom_on_keep_version != schedule_bottom_version {
        return Err(malformed("config.mulligan_bottom_on_keep_version"));
    }
    let turns = continuations::turns::read::read_turns(verified)?;
    if turns.turn_order != schedule.turn_order {
        return Err(malformed("state.turn_order"));
    }
    let players = continuations::players::read::read_players_state(verified)?;
    if opening.players.len() != players.players.len()
        || !opening
            .players
            .keys()
            .all(|seat| players.players.contains_key(seat))
    {
        return Err(malformed("state.players"));
    }
    if players.departed_life != schedule.departed_life {
        return Err(malformed("state.departed_life"));
    }
    if let Some(ref eliminated) = players.eliminated_players
        && eliminated != &schedule.eliminated_players
    {
        return Err(malformed("state.eliminated_players"));
    }
    for seat in registration.commander_oracle_ids.keys() {
        if !players.players.contains_key(seat) {
            return Err(malformed(&format!("state.commander_oracle_ids.{seat}")));
        }
    }
    for seat in registration.commander_pairings.keys() {
        if !players.players.contains_key(seat) {
            return Err(malformed(&format!("state.players.{seat}.commander_pairing")));
        }
    }
    let players_in_game: BTreeMap<String, bool> = players
        .players
        .iter()
        .map(|(seat, resources)| (seat.clone(), resources.in_game))
        .collect();
    let priority = continuations::priority::read::read_priority_fields(
        verified,
        &turns.turn_order,
        &players_in_game,
    )?;
    let stack = continuations::stack::read::read_stack_continuation(verified, &turns.turn_order)?;
    let decisions = continuations::decisions::read::read_decisions(verified, &turns.turn_order)?;
    let triggers = continuations::triggers::read::read_triggers(verified)?;
    let battlefield = {
        let admitted =
            continuations::battlefield::read::read_battlefield(verified, &characteristics)?;
        AdmittedBattlefield::from_borrowed(admitted)
    };
    let conditions = continuations::conditions::read::read_conditions(
        verified,
        &characteristics.counter_timestamps,
    )?;
    let attack = continuations::attack::read::read_attack_continuation(verified)?;
    let combat_damage =
        continuations::combat_damage::read::read_combat_damage_continuation(verified)?;
    let history = continuations::history::read::read_history(verified)?;
    let yield_policies =
        continuations::yield_policy::read::read_all_yield_policies(verified, &turns.turn_order)?;

    Ok(FullRecordAdmission {
        cohort1: CohortOneAdmission {
            registration,
            identities,
            mana,
            casting,
            characteristics,
            combat,
            events,
            entry,
            abilities,
            schedule,
        },
        opening,
        turns,
        priority,
        players,
        stack,
        decisions,
        triggers,
        battlefield,
        conditions,
        attack,
        combat_damage,
        history,
        yield_policies,
    })
}
