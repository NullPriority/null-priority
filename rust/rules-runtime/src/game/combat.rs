//! Combat declarations and assignment state. The scheduler owns turn timing.

mod aims;
mod attack_events;
mod attack_obligations;
mod constraints;
pub mod creature_damage;
mod damage;
pub mod declaration_rules;
mod declarations;
pub(crate) mod enlist;
pub mod protection;
pub mod restrictions;
pub mod rule_modes;
mod stabilization;

use crate::game::artifacts::CardDefinitionExt as _;
use super::artifacts::Catalog;
use super::events::{self, EventKind};
use super::state::{ObjectRef, SeatId, State};
use super::wire::{
    Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer, OfferId, Selection, Target,
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

pub use super::sba::CommanderZoneDecision;
pub use aims::{
    AttackRecipient, AttackedObject, AttackedPermanent, AttackedPermanentKind, CheckedEnteringAttack,
    EnteringAttack, EntryAim, PaidUnblockedDeparture, commit_attacking_entry, prepare_attacking_entry,
};
pub use attack_events::{
    AttackDeclaration, DeclaredAttack, DeclaredBlockPair, DeclaredCommander, DeclaredPlayerAttack, NinjutsuReturnCandidate,
    attack_recipient, attack_recipient_for_declaration, attack_scope_receipt, beginning_combat_receipt, ninjutsu_return_candidates, current_attackers, declaration_id,
    declared_attacked_players, declared_player_attacks, finalized_block_pairs, last_declared_attacks,
    token_attack_performed, mentor_eligible_target,
    publish_blocking_outcome, publish_unblocked_attackers,
};
pub use attack_obligations::{BlockingRequirement, install_created_attack_grants};
#[cfg(test)]
pub(crate) use attack_obligations::{AttackDuty, attack_objective};
pub use declaration_rules::bands::{AttackBand, BandQuality};
pub use damage::{
    CombatDamageTraits, DamageAssignment, DamageAssignmentOption, DamageOutcomeBreakdown,
    DamageRecipientKind, DamageStageFacts, assign_damage, automatic_damage, begin_damage_step,
    compute_damage_outcome_breakdown, compute_damage_outcome_for_recipient, damage_actors,
    damage_offers, damage_proposals, damage_stage_facts, finish_damage_step,
    finish_damage_step_with_receipt, has_second_damage_step, in_first_strike_step,
    pending_damage_actor, public_damage_step,
};
pub use declarations::{
    AttackOption, BlockOption, attacker_offers, blocker_offers, declare_attackers,
    declare_attackers_with_exert, declare_blockers, enlist_candidates, exert_offers,
};
pub use enlist::EnlistReceipt;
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub permanent: Option<AttackedPermanent>,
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
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    recipient_removed: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    entry_receipt: Option<events::EventId>,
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
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    declared_required_attackers: BTreeSet<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    blocking_requirements: Vec<BlockingRequirement>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    declaration: Option<events::EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    unblocked: Option<events::EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    blocking: Option<events::EventId>,
    attackers_declared: bool,
    had_attackers: bool,
    blockers_declared: BTreeSet<SeatId>,
    attacks: Vec<Attack>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    attack_bands: Vec<AttackBand>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    attack_taxes: Vec<restrictions::AttackTaxSource>,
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

    pub fn attackers_declared(&self) -> bool {
        self.attackers_declared
    }

    pub fn attack_bands(&self) -> &[AttackBand] {
        &self.attack_bands
    }

    pub fn attack_taxes(&self) -> &[restrictions::AttackTaxSource] {
        &self.attack_taxes
    }

    /// The actual blocker relationships include members joined by the
    /// authoritative declared band, separately from submitted block rows.
    pub fn effective_blocks(&self) -> Vec<BlockAssignment> {
        if self.attack_bands.is_empty() {
            return self.blocks().collect();
        }
        let live = self.attacks().map(|row| row.attacker).collect();
        declaration_rules::bands::expand_block_edges(
            &self.blocks().collect::<Vec<_>>(),
            &self.attack_bands,
            &live,
        )
    }

    pub fn blockers_declared(&self) -> &BTreeSet<SeatId> {
        &self.blockers_declared
    }

    /// Existing rule declarations are frozen when attackers are declared.
    /// An unable creature can still have been required by an actual effect.
    pub fn required_attackers_at_declaration(&self) -> &BTreeSet<ObjectRef> {
        &self.declared_required_attackers
    }

    pub fn had_to_attack(&self, creature: ObjectRef) -> bool {
        self.attacks_were_required_for(creature)
    }

    fn attacks_were_required_for(&self, creature: ObjectRef) -> bool {
        self.attackers_declared && self.declared_required_attackers.contains(&creature)
    }

    pub fn attack_requirements(&self) -> &BTreeSet<ObjectRef> {
        &self.required_attackers
    }

    pub fn blocking_requirements(&self) -> &[BlockingRequirement] {
        &self.blocking_requirements
    }

    pub fn had_attacking_creature(&self) -> bool {
        self.had_attackers
    }

    /// Exact currently participating Board identities. A retained detached
    /// blocker remains blocking until combat ends.
    pub fn is_attacking(&self, object: ObjectRef) -> bool {
        self.attacks().any(|attack| attack.attacker == object)
    }

    pub(crate) fn is_blocked_attacker(&self, object: ObjectRef) -> bool {
        self.attacks.iter().any(|attack| attack.assignment.attacker == object && attack.was_blocked)
    }

    pub fn is_blocking(&self, object: ObjectRef) -> bool {
        self.blocks().any(|block| block.blocker == object)
    }

    pub fn detached_blockers(&self) -> impl Iterator<Item = ObjectRef> + '_ {
        let attached: BTreeSet<_> = self.effective_blocks().iter()
            .filter(|pair| self.is_attacking(pair.attacker)).map(|pair| pair.blocker).collect();
        self.blocks().filter(move |pair| !attached.contains(&pair.blocker)).map(|pair| pair.blocker)
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum CombatEvent {
    Enlisted { receipt: EnlistReceipt },
    AttackBandsDeclared {
        declaration: events::EventId,
        bands: Vec<AttackBand>,
    },
    AttackBandsCleared {
        entry: events::EventId,
    },
    EnteredAttacking {
        assignment: AttackAssignment,
        arrival: events::EventId,
        publication: rule_modes::AttackingEntryPublication,
    },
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
    DamageAssignmentSuppressed {
        source: ObjectRef,
        turn: u64,
    },
    DamageCommitted {
        turn: u64,
        step: u8,
        first_strike: bool,
        damage: Vec<events::EventId>,
    },
    BlockingPairs {
        declaration: events::EventId,
        pairs: Vec<DeclaredBlockPair>,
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

/// Install one active per-attacker generic-mana tax for the current combat
/// before attackers are declared (CR 508.1h).
pub fn install_attack_tax(
    state: &mut State,
    tax: restrictions::AttackTaxSource,
) -> Result<(), CombatError> {
    if state.combat.attacking_player.is_none() || state.combat.attackers_declared {
        return Err(invalid_state(
            "Attack taxes can only be installed before attackers are declared",
        ));
    }
    if state.player(tax.defender).is_err() {
        return Err(invalid_state(
            "Attack tax names a defending seat outside this match",
        ));
    }
    if tax.generic_mana_per_attacker > 0 {
        state.combat.attack_taxes.push(tax);
    }
    Ok(())
}

/// Collect and install live unphased battlefield `AbilityKind::AttackTax`
/// sources into `state.combat.attack_taxes` before attackers are declared.
///
/// Replaces any previously installed entries so repeated calls before
/// declaration stay idempotent.
pub fn install_battlefield_attack_taxes(
    catalog: &Catalog,
    state: &mut State,
) -> Result<usize, CombatError> {
    if state.combat.attacking_player.is_none() || state.combat.attackers_declared {
        return Err(invalid_state(
            "Attack taxes can only be installed before attackers are declared",
        ));
    }
    let collected = {
        let read = super::layers::CharacteristicRead::new(state, catalog);
        let mut enchantment_counts = BTreeMap::<SeatId, u32>::new();
        let mut taxes = Vec::new();
        for card in state.battlefield().filter(|card| !card.phased_out) {
            if state.synthetic_token_form(card.reference()).is_some() {
                continue;
            }
            let Some(facts) = read.current(card.reference())? else {
                continue;
            };
            let definition = catalog.card(&card.definition).ok_or_else(|| {
                invalid_state("A battlefield permanent is missing its definition")
            })?;
            let defender = facts.controller;
            for ability in definition.live_programs(card) {
                let super::artifacts::AbilityKind::AttackTax {
                    scope,
                    generic_per_attacker,
                    enchantment_count,
                } = ability.kind
                else {
                    continue;
                };
                let mut amount = generic_per_attacker.unwrap_or(0);
                if enchantment_count {
                    let count = match enchantment_counts.get(&defender) {
                        Some(&cached) => cached,
                        None => {
                            let count =
                                restrictions::count_controlled_enchantments(&read, defender)?;
                            enchantment_counts.insert(defender, count);
                            count
                        }
                    };
                    amount = amount.saturating_add(count);
                }
                if amount > 0 {
                    taxes.push(restrictions::AttackTaxSource {
                        defender,
                        scope,
                        generic_mana_per_attacker: amount,
                    });
                }
            }
        }
        taxes
    };
    state.combat.attack_taxes.clear();
    let mut installed = 0usize;
    for tax in collected {
        install_attack_tax(state, tax)?;
        installed += 1;
    }
    Ok(installed)
}

/// Open combat and immediately install live battlefield `AbilityKind::AttackTax`
/// sources into `combat.attack_taxes`.
pub fn begin_combat_with_taxes(
    catalog: &Catalog,
    state: &mut State,
) -> Result<(), CombatError> {
    begin_combat(state);
    install_battlefield_attack_taxes(catalog, state)?;
    Ok(())
}

/// Open combat with its beginning-of-combat receipt and immediately install
/// live battlefield `AbilityKind::AttackTax` sources into `combat.attack_taxes`.
pub fn begin_combat_with_receipt_and_taxes(
    catalog: &Catalog,
    state: &mut State,
    beginning: events::EventId,
) -> Result<(), CombatError> {
    begin_combat_with_receipt(state, beginning)?;
    install_battlefield_attack_taxes(catalog, state)?;
    Ok(())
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

/// Commit a source-bound instruction which suppresses damage assignment.
/// The caller supplies the admitted exact ability resolution cause.
pub fn suppress_combat_damage(
    state: &mut State,
    source: ObjectRef,
    cause: events::EventId,
) -> Result<bool, CombatError> {
    let Ok(card) = state.object(source) else {
        return Ok(false);
    };
    if card.zone != super::state::Zone::Battlefield {
        return Ok(false);
    }
    if events::event_at(state, cause).is_none() {
        return Err(invalid_state("Damage assignment suppression lost its authorized occurrence"));
    }
    if damage_suppression_this_turn(state).contains(&source) {
        return Ok(false);
    }
    let turn = state.turn_sequence();
    events::emit_caused(
        state,
        cause,
        EventKind::Combat(CombatEvent::DamageAssignmentSuppressed { source, turn }),
    )?;
    Ok(true)
}

/// Only the current named turn supplies assignment suppression. No state
/// mirrors a second damage-prevention store and no prevented hit is created.
pub fn damage_suppression_this_turn(state: &State) -> BTreeSet<ObjectRef> {
    let current = state.turn_sequence();
    events::journal(state).iter().rev().take_while(|event| {
        !matches!(event.kind, EventKind::Scheduler(
            super::scheduler::SchedulerEvent::TurnBegan { number, .. }
        ) if number == current)
    }).filter_map(|event| match event.kind {
        EventKind::Combat(CombatEvent::DamageAssignmentSuppressed { source, turn })
            if turn == current => Some(source),
        _ => None,
    }).collect()
}

pub fn no_combat_damage_attackers(state: &State) -> BTreeSet<ObjectRef> {
    let suppressed = damage_suppression_this_turn(state);
    state.combat.attacks()
        .map(|attack| attack.attacker)
        .filter(|source| suppressed.contains(source))
        .collect()
}

/// Record the exact binding from a resolving, authorized block requirement.
/// A departed attacker has no new requirement to apply.
pub fn require_blocking_this_combat(
    state: &mut State,
    requirement: BlockingRequirement,
) -> Result<bool, CombatError> {
    if events::event_at(state, requirement.cause).is_none() {
        return Err(invalid_state("Block requirement lacks its authorized effect occurrence"));
    }
    if !state.combat.is_attacking(requirement.attacker) {
        return Ok(false);
    }
    if requirement.blocker == Some(requirement.attacker)
        || state.combat.blocking_requirements.iter().any(|row| {
            row.cause == requirement.cause && row.member == requirement.member
        })
    {
        return Err(invalid_state("Block requirement repeats or mismatches its exact subject"));
    }
    state.combat.blocking_requirements.push(requirement);
    Ok(true)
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

/// Ordered potential defending players in this combat. An unchosen defender
/// is still a rules-defined defender but receives no blocker declaration.
pub fn defending_players(state: &State) -> Vec<SeatId> {
    super::scheduler::apnap_order(state)
        .into_iter()
        .filter(|seat| Some(*seat) != state.combat.attacking_player)
        .collect()
}

pub fn blocker_cursor(state: &State) -> usize {
    defenders(state)
        .into_iter()
        .take_while(|seat| state.combat.blockers_declared.contains(seat))
        .count()
}

pub fn defenders(state: &State) -> Vec<SeatId> {
    defending_players(state)
        .into_iter()
        .filter(|seat| {
            state
                .combat
                .attacks()
                .any(|attack| attack.defender == *seat && state.object(attack.attacker).is_ok())
        })
        .collect()
}

pub(super) fn all_defenders_declared(state: &State) -> bool {
    defenders(state)
        .iter()
        .all(|seat| state.combat.blockers_declared.contains(seat))
}

/// CR 509.1h: an effect can block a creature without creating a blocking pair.
/// Retain the original declaration and the historical unblocked cohort.
pub(crate) fn become_blocked_by_effect(
    state: &mut State,
    catalog: &Catalog,
    attacker: ObjectRef,
    cause: Option<events::EventId>,
) -> Result<bool, CombatError> {
    if catalog.schema_version() < 6 || !all_defenders_declared(state)
        || !state.combat.attackers_declared || !state.combat.is_attacking(attacker)
        || state.combat.is_blocked_attacker(attacker)
    {
        return Ok(false);
    }
    let Some(facts) = crate::game::layers::current_characteristics(state, catalog, attacker)?
        .filter(|facts| facts.has_type(crate::game::artifacts::CardType::Creature))
    else { return Ok(false); };
    let controller = facts.controller;
    let attached: Vec<_> = state.object(attacker)?.attachments.iter().copied().collect();
    let attack = state.combat.attacks.iter_mut()
        .find(|attack| attack.assignment.attacker == attacker)
        .ok_or_else(|| invalid_state("missing attacking creature"))?;
    attack.was_blocked = true;
    let kind = EventKind::AttackerBecameBlocked { attacker, controller, attached: attached.clone() };
    let event = if let Some(parent) = cause { events::emit_caused(state, parent, kind) }
        else { events::emit(state, kind) }.map_err(Error::from)?;
    events::occurrences::discover_effect_block(state, catalog, event, attacker, controller, &attached)
        .map_err(Error::from)?;
    Ok(true)
}

pub(crate) fn is_blocking_step_ready(state: &State) -> bool {
    state.combat.attackers_declared
        && super::scheduler::turn(state).step == super::scheduler::Step::DeclareBlockers
        && all_defenders_declared(state)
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
        || rule_modes::CombatRuleModes::schema_requires_beginning_receipt(catalog.schema_version())
            != combat.beginning.is_some()
        || (!combat.had_attackers && (!combat.attacks.is_empty() || !combat.blocks.is_empty()))
    {
        return Err(invalid_state(
            "Invalid restored combat anchor or declaration state",
        ));
    }
    if combat.attack_taxes.iter().any(|tax| {
        tax.generic_mana_per_attacker == 0 || state.player(tax.defender).is_err()
    }) {
        return Err(invalid_state(
            "Invalid restored attack tax source on combat state",
        ));
    }
    attack_obligations::validate_grants(state, active)?;
    attack_events::validate_unblocked(state)?;
    attack_events::validate_blocking(state, catalog)?;
    stabilization::validate_restored_combatants(catalog, state, active)?;
    attack_events::validate_declared_entries(state)?;
    attack_events::validate_declaration(state)?;
    declarations::validate_saved_bands(state)?;
    damage::validate_checkpoint(catalog, state)
}

pub fn declaration_slot_id(source: ObjectRef) -> String {
    format!("{}:{}", source.id.0, source.incarnation)
}

/// Deterministic typed option encoding for a dual-role Planeswalker+Battle
/// attack aim so `offer` and `submit` stay unambiguous without altering
/// single-role `ChoiceValue::Target` wire compatibility.
pub fn attack_aim_option_id(object: ObjectRef, kind: AttackedPermanentKind) -> String {
    let role = match kind {
        AttackedPermanentKind::Planeswalker => "planeswalker",
        AttackedPermanentKind::Battle => "battle",
    };
    format!("aim:{}:{}:{}", object.id.0, object.incarnation, role)
}

/// Decode a canonical typed dual-role attack aim option id.
pub fn parse_attack_aim_option_id(id: &str) -> Option<(ObjectRef, AttackedPermanentKind)> {
    let rest = id.strip_prefix("aim:")?;
    let mut parts = rest.split(':');
    let object_id = parts.next()?.parse::<u64>().ok()?;
    let incarnation = parts.next()?.parse::<u32>().ok()?;
    let kind = match parts.next()? {
        "planeswalker" => AttackedPermanentKind::Planeswalker,
        "battle" => AttackedPermanentKind::Battle,
        _ => return None,
    };
    if parts.next().is_some() {
        return None;
    }
    let object = ObjectRef {
        id: super::state::ObjectId(object_id),
        incarnation,
    };
    (attack_aim_option_id(object, kind) == id).then_some((object, kind))
}

fn dual_role_attack_objects(aims: &[AttackRecipient]) -> BTreeSet<ObjectRef> {
    let mut roles = BTreeMap::<ObjectRef, (bool, bool)>::new();
    for aim in aims {
        if let AttackRecipient::Object(object) = aim {
            let entry = roles.entry(object.permanent.object).or_default();
            match object.permanent.kind {
                AttackedPermanentKind::Planeswalker => entry.0 = true,
                AttackedPermanentKind::Battle => entry.1 = true,
            }
        }
    }
    roles
        .into_iter()
        .filter_map(|(object, (planeswalker, battle))| (planeswalker && battle).then_some(object))
        .collect()
}

fn attack_choice_value(aim: AttackRecipient, dual_roles: &BTreeSet<ObjectRef>) -> ChoiceValue {
    match aim {
        AttackRecipient::Object(object) if dual_roles.contains(&object.permanent.object) => {
            ChoiceValue::Option {
                id: attack_aim_option_id(object.permanent.object, object.permanent.kind),
            }
        }
        other => ChoiceValue::Target {
            target: other.target(),
        },
    }
}

/// Enumerate legal entering-attack destinations for `actor` under CR 508.4c
/// (skips declaration taxes, restrictions, goad, and summoning checks).
pub fn attacking_entry_candidates(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Vec<AttackRecipient>, CombatError> {
    let read = super::layers::CharacteristicRead::new(state, catalog);
    aims::candidates(&read, actor)
}

/// Map a filtered entering-attack candidate slice to stable wire values,
/// emitting typed dual-role options only when both Planeswalker and Battle
/// roles remain present in the filtered domain.
pub fn attack_choice_values(aims: &[AttackRecipient]) -> Vec<ChoiceValue> {
    let dual_roles = dual_role_attack_objects(aims);
    aims.iter()
        .map(|&aim| attack_choice_value(aim, &dual_roles))
        .collect()
}

fn build_attack_choice_slot(option: &AttackOption) -> ChoiceSlot {
    let dual_roles = dual_role_attack_objects(&option.aims);
    ChoiceSlot {
        id: declaration_slot_id(option.attacker),
        min: u16::from(option.required),
        max: 1,
        options: option
            .aims
            .iter()
            .copied()
            .map(|aim| attack_choice_value(aim, &dual_roles))
            .collect(),
    }
}

fn resolve_attack_choice(
    offer: &AttackOption,
    value: &ChoiceValue,
    dual_roles: &BTreeSet<ObjectRef>,
) -> Option<AttackAssignment> {
    let selected = match value {
        ChoiceValue::Target { target } => {
            if let Target::Object { object } = target
                && dual_roles.contains(object)
            {
                return None;
            }
            let mut aims = offer
                .aims
                .iter()
                .copied()
                .filter(|aim| aim.target() == *target);
            let aim = aims.next()?;
            aims.next().is_none().then_some(aim)?
        }
        ChoiceValue::Option { id } => {
            let (object, kind) = parse_attack_aim_option_id(id)?;
            if !dual_roles.contains(&object) {
                return None;
            }
            let mut aims = offer.aims.iter().copied().filter(|aim| {
                matches!(
                    aim,
                    AttackRecipient::Object(target)
                        if target.permanent.object == object && target.permanent.kind == kind
                )
            });
            let aim = aims.next()?;
            aims.next().is_none().then_some(aim)?
        }
        _ => return None,
    };
    Some(AttackAssignment::for_recipient(offer.attacker, selected))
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

fn exert_slot_id(attacker: ObjectRef) -> String {
    format!("exert:{}", declaration_slot_id(attacker))
}

fn exert_option(index: usize) -> ChoiceValue {
    ChoiceValue::Option { id: format!("exert:{index}") }
}

// Resolve ordinals only against the sorted, current options of this incarnation.
// Never interpret a caller-provided ability key as permission to pay an exert cost.
fn take_exert_choices(
    catalog: &Catalog,
    state: &State,
    options: &[AttackOption],
    inputs: &mut SlotInputs<'_>,
) -> Result<Vec<(ObjectRef, String)>, CombatError> {
    let mut selected = Vec::new();
    if catalog.schema_version() < 6 {
        return Ok(selected);
    }
    for option in options {
        let Some(values) = inputs.remove(exert_slot_id(option.attacker).as_str()) else {
            continue;
        };
        let offered = exert_offers(catalog, state, option.attacker)?;
        if offered.is_empty() || values.len() > offered.len() {
            return Err(invalid_selection("Invalid attacker exert choice count"));
        }
        for value in values {
            let index = (0..offered.len())
                .find(|&index| &exert_option(index) == value)
                .ok_or_else(|| invalid_selection("Unknown attacker exert option"))?;
            selected.push((option.attacker, offered[index].result_semantic_key.clone()));
        }
    }
    Ok(selected)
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
        CombatPrompt::Attackers => {
            let options = attacker_offers(catalog, state, actor)?;
            let mut slots = options
                .iter()
                .map(build_attack_choice_slot)
                .collect::<Vec<_>>();
            slots.extend(declarations::attack_band_slots(&options));
            slots.extend(enlist::offer_slots(catalog, state, actor, &options)?);
            if catalog.schema_version() >= 6 {
                for option in &options {
                    let offered = exert_offers(catalog, state, option.attacker)?;
                    if !offered.is_empty() {
                        slots.push(ChoiceSlot {
                            id: exert_slot_id(option.attacker),
                            min: 0,
                            max: u16::try_from(offered.len())
                                .map_err(|_| invalid_state("Too many exert choices"))?,
                            options: (0..offered.len()).map(exert_option).collect(),
                        });
                    }
                }
            }
            (Action::DeclareAttackers, slots)
        }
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
    let mut inputs = selection_inputs(selection)?;
    match prompt {
        CombatPrompt::Attackers => {
            let options = attacker_offers(catalog, state, actor)?;
            let bands = declarations::take_attack_band_choices(&options, &mut inputs)?;
            let exerts = take_exert_choices(catalog, state, &options, &mut inputs)?;
            let enlists = enlist::take_choices(catalog, state, actor, &options, &mut inputs)?;
            let assignments = declaration_values(
                inputs,
                options.iter().map(|option| option.attacker),
                |attacker, value| {
                    let offer = options.iter().find(|option| option.attacker == attacker)?;
                    let dual_roles = dual_role_attack_objects(&offer.aims);
                    resolve_attack_choice(offer, value, &dual_roles)
                },
            )?;
            if enlists.is_empty() {
                return declarations::commit_attackers_with_exert(
                    catalog, state, actor, &options, assignments, bands, &exerts,
                );
            }
            let mut transaction = state.stage_transaction();
            declarations::commit_attackers_with_costs(
                catalog, transaction.state_mut(), actor, &options, assignments, bands, &exerts, &enlists,
            )?;
            transaction.commit();
            Ok(())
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

fn declaration_values<T>(
    mut inputs: SlotInputs<'_>,
    sources: impl IntoIterator<Item = ObjectRef>,
    assignment: impl Fn(ObjectRef, &ChoiceValue) -> Option<T>,
) -> Result<Vec<T>, CombatError> {
    let mut selected = Vec::new();
    for source in sources {
        if let Some(values) = inputs.remove(declaration_slot_id(source).as_str()) {
            match values {
                [] => {}
                [value] => {
                    selected.push(assignment(source, value).ok_or_else(|| {
                        invalid_selection("Invalid target kind or ambiguous role for this combat declaration")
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

fn declaration_targets<T>(
    inputs: SlotInputs<'_>,
    sources: impl IntoIterator<Item = ObjectRef>,
    assignment: impl Fn(ObjectRef, Target) -> Option<T>,
) -> Result<Vec<T>, CombatError> {
    declaration_values(inputs, sources, |source, value| match value {
        ChoiceValue::Target { target } => assignment(source, *target),
        _ => None,
    })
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

#[cfg(test)]
pub(in crate::game::combat) fn test_obj(id: u64, incarnation: u32) -> ObjectRef {
    ObjectRef {
        id: super::state::ObjectId(id),
        incarnation,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dual_role_planeswalker_battle_aims_encode_and_resolve_deterministically() {
        let attacker = test_obj(1, 1);
        let hybrid = test_obj(42, 3);
        let single_pw = test_obj(99, 1);
        let pw_aim = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: hybrid,
                kind: AttackedPermanentKind::Planeswalker,
            },
            defending_player: SeatId(1),
        });
        let battle_aim = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: hybrid,
                kind: AttackedPermanentKind::Battle,
            },
            defending_player: SeatId(2),
        });
        let single_pw_aim = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: single_pw,
                kind: AttackedPermanentKind::Planeswalker,
            },
            defending_player: SeatId(1),
        });
        let option = AttackOption {
            attacker,
            aims: vec![
                AttackRecipient::Player(SeatId(1)),
                pw_aim,
                battle_aim,
                single_pw_aim,
            ],
            required: false,
            band_leader: false,
        };
        let dual_roles = dual_role_attack_objects(&option.aims);
        assert_eq!(dual_roles, BTreeSet::from([hybrid]));

        let slot = build_attack_choice_slot(&option);
        let pw_option_id = attack_aim_option_id(hybrid, AttackedPermanentKind::Planeswalker);
        let battle_option_id = attack_aim_option_id(hybrid, AttackedPermanentKind::Battle);
        assert_eq!(
            parse_attack_aim_option_id(&pw_option_id),
            Some((hybrid, AttackedPermanentKind::Planeswalker))
        );
        assert_eq!(
            parse_attack_aim_option_id(&battle_option_id),
            Some((hybrid, AttackedPermanentKind::Battle))
        );
        assert_eq!(parse_attack_aim_option_id("aim:42:3:other"), None);
        assert_eq!(parse_attack_aim_option_id("aim:042:3:battle"), None);

        assert_eq!(
            slot.options,
            vec![
                ChoiceValue::Target {
                    target: Target::Player { seat: SeatId(1) },
                },
                ChoiceValue::Option {
                    id: pw_option_id.clone(),
                },
                ChoiceValue::Option {
                    id: battle_option_id.clone(),
                },
                ChoiceValue::Target {
                    target: Target::Object { object: single_pw },
                },
            ]
        );

        let chosen_pw = resolve_attack_choice(
            &option,
            &ChoiceValue::Option { id: pw_option_id },
            &dual_roles,
        )
        .expect("planeswalker role resolves");
        assert_eq!(chosen_pw.defender, SeatId(1));
        assert_eq!(
            chosen_pw.permanent,
            Some(AttackedPermanent {
                object: hybrid,
                kind: AttackedPermanentKind::Planeswalker,
            })
        );

        let chosen_battle = resolve_attack_choice(
            &option,
            &ChoiceValue::Option { id: battle_option_id },
            &dual_roles,
        )
        .expect("battle role resolves");
        assert_eq!(chosen_battle.defender, SeatId(2));
        assert_eq!(
            chosen_battle.permanent,
            Some(AttackedPermanent {
                object: hybrid,
                kind: AttackedPermanentKind::Battle,
            })
        );

        // Bare Target::Object for a dual-role permanent must remain rejected as ambiguous.
        assert_eq!(
            resolve_attack_choice(
                &option,
                &ChoiceValue::Target {
                    target: Target::Object { object: hybrid },
                },
                &dual_roles,
            ),
            None
        );

        // Single-role targets continue resolving as ChoiceValue::Target.
        assert_eq!(
            resolve_attack_choice(
                &option,
                &ChoiceValue::Target {
                    target: Target::Object { object: single_pw },
                },
                &dual_roles,
            )
            .map(AttackAssignment::recipient),
            Some(single_pw_aim)
        );
    }

    #[test]
    fn battle_and_planeswalker_attack_assignment_round_trips() {
        let attacker = test_obj(5, 1);
        let battle_obj = test_obj(50, 2);
        let pw_obj = test_obj(60, 1);

        let player_aim = AttackRecipient::Player(SeatId(1));
        let pw_aim = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: pw_obj,
                kind: AttackedPermanentKind::Planeswalker,
            },
            defending_player: SeatId(1),
        });
        let battle_aim = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: battle_obj,
                kind: AttackedPermanentKind::Battle,
            },
            defending_player: SeatId(2),
        });

        for (aim, expected_seat, expected_damage) in [
            (player_aim, SeatId(1), events::DamageTarget::Player(SeatId(1))),
            (pw_aim, SeatId(1), events::DamageTarget::Object(pw_obj)),
            (battle_aim, SeatId(2), events::DamageTarget::Object(battle_obj)),
        ] {
            let assignment = AttackAssignment::for_recipient(attacker, aim);
            assert_eq!(assignment.attacker, attacker);
            assert_eq!(assignment.defender, expected_seat);
            assert_eq!(assignment.recipient(), aim);
            assert_eq!(aim.defending_player(), expected_seat);
            assert_eq!(aim.damage_target(), expected_damage);
        }
    }
}
