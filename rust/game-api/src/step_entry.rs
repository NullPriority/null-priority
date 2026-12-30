//! Prepare the selected step after a priority round ends.

use crate::checkpoint_io::{
    active, invalid, read_draft_field, read_draft_optional as optional, unsupported,
};
use crate::turn_step_contract::TURN_STEPS;
use crate::{CheckpointDraft, GameEvent, TurnAdvancePlan, TurnAdvanceState, VerifiedCheckpoint};
use serde::{Deserialize, Serialize, de::DeserializeOwned};
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    io,
};

#[derive(Clone, Copy, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
enum Boundary {
    Turn,
    Main,
    Combat,
    Untap,
    Upkeep,
    Draw,
}

impl Boundary {
    fn for_step(step: &str) -> Option<Self> {
        match step {
            "beginning_combat" => Some(Self::Combat),
            "untap" => Some(Self::Untap),
            "upkeep" => Some(Self::Upkeep),
            "draw" => Some(Self::Draw),
            "main" => Some(Self::Main),
            _ => None,
        }
    }

    fn name(self) -> &'static str {
        match self {
            Self::Turn => "turn",
            Self::Main => "main",
            Self::Combat => "combat",
            Self::Untap => "untap",
            Self::Upkeep => "upkeep",
            Self::Draw => "draw",
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
enum Scope {
    Next,
    ThisTurn,
    AllOfNextTurn,
    AllOfThisTurn,
}

impl Scope {
    fn name(self) -> &'static str {
        match self {
            Self::Next => "next",
            Self::ThisTurn => "this_turn",
            Self::AllOfNextTurn => "all_of_next_turn",
            Self::AllOfThisTurn => "all_of_this_turn",
        }
    }
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct SkipGrant {
    grant_id: String,
    player: String,
    spec: SkipSpec,
    #[serde(deserialize_with = "declared_turn_binding")]
    turn_sequence: Option<u64>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct SkipSpec {
    boundary: Boundary,
    scope: Scope,
    count: u64,
}

/// An applicable static component already resolved by the native rules read.
#[derive(Deserialize)]
pub struct StepSkipSource {
    pub logical_object_id: String,
    pub reference: String,
    pub program_key: String,
    pub handler_index: usize,
}

#[derive(Serialize, PartialEq, Eq)]
pub struct StepSkipChoice {
    pub id: String,
    pub label: String,
    pub source: String,
    pub decline: bool,
}

pub enum StepEntryPreparation {
    ResumeTurnEnd,
    ChooseSkip {
        chooser: String,
        event_id: String,
        options: Vec<StepSkipChoice>,
    },
    Skipped {
        events: Vec<GameEvent>,
    },
    Enter(StepIdentity),
}

impl StepEntryPreparation {
    /// Recheck the entire live offer, including the occurrence, before taking
    /// a repeated skip. The authenticated command owner supplies the selection.
    pub fn resume_skip(
        &self,
        before: &VerifiedCheckpoint,
        draft: &mut CheckpointDraft<'_>,
        static_skips: &[StepSkipSource],
        selection: &str,
    ) -> io::Result<Self> {
        let Self::ChooseSkip { .. } = self else {
            return Err(invalid("Expected a held step skip choice"));
        };
        prepare_with_offer(before, draft, static_skips, Some(selection), Some(self))
    }
}

pub struct StepIdentity {
    pub phase: &'static str,
    pub step: &'static str,
    pub active_player: String,
    phase_index: usize,
    checkpoint_hash: String,
}

pub struct EnteredStep(StepIdentity);

/// Read the next scheduled step for the caller's static rules query.
pub fn step_entry_target(draft: &CheckpointDraft<'_>) -> io::Result<(&'static str, &'static str)> {
    let phase_index = field::<usize>(draft, "phase_index")?;
    TURN_STEPS
        .get(phase_index)
        .copied()
        .ok_or_else(|| invalid("Invalid turn-step index"))
}

impl StepIdentity {
    /// Set phase and step before expiration and forecast owners act on entry.
    pub fn apply(self, draft: &mut CheckpointDraft<'_>) -> io::Result<EnteredStep> {
        self.verify(draft)?;
        let inserted = (self.phase, self.step) == ("postcombat_main", "main")
            && TurnAdvanceState::read_draft(draft)?.starts_inserted_main();
        if inserted {
            let count: u64 = optional(draft, "inserted_main_phase_count")?.unwrap_or_default();
            let count = count
                .checked_add(1)
                .ok_or_else(|| invalid("Inserted main count overflow"))?;
            draft.set("inserted_main_phase_count", &count)?;
        }
        draft.set("phase", &self.phase)?;
        draft.set("step", &self.step)?;
        if self.step == "cleanup" {
            draft.remove("additional_end_steps")?;
        }
        Ok(EnteredStep(self))
    }

    fn finish(self, draft: &mut CheckpointDraft<'_>) -> io::Result<GameEvent> {
        self.verify(draft)?;
        if field::<String>(draft, "phase")? != self.phase
            || field::<String>(draft, "step")? != self.step
        {
            return Err(invalid("The step identity was not applied"));
        }
        let turn: u64 = field(draft, "turn_sequence")?;
        let mut details = json!({});
        if self.step == "end_step"
            && let Some(queue) = optional::<EndStepPosition>(draft, "additional_end_steps")?
        {
            let insertion_id = queue
                .entered
                .last()
                .ok_or_else(|| invalid("An extra end-step has no current instance"))?;
            if queue.turn_sequence != turn {
                return Err(invalid("The end-step instance belongs to another turn"));
            }
            details["end_step_instance"] = json!({"turn_sequence":turn,"ordinal":queue.entered.len(),"insertion_id":insertion_id});
        }
        if self.phase == "beginning"
            && let Some(anchor) =
                TurnAdvanceState::read_draft(draft)?.inserted_beginning_anchor()?
        {
            let counter = bump_ref_counter(draft, "P", "Phase sequence overflow")?;
            details = json!({"inserted_beginning":format!("P{counter}"),"after":anchor});
        }
        let event = boundary_event(
            draft,
            "step.begin",
            format!("{turn}:{}/{}.", self.phase, self.step),
            None,
            details,
            0,
            Vec::new(),
        )?;
        if self.step == "beginning_combat" {
            let seats: Vec<String> = field(draft, "turn_order")?;
            let players: BTreeMap<String, Player> = field(draft, "players")?;
            let eliminated: BTreeSet<String> =
                optional(draft, "eliminated_players")?.unwrap_or_default();
            let defending_players = seats
                .into_iter()
                .filter(|seat| {
                    seat != &self.active_player
                        && !eliminated.contains(seat)
                        && players.get(seat).is_some_and(|player| player.in_game)
                })
                .collect();
            let counter = bump_ref_counter(draft, "CD", "Combat sequence counter overflow")?;
            let previous = draft
                .state_member("combat")
                .ok_or_else(|| invalid("Missing combat checkpoint"))?;
            let combat = crate::combat_end::fresh_combat(
                previous,
                Some(format!("CD{counter}")),
                defending_players,
            )?;
            draft.set("combat", &combat)?;
        }
        draft.set("priority_player", &Value::Null)?;
        draft.set("priority_passes", &Vec::<String>::new())?;
        draft.set("event_sequence", &event.id)?;
        Ok(event)
    }

    fn verify(&self, draft: &CheckpointDraft<'_>) -> io::Result<()> {
        if self.checkpoint_hash != draft.base_state_hash()
            || self.phase_index != field::<usize>(draft, "phase_index")?
            || TURN_STEPS.get(self.phase_index) != Some(&(self.phase, self.step))
            || self.active_player != field::<String>(draft, "active_player")?
        {
            return Err(invalid("The step entry is stale"));
        }
        Ok(())
    }
}

impl EnteredStep {
    /// Log step entry after expiry effects and initialize combat when due.
    /// The turn owner performs the new step's rules actions after this event.
    pub fn finish(self, draft: &mut CheckpointDraft<'_>) -> io::Result<GameEvent> {
        self.0.finish(draft)
    }
}

#[derive(Deserialize)]
struct EndStepPosition {
    turn_sequence: u64,
    entered: Vec<u64>,
}

/// Apply a skip to the command draft, or prepare a replacement choice or
/// an entry. A skipped step does not clear the mana pool a second time.
pub fn prepare_step_entry(
    before: &VerifiedCheckpoint,
    draft: &mut CheckpointDraft<'_>,
    static_skips: &[StepSkipSource],
    selection: Option<&str>,
) -> io::Result<StepEntryPreparation> {
    prepare_with_offer(before, draft, static_skips, selection, None)
}

fn prepare_with_offer(
    before: &VerifiedCheckpoint,
    draft: &mut CheckpointDraft<'_>,
    static_skips: &[StepSkipSource],
    selection: Option<&str>,
    held: Option<&StepEntryPreparation>,
) -> io::Result<StepEntryPreparation> {
    if before.state_hash() != draft.base_state_hash() {
        return Err(invalid("Step entry belongs to another checkpoint"));
    }
    let annotations: Vec<Value> = optional(draft, "annotations")?.unwrap_or_default();
    if annotations
        .iter()
        .any(|row| row["kind"] == "end_turn_cleanup_pending")
    {
        if held.is_some() {
            return Err(invalid("The pending turn end supersedes the skip offer"));
        }
        return Ok(StepEntryPreparation::ResumeTurnEnd);
    }
    let phase_index: usize = field(draft, "phase_index")?;
    let (phase, step) = step_entry_target(draft)?;
    let active: String = field(draft, "active_player")?;
    let seats: BTreeMap<String, Player> = field(draft, "players")?;
    let eliminated: BTreeSet<String> = optional(draft, "eliminated_players")?.unwrap_or_default();
    let player = seats
        .get(&active)
        .ok_or_else(|| invalid("A turn names an unknown active player"))?;
    if player.in_game && eliminated.contains(&active) {
        return Err(invalid("Eliminated player is still marked in_game"));
    }
    let turn: u64 = field(draft, "turn_sequence")?;
    let mut grants: Vec<SkipGrant> = optional(draft, "scheduled_turn_skips")?.unwrap_or_default();
    validate_grants(&grants, &seats, &active, turn)?;
    if annotations
        .iter()
        .any(|row| row["kind"] == "turn.insert_steps")
    {
        // Validate the live anchor before offering any replacement.
        TurnAdvanceState::read_draft(draft)?.inserted_beginning_anchor()?;
    }
    if grants
        .iter()
        .any(|grant| grant.spec.scope == Scope::AllOfThisTurn)
        && annotations
            .iter()
            .any(|row| row["kind"] == "turn.skip.then_lose_life")
    {
        return Err(unsupported(
            "Skip followups require their delayed action owner",
        ));
    }
    let boundary = Boundary::for_step(step);
    if !static_skips.is_empty()
        && (!player.in_game
            || !matches!(
                boundary,
                Some(Boundary::Untap | Boundary::Upkeep | Boundary::Draw)
            ))
    {
        return Err(invalid("Static skip inputs do not match the active step"));
    }
    let scheduled: Vec<(usize, &SkipGrant)> = grants
        .iter()
        .enumerate()
        .filter(|(_, grant)| {
            player.in_game
                && grant.player == active
                && Some(grant.spec.boundary) == boundary
                && (grant.spec.scope == Scope::Next || grant.turn_sequence == Some(turn))
        })
        .collect();
    if scheduled.is_empty() {
        if selection.is_some() {
            return Err(invalid("Scheduled skip choice is no longer applicable"));
        }
        if static_skips.is_empty() {
            return Ok(StepEntryPreparation::Enter(StepIdentity {
                phase,
                step,
                active_player: active,
                phase_index,
                checkpoint_hash: before.state_hash().into(),
            }));
        }
        apply_skipped_step(draft)?;
        return Ok(StepEntryPreparation::Skipped { events: Vec::new() });
    }

    let boundary = boundary.expect("the grant identifies a step");
    let repeating = scheduled
        .iter()
        .any(|(_, grant)| grant.spec.scope == Scope::AllOfThisTurn);
    let mut options = BTreeMap::new();
    for (index, grant) in scheduled {
        options.insert(
            grant.grant_id.clone(),
            (
                Some(index),
                StepSkipChoice {
                    id: grant.grant_id.clone(),
                    label: format!(
                        "Scheduled {} skip ({})",
                        boundary.name(),
                        grant.spec.scope.name()
                    ),
                    source: grant.grant_id.clone(),
                    decline: false,
                },
            ),
        );
    }
    for effect in static_skips {
        if [
            &effect.logical_object_id,
            &effect.program_key,
            &effect.reference,
        ]
        .into_iter()
        .any(String::is_empty)
        {
            return Err(invalid("A static step skip needs its source identity"));
        }
        let id = format!(
            "static-skip:{}:{}:{}",
            effect.logical_object_id, effect.program_key, effect.handler_index
        );
        let label = format!("{} — static {} skip", effect.reference, boundary.name());
        if options
            .insert(
                id.clone(),
                (
                    None,
                    StepSkipChoice {
                        id,
                        label,
                        source: effect.reference.clone(),
                        decline: false,
                    },
                ),
            )
            .is_some()
        {
            return Err(invalid("Repeated step skip effect"));
        }
    }
    let mut event_id = format!("turn-boundary:{turn}:{phase_index}");
    if repeating {
        // Only events committed to this command draft can supply a cursor.
        // An untrusted checkpoint's ephemeral event rows are never authority.
        let previous = draft
            .last_step_skip
            .filter(|(seq, _)| *seq == turn)
            .map_or(0, |(_, id)| id);
        event_id.push_str(&format!(":after:{previous}"));
    }
    if let Some(StepEntryPreparation::ChooseSkip {
        chooser,
        event_id: original,
        options: offered,
    }) = held
    {
        if chooser != &active
            || original != &event_id
            || !offered
                .iter()
                .eq(options.values().map(|(_, option)| option))
        {
            return Err(invalid("The scheduled step skip offer changed"));
        }
    } else if repeating && selection.is_some() {
        return Err(invalid("A repeating skip requires its original offer"));
    }
    let (grant_index, choice) = match (selection, options.len()) {
        (None, 1) => options.into_values().next().expect("single skip"),
        (Some(_), 1) => return Err(invalid("Replacement selection contains unused choices")),
        (None, _) => {
            return Ok(StepEntryPreparation::ChooseSkip {
                chooser: active,
                event_id,
                options: options.into_values().map(|(_, option)| option).collect(),
            });
        }
        (Some(selected), _) => options
            .remove(selected)
            .ok_or_else(|| invalid("The step skip selection is stale"))?,
    };
    let event = boundary_event(
        draft,
        "turn.skip.applied",
        format!("{active} skipped {}.", boundary.name()),
        Some(active.clone()),
        json!({"boundary":boundary.name(),"effect":choice.id}),
        2,
        vec![active],
    )?;
    let history = if boundary == Boundary::Combat {
        skipped_combat_history(draft, turn)?
    } else {
        None
    };
    apply_skipped_step(draft)?;
    if let Some(history) = history {
        draft.set("turn_history", &history)?;
    }
    if let Some(index) = grant_index
        && !matches!(
            grants[index].spec.scope,
            Scope::AllOfNextTurn | Scope::AllOfThisTurn
        )
    {
        if grants[index].spec.count == 1 {
            grants.remove(index);
        } else {
            grants[index].spec.count -= 1;
        }
    }
    if grants.is_empty() {
        draft.remove("scheduled_turn_skips")?;
    } else {
        draft.set("scheduled_turn_skips", &grants)?;
    }
    draft.set("event_sequence", &event.id)?;
    draft.last_step_skip = Some((turn, event.id));
    Ok(StepEntryPreparation::Skipped {
        events: vec![event],
    })
}

fn skipped_combat_history(draft: &CheckpointDraft<'_>, turn: u64) -> io::Result<Option<Value>> {
    let Some(mut history) = optional::<Value>(draft, "turn_history")? else {
        return Ok(None);
    };
    if history.get("first_combat_progress").is_none() {
        return Ok(None);
    }
    if history["turn_sequence"].as_u64() != Some(turn)
        || history["combat_phase_history_version"].as_u64() != Some(1)
        || !matches!(
            history["first_combat_progress"].as_str(),
            Some(
                "pending"
                    | "skipped"
                    | "beginning_combat"
                    | "declare_attackers"
                    | "declare_blockers"
                    | "combat_damage"
                    | "end_combat"
                    | "end_empty"
            )
        )
    {
        return Err(invalid("Stale first combat history"));
    }
    match history["combat_phases_begun"].as_u64() {
        Some(0) => {
            history["first_combat_progress"] = json!("skipped");
            Ok(Some(history))
        }
        Some(_) => Ok(None),
        None => Err(invalid("Missing combat phase count")),
    }
}

fn apply_skipped_step(draft: &mut CheckpointDraft<'_>) -> io::Result<()> {
    let plan: TurnAdvancePlan = TurnAdvanceState::read_draft(draft)?.skip_entry()?;
    if let Some(grant) = &plan.cancel_combat_grant {
        let mut rows: Vec<Value> = optional(draft, "delayed_triggers")?.unwrap_or_default();
        for row in &mut rows {
            if row["active"] == true
                && row["condition"]["main_phase_combat_grant"].as_str() == Some(grant)
            {
                row["active"] = json!(false);
            }
        }
        if !rows.is_empty() {
            draft.set("delayed_triggers", &rows)?;
        }
    }
    plan.apply_schedule(draft)
}

#[derive(Deserialize)]
struct Player {
    #[serde(default = "active")]
    in_game: bool,
}

fn validate_grants(
    grants: &[SkipGrant],
    seats: &BTreeMap<String, Player>,
    active: &str,
    turn: u64,
) -> io::Result<()> {
    let mut keys = BTreeSet::new();
    let mut whole_turns = BTreeSet::new();
    for grant in grants {
        if grant.grant_id.is_empty()
            || !keys.insert(&grant.grant_id)
            || !seats.contains_key(&grant.player)
            || grant.spec.count == 0
            || (grant.spec.boundary != Boundary::Turn && grant.spec.count != 1)
            || !match grant.spec.scope {
                Scope::Next => {
                    grant.spec.boundary != Boundary::Main && grant.turn_sequence.is_none()
                }
                Scope::ThisTurn => {
                    grant.spec.boundary == Boundary::Combat && grant.turn_sequence.is_some()
                }
                Scope::AllOfNextTurn => grant.spec.boundary == Boundary::Combat,
                Scope::AllOfThisTurn => {
                    grant.turn_sequence.is_some()
                        && matches!(
                            grant.spec.boundary,
                            Boundary::Draw | Boundary::Main | Boundary::Combat
                        )
                }
            }
            || grant
                .turn_sequence
                .is_some_and(|bound| bound != turn || grant.player != active)
            || (grant.spec.boundary == Boundary::Turn && !whole_turns.insert(&grant.player))
        {
            return Err(invalid("Invalid scheduled turn skip"));
        }
    }
    Ok(())
}

fn boundary_event(
    draft: &CheckpointDraft<'_>,
    code: &str,
    summary: String,
    actor: Option<String>,
    details: Value,
    importance: i64,
    changed_players: Vec<String>,
) -> io::Result<GameEvent> {
    let sequence: u64 = field(draft, "event_sequence")?;
    let turn_order: Vec<String> = field(draft, "turn_order")?;
    Ok(GameEvent {
        id: sequence
            .checked_add(1)
            .ok_or_else(|| invalid("Turn event sequence overflow"))?,
        revision: field(draft, "revision")?,
        turn: field(draft, "turn_sequence")?,
        active_player: field(draft, "active_player")?,
        phase: field(draft, "phase")?,
        step: field(draft, "step")?,
        actor,
        code: code.into(),
        summary,
        details: details.as_object().cloned().unwrap_or_default(),
        visibility: turn_order
            .into_iter()
            .chain(["arbiter".into(), "analyst".into(), "spectator".into()])
            .collect(),
        importance,
        changed_objects: Vec::new(),
        changed_players,
    })
}

fn declared_turn_binding<'de, D: serde::Deserializer<'de>>(
    input: D,
) -> Result<Option<u64>, D::Error> {
    Option::<u64>::deserialize(input)
}

fn bump_ref_counter(
    draft: &mut CheckpointDraft<'_>,
    prefix: &str,
    overflow_msg: &'static str,
) -> io::Result<u64> {
    let mut counters: BTreeMap<String, u64> =
        optional(draft, "ref_counters")?.unwrap_or_default();
    let counter = counters.entry(prefix.into()).or_default();
    *counter = counter.checked_add(1).ok_or_else(|| invalid(overflow_msg))?;
    let value = *counter;
    draft.set("ref_counters", &counters)?;
    Ok(value)
}

fn field<T: DeserializeOwned>(draft: &CheckpointDraft<'_>, name: &str) -> io::Result<T> {
    read_draft_field(draft, name, "A required step-entry field is missing")
}
