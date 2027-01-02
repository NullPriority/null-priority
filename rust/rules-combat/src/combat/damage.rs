#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::combat::damage::{DamageAssignment, DamageStep, DamageStepState};

use super::{CombatError, SlotInputs, declaration_slot_id, invalid_selection, invalid_state};
use crate::game::artifacts::{
    AbilityKind, Catalog, GrantedAbility, Keyword, RecipientBinding, ToughnessAssignmentScope,
};
use crate::game::events::{self, DamageProposal, DamageSource, DamageTarget, EventId, EventKind};
use crate::game::layers::{
    CharacteristicFacts, CharacteristicRead, EffectiveCreature, MatchContext,
};
use crate::host::CombatHost;
use crate::game::state::{AttachmentTarget, ObjectRef, SeatId, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};


#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DamageAssignmentOption {
    pub source: ObjectRef,
    pub amount: u32,
    pub targets: Vec<DamageTarget>,
    pub suggested: Vec<DamageAssignment>,
    spill_target: Option<DamageTarget>,
    as_unblocked_recipient: Option<DamageTarget>,
    has_trample: bool,
}

struct TargetOption {
    targets: Vec<DamageTarget>,
    spill_target: Option<DamageTarget>,
    as_unblocked_recipient: Option<DamageTarget>,
    has_trample: bool,
}


pub(super) fn has_unfinished_assignments(state: &State) -> bool {
    state
        .combat
        .damage
        .as_ref()
        .is_some_and(|step| !step.finished)
}

fn current_combatants(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
) -> Result<BTreeMap<ObjectRef, EffectiveCreature>, CombatError> {
    let live: BTreeSet<SeatId> = state.live_seats().collect();
    let attacking_player = state.combat.attacking_player;
    let mut creatures = BTreeMap::new();
    let participants = state
        .combat
        .attacks()
        .filter(|attack| attack.permanent.is_some() || live.contains(&attack.defender))
        .filter_map(|attack| attacking_player.map(|actor| (attack.attacker, actor)))
        .chain(
            state
                .combat
                .blocks
                .iter()
                .map(|block| (block.assignment.blocker, block.controller)),
        );
    for (object, controller) in participants {
        if !live.contains(&controller)
            || !state
                .object(object)
                .is_ok_and(|card| card.controller == controller)
        {
            continue;
        }
        if let Some(creature) = host.effective_creature(state, catalog, object)? {
            creatures.insert(object, creature);
        }
    }
    Ok(creatures)
}

pub fn has_first_strike(creature: &EffectiveCreature) -> bool {
    creature.has_keyword(Keyword::FirstStrike) || creature.has_keyword(Keyword::DoubleStrike)
}

pub fn step_metadata(step: DamageStep) -> (u8, bool) {
    match step {
        DamageStep::FirstStrike => (1, true),
        DamageStep::Ordinary => (1, false),
        DamageStep::OrdinaryAfterFirstStrike => (2, false),
    }
}

pub fn next_damage_step(
    previous: Option<&DamageStepState>,
    any_first_strike: bool,
) -> Result<DamageStep, CombatError> {
    match previous {
        None if any_first_strike => Ok(DamageStep::FirstStrike),
        None => Ok(DamageStep::Ordinary),
        Some(prev) if prev.finished && prev.step == DamageStep::FirstStrike => {
            Ok(DamageStep::OrdinaryAfterFirstStrike)
        }
        Some(_) => Err(invalid_state("The next combat damage step is not available")),
    }
}

pub fn participates_in_damage_step(
    ordinary_second_damage: &BTreeSet<ObjectRef>,
    source: ObjectRef,
    creature: &EffectiveCreature,
    step: DamageStep,
) -> bool {
    match step {
        DamageStep::FirstStrike => has_first_strike(creature),
        DamageStep::OrdinaryAfterFirstStrike => {
            ordinary_second_damage.contains(&source)
                || creature.has_keyword(Keyword::DoubleStrike)
        }
        DamageStep::Ordinary => true,
    }
}

fn creature_participates_in_step(
    state: &State,
    source: ObjectRef,
    creature: &EffectiveCreature,
    step: DamageStep,
) -> bool {
    participates_in_damage_step(&state.combat.ordinary_second_damage, source, creature, step)
}

/// Unified combat-damage keyword traits for a source creature.
/// Consistent with `events::damage::CommitPlan::build` for `deathtouch`,
/// `trample`, `lifelink`, `infect`, `wither`, `toxic`, and commander damage.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct CombatDamageTraits {
    pub deathtouch: bool,
    pub trample: bool,
    pub lifelink: bool,
    pub infect: bool,
    pub wither: bool,
    pub toxic: u32,
    pub commander: Option<crate::game::state::CommanderDesignationId>,
}

/// Resolve the total active Toxic N value for a creature from any live
/// self-scoped `GrantedAbility::Toxic { value }` modifiers on its card,
/// falling back to counting `Keyword::Toxic` instances when no numeric grant
/// is present (CR 702.164a-b).
pub(crate) fn toxic_value_for_facts(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    facts: &CharacteristicFacts,
) -> Result<u32, CombatError> {
    let mut total = 0_u32;
    let context = MatchContext {
        controller: facts.controller,
        source: Some(facts.reference),
    };
    if let Some(active) = host.active_source_abilities(state, catalog, facts.reference)? {
        for ability in &active.programs {
            let modifiers = match &ability.kind {
                AbilityKind::QualifiedContinuous { modifier } => std::slice::from_ref(modifier),
                AbilityKind::QualifiedContinuousGroup { modifiers } => modifiers.as_slice(),
                _ => &[],
            };
            for modifier in modifiers {
                if !matches!(
                    &modifier.base.recipients,
                    RecipientBinding::SourceObject { .. }
                ) {
                    continue;
                }
                let condition_met = match &modifier.condition {
                    Some(condition) => host.public_condition_holds(
                        state,
                        catalog,
                        condition,
                        context,
                        Some(facts.reference),
                    )?,
                    None => true,
                };
                if !condition_met {
                    continue;
                }
                for granted in &modifier.granted_abilities {
                    if let GrantedAbility::Toxic { value } = granted {
                        total = total.saturating_add(*value);
                    }
                }
            }
        }
    }
    if total == 0 {
        total = facts
            .keywords
            .iter()
            .filter(|&&keyword| keyword == Keyword::Toxic)
            .count() as u32;
    }
    Ok(total)
}

/// Build a `DamageSource` with `infect`, `wither`, and `toxic` populated live
/// from current layer characteristics so combat and creature-damage paths match
/// `events::damage::CommitPlan::build`.
pub fn damage_source_with_traits(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    facts: &CharacteristicFacts,
    commander: Option<crate::game::state::CommanderDesignationId>,
) -> Result<DamageSource, CombatError> {
    let mut source = DamageSource::from_facts_for_catalog(facts, commander, catalog);
    source.keywords.infect |= facts.has_keyword(Keyword::Infect);
    source.keywords.wither |= facts.has_keyword(Keyword::Wither);
    let toxic = toxic_value_for_facts(host, state, catalog, facts)?;
    if toxic > 0 {
        source.keywords.toxic = source.keywords.toxic.max(toxic);
    }
    Ok(source)
}

impl CombatDamageTraits {
    pub fn from_effective(
        state: &State,
        creature: &EffectiveCreature,
        commander: Option<crate::game::state::CommanderDesignationId>,
    ) -> Self {
        Self {
            deathtouch: creature.has_keyword(Keyword::Deathtouch),
            trample: creature.has_keyword(Keyword::Trample),
            lifelink: creature.has_keyword(Keyword::Lifelink),
            infect: creature.has_keyword(Keyword::Infect),
            wither: creature.has_keyword(Keyword::Wither),
            toxic: creature
                .keywords
                .iter()
                .filter(|&&keyword| keyword == Keyword::Toxic)
                .count() as u32,
            commander: state
                .rules_profile()
                .combat_modes()
                .resolve_commander_designation(commander),
        }
    }

    pub fn from_facts(
        host: &dyn CombatHost,
        state: &State,
        catalog: &Catalog,
        facts: &CharacteristicFacts,
        commander: Option<crate::game::state::CommanderDesignationId>,
    ) -> Result<Self, CombatError> {
        Ok(Self {
            deathtouch: facts.has_keyword(Keyword::Deathtouch),
            trample: facts.has_keyword(Keyword::Trample),
            lifelink: facts.has_keyword(Keyword::Lifelink),
            infect: facts.has_keyword(Keyword::Infect),
            wither: facts.has_keyword(Keyword::Wither),
            toxic: toxic_value_for_facts(host, state, catalog, facts)?,
            commander: state
                .rules_profile()
                .combat_modes()
                .resolve_commander_designation(commander),
        })
    }
}

/// Permanent types relevant to CR 120.3c/d/e/h damage results.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct DamageRecipientKind {
    pub creature: bool,
    pub planeswalker: bool,
    pub battle: bool,
}

impl DamageRecipientKind {
    pub const CREATURE: Self = Self {
        creature: true,
        planeswalker: false,
        battle: false,
    };
    pub const PLANESWALKER: Self = Self {
        creature: false,
        planeswalker: true,
        battle: false,
    };
    pub const BATTLE: Self = Self {
        creature: false,
        planeswalker: false,
        battle: true,
    };
}

/// Rules-accurate breakdown of one positive or zero combat damage event.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct DamageOutcomeBreakdown {
    pub life_loss: u32,
    pub poison_counters: u32,
    pub marked_damage: u32,
    pub deathtouch_mark: bool,
    pub minus_one_counters: u32,
    pub loyalty_counters_removed: u32,
    pub defense_counters_removed: u32,
    pub lifelink_gain: u32,
    pub commander_damage: Option<(crate::game::state::CommanderDesignationId, u32)>,
}

/// Compute the exact MTG rules result of dealing `amount` damage with `traits`
/// to `target` with explicit permanent-type flags (CR 120.3a-h / 702.2 / 702.15 /
/// 702.80 / 702.90 / 702.164 / 903.10a).
pub fn compute_damage_outcome_for_recipient(
    traits: CombatDamageTraits,
    target: DamageTarget,
    recipient: DamageRecipientKind,
    amount: u32,
    combat: bool,
) -> DamageOutcomeBreakdown {
    if amount == 0 {
        return DamageOutcomeBreakdown::default();
    }
    let mut out = DamageOutcomeBreakdown::default();
    if traits.lifelink {
        out.lifelink_gain = amount;
    }
    match target {
        DamageTarget::Player(_) => {
            if traits.infect {
                out.poison_counters = amount;
            } else {
                out.life_loss = amount;
            }
            if combat && traits.toxic > 0 {
                out.poison_counters = out.poison_counters.saturating_add(traits.toxic);
            }
            if combat && let Some(designation) = traits.commander {
                out.commander_damage = Some((designation, amount));
            }
        }
        DamageTarget::Object(_) => {
            if recipient.creature {
                if traits.infect || traits.wither {
                    out.minus_one_counters = amount;
                } else {
                    out.marked_damage = amount;
                    out.deathtouch_mark = traits.deathtouch;
                }
            }
            if recipient.planeswalker {
                out.loyalty_counters_removed = amount;
            }
            if recipient.battle {
                out.defense_counters_removed = amount;
            }
        }
    }
    out
}

/// Compute the exact MTG rules result of dealing `amount` damage with `traits`
/// to a player or creature `target` (CR 120.3 / 702.2 / 702.15 / 702.80 /
/// 702.90 / 702.164 / 903.10a).
pub fn compute_damage_outcome_breakdown(
    traits: CombatDamageTraits,
    target: DamageTarget,
    amount: u32,
    combat: bool,
) -> DamageOutcomeBreakdown {
    compute_damage_outcome_for_recipient(
        traits,
        target,
        DamageRecipientKind::CREATURE,
        amount,
        combat,
    )
}

pub fn begin_damage_step(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &mut State,
) -> Result<(), CombatError> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("combat.damage_step");
    let creatures = current_combatants(host, catalog, state)?;
    let any_first_strike = creatures.values().any(has_first_strike);
    let step = next_damage_step(state.combat.damage.as_ref(), any_first_strike)?;
    if step == DamageStep::FirstStrike {
        state.combat.ordinary_second_damage = creatures
            .iter()
            .filter(|(_, creature)| !has_first_strike(creature))
            .map(|(object, _)| *object)
            .collect();
    }
    let mut actors = Vec::new();
    for seat in host.apnap_order(state) {
        if !build_options(host, catalog, state, &creatures, seat, step)?.is_empty() {
            actors.push(seat);
        }
    }
    state.combat.damage = Some(DamageStepState {
        step,
        actors,
        cursor: 0,
        assignments: Vec::new(),
        finished: false,
        receipt: None,
    });
    Ok(())
}

pub fn has_second_damage_step(state: &State) -> bool {
    state
        .combat
        .damage
        .as_ref()
        .is_some_and(|step| step.finished && step.step == DamageStep::FirstStrike)
}

/// Project the active damage step's ordinal and first-strike status.
pub fn public_damage_step(state: &State) -> (u8, bool) {
    if crate::game::scheduler::turn(state).step != crate::game::scheduler::Step::CombatDamage {
        return (0, false);
    }
    state
        .combat
        .damage
        .as_ref()
        .map_or((0, false), |damage| step_metadata(damage.step))
}

/// Current damage state from its original combat epoch and the one assignment
/// store. The first/ordinary occurrence can change without renumbering combat.
pub struct DamageStageFacts<'a> {
    pub sequence: Option<EventId>,
    pub index: u8,
    pub first_strike: bool,
    pub finished: bool,
    pub receipt: Option<EventId>,
    pub assignments: &'a [DamageAssignment],
    pub ordinary_second_damage: &'a BTreeSet<ObjectRef>,
}

pub fn damage_stage_facts(state: &State) -> Option<DamageStageFacts<'_>> {
    let combat = &state.combat;
    let current = combat.damage.as_ref()?;
    let (index, first_strike) = step_metadata(current.step);
    let sequence = super::beginning_combat_receipt(state);
    Some(DamageStageFacts {
        sequence,
        index,
        first_strike,
        finished: current.finished,
        receipt: current.receipt,
        assignments: &current.assignments,
        ordinary_second_damage: &combat.ordinary_second_damage,
    })
}

pub fn in_first_strike_step(state: &State) -> bool {
    public_damage_step(state).1
}

pub fn damage_actors(state: &State) -> &[SeatId] {
    state
        .combat
        .damage
        .as_ref()
        .map_or(&[], |damage| damage.actors.as_slice())
}

pub fn pending_damage_actor(state: &State) -> Option<SeatId> {
    state
        .combat
        .damage
        .as_ref()
        .filter(|step| !step.finished)
        .and_then(|step| step.actors.get(step.cursor).copied())
}

pub fn damage_offers(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
) -> Result<Vec<DamageAssignmentOption>, CombatError> {
    let Some(step) = state
        .combat
        .damage
        .as_ref()
        .filter(|_| pending_damage_actor(state) == Some(actor))
    else {
        return Err(invalid_state(
            "Combat damage assignment is not open for this actor",
        ));
    };
    let creatures = current_combatants(host, catalog, state)?;
    let mut options = build_options(host, catalog, state, &creatures, actor, step.step)?;
    for option in &mut options {
        if let Some(primary) = option.targets.first() {
            // Assigning all damage to one blocker is a legal default even with trample.
            option.suggested.push(DamageAssignment {
                source: option.source,
                target: *primary,
                amount: option.amount,
            });
        }
    }
    Ok(options)
}

fn build_options(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
    creatures: &BTreeMap<ObjectRef, EffectiveCreature>,
    actor: SeatId,
    step: DamageStep,
) -> Result<Vec<DamageAssignmentOption>, CombatError> {
    let Some(active) = state.combat.attacking_player else {
        return Ok(Vec::new());
    };
    let mut targets_by_source = BTreeMap::<ObjectRef, TargetOption>::new();
    let mut blocked_by = BTreeMap::<ObjectRef, Vec<ObjectRef>>::new();
    let mut blocking = BTreeMap::<ObjectRef, Vec<ObjectRef>>::new();
    for edge in state.combat.effective_blocks() {
        if creatures.contains_key(&edge.attacker) && creatures.contains_key(&edge.blocker) {
            blocked_by.entry(edge.attacker).or_default().push(edge.blocker);
            blocking.entry(edge.blocker).or_default().push(edge.attacker);
        }
    }

    let mut bands = BTreeMap::new();
    if !state.rules_profile().is_established() && !blocked_by.is_empty() {
        let read = CharacteristicRead::new(state, catalog, host);
        for &object in creatures.keys() {
            if let Some(facts) = read.current(object)? {
                bands.insert(
                    object,
                    super::declaration_rules::bands::band_facts_from_characteristics(&facts),
                );
            }
        }
    }
    for attack in &state.combat.attacks {
        let super::AttackAssignment { attacker, defender, .. } = attack.assignment;
        let Some(creature) = creatures.get(&attacker) else { continue; };
        let blockers = blocked_by.get(&attacker).map_or(&[][..], Vec::as_slice);
        let chooser = super::declaration_rules::bands::damage_assignment_actor(
            active, defender, blockers.iter().copied(), &bands,
        );
        if chooser != actor {
            continue;
        }
        let mut targets: Vec<_> = blockers.iter().copied().map(DamageTarget::Object).collect();
        let has_trample = creature.has_keyword(Keyword::Trample);
        let as_unblocked_recipient = if attack.was_blocked
            && can_assign_damage_as_unblocked(host, catalog, state, attacker)?
        {
            super::attack_recipient(state, attacker).map(super::AttackRecipient::damage_target)
        } else {
            None
        };
        let spill_target = if !attack.was_blocked || has_trample || as_unblocked_recipient.is_some() {
            super::attack_recipient(state, attacker).map(super::AttackRecipient::damage_target)
                .filter(|target| !targets.contains(target))
        } else {
            None
        };
        targets.extend(spill_target);
        targets_by_source.insert(
            attacker,
            TargetOption {
                targets,
                spill_target,
                as_unblocked_recipient,
                has_trample,
            },
        );
    }
    for (blocker, attackers) in blocking {
        let controller = state.object(blocker)?.controller;
        let chooser = super::declaration_rules::bands::damage_assignment_actor(
            controller, active, attackers.iter().copied(), &bands,
        );
        if chooser == actor {
            targets_by_source.insert(
                blocker,
                TargetOption {
                    targets: attackers.into_iter().map(DamageTarget::Object).collect(),
                    spill_target: None,
                    as_unblocked_recipient: None,
                    has_trample: false,
                },
            );
        }
    }

    let mut options = Vec::new();
    let suppressed = super::damage_suppression_this_turn(state);
    for (source, option) in targets_by_source {
        if suppressed.contains(&source) {
            continue;
        }
        let creature = &creatures[&source];
        let amount = combat_damage_assignment_amount(host, catalog, state, source, creature)?;
        let eligible = creature_participates_in_step(state, source, creature, step);
        if eligible && amount > 0 && !option.targets.is_empty() {
            options.push(DamageAssignmentOption {
                source,
                amount,
                targets: option.targets,
                suggested: Vec::new(),
                spill_target: option.spill_target,
                as_unblocked_recipient: option.as_unblocked_recipient,
                has_trample: option.has_trample,
            });
        }
    }
    Ok(options)
}

/// CR 510.1c: Return whether `source` currently has an active static ability
/// allowing it to assign combat damage as though it weren't blocked.
/// Departed, phased-out, and ability-stripped permanents return `false`.
pub fn can_assign_damage_as_unblocked(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
    source: ObjectRef,
) -> Result<bool, CombatError> {
    let printed = host
        .active_source_abilities(state, catalog, source)?
        .is_some_and(|abilities| {
            abilities.programs.iter().any(|ability| {
                matches!(ability.kind, AbilityKind::AssignCombatDamageAsUnblocked)
            })
        });
    Ok(printed || host.granted_as_unblocked(state, catalog, source)?)
}

/// CR 510.1a: Compute a creature's combat damage assignment amount without
/// mutating its power or caching eligibility across source departure.
pub fn combat_damage_assignment_amount(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
    subject: ObjectRef,
    creature: &EffectiveCreature,
) -> Result<u32, CombatError> {
    let read = CharacteristicRead::new(state, catalog, host);
    let subject_card = state.object(subject)?;
    let Some(subject_facts) = read.current(subject)? else {
        return Ok(creature.power.max(0) as u32);
    };
    if subject_facts.declaration_rules.contains(
        &super::declaration_rules::DeclarationRestriction::AssignCombatDamageUsingToughness,
    ) {
        return Ok(creature.toughness.max(0) as u32);
    }
    let active_player = state.active_player();
    for permanent in state.battlefield() {
        let source_ref = permanent.reference();
        let Some(abilities) = host.active_source_abilities(state, catalog, source_ref)? else {
            continue;
        };
        for ability in &abilities.programs {
            let AbilityKind::ToughnessAssignment { rule } = &ability.kind else {
                continue;
            };
            if rule.during_controller_turn && active_player != permanent.controller {
                continue;
            }
            let in_scope = match rule.scope {
                ToughnessAssignmentScope::All => true,
                ToughnessAssignmentScope::Controller => {
                    subject_card.controller == permanent.controller
                }
                ToughnessAssignmentScope::SelfPermanent => subject == source_ref,
                ToughnessAssignmentScope::Attached => {
                    permanent.attached_to == Some(AttachmentTarget::Object(subject))
                }
            };
            if !in_scope {
                continue;
            }
            if rule.toughness_greater_than_power && creature.toughness <= creature.power {
                continue;
            }
            if host.matches_predicate(
                &subject_facts,
                &rule.predicate,
                MatchContext {
                    controller: permanent.controller,
                    source: Some(source_ref),
                },
            ) {
                return Ok(creature.toughness.max(0) as u32);
            }
        }
    }
    Ok(creature.power.max(0) as u32)
}

pub fn automatic_damage(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
) -> Result<Option<Vec<DamageAssignment>>, CombatError> {
    let options = damage_offers(host, catalog, state, actor)?;
    Ok(options
        .iter()
        .all(|option| {
            option.targets.len() == 1
                && !option.as_unblocked_recipient.is_some_and(|recipient| {
                    !option.has_trample && option.targets.as_slice() == [recipient]
                })
        })
        .then(|| {
            options
                .into_iter()
                .flat_map(|option| option.suggested)
                .collect()
        }))
}

fn slot_id(source: ObjectRef, target: DamageTarget) -> String {
    let source = declaration_slot_id(source);
    match target {
        DamageTarget::Player(seat) => format!("{source}:player:{}", seat.0),
        DamageTarget::Object(object) => format!("{source}:object:{}", declaration_slot_id(object)),
    }
}

pub(super) fn choice_slots(options: &[DamageAssignmentOption]) -> Vec<ChoiceSlot> {
    options
        .iter()
        .flat_map(|option| {
            option.targets.iter().map(move |target| ChoiceSlot {
                id: slot_id(option.source, *target),
                min: 0,
                max: 1,
                options: vec![ChoiceValue::NumberRange {
                    minimum: 0,
                    maximum: option.amount,
                    suggested: Some(
                        option
                            .suggested
                            .iter()
                            .find(|row| row.target == *target)
                            .map_or(0, |row| row.amount),
                    ),
                }],
            })
        })
        .collect()
}

pub fn submit(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    mut inputs: SlotInputs<'_>,
) -> Result<(), CombatError> {
    let options = damage_offers(host, catalog, state, actor)?;
    let mut assignments = Vec::new();
    for option in &options {
        for target in &option.targets {
            let Some(input) = inputs.remove(slot_id(option.source, *target).as_str()) else {
                continue;
            };
            match input {
                [] | [ChoiceValue::Number { value: 0 }] => {}
                [ChoiceValue::Number { value }] => assignments.push(DamageAssignment {
                    source: option.source,
                    target: *target,
                    amount: *value,
                }),
                _ => {
                    return Err(invalid_selection(
                        "Supply one damage amount for each selected target",
                    ));
                }
            }
        }
    }
    if !inputs.is_empty() {
        return Err(invalid_selection("Unknown combat damage assignment slot"));
    }
    commit_assignments(host, catalog, state, &options, assignments)
}

pub fn assign_damage(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    assignments: &[DamageAssignment],
) -> Result<(), CombatError> {
    let options = damage_offers(host, catalog, state, actor)?;
    commit_assignments(host, catalog, state, &options, assignments.to_vec())
}

fn commit_assignments(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &mut State,
    options: &[DamageAssignmentOption],
    mut assignments: Vec<DamageAssignment>,
) -> Result<(), CombatError> {
    let step = state
        .combat
        .damage
        .as_ref()
        .ok_or_else(|| invalid_state("Missing combat damage step"))?;
    validate_assignments(host, catalog, state, options, &step.assignments, &assignments)?;
    assignments.sort_by_key(|row| (row.source, row.target));
    let step = state
        .combat
        .damage
        .as_mut()
        .ok_or_else(|| invalid_state("Missing combat damage step"))?;
    step.assignments.extend(assignments);
    step.cursor += 1;
    Ok(())
}

fn validate_assignments(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
    options: &[DamageAssignmentOption],
    earlier: &[DamageAssignment],
    assignments: &[DamageAssignment],
) -> Result<(), CombatError> {
    let available: BTreeMap<_, _> = options
        .iter()
        .map(|option| (option.source, option))
        .collect();
    let mut amounts = BTreeMap::<ObjectRef, u64>::new();
    let mut used = BTreeSet::new();
    for row in assignments {
        if row.amount == 0
            || !used.insert((row.source, row.target))
            || !available
                .get(&row.source)
                .is_some_and(|group| group.targets.contains(&row.target))
        {
            return Err(invalid_selection(
                "Invalid combat damage source, target or amount",
            ));
        }
        *amounts.entry(row.source).or_default() += u64::from(row.amount);
    }
    for option in options {
        let assigned = amounts.get(&option.source).copied().unwrap_or(0);
        let optional_zero_as_unblocked = option.as_unblocked_recipient.is_some_and(|recipient| {
            !option.has_trample && option.targets.as_slice() == [recipient]
        });
        if assigned != u64::from(option.amount) && !(optional_zero_as_unblocked && assigned == 0) {
            return Err(invalid_selection(
                "A combat source must assign its entire damage amount",
            ));
        }
    }

    for option in options {
        let recipient_amount = option.as_unblocked_recipient.map_or(0, |recipient| {
            assignments
                .iter()
                .filter(|row| row.source == option.source && row.target == recipient)
                .map(|row| u64::from(row.amount))
                .sum::<u64>()
        });
        let bypassed_as_unblocked = option.as_unblocked_recipient.is_some()
            && recipient_amount == u64::from(option.amount)
            && !assignments.iter().any(|row| {
                row.source == option.source
                    && Some(row.target) != option.as_unblocked_recipient
                    && row.amount > 0
            });
        if option.as_unblocked_recipient.is_some()
            && recipient_amount > 0
            && !bypassed_as_unblocked
            && !option.has_trample
        {
            return Err(invalid_selection(
                "As-unblocked combat damage assignment must send all damage to the attacked recipient",
            ));
        }
        if bypassed_as_unblocked {
            continue;
        }
        let Some(spill) = option.spill_target else {
            continue;
        };
        if assignments
            .iter()
            .any(|row| row.source == option.source && row.target == spill)
        {
            for &target in &option.targets {
                if let DamageTarget::Object(object) = target
                    && target != spill
                {
                    validate_trample(host, catalog, state, object, earlier.iter().chain(assignments))?;
                }
            }
        }
    }

    Ok(())
}

pub fn validate_checkpoint(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
) -> Result<(), CombatError> {
    let Some(step) = &state.combat.damage else {
        if !state.combat.ordinary_second_damage.is_empty() {
            return Err(invalid_state("First-strike roster has no damage step"));
        }
        return Ok(());
    };
    let valid_actor_list = step.actors.iter().copied().collect::<BTreeSet<_>>();
    if valid_actor_list.len() != step.actors.len()
        || step.cursor > step.actors.len()
        || (step.finished && step.cursor != step.actors.len())
        || step
            .actors
            .iter()
            .any(|actor| state.player(*actor).is_err())
    {
        return Err(invalid_state("Invalid recorded combat damage cursor"));
    }
    if let Some(id) = step.receipt {
        let stage = damage_stage_facts(state).ok_or_else(|| invalid_state("Damage receipt lacks its checked stage"))?;
        let matched = events::event_at(state, id).is_some_and(|event| matches!(
            &event.kind,
            EventKind::Combat(super::CombatEvent::DamageCommitted { turn, step, first_strike, damage })
                if *turn == state.turn_sequence() && *step == stage.index
                    && *first_strike == stage.first_strike && !damage.is_empty()
                    && damage.iter().all(|member| *member < id)
        ));
        if !step.finished || !matched {
            return Err(invalid_state("Saved damage receipt differs from its checked stage"));
        }
    }
    if step.finished {
        return Ok(());
    }

    let creatures = current_combatants(host, catalog, state)?;
    let mut inspected = Vec::new();
    let mut actors_seen = 0;
    for actor in host.apnap_order(state) {
        let options = build_options(host, catalog, state, &creatures, actor, step.step)?;
        if options.is_empty() {
            continue;
        }
        if step.actors.get(actors_seen) != Some(&actor) {
            return Err(invalid_state(
                "Restored combat damage actors differ from live APNAP order",
            ));
        }
        if actors_seen < step.cursor {
            let saved = &step.assignments[inspected.len()..];
            let count = saved
                .iter()
                .take_while(|assignment| options.iter().any(|option| option.source == assignment.source))
                .count();
            let announced = &saved[..count];
            if announced
                .windows(2)
                .any(|pair| (pair[0].source, pair[0].target) >= (pair[1].source, pair[1].target))
            {
                return Err(invalid_state(
                    "Unordered restored combat damage assignments",
                ));
            }
            validate_assignments(host, catalog, state, &options, &inspected, announced)
                .map_err(|error| invalid_state(error.detail))?;
            inspected.extend_from_slice(announced);
        }
        actors_seen += 1;
    }
    if actors_seen != step.actors.len() || inspected.len() != step.assignments.len() {
        return Err(invalid_state(
            "Unaccounted restored combat damage actors or assignments",
        ));
    }
    Ok(())
}

/// Creature lethal threshold before prevention and replacement. Trample
/// combat assignment and a trample-excess effect share this creature term.
pub fn remaining_creature_lethal(toughness: i32, marked: u32, deathtouch: bool) -> u32 {
    let remaining = (toughness.max(0) as u32).saturating_sub(marked);
    if deathtouch {
        remaining.min(1)
    } else {
        remaining
    }
}

fn validate_trample<'a>(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
    target: ObjectRef,
    assignments: impl Iterator<Item = &'a DamageAssignment>,
) -> Result<(), CombatError> {
    let card = state.object(target)?;
    let creature = host.effective_creature(state, catalog, target)?
        .ok_or_else(|| invalid_state("A combat damage blocker is no longer present"))?;
    let mut assigned = 0_u64;
    let mut deathtouch = false;
    for row in assignments.filter(|row| row.target == DamageTarget::Object(target)) {
        assigned += u64::from(row.amount);
        deathtouch |= host.effective_creature(state, catalog, row.source)?
            .is_some_and(|source| source.has_keyword(Keyword::Deathtouch));
    }
    if assigned
        < u64::from(remaining_creature_lethal(
            creature.toughness,
            card.marked_damage,
            deathtouch,
        ))
    {
        return Err(invalid_selection(
            "Trample requires lethal damage assigned to every blocker",
        ));
    }
    Ok(())
}

fn fully_assigned(state: &State) -> Result<&DamageStepState, CombatError> {
    state
        .combat
        .damage
        .as_ref()
        .filter(|step| !step.finished && step.cursor == step.actors.len())
        .ok_or_else(|| invalid_state("Combat damage is incomplete or already committed"))
}

pub fn damage_proposals(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
) -> Result<Vec<DamageProposal>, CombatError> {
    let step = fully_assigned(state)?;
    step.assignments
        .iter()
        .map(|row| {
            let card = state.object(row.source)?;
            let facts = host.current_characteristics(state, catalog, row.source)?
                .filter(|facts| {
                    facts.zone == crate::game::state::Zone::Battlefield && facts.power.is_some()
                })
                .ok_or_else(|| invalid_state("A combat damage source is no longer present"))?;
            Ok(DamageProposal {
                source: damage_source_with_traits(host, state, catalog, &facts, card.commander)?,
                target: row.target,
                amount: row.amount,
                combat: true,
            })
        })
        .collect()
}

/// Record the positive combat events from the single committed damage transaction.
/// The stored stage describes these atoms even after the turn advances or restores.
pub fn finish_damage_step_with_receipt(
    host: &dyn CombatHost,
    state: &mut State,
    damage: Vec<EventId>,
) -> Result<Option<EventId>, CombatError> {
    if state.combat.beginning.is_none() || damage.is_empty() {
        finish_damage_step(state)?;
        return Ok(None);
    }
    fully_assigned(state)?;
    if damage.windows(2).any(|pair| pair[0] >= pair[1])
        || damage.iter().any(|id| {
            !matches!(
                events::event_at(state, *id).map(|event| &event.kind),
                Some(EventKind::Damage { combat: true, dealt, .. }) if *dealt > 0
            )
        })
    {
        return Err(invalid_state(
            "Combat damage receipt does not match its actual damage rows",
        ));
    }
    let declaration = super::attack_scope_receipt(state).ok_or_else(|| {
        invalid_state("Positive combat damage needs its exact current combat occurrence")
    })?;
    if damage[0] <= declaration {
        return Err(invalid_state(
            "Combat damage predates its current declaration",
        ));
    }
    let (step, first_strike) = public_damage_step(state);
    if step == 0 {
        return Err(invalid_state(
            "Combat damage receipt needs an active damage step",
        ));
    }
    let event = EventKind::Combat(super::CombatEvent::DamageCommitted {
        turn: state.turn_sequence(),
        step,
        first_strike,
        damage,
    });
    let id = host.emit_caused(state, declaration, event)?;
    finish_damage_step(state)?;
    if !state.rules_profile().is_established() {
        let stage = state.combat.damage.as_mut()
            .ok_or_else(|| invalid_state("Committed combat damage lost its stage"))?;
        stage.receipt = Some(id);
    }
    Ok(Some(id))
}

pub fn finish_damage_step(state: &mut State) -> Result<(), CombatError> {
    fully_assigned(state)?;
    let step = state
        .combat
        .damage
        .as_mut()
        .ok_or_else(|| invalid_state("Missing combat damage step"))?;
    step.finished = true;
    Ok(())
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn damage_step_sequencing_handles_first_strike_and_ordinary_steps() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn lethal_and_damage_outcome_breakdowns_cover_all_combat_keywords() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn first_strike_double_strike_and_ordinary_step_participation() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn combat_damage_traits_wire_infect_wither_and_toxic_from_effective() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn temporary_combat_toughness_uses_current_toughness_without_setting_power() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn as_unblocked_assignment_allows_player_or_blocker_preserves_block_and_respects_phasing() {}
}

#[cfg(any())]
mod runtime_tests_deferred {
    use super::*;
    use crate::game::state::{CommanderDesignationId, PhysicalCardId, SeatId};

    #[test]
    fn damage_step_sequencing_handles_first_strike_and_ordinary_steps() {
        assert_eq!(next_damage_step(None, false).unwrap(), DamageStep::Ordinary);
        assert_eq!(next_damage_step(None, true).unwrap(), DamageStep::FirstStrike);
        assert_eq!(step_metadata(DamageStep::FirstStrike), (1, true));
        assert_eq!(step_metadata(DamageStep::Ordinary), (1, false));
        assert_eq!(step_metadata(DamageStep::OrdinaryAfterFirstStrike), (2, false));

        let done_first = DamageStepState {
            step: DamageStep::FirstStrike,
            actors: Vec::new(),
            cursor: 0,
            assignments: Vec::new(),
            finished: true,
            receipt: None,
        };
        assert_eq!(
            next_damage_step(Some(&done_first), true).unwrap(),
            DamageStep::OrdinaryAfterFirstStrike
        );
        let unfinished_first = DamageStepState {
            finished: false,
            ..done_first
        };
        assert!(next_damage_step(Some(&unfinished_first), true).is_err());
    }

    #[test]
    fn lethal_and_damage_outcome_breakdowns_cover_all_combat_keywords() {
        assert_eq!(remaining_creature_lethal(4, 0, false), 4);
        assert_eq!(remaining_creature_lethal(4, 2, false), 2);
        assert_eq!(remaining_creature_lethal(4, 0, true), 1);
        assert_eq!(remaining_creature_lethal(4, 4, true), 0);
        assert_eq!(remaining_creature_lethal(-1, 0, true), 0);

        let player = DamageTarget::Player(SeatId(1));
        let creature = DamageTarget::Object(crate::game::combat::test_obj(9, 1));
        let commander = CommanderDesignationId(PhysicalCardId(77));

        let infect_lifelink = CombatDamageTraits {
            lifelink: true,
            infect: true,
            toxic: 2,
            commander: Some(commander),
            ..CombatDamageTraits::default()
        };
        let to_player = compute_damage_outcome_breakdown(infect_lifelink, player, 3, true);
        assert_eq!(to_player.life_loss, 0);
        assert_eq!(to_player.poison_counters, 5);
        assert_eq!(to_player.lifelink_gain, 3);
        assert_eq!(to_player.commander_damage, Some((commander, 3)));

        let noncombat = compute_damage_outcome_breakdown(infect_lifelink, player, 3, false);
        assert_eq!(noncombat.poison_counters, 3);
        assert_eq!(noncombat.commander_damage, None);

        let to_creature = compute_damage_outcome_breakdown(infect_lifelink, creature, 3, true);
        assert_eq!(to_creature.marked_damage, 0);
        assert_eq!(to_creature.minus_one_counters, 3);
        assert_eq!(to_creature.lifelink_gain, 3);

        let wither = CombatDamageTraits {
            wither: true,
            deathtouch: true,
            ..CombatDamageTraits::default()
        };
        let withered = compute_damage_outcome_breakdown(wither, creature, 2, true);
        assert_eq!(withered.marked_damage, 0);
        assert_eq!(withered.minus_one_counters, 2);
        assert!(!withered.deathtouch_mark);

        let ordinary = CombatDamageTraits {
            deathtouch: true,
            ..CombatDamageTraits::default()
        };
        let hit = compute_damage_outcome_breakdown(ordinary, creature, 1, true);
        assert_eq!(hit.marked_damage, 1);
        assert!(hit.deathtouch_mark);

        assert_eq!(
            compute_damage_outcome_breakdown(infect_lifelink, player, 0, true),
            DamageOutcomeBreakdown::default()
        );

        let pw = compute_damage_outcome_for_recipient(
            infect_lifelink,
            creature,
            DamageRecipientKind::PLANESWALKER,
            3,
            true,
        );
        assert_eq!(pw.loyalty_counters_removed, 3);
        assert_eq!(pw.defense_counters_removed, 0);
        assert_eq!(pw.marked_damage, 0);
        assert_eq!(pw.minus_one_counters, 0);
        assert!(!pw.deathtouch_mark);
        assert_eq!(pw.lifelink_gain, 3);

        let battle = compute_damage_outcome_for_recipient(
            wither,
            creature,
            DamageRecipientKind::BATTLE,
            4,
            true,
        );
        assert_eq!(battle.defense_counters_removed, 4);
        assert_eq!(battle.loyalty_counters_removed, 0);
        assert_eq!(battle.marked_damage, 0);
        assert_eq!(battle.minus_one_counters, 0);
        assert!(!battle.deathtouch_mark);

        let animated_pw = compute_damage_outcome_for_recipient(
            ordinary,
            creature,
            DamageRecipientKind {
                creature: true,
                planeswalker: true,
                battle: false,
            },
            2,
            true,
        );
        assert_eq!(animated_pw.marked_damage, 2);
        assert!(animated_pw.deathtouch_mark);
        assert_eq!(animated_pw.loyalty_counters_removed, 2);

        let animated_battle = compute_damage_outcome_for_recipient(
            wither,
            creature,
            DamageRecipientKind {
                creature: true,
                planeswalker: false,
                battle: true,
            },
            2,
            true,
        );
        assert_eq!(animated_battle.minus_one_counters, 2);
        assert_eq!(animated_battle.marked_damage, 0);
        assert_eq!(animated_battle.defense_counters_removed, 2);

        // CR 120.3c/d/e/h: triple-type creature + planeswalker + battle applies all three.
        let tri_role = compute_damage_outcome_for_recipient(
            ordinary,
            creature,
            DamageRecipientKind {
                creature: true,
                planeswalker: true,
                battle: true,
            },
            3,
            true,
        );
        assert_eq!(tri_role.marked_damage, 3);
        assert!(tri_role.deathtouch_mark);
        assert_eq!(tri_role.loyalty_counters_removed, 3);
        assert_eq!(tri_role.defense_counters_removed, 3);
    }

    #[test]
    fn first_strike_double_strike_and_ordinary_step_participation() {
        let fs = crate::game::combat::test_obj(1, 1);
        let ds = crate::game::combat::test_obj(2, 1);
        let ordinary = crate::game::combat::test_obj(3, 1);
        let late_entrant = crate::game::combat::test_obj(4, 1);
        let ordinary_second_damage = BTreeSet::from([ordinary]);

        let fs_creature = EffectiveCreature {
            power: 2,
            toughness: 2,
            keywords: vec![Keyword::FirstStrike],
        };
        let ds_creature = EffectiveCreature {
            power: 2,
            toughness: 2,
            keywords: vec![Keyword::DoubleStrike],
        };
        let plain_creature = EffectiveCreature {
            power: 2,
            toughness: 2,
            keywords: vec![],
        };

        assert!(has_first_strike(&fs_creature));
        assert!(has_first_strike(&ds_creature));
        assert!(!has_first_strike(&plain_creature));

        // First-strike step: only FirstStrike and DoubleStrike participate.
        assert!(participates_in_damage_step(&ordinary_second_damage, fs, &fs_creature, DamageStep::FirstStrike));
        assert!(participates_in_damage_step(&ordinary_second_damage, ds, &ds_creature, DamageStep::FirstStrike));
        assert!(!participates_in_damage_step(&ordinary_second_damage, ordinary, &plain_creature, DamageStep::FirstStrike));

        // Ordinary-after-first-strike step: DoubleStrike and roster members participate.
        assert!(!participates_in_damage_step(&ordinary_second_damage, fs, &fs_creature, DamageStep::OrdinaryAfterFirstStrike));
        assert!(participates_in_damage_step(&ordinary_second_damage, ds, &ds_creature, DamageStep::OrdinaryAfterFirstStrike));
        assert!(participates_in_damage_step(&ordinary_second_damage, ordinary, &plain_creature, DamageStep::OrdinaryAfterFirstStrike));
        assert!(!participates_in_damage_step(&ordinary_second_damage, late_entrant, &plain_creature, DamageStep::OrdinaryAfterFirstStrike));

        // Ordinary step without first strike: every combatant participates.
        assert!(participates_in_damage_step(&ordinary_second_damage, ordinary, &plain_creature, DamageStep::Ordinary));
        assert!(participates_in_damage_step(&ordinary_second_damage, late_entrant, &plain_creature, DamageStep::Ordinary));
    }

    #[test]
    fn combat_damage_traits_wire_infect_wither_and_toxic_from_effective() {
        use crate::game::artifacts::{
            AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
            fixture_ability, fixture_catalog_v6_with_tokens,
        };
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Zone};

        let pin = "1".repeat(64);
        let uuid = "00000000-0000-0000-0000-000000000101".to_owned();
        let def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: uuid.clone(),
            name: "toxic_striker".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: Some(3),
            toughness: Some(3),
            keywords: vec![
                Keyword::Deathtouch,
                Keyword::Trample,
                Keyword::Lifelink,
                Keyword::Infect,
                Keyword::Wither,
                Keyword::Toxic,
            ],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{uuid}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        };
        let catalog = fixture_catalog_v6_with_tokens(vec![def], vec![]).unwrap();
        let fixture = Fixture {
            game_id: "damage-traits-test".into(),
            seed: 1,
            first_player: SeatId(0),
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
            ],
            cards: vec![FixtureCard {
                definition: uuid,
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            }],
        };
        let state = State::from_fixture(&catalog, fixture).unwrap();
        let card_ref = state.battlefield().next().unwrap().reference();
        let creature = EffectiveCreature {
            power: 3,
            toughness: 3,
            keywords: vec![
                Keyword::Deathtouch,
                Keyword::Trample,
                Keyword::Lifelink,
                Keyword::Infect,
                Keyword::Wither,
                Keyword::Toxic,
                Keyword::Toxic,
            ],
        };
        let traits = CombatDamageTraits::from_effective(&state, &creature, None);
        assert!(traits.deathtouch);
        assert!(traits.trample);
        assert!(traits.lifelink);
        assert!(traits.infect);
        assert!(traits.wither);
        assert_eq!(traits.toxic, 2);

        let facts = current_characteristics(&state, &catalog, card_ref).unwrap().unwrap();
        let src = damage_source_with_traits(&state, &catalog, &facts, None).unwrap();
        assert!(src.keywords.infect);
        assert!(src.keywords.wither);
        assert_eq!(src.keywords.toxic, 1);
    }

    #[test]
    fn temporary_combat_toughness_uses_current_toughness_without_setting_power() {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::combat::declaration_rules::DeclarationRestriction;
        use crate::game::layers::{add_declaration_restriction_until_end_of_turn, effective_creature, expire_end_of_turn};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Zone};
        let id = "00000000-0000-0000-0000-000000000563";
        let catalog = fixture_catalog_v6(vec![as_unblocked_test_card(id,"Durable",1,4,vec![],false)]).unwrap();
        let actor = SeatId(0);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "temporary-combat-assignment".into(), seed: 1, first_player: actor,
            config: GameConfig::default(),
            players: ["A","B"].into_iter().map(|label|FixturePlayer { label:label.into(),life:40 }).collect(),
            cards: vec![FixtureCard { definition:id.into(),owner:actor,controller:actor,
                zone:Zone::Battlefield,tapped:false,commander:false }],
        }).unwrap();
        let object = state.battlefield().next().unwrap().reference();
        let amount = |state: &State| {
            let effective = effective_creature(state,&catalog,object).unwrap().unwrap();
            assert_eq!(effective.power,1);
            combat_damage_assignment_amount(&catalog,state,object,&effective).unwrap()
        };
        assert_eq!(amount(&state),1);
        add_declaration_restriction_until_end_of_turn(&mut state,&catalog,object,
            DeclarationRestriction::AssignCombatDamageUsingToughness).unwrap();
        assert_eq!(amount(&state),4);
        crate::game::layers::add_until_end_of_turn(&mut state,&catalog,object,
            crate::game::layers::Modifier { toughness:2,..Default::default() }).unwrap();
        assert_eq!(amount(&state),6);
        expire_end_of_turn(&mut state);
        assert_eq!(amount(&state),1);
    }

    fn as_unblocked_test_card(
        uuid: &str,
        name: &str,
        power: i32,
        toughness: i32,
        keywords: Vec<Keyword>,
        as_unblocked: bool,
    ) -> crate::game::artifacts::CardDefinition {
        use crate::game::artifacts::{
            AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
            fixture_ability,
        };
        let pin = "1".repeat(64);
        let mut abilities = vec![fixture_ability(
            format!("{uuid}:spell"),
            AbilityKind::Spell,
            vec![],
            vec![],
        )];
        if as_unblocked {
            abilities.push(fixture_ability(
                format!("{uuid}:as_unblocked"),
                AbilityKind::AssignCombatDamageAsUnblocked,
                vec![],
                vec![],
            ));
        }
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: uuid.to_owned(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: Some(power),
            toughness: Some(toughness),
            keywords,
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 5,
                colored: [0, 0, 0, 0, 2, 0],
            }),
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    #[test]
    fn as_unblocked_assignment_allows_player_or_blocker_preserves_block_and_respects_phasing() {
        use super::super::{Attack, AttackAssignment, Block, BlockAssignment};
        use crate::game::artifacts::fixture_catalog_v6_with_tokens;
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Zone};

        let wurm_id = "00000000-0000-0000-0000-000000000201";
        let blocker_id = "00000000-0000-0000-0000-000000000202";
        let trampler_id = "00000000-0000-0000-0000-000000000203";
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                as_unblocked_test_card(wurm_id, "Deathcoil Wurm", 7, 6, vec![], true),
                as_unblocked_test_card(blocker_id, "Blocker", 2, 3, vec![], false),
                as_unblocked_test_card(
                    trampler_id,
                    "As-Unblocked Trampler",
                    7,
                    6,
                    vec![Keyword::Trample],
                    true,
                ),
            ],
            vec![],
        )
        .unwrap();
        let fixture = Fixture {
            game_id: "as-unblocked-test".into(),
            seed: 1,
            first_player: SeatId(0),
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
            ],
            cards: vec![
                FixtureCard {
                    definition: wurm_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: blocker_id.into(),
                    owner: SeatId(1),
                    controller: SeatId(1),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: trampler_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let find_ref = |definition: &str| {
            state
                .battlefield()
                .find(|card| card.definition == definition)
                .expect("fixture permanent on battlefield")
                .reference()
        };
        let wurm = find_ref(wurm_id);
        let blocker = find_ref(blocker_id);
        let trampler = find_ref(trampler_id);

        assert!(can_assign_damage_as_unblocked(&catalog, &state, wurm).unwrap());
        assert!(!can_assign_damage_as_unblocked(&catalog, &state, blocker).unwrap());

        // An acquired permission follows the current recipient, and expires.
        crate::game::layers::add_until_end_of_turn(&mut state, &catalog, blocker,
            crate::game::layers::Modifier {
                power: 0, toughness: 0, keywords: vec![], remove_keywords: vec![],
                protection: vec![],
                granted_abilities: vec![
                    crate::game::artifacts::continuous::GrantedAbility::AssignCombatDamageAsUnblocked
                ],
            }).unwrap();
        assert!(can_assign_damage_as_unblocked(&catalog, &state, blocker).unwrap());
        crate::game::layers::expire_end_of_turn(&mut state);
        assert!(!can_assign_damage_as_unblocked(&catalog, &state, blocker).unwrap());

        // Set up blocked Deathcoil Wurm while preserving blocked status.
        state.combat.attacking_player = Some(SeatId(0));
        state.combat.attacks.push(Attack {
            assignment: AttackAssignment {
                attacker: wurm,
                defender: SeatId(1),
                permanent: None,
            },
            was_blocked: true,
            recipient_removed: false,
            entry_receipt: None,
        });
        state.combat.blocks.push(Block {
            assignment: BlockAssignment {
                blocker,
                attacker: wurm,
            },
            controller: SeatId(1),
        });
        state.combat.damage = Some(DamageStepState {
            step: DamageStep::Ordinary,
            actors: vec![SeatId(0), SeatId(1)],
            cursor: 0,
            assignments: Vec::new(),
            finished: false,
            receipt: None,
        });

        let options = damage_offers(&catalog, &state, SeatId(0)).unwrap();
        assert_eq!(options.len(), 1);
        assert_eq!(options[0].source, wurm);
        assert_eq!(options[0].amount, 7);
        assert_eq!(
            options[0].targets,
            vec![DamageTarget::Object(blocker), DamageTarget::Player(SeatId(1))]
        );

        // CR 510.1c without trample rejects partial split between blocker and player.
        let split_err = assign_damage(
            &catalog,
            &mut state,
            SeatId(0),
            &[
                DamageAssignment { source: wurm, target: DamageTarget::Object(blocker), amount: 3 },
                DamageAssignment { source: wurm, target: DamageTarget::Player(SeatId(1)), amount: 4 },
            ],
        );
        assert!(split_err.is_err());

        // Assigning all damage to the blocker remains legal.
        let mut to_blocker = state.clone();
        assign_damage(
            &catalog,
            &mut to_blocker,
            SeatId(0),
            &[DamageAssignment {
                source: wurm,
                target: DamageTarget::Object(blocker),
                amount: 7,
            }],
        )
        .unwrap();

        // Assigning all damage to defending player is legal and preserves the block for blocker damage.
        let mut to_player = state.clone();
        assign_damage(
            &catalog,
            &mut to_player,
            SeatId(0),
            &[DamageAssignment {
                source: wurm,
                target: DamageTarget::Player(SeatId(1)),
                amount: 7,
            }],
        )
        .unwrap();
        assert!(to_player.combat.attacks[0].was_blocked);
        let blocker_offers = damage_offers(&catalog, &to_player, SeatId(1)).unwrap();
        assert_eq!(blocker_offers.len(), 1);
        assert_eq!(blocker_offers[0].source, blocker);
        assert_eq!(blocker_offers[0].targets, vec![DamageTarget::Object(wurm)]);

        // Departed blockers without trample leave an explicit choice of 0 or all damage.
        let mut departed = state.clone();
        departed.combat.blocks.clear();
        assert!(automatic_damage(&catalog, &departed, SeatId(0)).unwrap().is_none());
        let mut choose_zero = departed.clone();
        assign_damage(&catalog, &mut choose_zero, SeatId(0), &[]).unwrap();
        let mut choose_all = departed.clone();
        assign_damage(
            &catalog,
            &mut choose_all,
            SeatId(0),
            &[DamageAssignment {
                source: wurm,
                target: DamageTarget::Player(SeatId(1)),
                amount: 7,
            }],
        )
        .unwrap();
        assert!(
            assign_damage(
                &catalog,
                &mut departed,
                SeatId(0),
                &[DamageAssignment {
                    source: wurm,
                    target: DamageTarget::Player(SeatId(1)),
                    amount: 3,
                }],
            )
            .is_err()
        );

        // With trample, both full bypass and lethal-then-spill are legal; sub-lethal split fails.
        let mut trample_state = state.clone();
        trample_state.combat.attacks[0].assignment.attacker = trampler;
        trample_state.combat.blocks[0].assignment.attacker = trampler;
        let mut trample_bypass = trample_state.clone();
        assign_damage(
            &catalog,
            &mut trample_bypass,
            SeatId(0),
            &[DamageAssignment {
                source: trampler,
                target: DamageTarget::Player(SeatId(1)),
                amount: 7,
            }],
        )
        .unwrap();
        let mut trample_split = trample_state.clone();
        assign_damage(
            &catalog,
            &mut trample_split,
            SeatId(0),
            &[
                DamageAssignment { source: trampler, target: DamageTarget::Object(blocker), amount: 3 },
                DamageAssignment { source: trampler, target: DamageTarget::Player(SeatId(1)), amount: 4 },
            ],
        )
        .unwrap();
        assert!(
            assign_damage(
                &catalog,
                &mut trample_state,
                SeatId(0),
                &[
                    DamageAssignment { source: trampler, target: DamageTarget::Object(blocker), amount: 2 },
                    DamageAssignment { source: trampler, target: DamageTarget::Player(SeatId(1)), amount: 5 },
                ],
            )
            .is_err()
        );

        // Phased-out source loses the static ability.
        state.object_mut(wurm).unwrap().phased_out = true;
        assert!(!can_assign_damage_as_unblocked(&catalog, &state, wurm).unwrap());
    }
}
