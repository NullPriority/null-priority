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

/// Typed reason an empty-table [`QuietRules`] operation failed closed.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum QuietRulesRejection {
    UnknownPrioritySeat { seat: String },
    NonEmptyTable,
    UnsupportedRuleField { field: String },
    AutoPassEnabled,
    UnsupportedSeatConfiguration,
    UnsupportedPhase { phase: String, step: String },
    UnsupportedStep { step: String },
    MissingStateField { field: String },
    InvalidStateText { field: String },
    InvalidStateCounter { field: String },
}

/// Typed `io::ErrorKind::Unsupported` diagnostic for [`QuietRules`].
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct QuietRulesError {
    pub rejection: QuietRulesRejection,
}

impl QuietRulesError {
    pub const fn new(rejection: QuietRulesRejection) -> Self {
        Self { rejection }
    }

    pub fn into_io_error(self) -> io::Error {
        io::Error::new(io::ErrorKind::Unsupported, self)
    }
}

impl fmt::Display for QuietRulesError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match &self.rejection {
            QuietRulesRejection::UnknownPrioritySeat { seat } => {
                write!(f, "No such priority seat '{seat}'")
            }
            QuietRulesRejection::NonEmptyTable => f.write_str(
                "Only an empty live table is represented by the resident prototype",
            ),
            QuietRulesRejection::UnsupportedRuleField { field } => write!(
                f,
                "This record contains a rule outside the empty table profile ('{field}')"
            ),
            QuietRulesRejection::AutoPassEnabled => {
                f.write_str("The resident prototype represents manual priority only")
            }
            QuietRulesRejection::UnsupportedSeatConfiguration => {
                f.write_str("The resident prototype requires ordinary manual seats")
            }
            QuietRulesRejection::UnsupportedPhase { phase, step } => write!(
                f,
                "The saved phase '{phase}/{step}' is outside the represented resident turn"
            ),
            QuietRulesRejection::UnsupportedStep { step } => {
                write!(f, "The upcoming step '{step}' needs more native rules")
            }
            QuietRulesRejection::MissingStateField { field } => {
                write!(f, "Missing required resident state field '{field}'")
            }
            QuietRulesRejection::InvalidStateText { field } => {
                write!(f, "Invalid resident state text field '{field}'")
            }
            QuietRulesRejection::InvalidStateCounter { field } => {
                write!(f, "Invalid resident state counter field '{field}'")
            }
        }
    }
}

impl std::error::Error for QuietRulesError {}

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
    let player = players.get(cursor.seat).ok_or_else(|| {
        unsupported(QuietRulesRejection::UnknownPrioritySeat {
            seat: cursor.seat.to_owned(),
        })
    })?;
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
        step_occurrence: integer(&member, "phase_index")?,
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
        return Err(unsupported(QuietRulesRejection::NonEmptyTable));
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
                return Err(unsupported(QuietRulesRejection::UnsupportedRuleField {
                    field: field.to_owned(),
                }));
            }
        }
    }
    let config = value(&member, "config")?;
    if config["auto_pass_empty_priority"].as_bool() != Some(false) {
        return Err(unsupported(QuietRulesRejection::AutoPassEnabled));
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
            QuietRulesRejection::UnsupportedSeatConfiguration,
        ));
    }
    let phase = text(&member, "phase")?;
    let step = text(&member, "step")?;
    if !matches!(
        (phase.as_str(), step.as_str()),
        ("precombat_main", "main") | ("combat", "beginning_combat")
    ) {
        return Err(unsupported(QuietRulesRejection::UnsupportedPhase {
            phase,
            step,
        }));
    }
    Ok(())
}

fn require_beginning_combat(step: &str) -> io::Result<()> {
    if step != "beginning_combat" {
        return Err(unsupported(QuietRulesRejection::UnsupportedStep {
            step: step.to_owned(),
        }));
    }
    Ok(())
}

fn value<'a>(member: &impl Fn(&str) -> Option<&'a RawValue>, name: &str) -> io::Result<Value> {
    let raw = member(name).ok_or_else(|| {
        unsupported(QuietRulesRejection::MissingStateField {
            field: name.to_owned(),
        })
    })?;
    serde_json::from_str(raw.get()).map_err(io::Error::other)
}

fn text<'a>(member: &impl Fn(&str) -> Option<&'a RawValue>, name: &str) -> io::Result<String> {
    value(member, name)?
        .as_str()
        .map(str::to_owned)
        .ok_or_else(|| {
            unsupported(QuietRulesRejection::InvalidStateText {
                field: name.to_owned(),
            })
        })
}

fn integer<'a>(member: &impl Fn(&str) -> Option<&'a RawValue>, name: &str) -> io::Result<u64> {
    value(member, name)?.as_u64().ok_or_else(|| {
        unsupported(QuietRulesRejection::InvalidStateCounter {
            field: name.to_owned(),
        })
    })
}

fn unsupported(rejection: QuietRulesRejection) -> io::Error {
    QuietRulesError::new(rejection).into_io_error()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn empty_state() -> BTreeMap<&'static str, Box<RawValue>> {
        let mut map = BTreeMap::new();
        map.insert("cards", to_raw_value(&json!({})).unwrap());
        map.insert("stack", to_raw_value(&json!([])).unwrap());
        map.insert("game_over", to_raw_value(&json!(false)).unwrap());
        map.insert(
            "config",
            to_raw_value(&json!({"auto_pass_empty_priority": false})).unwrap(),
        );
        map.insert(
            "players",
            to_raw_value(&json!({
                "p1": {"stats": {}, "yield_policy": {"mode": "none"}, "rad": 0},
                "p2": {"stats": {}, "yield_policy": {"mode": "none"}, "rad": 0}
            }))
            .unwrap(),
        );
        map.insert("phase", to_raw_value(&json!("precombat_main")).unwrap());
        map.insert("step", to_raw_value(&json!("main")).unwrap());
        map
    }

    fn rejection_of(err: io::Error) -> QuietRulesRejection {
        assert_eq!(err.kind(), io::ErrorKind::Unsupported);
        err.get_ref()
            .and_then(|inner| inner.downcast_ref::<QuietRulesError>())
            .expect("quiet_rules error must be typed")
            .rejection
            .clone()
    }

    #[test]
    fn non_empty_registry_error_identifies_full_card_authority() {
        let err = NonEmptyRegistryError {
            semantics_fingerprint: "abc123".to_owned(),
            card_count: 2,
            ability_count: 5,
        };
        let rendered = err.to_string();
        assert!(rendered.contains("abc123"));
        assert!(rendered.contains("card_count=2"));
        assert!(rendered.contains("ability_count=5"));
        assert!(rendered.contains(NonEmptyRegistryError::FULL_CARD_AUTHORITY));
    }

    #[test]
    fn validate_state_accepts_empty_manual_table_and_rejects_rules_typed() {
        let valid = empty_state();
        assert!(validate_state(|k| valid.get(k).map(|v| &**v)).is_ok());

        let mut with_card = empty_state();
        with_card.insert("cards", to_raw_value(&json!({"c1": {}})).unwrap());
        assert_eq!(
            rejection_of(validate_state(|k| with_card.get(k).map(|v| &**v)).unwrap_err()),
            QuietRulesRejection::NonEmptyTable
        );

        let mut with_monarch = empty_state();
        with_monarch.insert("monarch", to_raw_value(&json!("p1")).unwrap());
        assert_eq!(
            rejection_of(validate_state(|k| with_monarch.get(k).map(|v| &**v)).unwrap_err()),
            QuietRulesRejection::UnsupportedRuleField {
                field: "monarch".to_owned()
            }
        );

        let mut auto_pass = empty_state();
        auto_pass.insert(
            "config",
            to_raw_value(&json!({"auto_pass_empty_priority": true})).unwrap(),
        );
        assert_eq!(
            rejection_of(validate_state(|k| auto_pass.get(k).map(|v| &**v)).unwrap_err()),
            QuietRulesRejection::AutoPassEnabled
        );

        let mut controlled = empty_state();
        controlled.insert(
            "players",
            to_raw_value(&json!({
                "p1": {"stats": {"turn_controlled_by": "p2"}},
                "p2": {"stats": {}}
            }))
            .unwrap(),
        );
        assert_eq!(
            rejection_of(validate_state(|k| controlled.get(k).map(|v| &**v)).unwrap_err()),
            QuietRulesRejection::UnsupportedSeatConfiguration
        );

        let mut bad_phase = empty_state();
        bad_phase.insert("phase", to_raw_value(&json!("ending")).unwrap());
        bad_phase.insert("step", to_raw_value(&json!("end")).unwrap());
        assert_eq!(
            rejection_of(validate_state(|k| bad_phase.get(k).map(|v| &**v)).unwrap_err()),
            QuietRulesRejection::UnsupportedPhase {
                phase: "ending".to_owned(),
                step: "end".to_owned()
            }
        );

        assert!(require_beginning_combat("beginning_combat").is_ok());
        assert_eq!(
            rejection_of(require_beginning_combat("declare_attackers").unwrap_err()),
            QuietRulesRejection::UnsupportedStep {
                step: "declare_attackers".to_owned()
            }
        );
    }
}
