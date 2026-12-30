//! Combat declarations and assignment state. The scheduler owns turn timing.

mod attack_events;
mod attack_obligations;
pub mod creature_damage;
mod damage;
pub mod declaration_rules;
mod declarations;
pub mod protection;
pub mod restrictions;
mod stabilization;

use super::artifacts::Catalog;
use super::events::{self, EventKind};
use super::state::{ObjectRef, SeatId, State};
use super::wire::{
    Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer, OfferId, Selection, Target,
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

pub use super::sba::CommanderZoneDecision;
pub use attack_events::{
    AttackDeclaration, AttackRecipient, DeclaredAttack, DeclaredCommander, attack_recipient,
    attack_recipient_for_declaration, declaration_id, mentor_eligible_target,
    publish_unblocked_attackers,
};
pub use attack_obligations::install_created_attack_grants;
pub use damage::{
    DamageAssignment, DamageAssignmentOption, assign_damage, automatic_damage, begin_damage_step,
    damage_actors, damage_offers, damage_proposals, finish_damage_step,
    finish_damage_step_with_receipt, has_second_damage_step, in_first_strike_step,
    pending_damage_actor, public_damage_step,
};
pub use declarations::{
    AttackOption, BlockOption, attacker_offers, blocker_offers, declare_attackers, declare_blockers,
};
pub use stabilization::reconcile_after_departure;

pub type CombatError = Error;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CombatPrompt {
    Attackers,
    Blockers,
    Damage,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttackAssignment {
    pub attacker: ObjectRef,
    pub defender: SeatId,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BlockAssignment {
    pub blocker: ObjectRef,
    pub attacker: ObjectRef,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct Attack {
    assignment: AttackAssignment,
    was_blocked: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct Block {
    assignment: BlockAssignment,
    controller: SeatId,
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CombatState {
    attacking_player: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    beginning: Option<events::EventId>,
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    required_attackers: BTreeSet<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    declaration: Option<events::EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    unblocked: Option<events::EventId>,
    attackers_declared: bool,
    had_attackers: bool,
    blockers_declared: BTreeSet<SeatId>,
    attacks: Vec<Attack>,
    blocks: Vec<Block>,
    ordinary_second_damage: BTreeSet<ObjectRef>,
    damage: Option<damage::DamageStepState>,
}

impl CombatState {
    pub fn attacks(&self) -> impl Iterator<Item = AttackAssignment> + '_ {
        self.attacks.iter().map(|attack| attack.assignment)
    }

    pub fn blocks(&self) -> impl Iterator<Item = BlockAssignment> + '_ {
        self.blocks.iter().map(|block| block.assignment)
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum CombatEvent {
    AttackersDeclared {
        player: SeatId,
        attackers: Vec<AttackAssignment>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        declaration: Option<AttackDeclaration>,
    },
    CreatedAttackersGranted {
        beginning: events::EventId,
        recipients: Vec<ObjectRef>,
    },
    BlockersDeclared {
        player: SeatId,
        blockers: Vec<BlockAssignment>,
        automatic: bool,
    },
    DamageCommitted {
        turn: u64,
        step: u8,
        first_strike: bool,
        damage: Vec<events::EventId>,
    },
    AttackersUnblocked {
        declaration: events::EventId,
        attackers: Vec<ObjectRef>,
    },
    Ended {
        attackers: usize,
        blockers: usize,
    },
}

pub fn begin_combat(state: &mut State) {
    state.combat = CombatState {
        attacking_player: Some(state.active_player()),
        ..CombatState::default()
    };
}

pub fn begin_combat_with_receipt(
    state: &mut State,
    beginning: events::EventId,
) -> Result<(), CombatError> {
    let actor = state.active_player();
    if super::scheduler::turn(state).step != super::scheduler::Step::BeginningCombat {
        return Err(invalid_state(
            "Combat can only open at its actual beginning step",
        ));
    }
    attack_obligations::validate_beginning(state, beginning, actor)?;
    begin_combat(state);
    state.combat.beginning = Some(beginning);
    Ok(())
}

/// Remove only this exact object from the current combat. Other creatures that
/// blocked it retain their declared relationship and deal no damage to it.
pub fn remove_from_combat(state: &mut State, object: ObjectRef) -> Result<bool, CombatError> {
    if !removal_status(state, object)? {
        return Ok(false);
    }
    state
        .combat
        .attacks
        .retain(|row| row.assignment.attacker != object);
    state
        .combat
        .blocks
        .retain(|row| row.assignment.blocker != object);
    state.combat.ordinary_second_damage.remove(&object);
    // Retain the declaration and was_blocked on every surviving attacker.
    Ok(true)
}

pub fn validate_removal_from_combat(state: &State, object: ObjectRef) -> Result<(), CombatError> {
    removal_status(state, object).map(|_| ())
}

fn removal_status(state: &State, object: ObjectRef) -> Result<bool, CombatError> {
    if state.object(object)?.zone != super::state::Zone::Battlefield {
        return Err(invalid_state(
            "Removing from combat requires the current permanent",
        ));
    }
    let present = state.combat.attacks().any(|row| row.attacker == object)
        || state.combat.blocks().any(|row| row.blocker == object);
    if present && damage::has_unfinished_assignments(state) {
        return Err(invalid_state(
            "Cannot remove a participant from a held damage assignment",
        ));
    }
    Ok(present)
}

pub fn end_combat(state: &mut State) -> Result<(), CombatError> {
    let event = CombatEvent::Ended {
        attackers: state.combat.attacks.len(),
        blockers: state.combat.blocks.len(),
    };
    state.combat = CombatState::default();
    emit(state, event)
}

/// CR 508.8 tests whether an attack was declared, even after attackers leave.
pub fn has_attackers(state: &State) -> bool {
    state.combat.had_attackers
}

pub fn defenders(state: &State) -> Vec<SeatId> {
    super::scheduler::apnap_order(state)
        .into_iter()
        .filter(|seat| {
            state
                .combat
                .attacks()
                .any(|attack| attack.defender == *seat && state.object(attack.attacker).is_ok())
        })
        .collect()
}

/// Validate live relationships and any pending, not-yet-committed assignments on restore.
pub fn validate_checkpoint(catalog: &Catalog, state: &State) -> Result<(), CombatError> {
    let combat = &state.combat;
    let Some(active) = combat.attacking_player else {
        return if *combat == CombatState::default() {
            Ok(())
        } else {
            Err(invalid_state(
                "Combat data is present without an active anchor",
            ))
        };
    };
    if active != state.active_player()
        || (catalog.schema_version() >= 5) != combat.beginning.is_some()
        || (!combat.attackers_declared && combat.had_attackers)
        || (!combat.had_attackers && (!combat.attacks.is_empty() || !combat.blocks.is_empty()))
    {
        return Err(invalid_state(
            "Invalid restored combat anchor or declaration state",
        ));
    }
    attack_obligations::validate_grants(state, active)?;
    attack_events::validate_unblocked(state)?;
    let mut attacks = BTreeMap::new();
    for attack in &combat.attacks {
        let AttackAssignment { attacker, defender } = attack.assignment;
        if defender == active
            || !state.player(defender).is_ok_and(|player| player.in_game)
            || !stabilization::live_combatant(catalog, state, attacker, active)?
            || attacks
                .insert(attacker, (defender, attack.was_blocked))
                .is_some()
        {
            return Err(invalid_state("Invalid restored attacker or defender"));
        }
    }
    let mut blocks = BTreeSet::new();
    for block in &combat.blocks {
        let BlockAssignment { blocker, attacker } = block.assignment;
        if block.controller == active
            || !combat.blockers_declared.contains(&block.controller)
            || !stabilization::live_combatant(catalog, state, blocker, block.controller)?
            || !blocks.insert(blocker)
            || attacks
                .get(&attacker)
                .is_some_and(|(defender, blocked)| *defender != block.controller || !blocked)
        {
            return Err(invalid_state("Invalid restored blocker or counterpart"));
        }
    }
    attack_events::validate_declaration(state)?;
    damage::validate_checkpoint(catalog, state)
}

pub fn declaration_slot_id(source: ObjectRef) -> String {
    format!("{}:{}", source.id.0, source.incarnation)
}

fn optional_target_slot(
    source: ObjectRef,
    targets: impl IntoIterator<Item = Target>,
) -> ChoiceSlot {
    ChoiceSlot {
        id: declaration_slot_id(source),
        min: 0,
        max: 1,
        options: targets
            .into_iter()
            .map(|target| ChoiceValue::Target { target })
            .collect(),
    }
}

pub fn offer(
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
    prompt: CombatPrompt,
) -> Result<Offer, CombatError> {
    #[cfg(feature = "native-profile")]
    let _profile = super::profile::scope("combat.offer");
    let (action, choices) = match prompt {
        CombatPrompt::Attackers => (
            Action::DeclareAttackers,
            attacker_offers(catalog, state, actor)?
                .into_iter()
                .map(|option| {
                    let mut slot = optional_target_slot(
                        option.attacker,
                        option
                            .defenders
                            .into_iter()
                            .map(|seat| Target::Player { seat }),
                    );
                    slot.min = u16::from(option.required);
                    slot
                })
                .collect(),
        ),
        CombatPrompt::Blockers => (
            Action::DeclareBlockers,
            blocker_offers(catalog, state, actor)?
                .into_iter()
                .map(|option| {
                    optional_target_slot(
                        option.blocker,
                        option
                            .attackers
                            .into_iter()
                            .map(|object| Target::Object { object }),
                    )
                })
                .collect(),
        ),
        CombatPrompt::Damage => (
            Action::AssignCombatDamage,
            damage::choice_slots(&damage_offers(catalog, state, actor)?),
        ),
    };
    Ok(Offer {
        id: OfferId(0),
        action,
        choices,
    })
}

pub fn submit(
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    prompt: CombatPrompt,
    selection: &Selection,
) -> Result<(), CombatError> {
    let inputs = selection_inputs(selection)?;
    match prompt {
        CombatPrompt::Attackers => {
            let options = attacker_offers(catalog, state, actor)?;
            let assignments = declaration_targets(
                inputs,
                options.iter().map(|option| option.attacker),
                |attacker, target| match target {
                    Target::Player { seat: defender } => {
                        Some(AttackAssignment { attacker, defender })
                    }
                    _ => None,
                },
            )?;
            declarations::commit_attackers(catalog, state, actor, &options, assignments)
        }
        CombatPrompt::Blockers => {
            let options = blocker_offers(catalog, state, actor)?;
            let assignments = declaration_targets(
                inputs,
                options.iter().map(|option| option.blocker),
                |blocker, target| match target {
                    Target::Object { object: attacker } => {
                        Some(BlockAssignment { blocker, attacker })
                    }
                    _ => None,
                },
            )?;
            declarations::commit_blockers(catalog, state, actor, &options, assignments)
        }
        CombatPrompt::Damage => damage::submit(catalog, state, actor, inputs),
    }
}

type SlotInputs<'a> = BTreeMap<&'a str, &'a [ChoiceValue]>;

fn selection_inputs(selection: &Selection) -> Result<SlotInputs<'_>, CombatError> {
    let mut inputs = BTreeMap::new();
    for input in &selection.choices {
        if inputs
            .insert(input.slot.as_str(), input.values.as_slice())
            .is_some()
        {
            return Err(invalid_selection("Duplicate combat choice slot"));
        }
    }
    Ok(inputs)
}

fn declaration_targets<T>(
    mut inputs: SlotInputs<'_>,
    sources: impl IntoIterator<Item = ObjectRef>,
    assignment: impl Fn(ObjectRef, Target) -> Option<T>,
) -> Result<Vec<T>, CombatError> {
    let mut selected = Vec::new();
    for source in sources {
        if let Some(values) = inputs.remove(declaration_slot_id(source).as_str()) {
            match values {
                [] => {}
                [ChoiceValue::Target { target }] => {
                    selected.push(assignment(source, *target).ok_or_else(|| {
                        invalid_selection("Invalid target kind for this combat declaration")
                    })?);
                }
                _ => {
                    return Err(invalid_selection(
                        "Combat declaration accepts one target per source",
                    ));
                }
            }
        }
    }
    if !inputs.is_empty() {
        return Err(invalid_selection("Unknown source in combat declaration"));
    }
    Ok(selected)
}

fn emit(state: &mut State, event: CombatEvent) -> Result<(), CombatError> {
    events::emit(state, EventKind::Combat(event))
        .map(|_| ())
        .map_err(CombatError::from)
}

fn invalid_selection(detail: impl Into<String>) -> CombatError {
    Error::new(ErrorCode::InvalidSelection, detail)
}

fn invalid_state(detail: impl Into<String>) -> CombatError {
    Error::new(ErrorCode::InvalidState, detail)
}
