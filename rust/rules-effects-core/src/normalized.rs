//! Drive the Catalog-normalized subset and extended zone/return helpers
//! through the ordinary event owners.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use std::collections::{BTreeMap, BTreeSet};

use crate::host::{DamageDraft, DamageProgress, EffectsCoreHost, LifeBatch, LifeGainPlan, Modifier, ScheduledCleanup, ZoneProgress};
use np_rules_state_data::scheduler::turn_agenda::DelayedCleanupKind;
use super::{
    EffectProgress, batch::canonical, bindings, cause, completed, effect_error, finish_damage,
    finish_zone_change, invalid_artifact, invalid_state, publish_draws_to,
};
use np_rules_state_data::artifacts::instruction::{EntryCounterOperand, LinkedReturnDestination};
use np_rules_state_data::artifacts::instruction_path::InstructionPath;
use np_rules_state_data::artifacts::{Catalog, CounterKind};
use np_rules_state_data::events::{self, ZoneArrival, ZoneOptions, ZoneProposal};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ExileLinkLifetime, ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{Error, Target};

pub fn prepare(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<Option<canonical::PreparedCanonicalEffect>, Error> {
    let ability = super::resolution_ability(host, catalog, entry)?
        .ok_or_else(|| invalid_state("normalized instruction has no exact ability identity"))?;
    if !entry.reflexive_body.is_empty() {
        use np_rules_state_data::artifacts::quantity::{AmountExpr, BoundAmountRef};
        use np_rules_state_data::artifacts::{Operation, RecipientRef};
        if catalog.schema_version() < 6 || path.root() != 0 || !path.children().is_empty()
            || entry.object.kind != np_rules_state_data::scheduler::StackKind::TriggeredAbility
        {
            return Err(invalid_state("paid reflexive damage lost its resolution frame"));
        }
        let [parent] = ability.instructions.as_slice() else {
            return Err(invalid_state("paid reflexive damage lost its parent"));
        };
        let child = parent.paid_creature_power_reflexive()
            .ok_or_else(|| invalid_state("paid reflexive damage lacks its authored sacrifice"))?;
        if entry.reflexive_body.as_slice() != std::slice::from_ref(child) {
            return Err(invalid_state("paid reflexive damage differs from its authored body"));
        }
        let operation = super::reflexive_operation_at(entry, path)?;
        let Operation::DamageAmount { target: 0, amount: amount @ AmountExpr::Captured(
            BoundAmountRef::ReflexiveSacrificedCreaturePower { .. },
        ) } = operation else {
            return Err(invalid_state("paid reflexive damage lacks its creature power operand"));
        };
        let binding = super::batch::Binding::new(host, state, catalog, entry);
        let amount = super::amounts::magnitude(host, state, catalog, entry, amount)?;
        let targets = binding.bind_damage_targets(&[RecipientRef::AnnouncedTarget { slot: 0 }])?;
        let proposals = if amount == 0 || targets.is_empty() {
            Vec::new()
        } else {
            super::batch::uniform_damage_proposals(binding.source()?, targets, amount)
        };
        return Ok(Some(canonical::PreparedCanonicalEffect::Damage(proposals)));
    }
    let current = super::current_instruction(host, catalog, entry)?
        .ok_or_else(|| invalid_state("normalized instruction has no exact selected body"))?;
    if path.root() != current.path.root() {
        return Err(invalid_state(
            "normalized instruction path does not match the active root instruction",
        ));
    }
    if let np_rules_state_data::artifacts::Operation::DrawIfAnotherCreatureDiedAttacking { otherwise_damage } =
        current.operation
    {
        if !path.children().is_empty() || current.mode.is_some() {
            return Err(invalid_state("death combat result changed its authored path"));
        }
        return host.death_combat_prepare(state, catalog, entry, *otherwise_damage).map(Some);
    }
    // One legal target lets the spell resolve. Its other clause must still
    // skip a target that became illegal, even if that incarnation exists.
    use np_rules_state_data::artifacts::{Operation, target_plan::OrderedDrawTargetPlan};
    if let Operation::DamageNonbasicDestroyTargetController { amount } = current.operation
        && path.children().is_empty()
    {
        let mut proposals = Vec::new();
        if let Some(facts) = host.zone_results_destroy_target_facts(state, catalog, entry)?
            && !facts.basic && state.player(facts.controller)?.in_game
        {
            let source = bindings::source_facts(host, state, catalog, entry)?
                .ok_or_else(|| invalid_state("nonbasic destruction damage lost its source"))?;
            proposals.push(events::DamageProposal {
                source, target: events::DamageTarget::Player(facts.controller),
                amount: *amount, combat: false,
            });
        }
        return Ok(Some(canonical::PreparedCanonicalEffect::Damage(proposals)));
    }
    if path.children().is_empty()
        && OrderedDrawTargetPlan::for_body(current.body).is_some()
        && let Some(slot) = current.operation.target_slot()
    {
        let requirement = ability.targets.get(slot)
            .ok_or_else(|| invalid_state("ordered draw spell lost a declared target slot"))?;
        let legal = if let Some(target) = bindings::current_bound_target(state, entry, slot)? {
            host.target_is_legal(
                state, catalog, bindings::target_context(entry), requirement, &target,
            )?
        } else {
            false
        };
        if !legal {
            use canonical::PreparedCanonicalEffect;
            return Ok(Some(match current.operation {
                Operation::DrawFor { .. } | Operation::DrawForAmount { .. } =>
                    PreparedCanonicalEffect::DrawMany { plan: Vec::new() },
                Operation::DamageAmount { .. } => PreparedCanonicalEffect::Damage(Vec::new()),
                Operation::DestructionBatch { .. } => PreparedCanonicalEffect::Destruction(Vec::new()),
                _ => return Err(invalid_state("ordered draw spell has an unknown targeted clause")),
            }));
        }
    }
    let ability = &ability.id;
    let mode = current.mode;
    let effect = match mode {
        Some(mode) => catalog.normalized_effect_in_mode(ability, mode, path),
        None => catalog.normalized_effect(ability, path),
    }
    .ok_or_else(|| {
        invalid_state("normalized instruction is absent from the authenticated catalog path")
    })?;
    canonical::prepare(host, state, catalog, entry, effect, cause(entry))
}

/// Start and resume through the same normalized damage and result owner.
pub fn finish_damage_for_operation(
    host: &dyn EffectsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    progress: DamageProgress,
    operation: &np_rules_state_data::artifacts::Operation,
) -> Result<EffectProgress, Error> {
    use np_rules_state_data::artifacts::{Operation, recipient::DamageBatchFollowup};

    if matches!(operation, Operation::OptionalWholeHandRedraw { .. }) {
        let current = super::current_instruction(host, catalog, entry)?
            .ok_or_else(|| invalid_state("Optional redraw lost its damage instruction"))?;
        return host.discard_hands_optional_finish_damage(state, catalog, entry, &current.path, progress);
    }
    if let Operation::TargetedDamageWithExcessPowerAndTrample { target, .. } = operation {
        let DamageProgress::Complete(draft) = progress else {
            return finish_damage(host, state, catalog, entry, progress);
        };
        let Some(Target::Object { object }) = entry.object.targets.get(usize::from(*target)) else {
            return Err(invalid_state("excess creature pump lost its announced creature"));
        };
        let excess = committed_excess_damage(host, state, catalog, entry, &draft, Some(*object))?;
        let power = i32::try_from(excess).map_err(|_| invalid_state("excess damage exceeds the native power range"))?;
        host.commit_damage_with_catalog_cause(state, catalog, draft, cause(entry))
            .map_err(|error| effect_error(entry, error))?;
        let mut recipients = host.live_battlefield_creatures(state, catalog, None)?;
        recipients.retain(|object| state.object(*object).is_ok_and(|card| card.controller == entry.object.controller));
        host.add_until_end_of_turn_set(state, catalog, &recipients,
            Modifier { power, keywords: vec![np_rules_state_data::artifacts::Keyword::Trample],
                ..Default::default() })?;
        return Ok(completed(true));
    }

    if let Operation::TargetedDamageWithExcessTreasure {
        target, token, announced_creature_only, ..
    } = operation {
        let DamageProgress::Complete(draft) = progress else {
            return finish_damage(host, state, catalog, entry, progress);
        };
        let announced = if *announced_creature_only {
            let Some(np_rules_state_data::wire::Target::Object { object }) = entry.object.targets.get(usize::from(*target)) else {
                return Err(invalid_state("excess treasure lost its original creature target"));
            };
            Some(*object)
        } else { None };
        let count = committed_excess_damage(host, state, catalog, entry, &draft, announced)?;
        host.commit_damage_with_catalog_cause(state, catalog, draft, cause(entry))
            .map_err(|error| effect_error(entry, error))?;
        if count > 0 && state.player(entry.object.controller).is_ok_and(|player| player.in_game) {
            host.create_predefined_ability_tokens_with_flags(
                state, catalog, entry, token, None, count, true, false, None,
            )?;
        }
        return Ok(completed(true));
    }

    let followup = match operation {
        Operation::DamageBatchWithFollowup { followup, .. } => *followup,
        Operation::AnnouncedXCreatureCohortDamage {
            cohort: np_rules_state_data::artifacts::instruction::CreatureDamageCohort::SharesColorWithLifeGain,
        } => DamageBatchFollowup::GainLifeEqualToDealt,
        Operation::DamageEntrantWithDinosaurPower => DamageBatchFollowup::BoostSourceOnDinosaurDamage,
        Operation::TargetedDamageWithLifeGain { .. } => DamageBatchFollowup::GainLifeEqualToDealt,
        Operation::TargetedDamageWithExcessLifeGain { .. } => DamageBatchFollowup::GainLifeEqualToExcessDealt,
        _ => return finish_damage(host, state, catalog, entry, progress),
    };
    finish_damage_with_followup(host, state, catalog, entry, progress, followup)
}

pub fn execute(
    host: &dyn EffectsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<Option<EffectProgress>, Error> {
    use canonical::PreparedCanonicalEffect::{Damage, Destruction, Draw, DrawMany, Life};

    Ok(match prepare(host, state, catalog, entry, path)? {
        Some(Damage(proposals)) => {
            if proposals.is_empty() {
                Some(completed(false))
            } else {
                let progress = host.prepare_damage_with_catalog(state, catalog, proposals)
                    .map_err(|error| effect_error(entry, error))?;
                if entry.reflexive_body.is_empty() {
                    let operation = super::path::operation_at(host, catalog, entry, path)?;
                    Some(finish_damage_for_operation(host, state, catalog, entry, progress, operation)?)
                } else {
                    Some(finish_damage(host, state, catalog, entry, progress)?)
                }
            }
        }
        Some(Destruction(proposals)) => {
            if proposals.is_empty() {
                Some(completed(false))
            } else {
                let draft = host.prepare_destructions(state, catalog, proposals, Vec::new())
                    .map_err(|error| effect_error(entry, error))?;
                let demands = host.zone_results_departure_demands(catalog, entry, Some(path))?;
                host.commit_destructions_with_demands(state, catalog, draft, demands)
                    .map_err(|error| effect_error(entry, error))?;
                Some(completed(true))
            }
        }
        Some(Draw { seat, amount }) => {
            if amount == 0 {
                Some(completed(false))
            } else if catalog.schema_version() >= 5 {
                Some(host.draws_start(state, catalog, entry, seat, amount)?)
            } else {
                publish_draws_to(host, state, catalog, entry, seat, amount)?;
                Some(completed(true))
            }
        }
        Some(DrawMany { plan }) => {
            if plan.is_empty() {
                Some(completed(false))
            } else if catalog.schema_version() >= 5 {
                Some(host.draws_start_many(state, catalog, entry, plan)?)
            } else {
                for (seat, amount) in plan {
                    publish_draws_to(host, state, catalog, entry, seat, amount)?;
                }
                Some(completed(true))
            }
        }
        Some(Life(plan)) => {
            if plan.losses.is_empty() && matches!(plan.gain, LifeGainPlan::None) {
                Some(completed(false))
            } else {
                host.apply_life_batch(state, catalog, plan)
                    .map_err(|error| effect_error(entry, error))?;
                Some(completed(true))
            }
        }
        None => None,
    })
}

/// Continue replacement choices normally and apply the rider only to the
/// original damage rows. Damage introduced by a prevention effect is excluded.
fn finish_damage_with_followup(
    host: &dyn EffectsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    progress: DamageProgress,
    followup: np_rules_state_data::artifacts::recipient::DamageBatchFollowup,
) -> Result<EffectProgress, Error> {
    use np_rules_state_data::artifacts::instruction::DeathExileScope;
    use np_rules_state_data::artifacts::recipient::DamageBatchFollowup;
    use LifeGainPlan;

    let DamageProgress::Complete(draft) = progress else {
        return finish_damage(host, state, catalog, entry, progress);
    };
    let (gain, marks) = match followup {
        DamageBatchFollowup::BoostSourceOnDinosaurDamage => {
            let mut dealt_to_dinosaur = false;
            for (target, _, _) in draft.original_positive_damage(entry.object.source) {
                let events::DamageTarget::Object(object) = target else { continue };
                if host.current_characteristics(state, catalog, object)?
                    .is_some_and(|facts| facts.all_creature_types
                        || facts.subtypes.iter().any(|name| name.eq_ignore_ascii_case("dinosaur")))
                {
                    dealt_to_dinosaur = true;
                    break;
                }
            }
            host.commit_damage_with_catalog_cause(state, catalog, draft, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            if dealt_to_dinosaur
                && let Some(source) = bindings::live_battlefield_source(state, entry)
            {
                host.add_until_end_of_turn(state, catalog, source,
                    Modifier { power: 2, ..Default::default() })?;
            }
            return Ok(completed(true));
        }
        DamageBatchFollowup::TapOriginalRecipients => {
            let recipients = draft.originally_proposed_objects();
            host.commit_damage_with_catalog_cause(state, catalog, draft, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            let live = recipients.into_iter().filter(|&object| state.object(object).is_ok_and(|card| {
                card.zone == Zone::Battlefield && !card.phased_out && !card.tapped
            })).collect::<Vec<_>>();
            host.commit_public_tap_state_snapshot(state, catalog, &live, true)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(true));
        }
        DamageBatchFollowup::GainLifeEqualToDealt => {
            (draft.original_dealt_by(entry.object.source).map_err(|error| effect_error(entry, error))?, Vec::new())
        }
        DamageBatchFollowup::GainLifeEqualToExcessDealt => {
            (committed_excess_damage(host, state, catalog, entry, &draft, None)?, Vec::new())
        }
        DamageBatchFollowup::ExileDealtCreaturesOnDeath => (0, draft.original_damaged_creatures()),
    };
    let source = if gain > 0 {
        bindings::source_facts(host, state, catalog, entry)?
    } else {
        None
    };
    host.commit_damage_with_catalog_cause(state, catalog, draft, cause(entry))
        .map_err(|error| effect_error(entry, error))?;
    if gain > 0 && state.player(entry.object.controller).is_ok_and(|player| player.in_game) {
        host.apply_life_batch(state, catalog, LifeBatch {
            losses: Vec::new(), gain: LifeGainPlan::Fixed { seat: entry.object.controller, amount: gain },
            source, cause: cause(entry),
        }).map_err(|error| effect_error(entry, error))?;
    }
    let turn = state.turn_sequence();
    for object in marks {
        if state.object(object).is_ok_and(|card| card.zone == Zone::Battlefield) {
            host.mark_death_exile(&mut state.death_exile_marks, object,
                DeathExileScope::DealtCreatureIncarnations, turn);
        }
    }
    Ok(completed(true))
}

/// Compute lethal damage before committing the marks or counter removal. Redirected
/// original damage measures the actual recipient, and prevention replies remain held.
pub fn committed_excess_damage(
    host: &dyn EffectsCoreHost,
    state: &State, catalog: &Catalog, entry: &StackEntry, draft: &DamageDraft,
    only_recipient: Option<np_rules_state_data::state::ObjectRef>,
) -> Result<u32, Error> {
    let mut dealt = BTreeMap::new();
    for (target, amount, deathtouch) in draft.original_positive_damage(entry.object.source) {
        let events::DamageTarget::Object(object) = target else { continue; };
        if only_recipient.is_some_and(|original| original != object) {
            continue;
        }
        let (total, has_deathtouch) = dealt.entry(object).or_insert((0u32, false));
        *total = total.checked_add(amount).ok_or_else(|| invalid_state("excess damage exceeds u32"))?;
        *has_deathtouch |= deathtouch;
    }
    dealt.into_iter().try_fold(0u32, |total, (object, (amount, deathtouch))| {
        let facts = host.current_characteristics(state, catalog, object)?
            .ok_or_else(|| invalid_state("excess damage lost its committed recipient"))?;
        let lethal = super::batch::grouped_excess_threshold(state, &facts, deathtouch)?;
        total.checked_add(amount.saturating_sub(lethal))
            .ok_or_else(|| invalid_state("excess damage exceeds u32"))
    })
}

/// Build zone proposals and options for `Operation::ReturnLinkedExiled` using
/// exact live exiled occurrences bound to `(entry.object.source, lifetime)`.
pub fn prepare_return_linked_exiled(
    host: &dyn EffectsCoreHost,
    state: &State,
    entry: &StackEntry,
    lifetime: ExileLinkLifetime,
    destination: LinkedReturnDestination,
    tapped: bool,
) -> Result<(Vec<ZoneProposal>, ZoneOptions), Error> {
    if tapped && destination == LinkedReturnDestination::Hand {
        return Err(invalid_artifact(
            "linked exile returned to hand cannot enter tapped",
        ));
    }
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("linked exile return lacks its exact source incarnation"))?;
    if !state.recognized_incarnation(source) {
        return Err(invalid_state(
            "linked exile return references an unrecognized source incarnation",
        ));
    }
    if destination == LinkedReturnDestination::BattlefieldController
        && !state
            .player(entry.object.controller)
            .is_ok_and(|player| player.in_game)
    {
        return Err(invalid_state(
            "linked exile return controller is out of the game",
        ));
    }
    let targets = state.linked_exile_return_targets(source, lifetime);
    let mut proposals = Vec::with_capacity(targets.len());
    let mut enters_tapped = Vec::new();
    for (subject, owner) in targets {
        let (zone, controller) = match destination {
            LinkedReturnDestination::BattlefieldOwner => (Zone::Battlefield, Some(owner)),
            LinkedReturnDestination::BattlefieldController => {
                (Zone::Battlefield, Some(entry.object.controller))
            }
            LinkedReturnDestination::Hand => (Zone::Hand, None),
        };
        proposals.push(
            ZoneProposal::for_object(state, subject, zone, controller)
                .map_err(|error| effect_error(entry, error))?,
        );
        if tapped && zone == Zone::Battlefield {
            enters_tapped.push(subject);
        }
    }
    let options = ZoneOptions {
        enters_tapped,
        cause: cause(entry),
        ..ZoneOptions::default()
    };
    Ok((proposals, options))
}

/// Real execution helper for `Operation::ReturnLinkedExiled`.
/// Drains remaining links for `(source, lifetime)` strictly after commit (never
/// before a pending zone replacement choice resolves).
pub fn execute_return_linked_exiled(
    host: &dyn EffectsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    lifetime: ExileLinkLifetime,
    destination: LinkedReturnDestination,
    tapped: bool,
) -> Result<EffectProgress, Error> {
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("linked exile return lacks its exact source incarnation"))?;
    let (proposals, options) =
        prepare_return_linked_exiled(host, state, entry, lifetime, destination, tapped)?;
    if proposals.is_empty() {
        let _ = state.drain_exile_links_for_source(source, lifetime);
        return Ok(completed(false));
    }
    let progress = host.prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    match progress {
        ZoneProgress::Complete(draft) => {
            let arrivals =
                host.commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
                    .map_err(|error| effect_error(entry, error))?;
            let _ = state.drain_exile_links_for_source(source, lifetime);
            Ok(completed(!arrivals.is_empty()))
        }
        awaiting @ ZoneProgress::Awaiting(_) => {
            finish_zone_change(host, state, catalog, entry, Some(path), awaiting)
        }
    }
}

/// Options governing multi-target graveyard-to-battlefield reanimation.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct ReanimateOptions {
    pub(crate) controller: Option<SeatId>,
    pub(crate) tapped: bool,
    pub(crate) entry_counter: Option<EntryCounterOperand>,
    pub(crate) finality: bool,
    pub(crate) own_graveyard_only: bool,
    pub(crate) cleanup: Option<DelayedCleanupKind>,
}

/// Result of executing `ReanimateTargets`, carrying committed arrivals and
/// any scheduled delayed cleanup record.
#[derive(Clone, Debug)]
pub struct ReanimateExecutionResult {
    pub(crate) progress: EffectProgress,
    pub(crate) arrivals: Vec<ZoneArrival>,
    pub(crate) scheduled_cleanup: Option<ScheduledCleanup>,
}

/// Build zone proposals and options for `Operation::ReanimateTargets` under
/// the requested controller, tapped state, and entry-counter options.
/// Delegates target legality checks to `State::validate_reanimate_target`.
pub fn prepare_reanimate_targets(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    target_slots: &[u8],
    options: &ReanimateOptions,
) -> Result<(Vec<ZoneProposal>, ZoneOptions), Error> {
    if target_slots.is_empty() {
        return Err(invalid_artifact(
            "multi-target reanimate requires at least one target slot",
        ));
    }
    let mut seen_slots = BTreeSet::new();
    for &slot in target_slots {
        if !seen_slots.insert(slot) {
            return Err(invalid_artifact(
                "multi-target reanimate cannot repeat a target slot",
            ));
        }
    }
    if let Some(counter) = options.entry_counter {
        counter.validate()?;
    }
    let controller = options.controller.unwrap_or(entry.object.controller);
    if !state.player(controller).is_ok_and(|player| player.in_game) {
        return Err(invalid_state("reanimation controller is out of the game"));
    }
    let mut seen_objects = BTreeSet::new();
    let mut proposals = Vec::with_capacity(target_slots.len());
    let mut enters_tapped = Vec::new();
    let mut entry_counters = Vec::new();
    for &slot in target_slots {
        let Some(target) = bindings::current_bound_target(state, entry, usize::from(slot))? else {
            continue;
        };
        let Target::Object { object } = target else {
            return Err(invalid_state(
                "reanimation requires announced object incarnations",
            ));
        };
        if !seen_objects.insert(object) {
            return Err(invalid_state(
                "multi-target reanimate repeats an exact graveyard occurrence",
            ));
        }
        let Ok(card) = state.object(object) else {
            continue;
        };
        if card.zone != Zone::Graveyard || card.phased_out {
            continue;
        }
        host.validate_reanimate_target(state, catalog, object)
            .map_err(|error| effect_error(entry, error))?;
        if options.own_graveyard_only && card.owner != controller {
            return Err(invalid_state(
                "reanimation lost its original own graveyard binding",
            ));
        }
        proposals.push(
            ZoneProposal::for_object(state, object, Zone::Battlefield, Some(controller))
                .map_err(|error| effect_error(entry, error))?,
        );
        if options.tapped {
            enters_tapped.push(object);
        }
        if let Some(counter) = options.entry_counter {
            entry_counters.push(events::ConditionalEntryCounter {
                object,
                kind: counter.kind,
                count: counter.count,
                required_type: Some(counter.required_type), required_subtype: None,
            });
        }
    }
    let zone_options = ZoneOptions {
        attacking_hand_entry: None,
        enchantment_return: None,
        declared_back_land: None,
        distinct_land_entry: None,
        throne_entry: None,
        fixed_entry_counter: None,
        reanimated_form: None,
        enters_tapped,
        entry_counters,
        cause: cause(entry),
        library_positions: Vec::new(),
        milled: false,
        enters_transformed: Vec::new(),
        counterless_stun_return: None,
    };
    Ok((proposals, zone_options))
}

/// Real execution helper for `Operation::ReanimateTargets`.
/// Places finality counters on all battlefield arrivals (regardless of card type)
/// without colliding with `ZoneOptions::entry_counters` uniqueness, and schedules
/// any requested delayed cleanup record strictly after commit.
pub fn execute_reanimate_targets(
    host: &dyn EffectsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    target_slots: &[u8],
    options: &ReanimateOptions,
) -> Result<ReanimateExecutionResult, Error> {
    let controller = options.controller.unwrap_or(entry.object.controller);
    let (proposals, zone_options) =
        prepare_reanimate_targets(host, state, catalog, entry, target_slots, options)?;
    if proposals.is_empty() {
        return Ok(ReanimateExecutionResult {
            progress: completed(false),
            arrivals: Vec::new(),
            scheduled_cleanup: None,
        });
    }
    let progress = host.prepare_zone_with_options(state, catalog, proposals, zone_options)
        .map_err(|error| effect_error(entry, error))?;
    match progress {
        ZoneProgress::Complete(draft) => {
            let arrivals =
                host.commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
                    .map_err(|error| effect_error(entry, error))?;
            let battlefield_arrivals: Vec<ObjectRef> = arrivals
                .iter()
                .filter(|arrival| arrival.destination == Zone::Battlefield)
                .map(|arrival| arrival.object)
                .collect();
            if options.finality && !battlefield_arrivals.is_empty() {
                let legs: Vec<crate::host::ResolvedCounterLeg> = battlefield_arrivals
                    .iter()
                    .copied()
                    .filter(|&object| !state.has_finality_counter(object))
                    .map(|object| crate::host::ResolvedCounterLeg {
                        object,
                        counter: CounterKind::Finality,
                        direction: crate::host::CounterDirection::Place,
                        amount: 1,
                        cause: cause(entry),
                    })
                    .collect();
                if !legs.is_empty() {
                    let prepared = host.prepare_resolved_counters_with_actor(
                        state,
                        legs,
                        Some(entry.object.controller),
                    )
                        .map_err(|error| effect_error(entry, error))?;
                    host.commit_counters_recording_types(state, Some(catalog), prepared)
                        .map_err(|error| effect_error(entry, error))?;
                }
            }
            let scheduled_cleanup = match options.cleanup {
                Some(kind) if !battlefield_arrivals.is_empty() => {
                    let cause_event = cause(entry).ok_or_else(|| {
                        invalid_state("reanimation delayed cleanup lacks its committed cause event")
                    })?;
                    Some(
                        host.delayed_schedule_cleanup_for_kind(
                            state,
                            catalog,
                            controller,
                            &battlefield_arrivals,
                            kind,
                            cause_event,
                            None,
                        )
                        .map_err(|error| effect_error(entry, error))?,
                    )
                }
                _ => None,
            };
            Ok(ReanimateExecutionResult {
                progress: completed(!arrivals.is_empty()),
                arrivals,
                scheduled_cleanup,
            })
        }
        awaiting @ ZoneProgress::Awaiting(_) => Ok(ReanimateExecutionResult {
            progress: finish_zone_change(host, state, catalog, entry, Some(path), awaiting)?,
            arrivals: Vec::new(),
            scheduled_cleanup: None,
        }),
    }
}

/// Direct `EffectProgress` wrapper matching `Operation::ReanimateTargets`.
#[allow(dead_code)]
pub fn execute_reanimate_targets_op(
    host: &dyn EffectsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    target_slots: &[u8],
    tapped: bool,
    entry_counter: Option<EntryCounterOperand>,
) -> Result<EffectProgress, Error> {
    let options = ReanimateOptions {
        controller: Some(entry.object.controller),
        tapped,
        entry_counter,
        finality: false,
        own_graveyard_only: false,
        cleanup: None,
    };
    Ok(execute_reanimate_targets(host, state, catalog, entry, path, target_slots, &options)?.progress)
}
