//! Turn progression through the next represented step boundary.

use crate::checkpoint_io::{declared_true, invalid, is_false};
use crate::turn_step_contract::{
    BEGIN_COMBAT, CLEANUP, END_COMBAT, END_STEP, POSTCOMBAT_MAIN, TURN_STEPS, UNTAP,
};
use crate::{CheckpointDraft, PriorityContinuation, VerifiedCheckpoint};
use _quorune_rules_native::priority::PriorityFollowup;
use serde::{Deserialize, Serialize};
use serde_json::value::RawValue;
use std::{
    collections::{BTreeMap, BTreeSet},
    io,
};

#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct TurnAdvanceState {
    phase: String,
    step: String,
    phase_index: usize,
    turn_sequence: u64,
    #[serde(default, skip_serializing_if = "is_zero")]
    extra_combat_phases: u64,
    #[serde(default, skip_serializing_if = "is_zero")]
    inserted_main_phase_count: u64,
    #[serde(
        default,
        deserialize_with = "present",
        skip_serializing_if = "Option::is_none"
    )]
    additional_beginning_phases: Option<AdditionalBeginning>,
    #[serde(
        default,
        deserialize_with = "present",
        skip_serializing_if = "Option::is_none"
    )]
    additional_end_steps: Option<AdditionalEndSteps>,
    #[serde(
        default,
        deserialize_with = "present",
        skip_serializing_if = "Option::is_none"
    )]
    main_phase_extra_combats: Option<LegacyCombats>,
    #[serde(
        default,
        deserialize_with = "present",
        skip_serializing_if = "Option::is_none"
    )]
    main_phase_combat_schedule: Option<InsertedPhases>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    upkeep_completed: Option<bool>,
    #[serde(default)]
    combat: CombatBoundary,
    // Private checkpoint annotations must not appear in a public plan.
    #[serde(default, skip_serializing)]
    annotations: Vec<serde_json::Value>,
    #[serde(skip)]
    changed_insertion: bool,
}

#[derive(Clone, Debug, Default, Deserialize, Serialize)]
#[serde(default)]
struct CombatBoundary {
    had_attacking_creature: bool,
    attackers: BTreeMap<String, String>,
    first_strike_step: bool,
    damage_step_index: u64,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct AdditionalBeginning {
    pending: u64,
    active: bool,
    draws_completed: u64,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct AdditionalEndSteps {
    schema_version: u64,
    turn_sequence: u64,
    entered: Vec<u64>,
    pending: Vec<u64>,
}

#[derive(Clone, Copy, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
enum MainPhase {
    PrecombatMain,
    PostcombatMain,
}

impl MainPhase {
    fn wire(self) -> &'static str {
        match self {
            Self::PrecombatMain => "precombat_main",
            Self::PostcombatMain => "postcombat_main",
        }
    }
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct LegacyCombats {
    schema_version: u64,
    after_phase: MainPhase,
    turn_sequence: u64,
    pending: Vec<LegacyInsertion>,
    engaged: bool,
    #[serde(deserialize_with = "declared_optional")]
    combat_grant: Option<String>,
    #[serde(
        default,
        deserialize_with = "declared_true",
        skip_serializing_if = "is_false"
    )]
    reached_added_main: bool,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct LegacyInsertion {
    kind: LegacyInsertionKind,
    #[serde(deserialize_with = "declared_optional")]
    grant: Option<String>,
}

#[derive(Clone, Copy, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
enum LegacyInsertionKind {
    Combat,
    Main,
    Beginning,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct InsertedPhases {
    main_phase: MainPhase,
    pending: Vec<InsertedPhase>,
    #[serde(deserialize_with = "declared_optional")]
    active_phase: Option<InsertedPhase>,
    #[serde(
        default,
        deserialize_with = "declared_true",
        skip_serializing_if = "is_false"
    )]
    reached_inserted_main: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
enum InsertedPhase {
    Combat,
    Beginning,
    PostcombatMain,
}

#[derive(Debug, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum ScheduledStepEntry {
    Enter {
        phase: &'static str,
        step: &'static str,
        carry_held_triggers: bool,
    },
    FinishCleanup,
}

/// A plan stops immediately before the chosen step's entry actions.
/// The turn owner clears mana before applying it, performs any combat
/// cleanup, and cancels the indicated delayed triggers before step entry.
#[derive(Debug, Serialize)]
pub struct TurnAdvancePlan {
    pub schedule: TurnAdvanceState,
    pub entry: ScheduledStepEntry,
    pub finish_combat: bool,
    pub cancel_combat_grant: Option<String>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct BeginningInsertion {
    kind: String,
    turn: u64,
    anchor: String,
    entered: bool,
    pending: Vec<String>,
}

impl BeginningInsertion {
    fn anchor_index(&self) -> io::Result<usize> {
        TURN_STEPS
            .iter()
            .position(|&(phase, step)| {
                ((phase == "beginning" || step == "end_combat") && self.anchor == step)
                    || (step == "main" && self.anchor == phase)
            })
            .ok_or_else(|| invalid("Invalid beginning step insertion anchor"))
    }
}

impl TurnAdvancePlan {
    pub(crate) fn apply_schedule(&self, draft: &mut CheckpointDraft<'_>) -> io::Result<()> {
        let schedule = &self.schedule;
        draft.set("phase_index", &schedule.phase_index)?;
        if schedule.changed_insertion {
            draft.set("annotations", &schedule.annotations)?;
        }
        set_or_remove(
            draft,
            "upkeep_completed",
            schedule.upkeep_completed.as_ref(),
        )?;
        set_or_remove(
            draft,
            "additional_beginning_phases",
            schedule.additional_beginning_phases.as_ref(),
        )?;
        set_or_remove(
            draft,
            "additional_end_steps",
            schedule.additional_end_steps.as_ref(),
        )?;
        set_or_remove(
            draft,
            "main_phase_extra_combats",
            schedule.main_phase_extra_combats.as_ref(),
        )?;
        set_or_remove(
            draft,
            "main_phase_combat_schedule",
            schedule.main_phase_combat_schedule.as_ref(),
        )?;
        set_or_remove(
            draft,
            "extra_combat_phases",
            (schedule.extra_combat_phases != 0).then_some(&schedule.extra_combat_phases),
        )?;
        set_or_remove(
            draft,
            "inserted_main_phase_count",
            (schedule.inserted_main_phase_count != 0)
                .then_some(&schedule.inserted_main_phase_count),
        )?;
        if !self.finish_combat
            && let Some(raw) = draft.state_member("combat")
        {
            let mut combat: BTreeMap<String, &RawValue> =
                serde_json::from_str(raw.get()).map_err(io::Error::other)?;
            let original: u64 = combat
                .get("damage_step_index")
                .map(|raw| serde_json::from_str(raw.get()))
                .transpose()
                .map_err(io::Error::other)?
                .unwrap_or_default();
            if schedule.combat.damage_step_index != original {
                let index = serde_json::value::to_raw_value(&schedule.combat.damage_step_index)
                    .map_err(io::Error::other)?;
                combat.insert("damage_step_index".into(), index.as_ref());
                let updated = serde_json::value::to_raw_value(&combat).map_err(io::Error::other)?;
                draft.set("combat", &updated)?;
            }
        }
        Ok(())
    }
}

fn set_or_remove(
    draft: &mut CheckpointDraft<'_>,
    field: &str,
    value: Option<&impl Serialize>,
) -> io::Result<()> {
    match value {
        Some(value) => draft.set(field, value),
        None => draft.remove(field),
    }
}

impl PriorityContinuation {
    pub fn plan_turn_advance(
        &self,
        checkpoint: &VerifiedCheckpoint,
    ) -> io::Result<TurnAdvancePlan> {
        if self.base_state_hash != checkpoint.state_hash()
            || self.stop != PriorityFollowup::AdvanceStep
        {
            return Err(invalid(
                "The priority transaction does not advance the current turn",
            ));
        }
        TurnAdvanceState::read(checkpoint)?.advance()
    }
}

impl TurnAdvanceState {
    pub fn read(checkpoint: &VerifiedCheckpoint) -> io::Result<Self> {
        Self::read_members(|name| checkpoint.state_member(name))
    }

    pub(crate) fn read_draft(draft: &CheckpointDraft<'_>) -> io::Result<Self> {
        Self::read_members(|name| draft.state_member(name))
    }

    pub(crate) fn starts_inserted_main(&self) -> bool {
        self.main_phase_combat_schedule
            .as_ref()
            .is_some_and(|plan| plan.active_phase == Some(InsertedPhase::PostcombatMain))
            || self
                .main_phase_extra_combats
                .as_ref()
                .is_some_and(|queue| queue.engaged && queue.reached_added_main)
    }

    fn read_members<'a>(get: impl Fn(&str) -> Option<&'a RawValue>) -> io::Result<Self> {
        let members: BTreeMap<&str, &RawValue> = [
            "phase",
            "step",
            "phase_index",
            "turn_sequence",
            "extra_combat_phases",
            "inserted_main_phase_count",
            "additional_beginning_phases",
            "additional_end_steps",
            "main_phase_extra_combats",
            "main_phase_combat_schedule",
            "upkeep_completed",
            "combat",
            "annotations",
        ]
        .into_iter()
        .filter_map(|name| get(name).map(|value| (name, value)))
        .collect();
        serde_json::from_slice(&serde_json::to_vec(&members).map_err(io::Error::other)?)
            .map_err(io::Error::other)
    }

    pub(crate) fn skip_entry(mut self) -> io::Result<TurnAdvancePlan> {
        self.validate()?;
        let &(phase, step) = TURN_STEPS
            .get(self.phase_index)
            .ok_or_else(|| invalid("The skipped step index is invalid"))?;
        let previous_phase = std::mem::replace(&mut self.phase, phase.into());
        let previous_step = std::mem::replace(&mut self.step, step.into());
        let mut cancel_combat_grant = None;
        self.phase_index = if step == "beginning_combat" {
            cancel_combat_grant = self.take_finished_combat_grant();
            self.after_combat()?
        } else {
            self.advance_insertions(&mut cancel_combat_grant)?
        };
        self.phase = previous_phase;
        self.step = previous_step;
        let &(phase, step) = TURN_STEPS
            .get(self.phase_index)
            .ok_or_else(|| invalid("Skipping advanced outside the current turn"))?;
        Ok(TurnAdvancePlan {
            schedule: self,
            entry: ScheduledStepEntry::Enter {
                phase,
                step,
                carry_held_triggers: true,
            },
            finish_combat: false,
            cancel_combat_grant,
        })
    }

    pub fn advance(mut self) -> io::Result<TurnAdvancePlan> {
        self.validate()?;
        if self.at("beginning", "upkeep") && self.upkeep_completed.is_some() {
            self.upkeep_completed = Some(true);
        }
        let finish_combat = self.at("combat", "end_combat");
        let no_attack = self.at("combat", "declare_attackers")
            && !self.combat.had_attacking_creature
            && self.combat.attackers.is_empty();
        let first_strike = self.at("combat", "combat_damage")
            && self.combat.first_strike_step
            && self.combat.damage_step_index == 0;
        let mut carry_held_triggers = true;
        let mut cancel_combat_grant = None;
        if finish_combat {
            self.combat = CombatBoundary::default();
        }
        self.phase_index = if no_attack {
            END_COMBAT
        } else if first_strike {
            self.combat.damage_step_index = 1;
            self.phase_index
        } else {
            self.advance_insertions(&mut cancel_combat_grant)?
        };
        if self.phase_index >= TURN_STEPS.len() && self.at("ending", "cleanup") {
            self.phase_index = CLEANUP;
            carry_held_triggers = false;
        }
        let entry = match TURN_STEPS.get(self.phase_index) {
            Some((phase, step)) => ScheduledStepEntry::Enter {
                phase,
                step,
                carry_held_triggers,
            },
            None => ScheduledStepEntry::FinishCleanup,
        };
        Ok(TurnAdvancePlan {
            schedule: self,
            entry,
            finish_combat,
            cancel_combat_grant,
        })
    }

    fn at(&self, phase: &str, step: &str) -> bool {
        self.phase == phase && self.step == step
    }

    fn beginning_insertion(&self) -> io::Result<Option<(usize, BeginningInsertion)>> {
        let mut plans = self
            .annotations
            .iter()
            .enumerate()
            .filter(|(_, row)| row["kind"] == "turn.insert_steps");
        let Some((index, row)) = plans.next() else {
            return Ok(None);
        };
        let plan: BeginningInsertion =
            serde_json::from_value(row.clone()).map_err(io::Error::other)?;
        let anchor = plan.anchor_index()?;
        let active = if plan.entered {
            matches!(
                TURN_STEPS.get(self.phase_index),
                Some(&("beginning", "draw" | "upkeep"))
            )
        } else {
            self.phase_index == anchor && !plan.pending.is_empty()
        };
        if !active
            || plans.next().is_some()
            || plan.turn != self.turn_sequence
            || plan
                .pending
                .iter()
                .any(|step| !matches!(step.as_str(), "draw" | "upkeep"))
        {
            return Err(invalid("Stale or malformed beginning step insertion"));
        }
        Ok(Some((index, plan)))
    }

    pub(crate) fn inserted_beginning_anchor(&self) -> io::Result<Option<String>> {
        if let Some((_, plan)) = self.beginning_insertion()?
            && plan.entered
            && TURN_STEPS[plan.anchor_index()?].0 != "beginning"
        {
            return Ok(Some(plan.anchor));
        }
        Ok(None)
    }

    fn advance_insertions(&mut self, cancelled: &mut Option<String>) -> io::Result<usize> {
        let mut previous = None;
        if let Some((index, mut plan)) = self.beginning_insertion()? {
            self.changed_insertion = true;
            if !plan.pending.is_empty() {
                let step = plan.pending.remove(0);
                plan.entered = true;
                self.annotations[index] = serde_json::to_value(plan).map_err(io::Error::other)?;
                return TURN_STEPS
                    .iter()
                    .position(|entry| *entry == ("beginning", step.as_str()))
                    .ok_or_else(|| invalid("Unsupported inserted step"));
            }
            self.annotations.remove(index);
            self.phase_index = plan.anchor_index()?;
            let (phase, step) = TURN_STEPS[self.phase_index];
            previous = Some((
                std::mem::replace(&mut self.phase, phase.into()),
                std::mem::replace(&mut self.step, step.into()),
            ));
        }
        let next = if self.at("combat", "end_combat") {
            *cancelled = self.take_finished_combat_grant();
            self.after_combat()?
        } else {
            self.next_scheduled_index()?
        };
        if let Some(previous) = previous {
            (self.phase, self.step) = previous;
        }
        Ok(next)
    }

    fn next_scheduled_index(&mut self) -> io::Result<usize> {
        if self.at("ending", "end_step")
            && let Some(queue) = &mut self.additional_end_steps
            && !queue.pending.is_empty()
        {
            let next = queue.pending.remove(0);
            queue.entered.push(next);
            return Ok(END_STEP);
        }
        let extra_active = self
            .additional_beginning_phases
            .as_ref()
            .is_some_and(|extra| extra.active);
        if self
            .main_phase_combat_schedule
            .as_ref()
            .is_some_and(|schedule| {
                (self.at(schedule.main_phase.wire(), "main") && schedule.active_phase.is_none())
                    || (self.at("beginning", "draw")
                        && schedule.active_phase == Some(InsertedPhase::Beginning))
                    || (self.at("postcombat_main", "main")
                        && schedule.active_phase == Some(InsertedPhase::PostcombatMain))
            })
        {
            return self.advance_inserted_phases();
        }
        if self.main_phase_extra_combats.as_ref().is_some_and(|queue| {
            self.at(queue.after_phase.wire(), "main")
                || (queue.engaged && queue.reached_added_main && self.at("postcombat_main", "main"))
                || (queue.engaged && extra_active && self.at("beginning", "draw"))
        }) {
            return self.advance_legacy_insertions();
        }
        if (self.at("postcombat_main", "main") || (extra_active && self.at("beginning", "draw")))
            && let Some(extra) = &mut self.additional_beginning_phases
        {
            if extra.pending != 0 {
                self.begin_extra_beginning()?;
                return Ok(UNTAP);
            }
            self.additional_beginning_phases = None;
            return Ok(END_STEP);
        }
        self.phase_index
            .checked_add(1)
            .ok_or_else(|| invalid("Turn index overflow"))
    }

    fn after_combat(&mut self) -> io::Result<usize> {
        if self.extra_combat_phases > 0 {
            self.extra_combat_phases -= 1;
            return Ok(BEGIN_COMBAT);
        }
        if self
            .main_phase_combat_schedule
            .as_ref()
            .is_some_and(|schedule| schedule.active_phase == Some(InsertedPhase::Combat))
        {
            return self.advance_inserted_phases();
        }
        if self
            .main_phase_extra_combats
            .as_ref()
            .is_some_and(|queue| queue.engaged)
        {
            return self.advance_legacy_insertions();
        }
        Ok(POSTCOMBAT_MAIN)
    }

    fn take_finished_combat_grant(&mut self) -> Option<String> {
        self.main_phase_extra_combats
            .as_mut()
            .filter(|queue| queue.engaged)
            .and_then(|queue| queue.combat_grant.take())
    }

    fn advance_inserted_phases(&mut self) -> io::Result<usize> {
        let schedule = self
            .main_phase_combat_schedule
            .as_mut()
            .expect("inserted phase owner exists");
        let main_phase = schedule.main_phase;
        let pending = !schedule.pending.is_empty();
        if pending {
            let phase = schedule.pending.remove(0);
            schedule.active_phase = Some(phase);
            schedule.reached_inserted_main |=
                main_phase == MainPhase::PrecombatMain && phase == InsertedPhase::PostcombatMain;
            match phase {
                InsertedPhase::Beginning => {
                    self.begin_extra_beginning()?;
                    return Ok(UNTAP);
                }
                InsertedPhase::PostcombatMain => return Ok(POSTCOMBAT_MAIN),
                InsertedPhase::Combat => {}
            }
        } else {
            self.main_phase_combat_schedule = None;
        }
        self.clear_active_beginning();
        Ok(if pending || main_phase == MainPhase::PrecombatMain {
            BEGIN_COMBAT
        } else {
            END_STEP
        })
    }

    fn advance_legacy_insertions(&mut self) -> io::Result<usize> {
        self.clear_active_beginning();
        let queue = self
            .main_phase_extra_combats
            .as_mut()
            .expect("legacy insertion owner exists");
        if queue.pending.is_empty() {
            let resume = if queue.after_phase == MainPhase::PrecombatMain {
                BEGIN_COMBAT
            } else {
                END_STEP
            };
            self.main_phase_extra_combats = None;
            return Ok(resume);
        }
        let first = queue.pending.remove(0);
        queue.engaged = true;
        queue.combat_grant = first.grant;
        queue.reached_added_main |= first.kind == LegacyInsertionKind::Main;
        match first.kind {
            LegacyInsertionKind::Combat => Ok(BEGIN_COMBAT),
            // Count this phase in StepIdentity::apply, only after replacement.
            LegacyInsertionKind::Main => Ok(POSTCOMBAT_MAIN),
            LegacyInsertionKind::Beginning => {
                self.begin_extra_beginning()?;
                Ok(UNTAP)
            }
        }
    }

    fn begin_extra_beginning(&mut self) -> io::Result<()> {
        let extra = self
            .additional_beginning_phases
            .as_mut()
            .filter(|extra| extra.pending > 0)
            .ok_or_else(|| invalid("The inserted beginning phase lost its queue"))?;
        extra.pending -= 1;
        extra.active = true;
        extra.draws_completed = 0;
        Ok(())
    }

    fn clear_active_beginning(&mut self) {
        if let Some(extra) = &mut self.additional_beginning_phases
            && extra.active
        {
            if extra.pending == 0 {
                self.additional_beginning_phases = None;
            } else {
                extra.active = false;
                extra.draws_completed = 0;
            }
        }
    }

    fn validate(&self) -> io::Result<()> {
        if let Some(schedule) = &self.additional_end_steps {
            let ids: BTreeSet<_> = schedule
                .entered
                .iter()
                .chain(&schedule.pending)
                .copied()
                .collect();
            if schedule.schema_version != 1
                || schedule.turn_sequence != self.turn_sequence
                || schedule.turn_sequence == 0
                || !self.at("ending", "end_step")
                || schedule.entered.first() != Some(&0)
                || ids.len() < 2
                || ids.len() != schedule.entered.len() + schedule.pending.len()
                || ids.iter().copied().ne(0..ids.len() as u64)
            {
                return Err(invalid("Invalid additional end steps"));
            }
        }
        if self
            .additional_beginning_phases
            .as_ref()
            .is_some_and(|extra| {
                !extra.active && (extra.pending == 0 || extra.draws_completed != 0)
            })
        {
            return Err(invalid("Invalid additional beginning phases"));
        }
        if let Some(queue) = &self.main_phase_extra_combats {
            queue.validate(self.turn_sequence)?;
        }
        if let Some(schedule) = &self.main_phase_combat_schedule {
            schedule.validate()?;
        }
        Ok(())
    }
}

impl LegacyCombats {
    fn validate(&self, turn: u64) -> io::Result<()> {
        let mut previous = self.engaged.then_some(LegacyInsertionKind::Combat);
        let mut grants = BTreeSet::new();
        if self.schema_version != 1
            || self.turn_sequence != turn
            || (!self.engaged
                && (self.pending.is_empty()
                    || self.combat_grant.is_some()
                    || self.reached_added_main))
            || self.combat_grant.as_ref().is_some_and(String::is_empty)
        {
            return Err(invalid("Invalid legacy additional combat schedule"));
        }
        for entry in &self.pending {
            match entry.kind {
                LegacyInsertionKind::Combat
                    if entry.grant.as_ref().is_some_and(|grant| {
                        !grant.is_empty()
                            && Some(grant) != self.combat_grant.as_ref()
                            && grants.insert(grant)
                    }) => {}
                LegacyInsertionKind::Main
                    if entry.grant.is_none() && previous == Some(LegacyInsertionKind::Combat) => {}
                LegacyInsertionKind::Beginning
                    if entry.grant.is_none()
                        && (self.after_phase == MainPhase::PostcombatMain
                            || self.reached_added_main) => {}
                _ => return Err(invalid("Invalid legacy phase insertion")),
            }
            previous = Some(entry.kind);
        }
        Ok(())
    }
}

impl InsertedPhases {
    fn validate(&self) -> io::Result<()> {
        if (self.pending.is_empty() && self.active_phase.is_none())
            || (self.reached_inserted_main
                && (self.main_phase == MainPhase::PostcombatMain || self.active_phase.is_none()))
            || (self.main_phase == MainPhase::PrecombatMain
                && !self.reached_inserted_main
                && (self.pending.contains(&InsertedPhase::Beginning)
                    || matches!(
                        self.active_phase,
                        Some(InsertedPhase::Beginning | InsertedPhase::PostcombatMain)
                    )))
        {
            return Err(invalid("Invalid inserted combat schedule"));
        }
        let mut previous = self.active_phase;
        for &phase in &self.pending {
            if phase == InsertedPhase::PostcombatMain && previous != Some(InsertedPhase::Combat) {
                return Err(invalid(
                    "An inserted main phase requires its preceding combat",
                ));
            }
            previous = Some(phase);
        }
        Ok(())
    }
}

pub(crate) fn declared_optional<'de, D: serde::Deserializer<'de>, T: Deserialize<'de>>(
    input: D,
) -> Result<Option<T>, D::Error> {
    Option::<T>::deserialize(input)
}

fn present<'de, D: serde::Deserializer<'de>, T: Deserialize<'de>>(
    input: D,
) -> Result<Option<T>, D::Error> {
    T::deserialize(input).map(Some)
}

fn is_zero(value: &u64) -> bool {
    *value == 0
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn parse(value: serde_json::Value) -> TurnAdvanceState {
        serde_json::from_value(value).unwrap()
    }

    #[test]
    fn extra_combat_and_inserted_main_schedule_progress_in_order() {
        let extra = parse(json!({
            "phase": "combat",
            "step": "end_combat",
            "phase_index": END_COMBAT,
            "turn_sequence": 3,
            "extra_combat_phases": 1
        }));
        let plan = extra.advance().unwrap();
        assert!(plan.finish_combat);
        assert!(matches!(
            plan.entry,
            ScheduledStepEntry::Enter {
                phase: "combat",
                step: "beginning_combat",
                carry_held_triggers: true
            }
        ));
        assert_eq!(plan.schedule.extra_combat_phases, 0);

        let inserted = parse(json!({
            "phase": "precombat_main",
            "step": "main",
            "phase_index": 3,
            "turn_sequence": 3,
            "main_phase_combat_schedule": {
                "main_phase": "precombat_main",
                "pending": ["combat", "postcombat_main"],
                "active_phase": null
            }
        }));
        let first = inserted.advance().unwrap();
        assert!(matches!(
            first.entry,
            ScheduledStepEntry::Enter {
                phase: "combat",
                step: "beginning_combat",
                ..
            }
        ));
        let mut second_state = first.schedule;
        second_state.phase = "combat".into();
        second_state.step = "end_combat".into();
        second_state.phase_index = END_COMBAT;
        let second = second_state.advance().unwrap();
        assert!(matches!(
            second.entry,
            ScheduledStepEntry::Enter {
                phase: "postcombat_main",
                step: "main",
                ..
            }
        ));
        assert!(second.schedule.starts_inserted_main());
        let mut third_state = second.schedule;
        third_state.phase = "postcombat_main".into();
        third_state.step = "main".into();
        third_state.phase_index = POSTCOMBAT_MAIN;
        let third = third_state.advance().unwrap();
        assert!(matches!(
            third.entry,
            ScheduledStepEntry::Enter {
                phase: "combat",
                step: "beginning_combat",
                ..
            }
        ));
        assert!(third.schedule.main_phase_combat_schedule.is_none());
    }

    #[test]
    fn extra_beginning_phases_and_end_steps_drain_queues_before_advancing() {
        let beginning = parse(json!({
            "phase": "postcombat_main",
            "step": "main",
            "phase_index": POSTCOMBAT_MAIN,
            "turn_sequence": 8,
            "additional_beginning_phases": {
                "pending": 1,
                "active": false,
                "draws_completed": 0
            }
        }));
        let plan = beginning.advance().unwrap();
        assert!(matches!(
            plan.entry,
            ScheduledStepEntry::Enter {
                phase: "beginning",
                step: "untap",
                ..
            }
        ));
        let mut draw = plan.schedule;
        draw.phase = "beginning".into();
        draw.step = "draw".into();
        draw.phase_index = 2;
        let done = draw.advance().unwrap();
        assert!(matches!(
            done.entry,
            ScheduledStepEntry::Enter {
                phase: "ending",
                step: "end_step",
                ..
            }
        ));
        assert!(done.schedule.additional_beginning_phases.is_none());

        let end_step = parse(json!({
            "phase": "ending",
            "step": "end_step",
            "phase_index": END_STEP,
            "turn_sequence": 8,
            "additional_end_steps": {
                "schema_version": 1,
                "turn_sequence": 8,
                "entered": [0],
                "pending": [2, 1]
            }
        }));
        let repeat = end_step.advance().unwrap();
        assert!(matches!(
            repeat.entry,
            ScheduledStepEntry::Enter {
                phase: "ending",
                step: "end_step",
                ..
            }
        ));
        assert_eq!(
            repeat.schedule.additional_end_steps.unwrap().entered,
            vec![0, 2]
        );
    }

    #[test]
    fn legacy_grants_cancel_and_invalid_schedules_fail_closed() {
        let bad_dup_grant = parse(json!({
            "phase": "precombat_main",
            "step": "main",
            "phase_index": 3,
            "turn_sequence": 5,
            "main_phase_extra_combats": {
                "schema_version": 1,
                "after_phase": "precombat_main",
                "turn_sequence": 5,
                "pending": [
                    { "kind": "combat", "grant": "g1" },
                    { "kind": "combat", "grant": "g1" }
                ],
                "engaged": false,
                "combat_grant": null
            }
        }));
        assert!(bad_dup_grant.advance().is_err());

        let bad_end_steps = parse(json!({
            "phase": "ending",
            "step": "end_step",
            "phase_index": END_STEP,
            "turn_sequence": 5,
            "additional_end_steps": {
                "schema_version": 1,
                "turn_sequence": 5,
                "entered": [0, 0],
                "pending": [1]
            }
        }));
        assert!(bad_end_steps.advance().is_err());

        let first_strike = parse(json!({
            "phase": "combat",
            "step": "combat_damage",
            "phase_index": 7,
            "turn_sequence": 5,
            "combat": { "first_strike_step": true, "damage_step_index": 0 }
        }));
        let fs_plan = first_strike.advance().unwrap();
        assert_eq!(fs_plan.schedule.phase_index, 7);
        assert_eq!(fs_plan.schedule.combat.damage_step_index, 1);
    }
}
