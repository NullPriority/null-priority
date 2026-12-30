//! A closed empty-table rules profile for testing resident ownership.
//!
//! This prototype intentionally implements no card or ability rules. Any record
//! with a populated compiled rules registry or non-empty table state is
//! rejected with `io::ErrorKind::Unsupported`; full-card execution lives in
//! `rules-runtime::game::Game`.

use null_priority_game_api::{
    CheckpointDraft, GameEvent, GameRecordDirectory, NativePriorityRules, NativeStepRules,
    PreparedCardPrograms, PreparedPriorityPass, PriorityEpochs, PriorityFrame, PriorityReadCursor,
    PriorityWindowRead, StepRuleContext, StepSkipSource, VerifiedCheckpoint,
};
use serde_json::{
    Value, json,
    value::{RawValue, to_raw_value},
};
use std::{collections::BTreeMap, fmt, io};

/// Typed diagnostic emitted when a Game Record's compiled rules registry is
/// non-empty and therefore outside the empty-table [`QuietRules`] profile.
///
/// Full-card matches must run through `rules-runtime::game::Game` rather than
/// adding stub or synthetic card rules to this resident prototype.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct NonEmptyRegistryError {
    pub semantics_fingerprint: String,
    pub card_count: usize,
    pub ability_count: usize,
}

impl NonEmptyRegistryError {
    pub const FULL_CARD_AUTHORITY: &'static str = "rules-runtime::game::Game";
}

impl fmt::Display for NonEmptyRegistryError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(
            f,
            "QuietRules requires an empty compiled rules registry \
             (card_count=0, ability_count=0), but record semantics '{}' has \
             card_count={}, ability_count={}; route full-card records to {} \
             instead of the empty-table resident prototype",
            self.semantics_fingerprint,
            self.card_count,
            self.ability_count,
            Self::FULL_CARD_AUTHORITY,
        )
    }
}

impl std::error::Error for NonEmptyRegistryError {}

pub struct QuietRules {
    catalog: PreparedCardPrograms,
}

impl QuietRules {
    /// Fail closed unless the record's compiled rules registry contains zero
    /// cards and zero abilities.
    pub fn ensure_empty_catalog(
        catalog: &PreparedCardPrograms,
    ) -> Result<(), NonEmptyRegistryError> {
        let card_count = catalog.card_count();
        let ability_count = catalog.ability_count();
        if card_count == 0 && ability_count == 0 {
            return Ok(());
        }
        Err(NonEmptyRegistryError {
            semantics_fingerprint: catalog.fingerprint().to_owned(),
            card_count,
            ability_count,
        })
    }

    pub fn load(record: &GameRecordDirectory) -> io::Result<Self> {
        let catalog = PreparedCardPrograms::open(record)?;
        Self::ensure_empty_catalog(&catalog)
            .map_err(|error| io::Error::new(io::ErrorKind::Unsupported, error))?;
        Ok(Self { catalog })
    }
}

impl NativePriorityRules for QuietRules {
    fn semantics_fingerprint(&self) -> &str {
        self.catalog.fingerprint()
    }

    fn admit_checkpoint(&self, checkpoint: &VerifiedCheckpoint) -> io::Result<()> {
        validate_state(|key| checkpoint.state_member(key))
    }

    fn read_window(
        &mut self,
        checkpoint: &VerifiedCheckpoint,
        _submitted: &PreparedPriorityPass,
        cursor: PriorityReadCursor<'_>,
    ) -> io::Result<PriorityWindowRead> {
        frame(|key| checkpoint.state_member(key), cursor)
    }

    fn step_owner(&mut self) -> Option<&mut dyn NativeStepRules> {
        Some(self)
    }
}

impl NativeStepRules for QuietRules {
    fn retained_mana(
        &mut self,
        prior: &VerifiedCheckpoint,
    ) -> io::Result<BTreeMap<String, Vec<String>>> {
        validate_state(|key| prior.state_member(key))?;
        Ok(BTreeMap::new())
    }

    fn static_skips(
        &mut self,
        state: &CheckpointDraft<'_>,
        step: &str,
    ) -> io::Result<Vec<StepSkipSource>> {
        validate_state(|key| state.state_member(key))?;
        require_beginning_combat(step)?;
        Ok(Vec::new())
    }

    fn before_entry(
        &mut self,
        state: &mut CheckpointDraft<'_>,
        step: &StepRuleContext,
    ) -> io::Result<Vec<GameEvent>> {
        validate_state(|key| state.state_member(key))?;
        require_beginning_combat(step.step)?;
        Ok(Vec::new())
    }

    fn after_entry(
        &mut self,
        state: &mut CheckpointDraft<'_>,
        step: &StepRuleContext,
    ) -> io::Result<Vec<GameEvent>> {
        validate_state(|key| state.state_member(key))?;
        require_beginning_combat(step.step)?;
        Ok(Vec::new())
    }

    fn read_priority(
        &mut self,
        draft: &CheckpointDraft<'_>,
        cursor: PriorityReadCursor<'_>,
    ) -> io::Result<PriorityWindowRead> {
        frame(|key| draft.state_member(key), cursor)
    }
}

fn frame<'a>(
    member: impl Fn(&str) -> Option<&'a RawValue>,
    cursor: PriorityReadCursor<'_>,
) -> io::Result<PriorityWindowRead> {
    validate_state(&member)?;
    let players = value(&member, "players")?;
    let player = players
        .get(cursor.seat)
        .ok_or_else(|| unsupported("No such priority seat"))?;
    let stats = player
        .get("stats")
        .and_then(|stats| stats.get("decision_optimization"))
        .map(|stats| serde_json::from_value(stats.clone()))
        .transpose()
        .map_err(io::Error::other)?
        .unwrap_or_default();
    let active_player = value(&member, "active_player")?.as_str().map(str::to_owned);
    let phase = text(&member, "phase")?;
    let step = text(&member, "step")?;
    let frame = PriorityFrame {
        seat: cursor.seat.into(),
        revision: cursor.revision,
        event_sequence: cursor.event_sequence,
        opportunity_sequence: cursor.opportunity_sequence,
        turn_sequence: integer(&member, "turn_sequence")?,
        priority_epoch: integer(&member, "priority_epoch")?,
        active_player,
        phase,
        step,
        held: false,
        auto_pass_empty: false,
        manual_main: false,
        special_actions: false,
        shared_rooms: false,
        land_plays_remaining: 0,
        epochs: PriorityEpochs::default(),
        stack: Vec::new(),
        yield_policy: to_raw_value(
            &player
                .get("yield_policy")
                .cloned()
                .unwrap_or(json!({"mode":"none"})),
        )
        .map_err(io::Error::other)?,
        optimization: stats,
    };
    let offers =
        to_raw_value(&json!({"actions":[{"id":"pass","action":"pass","label":"Pass priority"}]}))
            .map_err(io::Error::other)?;
    Ok(PriorityWindowRead {
        frame,
        offers,
        controller: None,
    })
}

fn validate_state<'a>(member: impl Fn(&str) -> Option<&'a RawValue>) -> io::Result<()> {
    if !value(&member, "cards")?
        .as_object()
        .is_some_and(|cards| cards.is_empty())
        || !value(&member, "stack")?
            .as_array()
            .is_some_and(|stack| stack.is_empty())
        || member("game_over").is_some_and(|raw| raw.get() != "false")
    {
        return Err(unsupported(
            "Only an empty live table is represented by the resident prototype",
        ));
    }
    for field in [
        "pending_trigger_batches",
        "delayed_triggers",
        "continuous_effects",
        "annotations",
        "scheduled_turn_skips",
        "extra_turns",
        "additional_beginning_phases",
        "additional_end_steps",
        "main_phase_extra_combats",
        "main_phase_combat_schedule",
        "extra_combat_phases",
        "post_resolution_priority_seat",
        "priority_concession_resume_from",
        "monarch",
        "initiative",
        "mandatory_linked_loop",
    ] {
        if let Some(raw) = member(field) {
            let value: Value = serde_json::from_str(raw.get()).map_err(io::Error::other)?;
            if !(value.is_null() || value == 0 || value.as_array().is_some_and(Vec::is_empty)) {
                return Err(unsupported(
                    "This record contains a rule outside the empty table profile",
                ));
            }
        }
    }
    let config = value(&member, "config")?;
    if config["auto_pass_empty_priority"].as_bool() != Some(false) {
        return Err(unsupported(
            "The resident prototype represents manual priority only",
        ));
    }
    let players = value(&member, "players")?;
    if players.as_object().is_none_or(|seats| {
        seats.len() < 2
            || seats.values().any(|player| {
                player["stats"].get("turn_controlled_by").is_some()
                    || player["stats"].get("current_turn_control_grants").is_some()
                    || player
                        .get("yield_policy")
                        .is_some_and(|policy| policy["mode"] != "none")
                    || player.get("rad").is_some_and(|count| count != 0)
            })
    }) {
        return Err(unsupported(
            "The resident prototype requires ordinary manual seats",
        ));
    }
    let phase = text(&member, "phase")?;
    let step = text(&member, "step")?;
    if !matches!(
        (phase.as_str(), step.as_str()),
        ("precombat_main", "main") | ("combat", "beginning_combat")
    ) {
        return Err(unsupported(
            "The saved phase is outside the represented resident turn",
        ));
    }
    Ok(())
}

fn require_beginning_combat(step: &str) -> io::Result<()> {
    if step != "beginning_combat" {
        return Err(unsupported("The upcoming step needs more native rules"));
    }
    Ok(())
}

fn value<'a>(member: &impl Fn(&str) -> Option<&'a RawValue>, name: &str) -> io::Result<Value> {
    let raw = member(name).ok_or_else(|| unsupported("Missing required resident state"))?;
    serde_json::from_str(raw.get()).map_err(io::Error::other)
}

fn text<'a>(member: &impl Fn(&str) -> Option<&'a RawValue>, name: &str) -> io::Result<String> {
    value(member, name)?
        .as_str()
        .map(str::to_owned)
        .ok_or_else(|| unsupported("Invalid resident state text"))
}

fn integer<'a>(member: &impl Fn(&str) -> Option<&'a RawValue>, name: &str) -> io::Result<u64> {
    value(member, name)?
        .as_u64()
        .ok_or_else(|| unsupported("Invalid resident state counter"))
}

fn unsupported(detail: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::Unsupported, detail)
}
